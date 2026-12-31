"""Constants for the SINAC integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "sinac"

CONF_COMMUNITY: Final = "community"
CONF_PROVINCE: Final = "province"
CONF_MUNICIPALITY: Final = "municipality"
CONF_MUNICIPALITY_NAME: Final = "municipality_name"
CONF_NETWORK: Final = "network"
CONF_NETWORK_NAME: Final = "network_name"

# Its networks are in SINAC, but the analyses arrive about a year late.
BASQUE_COUNTRY: Final = "16"

ATTRIBUTION: Final = "Fuente: SINAC, Ministerio de Sanidad. Integración no oficial."
SINAC_URL: Final = (
    "https://sinac.sanidad.gob.es/CiudadanoWeb/ciudadano/informacionAbastecimientoActionEntrada.do"
)

# The report of a big city keeps SINAC busy for minutes, so it is requested less often.
CHECK_INTERVAL: Final = timedelta(days=1)
SLOW_CHECK_INTERVAL: Final = timedelta(days=3)
SLOW_REPORT_SECONDS: Final = 60
RETRY_INTERVALS: Final = (
    timedelta(hours=1),
    timedelta(hours=6),
    timedelta(hours=12),
    timedelta(days=1),
)
MIN_REQUEST_INTERVAL: Final = timedelta(hours=1)
# The button skips the interval above, but SINAC is a public service.
MIN_FORCED_INTERVAL: Final = timedelta(minutes=10)
STARTUP_DELAY_SECONDS: Final = (60, 600)

# The previous analyses are requested once, one by one. A report lists about 25 at most.
HISTORY_PAUSE_SECONDS: Final = 12
HISTORY_WAKE_SECONDS: Final = 5
HISTORY_BUSY_SECONDS: Final = 60
HISTORY_ATTEMPTS: Final = 3
# The recorder writes the statistics of an hour just after it ends.
HISTORY_SETTLE_MINUTES: Final = 5

FAILURES_BEFORE_ISSUE: Final = 3
OUTAGE_BEFORE_ISSUE: Final = timedelta(days=14)

ISSUE_NETWORK_GONE: Final = "network_gone"
ISSUE_NO_ANALYSES: Final = "no_analyses"
ISSUE_NOT_RESPONDING: Final = "not_responding"
ISSUE_WEBSITE_CHANGED: Final = "website_changed"
ISSUES: Final = (
    ISSUE_NETWORK_GONE,
    ISSUE_NO_ANALYSES,
    ISSUE_NOT_RESPONDING,
    ISSUE_WEBSITE_CHANGED,
)

# Every network needs at least one complete analysis a year, except the smallest ones.
MAX_AGE: Final = timedelta(days=730)
