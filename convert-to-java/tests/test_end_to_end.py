"""Whole conversions of both example models with the fixture answers (the LLM's part), then `mvn test`."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from helpers import COBOL, JAVA, SCRIPTS, build_answer, run

MVN = shutil.which("mvn")
JAVA_HOME = os.environ.get("JAVA_HOME") or ("/usr/local/opt/openjdk@21" if os.path.isdir("/usr/local/opt/openjdk@21")
                                            else None)


def answer_02(repo, item_id):
    """The fixture answers were written for 0.1: answer the obligations 0.2 adds (test units, fall-through) the way
    an LLM would, from the bundle."""
    b = json.loads((repo / ".convert" / "bundles" / (item_id.replace(":", "_") + ".json")).read_text()) \
        if (repo / ".convert" / "bundles" / (item_id.replace(":", "_") + ".json")).exists() else None

    def mutate(a):
        if not b:
            return
        ids = {o["id"] for o in b["obligations"]}
        a["obligations"] = [o for o in a["obligations"] if o["id"] in ids]     # the template lists only these
        have = {o["id"] for o in a["obligations"]} | {r.get("id") for r in a.get("reported", [])}
        for o in b["obligations"]:
            if o["id"] not in have and o["category"] in ("test", "fallthrough"):
                a["obligations"].append({"id": o["id"], "how": "ported into this item's tests", "where": "tests"})
    return mutate


def convert(tmp_path, model):
    repo = tmp_path / "repo"
    run("plan.py", "--model", model, "--repo", repo, "--mode", "workflow", "--start", "none", check=0)
    order = []
    while True:
        b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
        if b["status"] == "ALL_DONE":
            break
        assert b["status"] == "ITEM", b
        name = b["item"]["id"].replace(":", "_")
        order.append(b["item"]["id"])
        run("place.py", "--repo", repo, "-i", build_answer(name, tmp_path, answer_02(repo, b["item"]["id"])),
            "--mode", "workflow", check=0)
    run("finish.py", "--repo", repo, "--no-git", "--no-build", "--mode", "workflow", check=0)
    return repo, order


def provenance_everywhere(repo):
    for f in (repo / "src").rglob("*.java"):
        first = f.read_text().splitlines()[0]
        if f.name == "Application.java" or "/support/" in str(f) or "/runtime/" in str(f):
            continue  # scaffold: same for every model
        assert first.startswith("// convert-to-java: "), f
        assert "ev:" in first or "evidence none" in first, f


def mvn_test(repo):
    if not MVN:
        pytest.skip("Maven is not installed here: compile with `mvn test` in the repository")
    env = dict(os.environ)
    if JAVA_HOME:
        env["JAVA_HOME"] = JAVA_HOME
    p = subprocess.run([MVN, "-q", "-B", "test"], cwd=repo, capture_output=True, text=True, env=env, timeout=900)
    assert p.returncode == 0, (p.stdout + p.stderr)[-6000:]


def test_e2e_cobol(tmp_path):
    repo, order = convert(tmp_path, COBOL)
    assert order == ["item:cobol-interest:2", "item:cobol-interest:1"]       # callee item first
    base = repo / "src/main/java/converted/example_cobol_interest"
    assert (base / "app/Intcalc.java").read_text().count("// ---- part ") == 2
    assert (base / "blockers/AuditlogStub.java").exists()
    tests = "\n".join(f.read_text() for f in (repo / "src/test/java").rglob("*Test.java"))
    for oid in ["behavior:prog:INTCALC#2000-ADD-INTEREST:rounding", "behavior:prog:INTCALC#2000-ADD-INTEREST:overflow",
                "resource:prog:INTCALC#1000-READ-ACCOUNT:0", "transaction:prog:INTCALC#0000-MAIN:0"]:
        assert f"// covers: {oid}" in tests
    provenance_everywhere(repo)
    mvn_test(repo)


def test_e2e_java(tmp_path):
    repo, order = convert(tmp_path, JAVA)
    assert order[:2] == ["item:java-transfer:1", "item:java-transfer:2"]
    provenance_everywhere(repo)
    mvn_test(repo)
