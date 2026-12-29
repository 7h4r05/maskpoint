# maskpoint

PII redaction for LangGraph checkpoints and streams.

The usual way to add a PII guardrail to LangGraph is a node that masks the state. The
final answer is then clean, but the raw value has already been:

- **stored**: LangGraph saves the input before the first node runs, and saves each
  node's output before the next node can mask it;
- **streamed**: tokens reach the user before a guard node sees the full message.

maskpoint masks data where it leaves the run: when the checkpointer writes it and when
the stream emits it.

[`examples/leak_demo.py`](https://github.com/7h4r05/maskpoint/blob/main/examples/leak_demo.py)
shows both. It needs no API key, only one more package:

```bash
pip install maskpoint langgraph-checkpoint-sqlite
python examples/leak_demo.py
```

It prints:

```text
Guard nodes
  checkpoints with the raw PESEL: 3 of 5
  streamed to the user: Found customer 44051401359

maskpoint
  checkpoints with the raw PESEL: 0 of 3
  streamed to the user: Found customer [PESEL]
```

## Usage

Requires Python 3.11+.

```bash
pip install maskpoint
```

Or the latest version from GitHub:

```bash
pip install git+https://github.com/7h4r05/maskpoint
```

```python
from maskpoint import protect

graph = protect(builder.compile(checkpointer=checkpointer))

for chunk, metadata in graph.stream(inputs, config, stream_mode="messages"):
    print(chunk.content, end="")
```

Values split between tokens are caught too: maskpoint holds back only text that could be
the start of a sensitive value, and releases the rest at once.

To mask only what is stored, wrap the checkpointer:

```python
from maskpoint import redact_checkpointer

graph = builder.compile(checkpointer=redact_checkpointer(checkpointer))
```

### What nodes and the model see

During a run, nodes and the model work on the **raw** data. To hide the input from them as
well, use `protect(graph, redact_input=True)`.

Masking cannot be undone. After an interrupt, a crash or in the next turn, state is loaded
from the checkpoint, so nodes see `[PESEL]` and not the number. If a later step needs the
real value, keep it outside the graph state and look it up by an ID.

## Detectors

| Detector | Finds | Check |
|---|---|---|
| `Pesel` | Polish national ID | checksum and birth date |
| `Nip` | Polish tax ID | checksum, plus dashes, `PL` or the word NIP nearby |
| `Regon` | Polish business ID | checksum, plus the word REGON nearby |
| `IbanPl` | Polish bank account | checksum |
| `CreditCard` | Payment card | Luhn checksum |
| `Email` | Email address | format |
| `Literal` | One exact value, such as an API key | exact match |

All except `Literal` are on by default. NIP and REGON need context because about one in
eleven random numbers, phone numbers included, passes their checksum. A dict key or state
field such as `company_nip` counts as context.

Choose your own set, or add a pattern:

```python
from maskpoint import Detector, protect
from maskpoint.detectors import Email, Pesel

case_id = Detector("CASE", r"SPR-[0-9]{6}", max_length=10)
graph = protect(graph, [Pesel(), Email(), case_id])
```

`max_length` is the longest text the pattern can match. A value that is longer than this
can leak when it is split between tokens.

Missing a format that others need too? [CONTRIBUTING.md](https://github.com/7h4r05/maskpoint/blob/main/CONTRIBUTING.md) explains how
to add a detector in a pull request.

## Testing your graph

```python
from maskpoint.testing import assert_not_persisted, assert_not_streamed


def test_pesel_does_not_leak():
    chunks = list(graph.stream(inputs, config, stream_mode="messages"))
    assert_not_streamed(chunks, ["44051401359"])
    assert_not_persisted(checkpointer, config, ["44051401359"])
```

The helpers also work on graphs that do not use maskpoint.

## Limits

maskpoint reduces the risk of a leak. It does not make a system GDPR compliant by itself.

- Names, addresses and phone numbers are **not** detected.
- Numbers stored as `int`, and `bytes`, are not scanned. Keep identifiers as strings.
- Objects that maskpoint cannot look inside pass through with a `MaskpointWarning`.
- Not covered: the LangGraph `Store`, LangSmith and other tracing, your own logs, the text
  of raised exceptions, and `thread_id` (do not put personal data in it).
- In `stream_mode="custom"` each item is masked separately, so a value that your code
  splits between items is not caught.
- A subgraph compiled with its own checkpointer needs its own `redact_checkpointer`.
- Data saved before you added maskpoint stays as it was.
- `astream_events`, `batch` and `stream_mode="tools"` raise an error, because maskpoint
  cannot mask them. `graph.unprotected` gives access to the original graph.

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install -e . --group dev
pytest
```

Postgres tests run only if `MASKPOINT_POSTGRES_URI` points to a test database.

## License

MIT
