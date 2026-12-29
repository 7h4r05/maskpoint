import re
from pathlib import Path

from maskpoint import __version__


def test_changelog_has_the_current_version():
    # CI publishes a new version as soon as it is on main, with this section as its notes.
    changelog = (Path(__file__).parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = rf"^## {re.escape(__version__)} \(\d{{4}}-\d{{2}}-\d{{2}}\)$"
    assert re.search(heading, changelog, re.MULTILINE)
