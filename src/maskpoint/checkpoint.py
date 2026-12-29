"""Redaction of everything a LangGraph checkpointer writes."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, TypeVar

from langgraph.checkpoint.base import BaseCheckpointSaver

from maskpoint.detectors import Detector
from maskpoint.redactor import Redactor

__all__ = ["redact_checkpointer"]

S = TypeVar("S", bound=BaseCheckpointSaver)

# LangGraph uses these to find and order checkpoints.
_METADATA_KEEP = frozenset(
    {"source", "step", "parents", "run_id", "thread_id", "checkpoint_id", "checkpoint_ns"}
)


class _RedactingMixin:
    # This works on the arguments and not in the serializer, because PostgresSaver
    # writes plain strings and metadata to JSONB without calling the serializer.
    _maskpoint: Redactor

    def _mask_checkpoint(self, checkpoint: Any) -> Any:
        values = checkpoint.get("channel_values")
        if not values:
            return checkpoint
        # Channel names stay as they are; only their contents are masked.
        masked = {k: self._maskpoint._walk(v, k, frozenset()) for k, v in values.items()}
        return {**checkpoint, "channel_values": masked}

    def _mask_metadata(self, metadata: Any) -> Any:
        return {
            k: v if k in _METADATA_KEEP else self._maskpoint._walk(v, k, frozenset())
            for k, v in metadata.items()
        }

    def _mask_config(self, config: Any) -> Any:
        # Savers copy config["metadata"] and custom configurable keys into the row.
        config = dict(config)
        for part in ("metadata", "configurable"):
            if config.get(part):
                config[part] = {
                    k: self._maskpoint._walk(v, k, frozenset())
                    if isinstance(v, (str, dict, list, tuple))
                    and k not in _METADATA_KEEP
                    and not k.startswith("__")
                    else v
                    for k, v in config[part].items()
                }
        return config

    def _mask_writes(self, writes: Sequence[tuple[str, Any]]) -> list[tuple[str, Any]]:
        return [(c, self._maskpoint._walk(v, c, frozenset())) for c, v in writes]

    def put(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        return super().put(  # type: ignore[misc]
            self._mask_config(config),
            self._mask_checkpoint(checkpoint),
            self._mask_metadata(metadata),
            new_versions,
        )

    async def aput(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        return await super().aput(  # type: ignore[misc]
            self._mask_config(config),
            self._mask_checkpoint(checkpoint),
            self._mask_metadata(metadata),
            new_versions,
        )

    def put_writes(self, config: Any, writes: Any, task_id: str, task_path: str = "") -> None:
        super().put_writes(config, self._mask_writes(writes), task_id, task_path)  # type: ignore[misc]

    async def aput_writes(
        self, config: Any, writes: Any, task_id: str, task_path: str = ""
    ) -> None:
        await super().aput_writes(  # type: ignore[misc]
            config, self._mask_writes(writes), task_id, task_path
        )


def redact_checkpointer(
    checkpointer: S, detectors: Iterable[Detector] | Redactor | None = None
) -> S:
    """Return a copy of ``checkpointer`` that masks data before writing it.

    The copy shares the connection with the original. Nodes still see the raw values
    during a run; a run that resumes from a checkpoint sees the masked ones.
    """
    if not isinstance(checkpointer, BaseCheckpointSaver):
        raise TypeError(f"Expected a LangGraph checkpointer, got {type(checkpointer).__name__}")
    if isinstance(checkpointer, _RedactingMixin):
        raise ValueError("This checkpointer is already protected by maskpoint")
    redactor = detectors if isinstance(detectors, Redactor) else Redactor(detectors)
    cls = type(checkpointer)
    redacting: Any = type(f"Redacting{cls.__name__}", (_RedactingMixin, cls), {})
    clone = redacting.__new__(redacting)
    clone.__dict__.update(checkpointer.__dict__)
    clone._maskpoint = redactor
    return clone
