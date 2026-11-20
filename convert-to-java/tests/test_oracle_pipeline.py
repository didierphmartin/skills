"""The oracle cases become the equivalence tests (phase 2 brief §4): CardDemo planned with --cases, a converted
CBACT03C placed, finish builds the project and its OracleCasesTest runs CBACT03C/xref against the recorded run."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import helpers  # noqa: F401
from helpers import ANSWERS, build_answer, run
import core_common as common
import phase4

ORACLE = Path(os.environ.get("ORACLE_ROOT", "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle"))
CASES = ORACLE / "cases" / "carddemo"
pytestmark = [pytest.mark.skipif(not phase4.CARDDEMO.is_dir() or not CASES.is_dir(), reason="no CardDemo or oracle"),
              pytest.mark.skipif(not common.which("mvn"), reason="no Maven")]


def report(repo):
    f = next((repo / "target/surefire-reports").glob("*OracleCasesTest.xml"))
    return f.read_text()


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("oracle")
    repo = tmp / "repo"
    run("plan.py", "--model", phase4.CARDDEMO, "--repo", repo, "--mode", "workflow", "--start", "none",
        "--cases", CASES, check=0)
    st = common.load_state(repo)[0]
    pkg = st["package"]

    def fill(a):
        text = json.dumps(a).replace("@RT@", f"{pkg}.runtime.cobol").replace("@APP@", f"{pkg}.app") \
            .replace("@TESTDIR@", f"src/test/java/{pkg.replace('.', '/')}/app")
        a.clear()
        a.update(json.loads(text))
    p = run("place.py", "--repo", repo, "-i", build_answer("carddemo_CBACT03C", tmp, fill), "--mode", "workflow")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "compile=ok" in p.stdout
    f = run("finish.py", "--repo", repo, "--mode", "workflow", "--no-git")
    c = run("finish.py", "--repo", repo, "--mode", "chat", "--no-git", "--no-build")
    assert "CBACT04C: its oracle cases are not run" in c.stdout
    return repo, p.stdout, f


def test_finish_writes_the_launcher_and_the_oracle_test(finished):
    repo, _, f = finished
    assert list(repo.rglob("Batch.java")) and list(repo.rglob("OracleCasesTest.java"))
    assert "Batch.java" in (repo / ".convert/wired.json").read_text()


def test_the_converted_program_matches_the_recorded_run(finished):
    repo, _, f = finished
    assert " build=ok " in f.stdout, f.stdout[-3000:]
    r = report(repo)
    total = len(list(CASES.glob("*/*/case.json")))
    own = len(list((CASES / "CBACT03C").glob("*/case.json")))
    assert f'tests="{total}"' in r and 'failures="0"' in r and 'errors="0"' in r and f'skipped="{total - own}"' in r
    assert "no batch entry in the model" in r


def test_a_changed_expected_byte_fails_that_case(finished, tmp_path):
    repo, _, _ = finished
    copy = tmp_path / "cases"
    shutil.copytree(CASES / "CBACT03C", copy / "CBACT03C")
    out = bytearray((copy / "CBACT03C/xref/out/stdout").read_bytes())
    out[45] = ord("8") if out[45] == ord("9") else ord("9")
    (copy / "CBACT03C/xref/out/stdout").write_bytes(bytes(out))
    p = subprocess.run(["mvn", "-o", "-q", "-B", "test", "-Dtest=OracleCasesTest"], cwd=repo, capture_output=True,
                       text=True, env=dict(os.environ, ORACLE_CASES=str(copy)))
    assert p.returncode != 0
    r = report(repo)
    assert 'failures="1"' in r and "differs at byte 45" in r


def _planned_with_answer(tmp_path):
    repo = tmp_path / "repo"
    run("plan.py", "--model", phase4.CARDDEMO, "--repo", repo, "--mode", "workflow", "--start", "none", check=0)
    pkg = common.load_state(repo)[0]["package"]

    def fill(a):
        text = json.dumps(a).replace("@RT@", f"{pkg}.runtime.cobol").replace("@APP@", f"{pkg}.app") \
            .replace("@TESTDIR@", f"src/test/java/{pkg.replace('.', '/')}/app")
        a.clear()
        a.update(json.loads(text))
    return repo, pkg, build_answer("carddemo_CBACT03C", tmp_path, fill)


def test_a_half_placed_split_unit_does_not_switch_the_check_off(tmp_path):
    repo, _, ans = _planned_with_answer(tmp_path)
    part = repo / ".convert/parts" / common.safe("prog:CBTRN02C") / (common.safe("item:prog:CBTRN02C#1") + ".json")
    part.parent.mkdir(parents=True)
    part.write_text(json.dumps({"item": "item:prog:CBTRN02C#1", "n": 1, "routines": [], "members": "", "imports": [],
                                "evidence": []}))
    p = run("place.py", "--repo", repo, "-i", ans, "--mode", "workflow")
    assert p.returncode == 0 and "compile=ok" in p.stdout, p.stdout


def test_errors_only_in_another_items_files_do_not_block(tmp_path):
    repo, pkg, ans = _planned_with_answer(tmp_path)
    bad = f"src/main/java/{pkg.replace('.', '/')}/app/Broken.java"
    (repo / bad).write_text(f"package {pkg}.app;\n\nclass Broken {{ void f() {{ missing(); }} }}\n")
    common.write_json_file(common.ledger_path(repo, "item:prog:CBACT01C"), {"item": "item:prog:CBACT01C", "files": [bad]})
    p = run("place.py", "--repo", repo, "-i", ans, "--mode", "workflow")
    assert p.returncode == 0, p.stdout
    assert "compile=others" in p.stdout
