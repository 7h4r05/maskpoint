"""Email address."""

from maskpoint.detectors._base import Detector


def Email() -> Detector:
    """Email address. Checks the format only."""
    return Detector(
        "EMAIL",
        r"[\w.+%-]{1,64}@(?:[\w-]{1,63}\.){1,8}[^\W\d_]{2,24}",
        601,  # 64 + 1 (@) + 8 * 64 + 24
    )
