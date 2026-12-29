from pathlib import Path

from maskpoint import Redactor, StreamRedactor, detectors


def test_every_detector_module_is_exported():
    # Search files, not packages: a country folder without __init__.py must not hide.
    root = Path(detectors.__file__).parent
    modules = {
        ".".join((detectors.__name__, *path.relative_to(root).with_suffix("").parts))
        for path in root.rglob("*.py")
        if not path.name.startswith("_")
    }
    exported = {getattr(detectors, name).__module__ for name in detectors.__all__}
    assert "maskpoint.detectors.pl.pesel" in modules
    assert modules - exported == set()


def test_default_detectors():
    # Changing this list changes the output for every user who relies on the defaults.
    names = [d.name for d in detectors.default_detectors()]
    assert names == ["PESEL", "NIP", "REGON", "IBAN", "EMAIL", "CARD"]


def test_email_max_length_covers_the_longest_match():
    email = detectors.Email()
    longest = "a" * 64 + "@" + ("b" * 63 + ".") * 8 + "c" * 24
    assert email.compiled.fullmatch(longest)
    assert email.max_length == len(longest)
    s = StreamRedactor(Redactor([email]))
    assert "".join(map(s.feed, f"{longest} ok")) + s.flush() == "[EMAIL] ok"
