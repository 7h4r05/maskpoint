"""Detectors: a bounded pattern plus an optional checksum.

Import detectors from here. The modules inside this package are not public.
"""

from maskpoint.detectors._base import Detector
from maskpoint.detectors.credit_card import CreditCard
from maskpoint.detectors.email import Email
from maskpoint.detectors.literal import Literal
from maskpoint.detectors.pl.iban import IbanPl
from maskpoint.detectors.pl.nip import Nip
from maskpoint.detectors.pl.pesel import Pesel
from maskpoint.detectors.pl.regon import Regon

__all__ = [
    "CreditCard",
    "Detector",
    "Email",
    "IbanPl",
    "Literal",
    "Nip",
    "Pesel",
    "Regon",
    "default_detectors",
]


def default_detectors() -> list[Detector]:
    return [Pesel(), Nip(), Regon(), IbanPl(), Email(), CreditCard()]
