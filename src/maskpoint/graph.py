"""A compiled graph whose checkpoints, results and streams are masked."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Iterator
from typing import Any

from langchain_core.messages import AIMessageChunk
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.pregel import Pregel

from maskpoint.checkpoint import _RedactingMixin, redact_checkpointer
from maskpoint.detectors import Detector
from maskpoint.redactor import Redactor, StreamRedactor

__all__ = ["ProtectedGraph", "protect"]

_MODES = frozenset({"values", "updates", "messages", "custom", "checkpoints", "tasks", "debug"})
_PASS = frozenset(
    {
        "aget_graph", "aget_state", "aget_state_history", "aupdate_state", "checkpointer",
        "get_graph", "get_input_jsonschema", "get_output_jsonschema", "get_state",
        "get_state_history", "name", "store", "update_state",
    }
)  # fmt: skip
_BLOCK_TEXT = ("text", "thinking", "reasoning", "partial_json", "args", "input")


class _MessageStream:
    """Masks the chunks of ``stream_mode="messages"``."""

    def __init__(self, redactor: Redactor) -> None:
        self._redactor = redactor
        # (namespace, message id) -> field -> redactor
        self._open: dict[Any, dict[Any, StreamRedactor]] = {}
        self._last: dict[Any, tuple[AIMessageChunk, Any]] = {}

    def feed(self, ns: Any, message: Any, meta: Any) -> list[tuple[Any, Any]]:
        meta = self._redactor.redact(meta)
        if not isinstance(message, AIMessageChunk):
            return [(self._redactor.redact(message), meta)]
        key = (ns, message.id)
        fields = self._open.setdefault(key, {})
        last = message.chunk_position == "last"
        touched: set[Any] = set()

        def mask(name: Any, text: str) -> str:
            stream = fields.setdefault(name, StreamRedactor(self._redactor))
            touched.add(name)
            return stream.feed(text) + (stream.flush() if last else "")

        chunk = self._mask_chunk(message, mask)
        self._last[key] = (chunk, meta)
        if not last:
            return [(chunk, meta)]
        tails = self._tails(key, exclude=touched)
        return [*tails, (chunk, meta)]

    def close(self) -> list[tuple[Any, tuple[Any, Any]]]:
        """Release what is left for messages that never sent a last chunk."""
        return [(key[0], part) for key in list(self._open) for part in self._tails(key)]

    def _tails(self, key: Any, exclude: Iterable[Any] = ()) -> list[tuple[Any, Any]]:
        chunk, meta = self._last.pop(key)
        out: list[tuple[Any, Any]] = []
        for name, stream in self._open.pop(key).items():
            text = "" if name in exclude else stream.flush()
            if text:
                out.append((_tail_chunk(chunk.id, name, text), meta))
        return out

    def _mask_chunk(self, message: AIMessageChunk, mask: Any) -> AIMessageChunk:
        content: Any = message.content
        if isinstance(content, str):
            if content or not message.tool_call_chunks:
                content = mask(("content",), content)
        else:
            content = [self._mask_block(b, i, mask) for i, b in enumerate(content)]
        calls = []
        for i, call in enumerate(message.tool_call_chunks):
            index = call.get("index")
            name = ("tool", index if index is not None else i)
            args = call.get("args")
            calls.append({**call, "args": mask(name, args) if args else args})
        extra = dict(message.additional_kwargs)
        reasoning = extra.pop("reasoning_content", None)
        extra = self._redactor.redact(extra)
        if isinstance(reasoning, str):
            extra["reasoning_content"] = mask(("reasoning_content",), reasoning)
        update = {
            "content": content,
            "additional_kwargs": extra,
            "response_metadata": self._redactor.redact(message.response_metadata),
        }
        if not calls:
            update["tool_calls"] = self._redactor.redact(message.tool_calls)
            update["invalid_tool_calls"] = self._redactor.redact(message.invalid_tool_calls)
            return message.model_copy(update=update)
        # tool_calls are parsed from the raw chunks, so let LangChain parse them again.
        return AIMessageChunk(
            **update,
            id=message.id,
            name=message.name,
            usage_metadata=message.usage_metadata,
            tool_call_chunks=calls,
            chunk_position=message.chunk_position,
        )

    def _mask_block(self, block: Any, position: int, mask: Any) -> Any:
        if isinstance(block, str):
            return mask(("content",), block)
        index = block.get("index", position)
        kind = block.get("type")
        out = {}
        for k, v in block.items():
            if k in _BLOCK_TEXT and isinstance(v, str):
                out[k] = mask(("block", index, kind, k), v)
            else:
                out[k] = self._redactor._walk(v, None, frozenset()) if k != "id" else v
        return out


def _tail_chunk(message_id: str | None, name: Any, text: str) -> AIMessageChunk:
    if name[0] == "content":
        return AIMessageChunk(content=text, id=message_id)
    if name[0] == "reasoning_content":
        return AIMessageChunk(
            content="", id=message_id, additional_kwargs={"reasoning_content": text}
        )
    if name[0] == "tool":
        call = {"name": None, "args": text, "id": None, "index": name[1], "type": "tool_call_chunk"}
        return AIMessageChunk(content="", id=message_id, tool_call_chunks=[call])  # type: ignore[list-item]
    _, index, kind, field = name
    return AIMessageChunk(content=[{"type": kind, field: text, "index": index}], id=message_id)


class _Outgoing:
    """Knows the shape of the items for one call of ``stream``."""

    def __init__(self, redactor: Redactor, mode: Any, subgraphs: bool, version: str) -> None:
        modes = [mode] if isinstance(mode, str) else list(mode)
        if unknown := set(modes) - _MODES:
            raise ValueError(f"maskpoint cannot mask stream_mode {sorted(unknown)}")
        self._redactor = redactor
        self._messages = _MessageStream(redactor)
        self._single = mode if isinstance(mode, str) else None
        self._subgraphs = subgraphs
        self._v2 = version == "v2"

    def feed(self, item: Any) -> list[Any]:
        if self._v2:
            ns, mode, data = item["ns"], item["type"], item["data"]
        else:
            parts = item if self._subgraphs or self._single is None else (item,)
            ns = parts[0] if self._subgraphs else ()
            data = parts[-1]
            mode = self._single or parts[-2]
        if mode != "messages":
            return [self._pack(item, ns, mode, self._redactor.redact(data))]
        return [self._pack(item, ns, mode, d) for d in self._messages.feed(ns, *data)]

    def close(self) -> list[Any]:
        empty = {"type": "messages"}
        return [self._pack(empty, ns, "messages", d) for ns, d in self._messages.close()]

    def _pack(self, item: Any, ns: Any, mode: str, data: Any) -> Any:
        if self._v2:
            rest = {k: self._redactor.redact(v) for k, v in item.items() if k not in _V2_KEYS}
            return {**rest, "type": mode, "ns": ns, "data": data}
        if self._single is None:
            return (ns, mode, data) if self._subgraphs else (mode, data)
        return (ns, data) if self._subgraphs else data


_V2_KEYS = frozenset({"type", "ns", "data"})


class ProtectedGraph:
    """Runs a compiled graph and masks what comes out of it.

    Only methods that maskpoint can mask are available. Use ``unprotected`` to reach
    the original graph.
    """

    def __init__(self, graph: Pregel, redactor: Redactor, *, redact_input: bool) -> None:
        self.unprotected = graph
        self.redactor = redactor
        self._redact_input = redact_input

    def _input(self, value: Any) -> Any:
        return self.redactor.redact(value) if self._redact_input else value

    def _outgoing(self, kwargs: dict[str, Any]) -> _Outgoing:
        _reject_printing(kwargs)
        mode = kwargs.get("stream_mode")
        if mode is None:
            mode = kwargs["stream_mode"] = self.unprotected.stream_mode
        return _Outgoing(
            self.redactor, mode, bool(kwargs.get("subgraphs")), kwargs.get("version", "v1")
        )

    def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        _check_invoke(kwargs)
        return self.redactor.redact(self.unprotected.invoke(self._input(input), config, **kwargs))

    async def ainvoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        _check_invoke(kwargs)
        result = await self.unprotected.ainvoke(self._input(input), config, **kwargs)
        return self.redactor.redact(result)

    def stream(self, input: Any, config: Any = None, **kwargs: Any) -> Iterator[Any]:
        outgoing = self._outgoing(kwargs)
        for item in self.unprotected.stream(self._input(input), config, **kwargs):
            yield from outgoing.feed(item)
        yield from outgoing.close()

    async def astream(self, input: Any, config: Any = None, **kwargs: Any) -> AsyncIterator[Any]:
        outgoing = self._outgoing(kwargs)
        async for item in self.unprotected.astream(self._input(input), config, **kwargs):
            for part in outgoing.feed(item):
                yield part
        for part in outgoing.close():
            yield part

    def __getattr__(self, name: str) -> Any:
        if name in _PASS:
            return getattr(self.unprotected, name)
        raise AttributeError(
            f"maskpoint does not mask {name!r}. Use .unprotected.{name} if raw data is fine there."
        )


def _reject_printing(kwargs: dict[str, Any]) -> None:
    if kwargs.get("print_mode") or kwargs.get("debug"):
        raise ValueError("print_mode and debug print raw data; maskpoint does not allow them")


def _check_invoke(kwargs: dict[str, Any]) -> None:
    _reject_printing(kwargs)
    mode = kwargs.get("stream_mode", "values")
    if mode not in ("values", "updates"):
        raise ValueError("invoke() supports stream_mode 'values' and 'updates' only")


def protect(
    graph: Pregel,
    detectors: Iterable[Detector] | Redactor | None = None,
    *,
    redact_input: bool = False,
) -> ProtectedGraph:
    """Mask a compiled graph's checkpoints, results and streams.

    Args:
        graph: Result of ``builder.compile(...)``. It is not modified.
        detectors: What to look for. Defaults to ``default_detectors()``.
        redact_input: Also mask the input before the graph sees it, so that neither
            nodes nor the model get the raw values.
    """
    if not isinstance(graph, Pregel):
        raise TypeError("protect() needs a compiled graph; call .compile() first")
    redactor = detectors if isinstance(detectors, Redactor) else Redactor(detectors)
    saver = graph.checkpointer
    if isinstance(saver, BaseCheckpointSaver) and not isinstance(saver, _RedactingMixin):
        graph = graph.copy({"checkpointer": redact_checkpointer(saver, redactor)})
    return ProtectedGraph(graph, redactor, redact_input=redact_input)
