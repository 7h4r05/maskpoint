"""Polish tax ID."""

from maskpoint.detectors._base import Detector, digits, weighted

_FORMATTED = r"[0-9]{3}-[0-9]{3}-[0-9]{2}-[0-9]{2}|[0-9]{3}-[0-9]{2}-[0-9]{2}-[0-9]{3}"


def _valid(value: str) -> bool:
    d = digits(value)
    return len(d) == 10 and any(d) and weighted(d, (6, 5, 7, 2, 3, 4, 5, 6, 7)) % 11 == d[9]


def Nip() -> Detector:
    """Polish tax ID.

    One in eleven random 10-digit numbers passes the NIP checksum, so a bare number
    is masked only with evidence: dashes, a ``PL`` prefix, or the word NIP shortly
    before it (a dict key or field name counts).
    """
    return Detector(
        "NIP",
        r"(?<![^\W_])NIP[^0-9\n]{0,24}(?P<value>[0-9](?:[ \u00a0-]?[0-9]){9})(?![0-9])"
        rf"|(?<![0-9-])(?P<value>{_FORMATTED})(?![0-9-])"
        r"|(?<![^\W_])(?P<value>PL ?[0-9]{10})(?![0-9])",
        46,
        _valid,
    )
