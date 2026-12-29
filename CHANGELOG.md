# Changelog

## 0.1.1 (2026-12-29)

- README: links that work on PyPI, and the package needed to run the demo.
- New versions are published to PyPI from GitHub Actions. The library itself is unchanged.

## 0.1.0 (2026-12-29)

- `protect()` masks checkpoints, results and streams of a compiled graph.
- `redact_checkpointer()` masks only what a checkpointer writes.
- Detectors for PESEL, NIP, REGON, Polish IBAN, payment cards and email.
- One file per detector, grouped by country, and a guide to adding one in `CONTRIBUTING.md`.
- Test helpers `assert_not_persisted()` and `assert_not_streamed()`.
