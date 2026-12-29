"""The ``Detector`` class and helpers shared by the detector modules."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import regex

# One optional separator between groups of digits.
SEP = r"[ \u00a0-]?"


@dataclass(frozen=True)
class Detector:
    """Find one kind of sensitive value.

    Args:
        name: Shown in the placeholder, e.g. ``PESEL`` becomes ``[PESEL]``.
        pattern: Regular expression. If it has a group called ``value``, only that
            group is masked; the rest is context.
        max_length: Longest text the whole pattern can match. Streaming uses it to
            decide how much text may have to be held back.
        validate: Optional extra check, such as a checksum.
    """

    name: str
    pattern: str
    max_length: int
    validate: Callable[[str], bool] | None = None
    ignore_case: bool = True
    compiled: Any = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.max_length < 1:
            raise ValueError("max_length must be at least 1")
        flags = regex.IGNORECASE if self.ignore_case else 0
        compiled = regex.compile(self.pattern, flags)
        if compiled.match(""):
            raise ValueError(f"Detector {self.name!r} must not match an empty string")
        object.__setattr__(self, "compiled", compiled)

    def accepts(self, value: str) -> bool:
        return self.validate is None or self.validate(value)


def digits(value: str) -> list[int]:
    return [int(c) for c in value if c in "0123456789"]


def weighted(numbers: list[int], weights: tuple[int, ...]) -> int:
    return sum(n * w for n, w in zip(numbers, weights, strict=False))
