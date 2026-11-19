# convert-to-python: generated scaffold (the same for every model)
"""Tests run in pytest's importlib mode, so two test files may share a name in different folders; each test folder
is put on sys.path so a test imports the helpers next to it by module name."""
import sys
from pathlib import Path

for _d in sorted({p.parent for p in Path(__file__).resolve().parent.rglob("*.py")}):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))
