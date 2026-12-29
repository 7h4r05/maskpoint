---
name: plan-detector
description: Plan a new PII detector for maskpoint, or a change to an existing one (pattern, checksum, context words, max_length), before any code is written. Use when the user wants to detect or mask a new kind of value, such as a phone number, ID card, passport or foreign tax ID, or reports that a value is missed or masked by mistake.
---

# Plan a detector

Follow `../plan-feature/SKILL.md` for the workflow, the plan format and the steps after
approval. Read "Changing detectors" in `CLAUDE.md`, `CONTRIBUTING.md` and the closest existing
detector in `src/maskpoint/detectors/` first.

Replace the "Leak check" section of the plan with these answers:

- **Format**: length, allowed separators and prefixes, with the official source.
- **Validation**: the checksum or other check. Without one, how false matches are limited.
- **False positives**: roughly what share of random numbers of this length passes. If it is
  high, require context, as `Nip` and `Regon` do, and list the context words.
- **`max_length`**: the calculation for the longest match, including context words.
- **Neighbours**: what happens when digits follow the value, and when another detector matches
  the same text.
- **Default or opt-in**: turning it on by default changes the output for existing users.

The test list must cover: valid, wrong checksum, part of a longer number, followed by another
number, and split across stream chunks. Test an opt-in detector with its own `Redactor([...])`.
For a default one, add a sample to `token` in `tests/test_redactor.py`. Use synthetic values only.

The changed-files table normally includes the detector's own file (in a country folder such as
`detectors/pl/` for a national format), the export in `detectors/__init__.py`,
`tests/test_redactor.py`, the detector table in `README.md` and `CHANGELOG.md`.
