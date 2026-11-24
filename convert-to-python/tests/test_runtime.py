"""The runtime pack (runtimes/<language>/python) replays its vectors, imported as a package of a scratch project."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import SKILL

RUNTIMES = SKILL / "runtimes"


def scratch(lang: str, root: Path) -> Path:
    src = RUNTIMES / lang
    pkg = root / "src" / "rt" / "runtime" / lang
    pkg.mkdir(parents=True)
    for d in (root / "src" / "rt", root / "src" / "rt" / "runtime"):
        (d / "__init__.py").write_text("")
    for f in [*(src / "python").glob("*.py"), *(src / "python").glob("profiles.json")]:
        shutil.copy(f, pkg / f.name)
    tests = root / "tests"
    tests.mkdir()
    for f in [*(src / "python-test").glob("*.py"), *(src / "python-test").glob("*.json")]:
        shutil.copy(f, tests / f.name)
    shutil.copytree(src / "vectors", tests / "vectors")
    return root


@pytest.mark.parametrize("lang", sorted(p.name for p in RUNTIMES.iterdir() if p.is_dir()))
def test_runtime_replays_its_vectors(lang, tmp_path):
    root = scratch(lang, tmp_path / "rt")
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=root,
                       env={"PYTHONPATH": str(root / "src"), "PATH": "/usr/bin:/bin",
                            "ORACLE_ROOT": os.environ.get("ORACLE_ROOT", "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle")},
                       capture_output=True, text=True)
    assert p.returncode == 0, (p.stdout + p.stderr)[-6000:]
    assert " passed" in p.stdout


def test_runtime_api_reference_is_current():
    p = subprocess.run([sys.executable, str(SKILL / "tools" / "runtime_api.py"), "--check"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + " — run tools/runtime_api.py"
