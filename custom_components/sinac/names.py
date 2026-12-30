"""Names that SINAC writes in capitals."""

from __future__ import annotations

_LOWERCASE = frozenset(
    {"a", "al", "de", "del", "dels", "des", "do", "dos", "da", "das", "e", "el", "els", "en"}
    | {"i", "l", "la", "las", "les", "lo", "los", "o", "os", "sa", "ses", "y"}
)


def place_name(text: str) -> str:
    """Return a name that SINAC writes in capitals as it is usually written."""
    words = text.title().split()
    return " ".join(
        word.lower() if index and word.lower() in _LOWERCASE else word
        for index, word in enumerate(words)
    )
