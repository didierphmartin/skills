"""--start for Python: a command (python -m <pkg> <unit> ...), a FastAPI endpoint (POST /<unit>), or both."""
import json
import os
import subprocess
import sys
import venv

import pytest

from helpers import COBOL2, build_answer, project_python, run
import test_end_to_end as e2e

PKG = "converted_example_cobol_interest"
SIG = "def start(self, inputs: dict[str, str]) -> dict[str, object]:"
START_MEMBER = '''

def start(self, inputs: dict[str, str]) -> dict[str, object]:
    ca = IntcalcStorage.Dfhcommarea()
    ca.ca_acct_id = inputs.get("CA-ACCT-ID", "")
    self.run(ca)
    return {"CA-RESULT": ca.ca_result, "CA-NEW-BALANCE": ca.ca_new_balance}
'''


def with_start(item_id):
    def mutate(a):
        if item_id == "item:cobol-interest:1":
            a["members"] += START_MEMBER
            a["signatures"].append(SIG)
            a["obligations"].append({"id": "entry:prog:INTCALC", "how": "start() fills the COMMAREA", "where": "start"})
    return mutate


def test_both(tmp_path):
    repo, _ = e2e.convert(tmp_path, COBOL2, start="both", mutate_for=with_start)
    base = repo / "src" / PKG
    for f in ["__main__.py", "api.py", "wiring.py", "stores.py"]:
        assert (base / f).exists(), f
    assert (repo / "tests/test_start_smoke.py").exists()
    py = (repo / "pyproject.toml").read_text()
    assert "fastapi" in py and f'{PKG.replace("_", "-")} = "{PKG}.__main__:main"' in py
    assert "plug" in (base / "stores.py").read_text().lower()
    p = e2e.pytest_project(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    cli = subprocess.run([project_python(), "-m", PKG, "intcalc", "--ca-acct-id", "0000012345"], cwd=repo / "src",
                         capture_output=True, text=True)
    assert cli.returncode == 0, cli.stderr
    assert json.loads(cli.stdout)["CA-RESULT"] == "NF"          # in-memory data: the account does not exist


def test_cli_only(tmp_path):
    repo, _ = e2e.convert(tmp_path, COBOL2, start="cli", mutate_for=with_start)
    assert not (repo / "src" / PKG / "api.py").exists()
    assert "fastapi" not in (repo / "pyproject.toml").read_text()
    p = e2e.pytest_project(repo)
    assert p.returncode == 0, p.stdout + p.stderr


def test_rest_without_fastapi_is_skipped_not_half_done(tmp_path):
    bare = tmp_path / "bare"
    venv.create(bare, with_pip=False)
    py = bare / "bin" / "python"
    repo, _ = e2e.convert(tmp_path, COBOL2, start="rest", mutate_for=with_start)
    assert (repo / "src" / PKG / "api.py").exists() and (repo / "src" / PKG / "wiring.py").exists()
    out = run("finish.py", "--repo", repo, "--no-git", "--mode", "workflow", check=0,
              env=dict(os.environ, CONVERT_PYTHON=str(py))).stdout
    assert "build=skipped" in out
    log = next((repo / ".convert/log").glob("*.md")).read_text()
    assert "pytest" in log or "fastapi" in log
