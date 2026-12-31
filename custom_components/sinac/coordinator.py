"""Checks of one network, always in the background."""

from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import replace
from datetime import timedelta
from math import ceil
from time import monotonic
from typing import TYPE_CHECKING, NoReturn, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
    UpdateFailedUnreachable,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from sinac import (
    NetworkReport,
    SinacConnectionError,
    SinacError,
    SinacResponseError,
)

from .const import (
    CHECK_INTERVAL,
    CONF_MUNICIPALITY,
    CONF_NETWORK,
    DOMAIN,
    FAILURES_BEFORE_ISSUE,
    ISSUE_NETWORK_GONE,
    ISSUE_NO_ANALYSES,
    ISSUE_NOT_RESPONDING,
    ISSUE_WEBSITE_CHANGED,
    ISSUES,
    MIN_FORCED_INTERVAL,
    MIN_REQUEST_INTERVAL,
    OUTAGE_BEFORE_ISSUE,
    RETRY_INTERVALS,
    SLOW_CHECK_INTERVAL,
    SLOW_REPORT_SECONDS,
    STARTUP_DELAY_SECONDS,
)
from .history import SinacHistory
from .store import Problem, SinacState, SinacStore

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.core import HomeAssistant

    from sinac import SinacClient

_LOGGER = logging.getLogger(__name__)

# One request to SINAC at a time, whatever the number of networks.
_TURN: HassKey[asyncio.Lock] = HassKey(f"{DOMAIN}_turn")
# The timers of the coordinator may fire up to a second early.
_TIMER_MARGIN = timedelta(seconds=5)

type SinacConfigEntry = ConfigEntry[SinacCoordinator]


class SinacCoordinator(DataUpdateCoordinator[SinacState]):
    """Keep the last report of a network.

    ``data`` always has a state: SINAC publishes analyses that stay true when it
    does not answer, so a failure never removes the last report.
    """

    config_entry: SinacConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SinacConfigEntry,
        client: SinacClient,
        store: SinacStore,
        state: SinacState,
    ) -> None:
        """Initialize the coordinator with the stored state."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN)
        self.client = client
        self.data = state
        self._store = store
        self._municipality: str = entry.data[CONF_MUNICIPALITY]
        self._network_id: int = entry.data[CONF_NETWORK]
        self.turn = hass.data.setdefault(_TURN, asyncio.Lock())
        self._checking = False
        self._forced = False
        self.history = SinacHistory(hass, self)
        self.last_update_success = state.problem is None
        self._schedule(state.next_check)
        if hass.state is not CoreState.running and self.update_interval is not None:
            # The checks that are due wait until Home Assistant has started.
            delay = timedelta(seconds=random.randint(*STARTUP_DELAY_SECONDS))  # noqa: S311
            self.update_interval = max(self.update_interval, delay)
        self._update_issues()

    @callback
    def _schedule(self, next_check: datetime | None) -> None:
        now = dt_util.utcnow()
        self.update_interval = max((next_check or now) - now, timedelta()) + _TIMER_MARGIN

    @callback
    def async_force_refresh(self) -> None:
        """Ask SINAC now, in the background: it can take minutes to answer.

        Raises:
            HomeAssistantError: if SINAC is being asked or has just been asked.

        """
        if self._checking or self._forced:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="already_checking")
        attempted_at = self.data.attempted_at
        if attempted_at is not None:
            wait = attempted_at + MIN_FORCED_INTERVAL - dt_util.utcnow()
            if wait > timedelta():
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="checked_recently",
                    translation_placeholders={"minutes": str(ceil(wait / timedelta(minutes=1)))},
                )
        self._forced = True
        self.config_entry.async_create_background_task(
            self.hass, self.async_refresh(), f"{DOMAIN}_forced_refresh"
        )

    @override
    async def _async_update_data(self) -> SinacState:
        # An unexpected exception must not repeat the request at once.
        self.update_interval = RETRY_INTERVALS[-1]
        forced, self._forced = self._forced, False
        self._checking = True
        try:
            return await self._async_check(forced=forced)
        finally:
            self._checking = False

    async def _async_check(self, *, forced: bool) -> SinacState:
        async with self.turn:
            now = dt_util.utcnow()
            state = self.data
            if (
                not forced
                and state.attempted_at is not None
                and state.next_check is not None
                and now < state.next_check
                and now - state.attempted_at < MIN_REQUEST_INTERVAL
            ):
                _LOGGER.debug("Ignoring the request: SINAC was asked less than an hour ago")
                self._schedule(state.next_check)
                if state.problem is not None:
                    self._raise(state)
                return state
            started = monotonic()
            try:
                report = await self.client.get_report(self._municipality, self._network_id)
            except SinacError as err:
                await self._async_failed(now, err)
            return await self._async_succeeded(now, report, monotonic() - started)

    async def _async_succeeded(
        self, now: datetime, report: NetworkReport, seconds: float
    ) -> SinacState:
        """Keep a new report."""
        latest = report.latest
        bulletin_id = sampling_point = None
        if latest is not None and latest.id == self.data.bulletin_id:
            bulletin_id, sampling_point = latest.id, self.data.sampling_point
        elif latest is not None:
            try:
                detail = await self.client.get_bulletin(
                    self._municipality, self._network_id, latest.id
                )
            except SinacError as err:  # optional: it is requested again the next time
                _LOGGER.debug("Could not read the last analysis: %s", err)
            else:
                bulletin_id, sampling_point = latest.id, detail.sampling_point
        slow = seconds >= SLOW_REPORT_SECONDS
        interval = SLOW_CHECK_INTERVAL if slow else CHECK_INTERVAL
        await self._async_keep(
            SinacState(
                report=report,
                bulletin_id=bulletin_id,
                sampling_point=sampling_point,
                checked_at=dt_util.utcnow(),
                attempted_at=now,
                next_check=dt_util.utcnow() + interval,
                report_seconds=round(seconds, 1),
            )
        )
        return self.data

    async def _async_failed(self, now: datetime, err: SinacError) -> NoReturn:
        """Keep the last report and try again later."""
        failures = self.data.failures + 1
        problem = Problem.UNAVAILABLE
        if isinstance(err, SinacResponseError):
            problem = Problem.WEBSITE_CHANGED
        elif (
            failures >= FAILURES_BEFORE_ISSUE
            and not isinstance(err, SinacConnectionError)
            and await self._async_network_is_gone()
        ):
            problem = Problem.NETWORK_GONE
        interval = RETRY_INTERVALS[min(failures, len(RETRY_INTERVALS)) - 1]
        await self._async_keep(
            replace(
                self.data,
                attempted_at=now,
                next_check=dt_util.utcnow() + interval,
                failures=failures,
                failing_since=self.data.failing_since or now,
                problem=problem,
                error=str(err),
            )
        )
        self._raise(self.data)

    async def _async_network_is_gone(self) -> bool:
        """Tell a network that no longer exists from a failure of SINAC.

        SINAC answers both with the same page, so the list of networks decides.
        """
        try:
            networks = await self.client.get_networks(self._municipality)
        except SinacError:
            return False
        return bool(networks) and all(item.id != self._network_id for item in networks)

    async def _async_keep(self, state: SinacState) -> None:
        self.data = state
        self._schedule(state.next_check)
        self._update_issues()
        await self._store.async_save(state)

    @staticmethod
    def _raise(state: SinacState) -> NoReturn:
        unreachable = state.problem is Problem.UNAVAILABLE
        raise (UpdateFailedUnreachable if unreachable else UpdateFailed)(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": state.error or ""},
        )

    @callback
    def _current_issue(self) -> str | None:
        state = self.data
        if state.problem is Problem.NETWORK_GONE:
            return ISSUE_NETWORK_GONE
        if state.problem is Problem.WEBSITE_CHANGED and state.failures >= FAILURES_BEFORE_ISSUE:
            return ISSUE_WEBSITE_CHANGED
        if (
            state.failing_since is not None
            and dt_util.utcnow() - state.failing_since >= OUTAGE_BEFORE_ISSUE
        ):
            return ISSUE_NOT_RESPONDING
        if state.problem is None and state.report is not None and not state.report.bulletins:
            return ISSUE_NO_ANALYSES
        return None

    @callback
    def _update_issues(self) -> None:
        current = self._current_issue()
        entry = self.config_entry
        for issue in ISSUES:
            issue_id = f"{issue}_{entry.entry_id}"
            if issue == current:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    config_entry_id=entry.entry_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=issue,
                    translation_placeholders={"title": entry.title},
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
