"""Polish bank account number."""

from maskpoint.detectors._base import SEP, Detector, digits


def _valid(value: str) -> bool:
    d = "".join(map(str, digits(value)))
    # "PL" is 2521 in the IBAN checksum.
    return len(d) == 26 and int(d[2:] + "2521" + d[:2]) % 97 == 1


def IbanPl() -> Detector:
    """Polish bank account number, with or without the ``PL`` prefix."""
    return Detector(
        "IBAN",
        rf"(?<![^\W_])(?:PL{SEP})?[0-9]{{2}}(?:{SEP}[0-9]{{4}}){{6}}(?![0-9])",
        35,
        _valid,
    )
