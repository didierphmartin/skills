"""The oracle cases become the equivalence tests (phase 2 brief §4): CardDemo planned with --cases, a converted
CBACT03C placed, finish builds the project and its oracle test runs CBACT03C/xref against the recorded run."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import helpers  # noqa: F401
from helpers import build_answer, run
import core_common as common

sys.path.insert(0, str(helpers.SKILL.parent / "convert-to-java" / "tests"))
import phase4  # noqa: E402

ORACLE = Path(os.environ.get("ORACLE_ROOT", "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle"))
CASES = ORACLE / "cases" / "carddemo"
PY = os.environ.get("CONVERT_PYTHON") or sys.executable
pytestmark = pytest.mark.skipif(not phase4.CARDDEMO.is_dir() or not CASES.is_dir(), reason="no CardDemo or oracle")


def oracle_tests(repo, cases):
    return subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_oracle_cases.py"], cwd=repo,
                          capture_output=True, text=True, env=dict(os.environ, ORACLE_CASES=str(cases)))


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("oracle")
    repo = tmp / "repo"
    run("plan.py", "--model", phase4.CARDDEMO, "--repo", repo, "--mode", "workflow", "--start", "none",
        "--cases", CASES, check=0)
    pkg = common.load_state(repo)[0]["package"]

    def fill(a):
        text = json.dumps(a).replace("@RT@", f"{pkg}.runtime.cobol").replace("@APP@", f"{pkg}.app") \
            .replace("@TESTDIR@", "tests/app")
        a.clear()
        a.update(json.loads(text))
    p = run("place.py", "--repo", repo, "-i", build_answer("carddemo_CBACT03C", tmp, fill), "--mode", "workflow")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "compile=ok" in p.stdout
    f = run("finish.py", "--repo", repo, "--mode", "workflow", "--no-git")
    c = run("finish.py", "--repo", repo, "--mode", "chat", "--no-git", "--no-build")
    assert "CBACT04C: its oracle cases are not run" in c.stdout
    return repo, f


def test_finish_writes_the_launcher_and_the_oracle_test(finished):
    repo, _ = finished
    assert list(repo.rglob("batch.py")) and (repo / "tests/test_oracle_cases.py").exists()


def test_the_converted_program_matches_the_recorded_run(finished):
    repo, f = finished
    assert " build=ok " in f.stdout, f.stdout[-3000:]
    p = oracle_tests(repo, CASES)
    total = len(list(CASES.glob("*/*/case.json")))
    own = len(list((CASES / "CBACT03C").glob("*/case.json")))
    assert p.returncode == 0 and f"{own} passed, {total - own} skipped" in p.stdout, p.stdout[-3000:]
    p = subprocess.run([PY, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "tests/test_oracle_cases.py"], cwd=repo,
                       capture_output=True, text=True, env=dict(os.environ, ORACLE_CASES=str(CASES)))
    assert "CBACT04C: no batch entry in the model" in p.stdout


def test_a_changed_expected_byte_fails_that_case(finished, tmp_path):
    repo, _ = finished
    copy = tmp_path / "cases"
    shutil.copytree(CASES / "CBACT03C", copy / "CBACT03C")
    out = bytearray((copy / "CBACT03C/xref/out/stdout").read_bytes())
    out[45] = ord("8") if out[45] == ord("9") else ord("9")
    (copy / "CBACT03C/xref/out/stdout").write_bytes(bytes(out))
    p = oracle_tests(repo, copy)
    assert p.returncode != 0 and "1 failed" in p.stdout and "differs at byte 45" in p.stdout
