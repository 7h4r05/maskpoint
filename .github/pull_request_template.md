## What and why

<!-- What changes for the user? Link the issue if there is one. -->

## Checklist

- [ ] `ruff format . && ruff check .` and `pytest` pass
- [ ] Tests cover the change
- [ ] `README.md` and `CHANGELOG.md` are updated if behaviour changes
- [ ] No real personal data in code, tests or this description

## New or changed detector

<!-- Delete this section if it does not apply. See CONTRIBUTING.md. -->

- Official description of the format:
- How false positives are limited (checksum, context word):
- How `max_length` was calculated:

- [ ] Tests: valid, wrong checksum, part of a longer number, followed by another number, split
      between stream chunks
- [ ] Exported in `src/maskpoint/detectors/__init__.py`
- [ ] `default_detectors()` is unchanged, or the reason for changing it is explained above
