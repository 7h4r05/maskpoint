"""Redaction of strings, nested objects and text that arrives in pieces."""

from __future__ import annotations

import copy
import dataclasses
import datetime
import decimal
import enum
import uuid
import warnings
from collections import deque
from collections.abc import Iterable, Mapping
from pathlib import PurePath
from typing import Any

from langchain_core.messages import BaseMessage
from langgraph.types import Send
from pydantic import BaseModel

from maskpoint.detectors import Detector, default_detectors

__all__ = ["MaskpointWarning", "Redactor", "StreamRedactor"]

_ATOMIC = (
    type(None), bool, int, float, complex, bytes, bytearray, decimal.Decimal, datetime.date,
    datetime.time, datetime.timedelta, datetime.tzinfo, uuid.UUID, enum.Enum, PurePath, type,
)  # fmt: skip
# Identifiers that link messages to each other. Changing one side breaks the pair.
_MESSAGE_IDS = frozenset({"id", "type", "tool_call_id", "tool_use_id"})
_CONTEXT = 8


class MaskpointWarning(UserWarning):
    """Maskpoint met an object that it cannot look into."""


@dataclasses.dataclass(frozen=True)
class _Span:
    start: int
    end: int
    name: str
    match_start: int  # differs from start if the pattern needs a word before the value


class Redactor:
    """Mask sensitive values in strings and nested objects.

    Inputs are never modified: changed objects are copied, unchanged ones are
    returned as they are.
    """

    def __init__(
        self, detectors: Iterable[Detector] | None = None, *, placeholder: str = "[{name}]"
    ) -> None:
        self.detectors = tuple(default_detectors() if detectors is None else detectors)
        if not self.detectors:
            raise ValueError("At least one detector is required")
        self.placeholder = placeholder
        self._opaque: set[type] = set()

    def redact_text(self, text: str, *, context: str | None = None) -> str:
        """Mask one string. ``context`` is a label such as a dict key."""
        if not text:
            return text
        if context is None:
            return self._render(text, 0, len(text), self._spans(text))
        prefix = f"{context}: "
        full = prefix + text
        spans = self._spans(full)
        if any(s.start < len(prefix) < s.end for s in spans):
            spans = self._spans(full, len(prefix))
        return self._render(full, len(prefix), len(full), spans)

    def redact(self, obj: Any) -> Any:
        """Mask every string inside ``obj``."""
        return self._walk(obj, None, frozenset())

    def _spans(self, text: str, pos: int = 0) -> list[_Span]:
        found: list[_Span] = []
        for detector in self.detectors:
            at = pos
            while m := detector.compiled.search(text, at):
                group = "value" if "value" in detector.compiled.groupindex else 0
                start, end = m.span(group)
                if detector.accepts(text[start:end]):
                    found.append(_Span(start, end, detector.name, m.start()))
                    at = m.end()
                else:
                    at = m.start() + 1
        found.sort(key=lambda s: (s.start, -s.end))
        merged: list[_Span] = []
        for span in found:
            if merged and span.start < merged[-1].end:
                # Overlap: cover both, so that no part of either value survives.
                last = merged[-1]
                begin = min(last.match_start, span.match_start)
                merged[-1] = _Span(last.start, max(last.end, span.end), last.name, begin)
            else:
                merged.append(span)
        return merged

    def _render(self, text: str, start: int, end: int, spans: list[_Span]) -> str:
        out: list[str] = []
        at = start
        for span in spans:
            if span.start < at or span.end > end:
                continue
            out += (text[at : span.start], self.placeholder.format(name=span.name))
            at = span.end
        out.append(text[at:end])
        return "".join(out)

    def _undecided(self, text: str, pos: int) -> int:
        """First position where a value may have begun but not yet ended."""
        first = len(text)
        for detector in self.detectors:
            for start in range(max(pos, len(text) - 2 * detector.max_length), first):
                m = detector.compiled.match(text, start, partial=True)
                if m is None:
                    continue
                tail = text[m.end() :]
                # "a@b.co" may still grow into "a@b.co.uk", so wait for whitespace.
                open_ended = len(tail) < detector.max_length and not any(map(str.isspace, tail))
                if m.partial or open_ended:
                    first = start
                    break
        return first

    def _walk(self, obj: Any, key: str | None, skip: frozenset[str]) -> Any:
        if isinstance(obj, str):
            if isinstance(obj, enum.Enum):
                return obj
            new = self.redact_text(obj, context=key)
            return obj if new == obj else new
        if isinstance(obj, _ATOMIC):
            return obj
        if isinstance(obj, BaseMessage):
            return self._fields(obj, type(obj).model_fields, _MESSAGE_IDS, _MESSAGE_IDS)
        if isinstance(obj, BaseModel):
            names = [*type(obj).model_fields, *(obj.model_extra or {})]
            return self._fields(obj, names, frozenset(), skip)
        if isinstance(obj, Mapping):
            return self._mapping(obj, skip)
        if isinstance(obj, (list, tuple, set, frozenset, deque)):
            return self._sequence(obj, key, skip)
        if isinstance(obj, BaseException):
            # LangGraph stores a failed node's exception as its repr().
            text = repr(obj)
            new = self.redact_text(text)
            return obj if new == text else new
        if dataclasses.is_dataclass(obj):
            return self._fields(obj, [f.name for f in dataclasses.fields(obj)], frozenset(), skip)
        if isinstance(obj, Send):
            return self._fields(obj, ["arg"], frozenset(), skip)
        if type(obj) not in self._opaque:
            self._opaque.add(type(obj))
            warnings.warn(
                f"maskpoint cannot look inside {type(obj).__qualname__}; "
                "it is passed through unmasked",
                MaskpointWarning,
                stacklevel=2,
            )
        return obj

    def _fields(
        self, obj: Any, names: Iterable[str], keep: frozenset[str], skip: frozenset[str]
    ) -> Any:
        changes = {}
        for name in names:
            if name in keep or not hasattr(obj, name):
                continue
            old = getattr(obj, name)
            new = self._walk(old, name, skip)
            if new is not old:
                changes[name] = new
        if not changes:
            return obj
        if isinstance(obj, BaseModel):
            return obj.model_copy(update=changes)
        clone = copy.copy(obj)
        for name, value in changes.items():
            object.__setattr__(clone, name, value)
        return clone

    def _mapping(self, obj: Mapping[Any, Any], skip: frozenset[str]) -> Any:
        items: dict[Any, Any] = {}
        changed = False
        for k, v in obj.items():
            new_k = self._walk(k, None, skip) if isinstance(k, (str, tuple)) else k
            if k in skip and isinstance(v, str):
                new_v = v
            else:
                new_v = self._walk(v, k if isinstance(k, str) else None, skip)
            changed = changed or new_k is not k or new_v is not v
            base, n = new_k, 2
            while new_k in items:  # two masked keys must not overwrite each other
                new_k, n = f"{base}#{n}", n + 1
            items[new_k] = new_v
        if not changed:
            return obj
        if type(obj) is dict or not isinstance(obj, dict):
            return items
        clone = copy.copy(obj)  # keeps defaultdict, OrderedDict and similar types
        clone.clear()
        clone.update(items)
        return clone

    def _sequence(self, obj: Any, key: str | None, skip: frozenset[str]) -> Any:
        items = [self._walk(v, key, skip) for v in obj]
        if all(new is old for new, old in zip(items, obj, strict=True)):
            return obj
        if isinstance(obj, tuple) and hasattr(obj, "_fields"):
            return type(obj)(*items)
        if isinstance(obj, deque):
            return deque(items, obj.maxlen)
        return type(obj)(items)


class StreamRedactor:
    """Mask text that arrives in pieces, even if a value is split between them.

    Text that could be the start of a sensitive value is held back until it is clear
    whether it is one. Everything else is released at once.
    """

    def __init__(self, redactor: Redactor) -> None:
        self._redactor = redactor
        self._buffer = ""
        self._done = 0  # already released; kept only as context

    def feed(self, text: str) -> str:
        """Add a piece and return the text that is safe to show."""
        self._buffer += text
        spans = self._redactor._spans(self._buffer, self._done)
        cut = self._redactor._undecided(self._buffer, self._done)
        # Never cut through a match, nor between a value and the word that identifies it.
        while crossing := [s.match_start for s in spans if s.match_start < cut < s.end]:
            cut = min(crossing)
        return self._release(cut, spans)

    def flush(self) -> str:
        """Return what is still held back. Call it once the text is complete."""
        return self._release(len(self._buffer), self._redactor._spans(self._buffer, self._done))

    def _release(self, cut: int, spans: list[_Span]) -> str:
        out = self._redactor._render(self._buffer, self._done, cut, spans)
        drop = max(0, cut - _CONTEXT)
        self._buffer = self._buffer[drop:]
        self._done = cut - drop
        return out
