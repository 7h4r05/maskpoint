"""One exact value."""

import regex

from maskpoint.detectors._base import Detector


def Literal(value: str, name: str = "SECRET") -> Detector:
    """One exact value, for example an API key."""
    if not value:
        raise ValueError("value must not be empty")
    return Detector(name, regex.escape(value), len(value), ignore_case=False)
