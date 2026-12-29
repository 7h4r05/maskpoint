"""Polish business ID."""

from maskpoint.detectors._base import Detector, digits, weighted


def _valid(value: str) -> bool:
    d = digits(value)
    if not any(d):
        return False
    if len(d) == 9:
        return weighted(d, (8, 9, 2, 3, 4, 5, 6, 7)) % 11 % 10 == d[8]
    weights = (2, 4, 8, 5, 0, 9, 7, 3, 6, 1, 2, 4, 8)
    return len(d) == 14 and weighted(d, weights) % 11 % 10 == d[13]


def Regon() -> Detector:
    """Polish business ID. Needs the word REGON shortly before the number."""
    return Detector(
        "REGON",
        r"(?<![^\W_])REGON[^0-9\n]{0,24}(?P<value>[0-9]{14}|[0-9]{9})(?![0-9])",
        43,
        _valid,
    )
