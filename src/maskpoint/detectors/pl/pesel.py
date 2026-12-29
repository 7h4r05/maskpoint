"""Polish national ID."""

from datetime import date

from maskpoint.detectors._base import SEP, Detector, digits, weighted


def _valid(value: str) -> bool:
    d = digits(value)
    if len(d) != 11 or (10 - weighted(d, (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)) % 10) % 10 != d[10]:
        return False
    month = d[2] * 10 + d[3]
    # The century is encoded by adding 80, 0, 20, 40 or 60 to the month.
    century = {4: 1800, 0: 1900, 1: 2000, 2: 2100, 3: 2200}[month // 20]
    try:
        date(century + d[0] * 10 + d[1], month % 20, d[4] * 10 + d[5])
    except ValueError:
        return False
    return True


def Pesel() -> Detector:
    """Polish national ID. Checks the checksum and the encoded birth date."""
    return Detector("PESEL", rf"(?<![0-9])[0-9]{{6}}{SEP}[0-9]{{5}}(?![0-9])", 12, _valid)
