"""Shows the leak and the fix. Needs no API key: python examples/leak_demo.py

Requires: pip install maskpoint langgraph-checkpoint-sqlite
"""

import sqlite3

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, MessagesState, StateGraph

from maskpoint import Redactor, protect

PESEL = "44051401359"  # synthetic
redactor = Redactor()


def guard(state):
    """The usual approach: a node that masks the last message."""
    return {"messages": [redactor.redact(state["messages"][-1])]}


def model(state):
    llm = GenericFakeChatModel(messages=iter([AIMessage(f"Found customer {PESEL}")]))
    return {"messages": [llm.invoke(state["messages"])]}


def build(db, guards):
    g = StateGraph(MessagesState)
    g.add_node("model", model)
    if guards:
        g.add_node("guard_in", guard)
        g.add_node("guard_out", guard)
        g.add_edge(START, "guard_in")
        g.add_edge("guard_in", "model")
        g.add_edge("model", "guard_out")
        g.add_edge("guard_out", END)
    else:
        g.add_edge(START, "model")
        g.add_edge("model", END)
    return g.compile(checkpointer=SqliteSaver(db))


def report(title, graph, db):
    config = {"configurable": {"thread_id": "1"}}
    question = {"messages": [HumanMessage(f"Find PESEL {PESEL}")]}
    chunks = graph.stream(question, config, stream_mode="messages")
    streamed = "".join(m.content for m, _ in chunks if m.type == "AIMessageChunk")
    rows = db.execute("SELECT checkpoint FROM checkpoints").fetchall()
    raw = sum(PESEL.encode() in row[0] for row in rows)
    print(title)
    print(f"  checkpoints with the raw PESEL: {raw} of {len(rows)}")
    print(f"  streamed to the user: {streamed}\n")


for title, guards in (("Guard nodes", True), ("maskpoint", False)):
    db = sqlite3.connect(":memory:", check_same_thread=False)
    graph = build(db, guards)
    report(title, graph if guards else protect(graph), db)
