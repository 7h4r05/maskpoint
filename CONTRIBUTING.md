# Contributing

Bug reports and pull requests are welcome. New detectors are a good first contribution.

**Never put real personal data in an issue, a test or a commit.** Use synthetic values with a
valid checksum.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install -e . --group dev
```

Before you open a pull request:

```bash
ruff format . && ruff check .
pytest
```

## Adding a detector

If you only need a pattern in your own project, you do not have to change maskpoint: pass a
`Detector` to `protect()`, as shown in the [README](README.md#detectors).

### 1. Add a module

One detector per file in `src/maskpoint/detectors/`:

- a national format goes in a folder named after the country code, such as `pl/pesel.py`. For a
  new country, add the folder with an `__init__.py` that holds only a docstring;
- a format used everywhere goes directly in `detectors/`, such as `email.py`.

```python
"""Example ID."""

from maskpoint.detectors._base import Detector, digits, weighted


def _valid(value: str) -> bool:
    d = digits(value)
    return len(d) == 8 and any(d) and weighted(d, (7, 6, 5, 4, 3, 2, 1)) % 11 == d[7]


def ExampleId() -> Detector:
    """Example ID. Needs the word EXAMPLE shortly before the number."""
    return Detector(
        "EXAMPLE_ID",
        r"(?<![^\W_])EXAMPLE[^0-9\n]{0,24}(?P<value>[0-9]{8})(?![0-9])",
        max_length=39,  # 7 (EXAMPLE) + 24 + 8
        validate=_valid,
    )
```

Use the name people know, such as `Pesel`. Add the country code only when several countries
share the name, as in `IbanPl`.

### 2. Export it

Import it in `src/maskpoint/detectors/__init__.py` and add it to `__all__`. A test fails if you
forget.

Leave `default_detectors()` as it is. A new default changes the output for every user, so
propose it separately and explain why it is worth it.

### 3. Get the pattern right

- **Digits after the value.** The pattern must not swallow them: the checksum then fails and the
  value leaks. `4111111111111111 123` must become `[CARD] 123`.
- **False positives.** If random numbers often pass the checksum, or there is no checksum,
  require a context word, as `Nip` and `Regon` do. Only the group called `value` is masked.
- **`max_length`** must cover the longest possible match, including the context words. If it is
  too small, a value split between stream chunks can leak.

### 4. Test it

Add tests to `tests/test_redactor.py`. The shared `R = Redactor()` there uses only the default
detectors, so give a new detector its own test with `Redactor([ExampleId()])`. Cover:

- a valid value, in each supported format;
- a wrong checksum;
- the value as part of a longer number;
- the value followed by another number;
- a value split between stream chunks, with `StreamRedactor`.

Only a detector in `default_detectors()` belongs in `test_text` and in `token`, which feeds the
random streaming test.

### 5. Document it

Add a row to the detector table in `README.md` and a line to `CHANGELOG.md`, under
`## Unreleased` at the top (add the heading if it is missing). In the pull request, link the
official description of the format.

## Releasing

For maintainers. A merge to `main` with a new version publishes it to PyPI at once, and a
published version can never be replaced.

1. In a pull request, change `__version__` in `src/maskpoint/__init__.py` and rename
   `## Unreleased` in `CHANGELOG.md` to `## <version> (YYYY-MM-DD)`. A test checks that they
   match.
2. Merge it. Once the tests pass, `.github/workflows/ci.yml` publishes the package, then creates
   the `v<version>` tag and a GitHub release with the notes from the changelog.

A merge that leaves the version alone publishes nothing. If a release job fails, use
**Re-run failed jobs**, not a full re-run: PyPI rejects files it already has.
