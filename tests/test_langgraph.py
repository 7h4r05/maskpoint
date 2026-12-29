import os
import sqlite3
from operator import add
from typing import Annotated, TypedDict

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command, interrupt

from maskpoint import Redactor, protect, redact_checkpointer
from maskpoint.graph import _MessageStream
from maskpoint.testing import assert_not_persisted, assert_not_streamed

PESEL = "44051401359"
OTHER = "02070803628"
CFG = {"configurable": {"thread_id": "t", "note": PESEL}, "metadata": {"user_note": PESEL}}


class State(MessagesState):
    raw: str  # PostgresSaver stores plain strings without using the serializer
    log: Annotated[list[str], add]


def build(checkpointer=None, seen=None):
    def model(state):
        if seen is not None:
            seen.append(state["messages"][-1].content)
        llm = GenericFakeChatModel(messages=iter([AIMessage(f"Znalazłem {OTHER} w bazie")]))
        return {"messages": [llm.invoke(state["messages"])], "raw": PESEL, "log": [OTHER]}

    g = StateGraph(State)
    g.add_node("model", model)
    g.add_edge(START, "model")
    g.add_edge("model", END)
    return g.compile(checkpointer=checkpointer)


INPUT = {"messages": [HumanMessage(f"PESEL {PESEL}")], "raw": PESEL}


@pytest.fixture(params=["memory", "sqlite", "postgres"])
def saver(request):
    if request.param == "memory":
        yield InMemorySaver(), None
    elif request.param == "sqlite":
        db = sqlite3.connect(":memory:", check_same_thread=False)
        yield SqliteSaver(db), lambda: "\n".join(map(str, db.iterdump())) + _blobs(db)
        db.close()
    else:
        uri = os.environ.get("MASKPOINT_POSTGRES_URI")
        if not uri:
            pytest.skip("MASKPOINT_POSTGRES_URI is not set")
        from langgraph.checkpoint.postgres import PostgresSaver

        with PostgresSaver.from_conn_string(uri) as s:
            s.setup()
            s.delete_thread("t")

            def dump():
                tables = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
                rows = [s.conn.execute(f"select * from {t}").fetchall() for t in tables]
                return repr(rows)

            yield s, dump
            s.delete_thread("t")


def _blobs(db):
    rows = [db.execute(f"select * from {t}").fetchall() for t in ("checkpoints", "writes")]
    return repr(rows)


def test_the_problem_exists_without_maskpoint(saver):
    s, _ = saver
    build(s).invoke(INPUT, CFG)
    with pytest.raises(AssertionError, match="Secret #1"):
        assert_not_persisted(s, CFG, [PESEL])


def test_nothing_raw_is_persisted(saver):
    s, dump = saver
    seen = []
    graph = protect(build(s, seen))
    out = graph.invoke(INPUT, CFG)
    assert seen == [f"PESEL {PESEL}"]  # nodes still work on real data
    assert PESEL not in repr(out) and OTHER not in repr(out)
    assert_not_persisted(s, CFG, [PESEL, OTHER])
    if dump:
        assert PESEL not in dump() and OTHER not in dump()
    again = {"messages": [HumanMessage("dalej")]}
    assert len(graph.invoke(again, CFG)["messages"]) == 4  # the thread goes on
    assert len(list(graph.get_state_history(CFG))) == 6


def test_errors_are_masked_and_the_run_can_resume(saver):
    s, dump = saver
    fail = [True]

    def node(state):
        if fail:
            fail.pop()
            raise RuntimeError(f"Brak klienta {PESEL}")
        return {"raw": "ok"}

    g = StateGraph(State)
    g.add_node("node", node)
    g.add_edge(START, "node")
    graph = protect(g.compile(checkpointer=s))
    with pytest.raises(RuntimeError):
        graph.invoke(INPUT, CFG)
    assert_not_persisted(s, CFG, [PESEL])
    if dump:
        assert PESEL not in dump()
    assert graph.invoke(None, CFG)["raw"] == "ok"


def test_after_interrupt_nodes_see_masked_state(saver):
    s, dump = saver
    seen = []

    def ask(state):
        answer = interrupt(f"Usunąć {PESEL}?")
        seen.append((state["raw"], answer))
        return {"raw": answer}

    g = StateGraph(State)
    g.add_node("ask", ask)
    g.add_edge(START, "ask")
    graph = protect(g.compile(checkpointer=s))
    assert "[PESEL]" in repr(graph.invoke(INPUT, CFG)["__interrupt__"])
    assert graph.invoke(Command(resume=f"tak {OTHER}"), CFG)["raw"] == "tak [PESEL]"
    assert seen[0][0] == "[PESEL]"
    assert_not_persisted(s, CFG, [PESEL, OTHER])
    if dump:
        assert PESEL not in dump() and OTHER not in dump()


def test_redact_checkpointer_alone_and_original_untouched():
    s = InMemorySaver()
    safe = redact_checkpointer(s)
    build(safe).invoke(INPUT, CFG)
    assert_not_persisted(s, CFG, [PESEL])
    assert type(s) is InMemorySaver
    with pytest.raises(ValueError, match="already protected"):
        redact_checkpointer(safe)
    with pytest.raises(TypeError):
        redact_checkpointer(object())


def test_update_state_is_masked():
    s = InMemorySaver()
    graph = protect(build(s))
    graph.update_state(CFG, {"raw": PESEL})
    assert_not_persisted(s, CFG, [PESEL])


def test_subgraph_checkpoints_are_masked():
    s = InMemorySaver()
    child = build()
    g = StateGraph(State)
    g.add_node("child", child)
    g.add_edge(START, "child")
    graph = protect(g.compile(checkpointer=s))
    items = list(graph.stream(INPUT, CFG, stream_mode=["updates", "messages"], subgraphs=True))
    assert PESEL not in repr(items) and OTHER not in repr(items)
    assert_not_persisted(s, {"configurable": {"thread_id": "t"}}, [PESEL, OTHER])


@pytest.mark.parametrize("version", ["v1", "v2"])
@pytest.mark.parametrize("subgraphs", [False, True])
@pytest.mark.parametrize(
    "mode",
    ["values", "updates", "messages", "checkpoints", "tasks", "debug", ["messages", "values"]],
)
def test_every_stream_shape_is_masked(mode, subgraphs, version):
    kw = {"stream_mode": mode, "subgraphs": subgraphs, "version": version}
    raw = list(build(InMemorySaver()).stream(INPUT, CFG, **kw))
    safe = list(protect(build(InMemorySaver())).stream(INPUT, CFG, **kw))
    assert PESEL in repr(raw) or OTHER in repr(raw)
    assert PESEL not in repr(safe) and OTHER not in repr(safe)
    assert type(safe[0]) is type(raw[0])


def test_split_tokens_are_masked_and_text_is_complete():
    chunks = list(protect(build()).stream(INPUT, stream_mode="messages"))
    assert "".join(c.content for c, _ in chunks) == "Znalazłem [PESEL] w bazie"
    assert_not_streamed(chunks, [OTHER])
    assert chunks[-1][0].chunk_position == "last"


def feed_all(chunks):
    stream = _MessageStream(Redactor())
    out = [m for c in chunks for m, _ in stream.feed((), c, {})]
    return out + [m for _, (m, _) in stream.close()]


def test_split_secret_in_text_tools_blocks_and_reasoning():
    def tool(args, **kw):
        call = {"name": None, "args": args, "id": None, "index": 0, "type": "tool_call_chunk"}
        return AIMessageChunk("", id="a", tool_call_chunks=[call], **kw)

    def block(text):
        return AIMessageChunk([{"type": "text", "text": text, "index": 0}], id="b")

    def think(text):
        return AIMessageChunk("", id="c", additional_kwargs={"reasoning_content": text})

    out = feed_all(
        [
            tool('{"pesel": "4405'), block("Nr 440514"), think("4405140"),
            tool("1401359"), block("01359"), think("1359"),
            tool('"}', chunk_position="last"),
        ]
    )  # fmt: skip
    total = {}
    for m in out:
        total[m.id] = m if m.id not in total else total[m.id] + m
    assert total["a"].tool_calls[0]["args"] == {"pesel": "[PESEL]"}
    assert total["b"].text == "Nr [PESEL]"
    assert total["c"].additional_kwargs["reasoning_content"] == "[PESEL]"
    assert_not_streamed(out, [PESEL])


def test_parallel_messages_do_not_mix():
    out = feed_all(
        [AIMessageChunk(t, id=i) for i, t in [("a", "440514"), ("b", "01359 "), ("a", "x")]]
    )
    text = {i: "".join(m.content for m in out if m.id == i) for i in "ab"}
    assert text == {"a": "440514x", "b": "01359 "}


async def test_async_paths(tmp_path):
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "a.db")) as s:
        graph = protect(build(s))
        out = await graph.ainvoke(INPUT, CFG)
        assert PESEL not in repr(out)
        chunks = [c async for c in graph.astream(INPUT, CFG, stream_mode="messages")]
        assert_not_streamed(chunks, [OTHER, PESEL])
        await s.conn.commit()
    raw = b"".join(p.read_bytes() for p in tmp_path.iterdir())
    assert PESEL.encode() not in raw and OTHER.encode() not in raw


def test_redact_input_hides_data_from_nodes():
    seen = []
    protect(build(seen=seen), redact_input=True).invoke(INPUT)
    assert seen == ["PESEL [PESEL]"]


def test_paths_that_cannot_be_masked_fail_loudly():
    graph = protect(build())
    with pytest.raises(AttributeError, match="unprotected"):
        _ = graph.astream_events
    with pytest.raises(ValueError, match="tools"):
        list(graph.stream(INPUT, stream_mode="tools"))
    with pytest.raises(ValueError, match="print_mode"):
        graph.invoke(INPUT, print_mode="values")
    with pytest.raises(ValueError, match="invoke"):
        graph.invoke(INPUT, stream_mode="messages")
    with pytest.raises(TypeError, match="compile"):
        protect(StateGraph(TypedDict("S", {"a": str})))


def test_helpers_do_not_pass_on_empty_data():
    with pytest.raises(AssertionError, match="proves nothing"):
        assert_not_persisted(InMemorySaver(), CFG, [PESEL])
    with pytest.raises(AssertionError, match="proves nothing"):
        assert_not_streamed([], [PESEL])
    with pytest.raises(ValueError):
        assert_not_streamed([AIMessage("x")], [])
    with pytest.raises(AssertionError, match="streamed"):
        assert_not_streamed(
            [AIMessageChunk("4405", id="a"), AIMessageChunk("1401359", id="a")], [PESEL]
        )
