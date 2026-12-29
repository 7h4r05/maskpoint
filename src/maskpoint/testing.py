"""Assertions that a known secret was neither stored nor streamed."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from langchain_core.messages import BaseMessage
from langgraph.checkpoint.base import BaseCheckpointSaver

__all__ = ["assert_not_persisted", "assert_not_streamed"]


def assert_not_persisted(
    checkpointer: BaseCheckpointSaver, config: Any, secrets: Iterable[str]
) -> None:
    """Fail if a secret is in any checkpoint, pending write or metadata of a thread."""
    saved = list(checkpointer.list(config))
    if not saved:
        raise AssertionError("No checkpoints found; the test proves nothing. Check thread_id.")
    wanted = _wanted(secrets)
    for item in saved:
        where = item.config["configurable"]["checkpoint_id"]
        parts = {
            "state": item.checkpoint.get("channel_values"),
            "metadata": item.metadata,
            "pending writes": item.pending_writes,
        }
        for part, value in parts.items():
            text = repr(value)
            for number, secret in enumerate(wanted, 1):
                if secret in text:
                    raise AssertionError(f"Secret #{number} is in the {part} of checkpoint {where}")


def assert_not_streamed(chunks: Iterable[Any], secrets: Iterable[str]) -> None:
    """Fail if a secret can be read from ``stream_mode="messages"`` output.

    Pieces of the same message are joined first, so a split secret is found too.
    """
    texts: dict[Any, str] = defaultdict(str)
    count = 0
    for item in chunks:
        message = item[0] if isinstance(item, tuple) else item
        if not isinstance(message, BaseMessage):
            raise TypeError('Pass the output of stream_mode="messages"')
        count += 1
        texts[message.id] += message.text if isinstance(message.text, str) else ""
        for call in getattr(message, "tool_call_chunks", []):
            texts[message.id, call.get("index")] += call.get("args") or ""
        texts[message.id, "raw"] += repr(message.content)
    if not count:
        raise AssertionError("The stream is empty; the test proves nothing.")
    for number, secret in enumerate(_wanted(secrets), 1):
        if any(secret in text for text in texts.values()):
            raise AssertionError(f"Secret #{number} was streamed")


def _wanted(secrets: Iterable[str]) -> list[str]:
    wanted = [secrets] if isinstance(secrets, str) else list(secrets)
    if not wanted or not all(wanted):
        raise ValueError("Pass at least one non-empty secret")
    return wanted
