"""A frozen app keeps its resources where importlib.resources finds them, not beside a
source file, so no module may compute a path from __file__."""

import re
from pathlib import Path

import tarot_canvas

FILE_DUNDER = re.compile(r"\b__file__\b")


def test_no_module_reads_its_own_file_path() -> None:
    root = Path(tarot_canvas.__path__[0])
    offenders = [
        f"{path.relative_to(root.parent)}:{number}"
        for path in sorted(root.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if FILE_DUNDER.search(line)
    ]
    assert offenders == [], "use importlib.resources instead: " + ", ".join(offenders)
