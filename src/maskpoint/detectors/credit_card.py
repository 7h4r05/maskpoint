"""Payment card number."""

from maskpoint.detectors._base import Detector, digits


def _valid(value: str) -> bool:
    d = digits(value)
    if not any(d):
        return False
    doubled = [x * 2 - 9 if x > 4 else x * 2 for x in d[-2::-2]]
    return (sum(d[-1::-2]) + sum(doubled)) % 10 == 0


def CreditCard() -> Detector:
    """Payment card number with a valid Luhn checksum, unbroken or in printed groups."""
    # Only real groupings: a looser pattern would swallow a CVV or a quantity after the
    # number, fail the checksum and let the card through.
    sep = r"[ \u00a0-]"
    return Detector(
        "CARD",
        r"(?<![0-9])(?:[0-9]{13,19}"
        rf"|[0-9]{{4}}(?:{sep}[0-9]{{4}}){{3}}"
        rf"|[0-9]{{4}}{sep}[0-9]{{6}}{sep}[0-9]{{5}})(?![0-9])",
        19,
        _valid,
    )
