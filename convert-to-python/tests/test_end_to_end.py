"""Whole conversions of both example models with the fixture answers (the LLM's part), then pytest on the result."""
import json
import os
import subprocess

import pytest

from helpers import COBOL2, JAVA2, build_answer, project_python, run


def convert(tmp_path, model, start="none", mutate_for=None):
    repo = tmp_path / "repo"
    run("plan.py", "--model", model, "--repo", repo, "--mode", "workflow", "--start", start, check=0)
    order = []
    while True:
        b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
        if b["status"] == "ALL_DONE":
            break
        assert b["status"] == "ITEM", b
        order.append(b["item"]["id"])
        mutate = mutate_for(b["item"]["id"]) if mutate_for else None
        run("place.py", "--repo", repo, "-i", build_answer(b["item"]["id"].replace(":", "_"), tmp_path, mutate),
            "--mode", "workflow", check=0)
    run("finish.py", "--repo", repo, "--no-git", "--no-build", "--mode", "workflow", check=0)
    return repo, order


def provenance_everywhere(repo):
    for f in list((repo / "src").rglob("*.py")) + list((repo / "tests").rglob("*.py")):
        if f.name in ("__init__.py", "conftest.py") or "/support/" in str(f) or "/runtime/" in str(f):
            continue
        first = f.read_text().splitlines()[0]
        assert first.startswith("# convert-to-python: "), f
        assert "ev:" in first or "evidence none" in first, f


def pytest_project(repo, *args):
    py = project_python()
    if not py:
        pytest.skip("no project Python (set CONVERT_PYTHON to a Python 3.12 with pytest, sqlalchemy, fastapi)")
    p = subprocess.run([py, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args], cwd=repo, capture_output=True,
                       text=True, timeout=600)
    return p


def test_e2e_cobol(tmp_path):
    repo, order = convert(tmp_path, COBOL2)
    assert order == ["item:cobol-interest:2", "item:cobol-interest:1"]          # callee item first
    src = (repo / "src/converted_example_cobol_interest/app/intcalc.py").read_text()
    assert src.count("# ---- part ") == 2 and src.index("def run(") < src.index("def add_interest(")   # part 1 first
    tests = "\n".join(f.read_text() for f in (repo / "tests").rglob("test_*.py"))
    for oid in ["behavior:prog:INTCALC#2000-ADD-INTEREST:rounding", "behavior:prog:INTCALC#2000-ADD-INTEREST:overflow",
                "resource:prog:INTCALC#1000-READ-ACCOUNT:0", "transaction:prog:INTCALC#0000-MAIN:0"]:
        assert f"# covers: {oid}" in tests
    provenance_everywhere(repo)
    p = pytest_project(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "5 passed, 1 skipped" in p.stdout, p.stdout          # equivalence: no case recorded yet


def test_e2e_java(tmp_path):
    repo, order = convert(tmp_path, JAVA2)
    assert order[:2] == ["item:java-transfer:1", "item:java-transfer:2"]
    provenance_everywhere(repo)
    p = pytest_project(repo)
    assert p.returncode == 0, p.stdout + p.stderr


def test_equivalence_passes_and_fails(tmp_path):
    repo, _ = convert(tmp_path, COBOL2)
    cases = repo / "tests/equivalence/prog_INTCALC.cases.json"
    c = json.loads(cases.read_text())
    case = {"name": "interest on A1", "inputs": {"COMMAREA CA-ACCT-ID": "A1"},
            "outputs": {"COMMAREA CA-RESULT": "OK", "COMMAREA CA-NEW-BALANCE": "1235.85"},
            "stores": {"file:ACCTFILE": {"before": [{"ACCT-ID": "A1        ", "ACCT-BALANCE": "1234.56",
                                                     "ACCT-RATE": "0.0125"}]}}, "raises": None}
    c["cases"] = [case]
    cases.write_text(json.dumps(c))
    p = pytest_project(repo, "-k", "equivalence")
    assert p.returncode == 0 and "1 passed" in p.stdout, p.stdout + p.stderr
    case["outputs"]["COMMAREA CA-NEW-BALANCE"] = "9999.99"
    cases.write_text(json.dumps(c))
    p = pytest_project(repo, "-k", "equivalence")
    assert p.returncode != 0 and "9999.99" in p.stdout, p.stdout


def test_finish_node_output_is_the_python_project(tmp_path):
    repo, _ = convert(tmp_path, COBOL2)
    (repo / "src/__pycache__").mkdir(exist_ok=True)
    (repo / "src/__pycache__/x.pyc").write_bytes(b"\0")
    out = tmp_path / "node-output"
    out.mkdir()
    run("finish.py", "--repo", repo, "--no-git", "--no-build", "--mode", "workflow", check=0,
        env=dict(os.environ, CONVERT_NODE_OUTPUT=str(out)))
    assert (out / "project/pyproject.toml").is_file()
    assert (out / "project/src/converted_example_cobol_interest/app/intcalc.py").is_file()
    assert not list((out / "project").rglob("__pycache__")) and not (out / "project/.convert").exists()
    assert "convert-to-python: 2/2 items converted" in (out / "_summary.txt").read_text()
