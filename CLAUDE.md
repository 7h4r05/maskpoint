# maskpoint

Python library that masks PII in LangGraph **checkpoints** and **streams**. Guard nodes run
too late: LangGraph has already stored and streamed the raw value. See `README.md` for the
public API and the list of limits.

## Start here

1. `examples/leak_demo.py`: the problem and the fix in one run, no API key.
2. `src/maskpoint/graph.py`: `protect()`, the main entry point.
3. The module you are about to change, then its tests.

| Module | Job |
|---|---|
| `detectors/` | Patterns and checksums, one file per detector, national ones in a country folder (`pl/`). No LangGraph code. |
| `redactor.py` | `Redactor` masks strings and nested objects; `StreamRedactor` masks text in pieces. |
| `checkpoint.py` | `redact_checkpointer()`: masks what a saver writes. |
| `graph.py` | `protect()` and `ProtectedGraph`: masks results and every stream shape. |
| `testing.py` | Public assertions for users' own tests. |

## Commands

```bash
source .venv/bin/activate
pip install -e . --group dev          # needs a recent pip
pytest                                # all tests
pytest tests/test_redactor.py -k stream
ruff format . && ruff check .
python examples/leak_demo.py
```

Postgres tests are **skipped** without `MASKPOINT_POSTGRES_URI`. The hook that checks your work
starts a temporary database if Docker is running. To run them yourself, for example after a
change to `checkpoint.py`:

```bash
docker run --rm -d -p 5432:5432 -e POSTGRES_PASSWORD=postgres postgres:16
MASKPOINT_POSTGRES_URI=postgresql://postgres:postgres@localhost:5432/postgres pytest
```

## Workflow

1. **Plan first.** For a feature or behaviour change use the `plan-feature` skill, or
   `plan-detector` for detectors. The plan shows what will change in each file.
2. **Wait for approval.** Do not change project files before the user accepts the plan.
3. **Implement the plan.** When you finish, a hook runs ruff and pytest. Fix what it reports.
4. **Review.** Once the tests pass and `src/` changed, the hook asks for the `code-reviewer`
   agent. Do not run it on red tests.

## Rules that are easy to break

- **Mask the saver's arguments, not the serializer.** `PostgresSaver` writes plain strings and
  metadata to JSONB without calling the serializer, so a masking serializer leaks.
- **Never modify the input.** Nodes work on the raw objects during the run. Copy what changes
  and return unchanged objects as they are.
- **Fail loudly.** A path we cannot mask raises an error or a `MaskpointWarning`. It never
  passes raw data silently. This is why `ProtectedGraph` allows only listed methods.
- **Streaming must equal batch.** For any split, `feed()` + `flush()` gives the same text as
  `redact_text()`. `test_stream_equals_batch` checks it with random input.
- **Never cut a stream between a value and the word that identifies it** (`NIP 526...`).
- **Keep message, tool call and thread IDs unchanged.** They link records together.

## Changing detectors

`CONTRIBUTING.md` has the steps and a template for a new one.

- Export every detector in `detectors/__init__.py`, the only public import path. A new one stays
  out of `default_detectors()` unless the user decides otherwise.
- A number pattern must not be able to swallow digits that follow the value: the checksum then
  fails and the value leaks. This happened with `4111111111111111 0`.
- If random numbers often pass the checksum, require context, as `Nip` and `Regon` do.
- `max_length` must cover the longest possible match, including the context words.
- Add cases for: valid, wrong checksum, part of a longer number, and followed by another number.
  Test an opt-in detector with its own `Redactor([...])`, also split across stream chunks. For a
  default one, add a sample value to `token` in `tests/test_redactor.py`.
- For a larger change, raise `max_examples` to about 50000 for one run. It takes minutes.

## Conventions

- A bug fix starts with a failing test. If hypothesis finds a bug, keep its example as a
  normal test.
- Test data is synthetic. Never put a real PESEL, card number or email in the repo.
- Support Python 3.11+ and LangGraph 1.1 and later 1.x. Check both ends before raising a limit.
- Docs, code and comments are in English. Update `README.md` (including Limits) and
  `CHANGELOG.md` when behaviour changes.
- The version is in `src/maskpoint/__init__.py` only. A new version on `main` is published to PyPI
  automatically, so change it only when the user asks for a release. See "Releasing" in
  `CONTRIBUTING.md`.

## Claude Code setup

`.claude/README.md` says where skills, hooks and agents go. `.plan` is for local notes and is
not in git.
