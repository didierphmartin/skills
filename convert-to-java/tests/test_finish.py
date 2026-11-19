import json
import os
import subprocess

from helpers import COBOL, JAVA, build_answer, run, read_json


def converted(tmp_path, model, names, git=False):
    repo = tmp_path / "repo"
    if git:
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "start"], cwd=repo, check=True, env=GIT_ENV)
    run("plan.py", "--model", model, "--repo", repo, check=0)
    for n in names:
        run("place.py", "--repo", repo, "-i", build_answer(n, tmp_path), "--mode", "workflow", check=0)
    return repo


GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
COBOL_ALL = ["item_cobol-interest_2", "item_cobol-interest_1"]


def finish(repo, *extra, check=0):
    import sys
    from helpers import SCRIPTS
    p = subprocess.run([sys.executable, str(SCRIPTS / "finish.py"), "--repo", str(repo), "--no-build", *extra],
                       capture_output=True, text=True, env=GIT_ENV)
    assert p.returncode == check, p.stdout + p.stderr
    return p


def test_finish_cases_file(tmp_path):
    repo = converted(tmp_path, COBOL, COBOL_ALL)
    finish(repo, "--no-git")
    cases = repo / "src/test/resources/equivalence/prog_INTCALC.cases.json"
    doc = read_json(cases)
    assert doc["unit"] == "prog:INTCALC" and doc["inputs"] == ["COMMAREA CA-ACCT-ID"] and doc["cases"] == []
    assert doc["outputs"] == ["COMMAREA CA-RESULT", "COMMAREA CA-NEW-BALANCE"]
    assert "file:ACCTFILE" in doc["stores"]
    test = (repo / "src/test/java/converted/example_cobol_interest/app/IntcalcEquivalenceTest.java").read_text()
    assert test.startswith("// convert-to-java: generated from prog:INTCALC")
    assert 'CASES = "/equivalence/prog_INTCALC.cases.json"' in test
    doc["cases"] = [{"name": "kept"}]
    cases.write_text(json.dumps(doc))
    finish(repo, "--no-git")
    assert read_json(cases)["cases"] == [{"name": "kept"}]


def test_finish_git_script_without_git(tmp_path):
    repo = converted(tmp_path, COBOL, COBOL_ALL)
    p = finish(repo, "--no-git")
    sh = (repo / ".convert" / "git-steps.sh").read_text()
    assert sh.index("convert/step-1") < sh.index("convert/step-2")
    assert "git checkout convert/step-1 2>/dev/null || git checkout -b convert/step-1" in sh
    assert 'convert item:cobol-interest:2 (prog:INTCALC)' in sh
    assert "git-steps.sh" in p.stdout


def test_finish_git_real(tmp_path):
    repo = converted(tmp_path, COBOL, COBOL_ALL, git=True)
    finish(repo)
    br = subprocess.run(["git", "branch", "--format=%(refname:short)"], cwd=repo, capture_output=True,
                        text=True).stdout.split()
    assert {"main", "convert/step-1", "convert/step-2"} <= set(br)
    log2 = subprocess.run(["git", "log", "--format=%s", "convert/step-2"], cwd=repo, capture_output=True,
                          text=True).stdout.splitlines()
    assert log2[:4] == ["convert-to-java: equivalence tests",
                        "convert item:cobol-interest:1 (prog:INTCALC)",
                        "convert item:cobol-interest:2 (prog:INTCALC)", "convert-to-java: scaffold"]
    log1 = subprocess.run(["git", "log", "--format=%s", "convert/step-1"], cwd=repo, capture_output=True,
                          text=True).stdout.splitlines()
    assert "convert item:cobol-interest:1 (prog:INTCALC)" not in log1
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout
    assert status.strip() == ""
    finish(repo)  # rerun: nothing new, no error
    again = subprocess.run(["git", "log", "--format=%s", "convert/step-2"], cwd=repo, capture_output=True,
                           text=True).stdout.splitlines()
    assert again == log2


def test_finish_pending_items_reported(tmp_path):
    repo = converted(tmp_path, JAVA, ["item_java-transfer_1"])
    p = finish(repo, "--no-git", "--mode", "workflow")
    assert p.stdout.startswith("FINISH items=1/4 pending=item:java-transfer:2,item:java-transfer:3,"
                               "item:java-transfer:4")


def test_finish_no_build_says_skipped(tmp_path):
    repo = converted(tmp_path, JAVA, ["item_java-transfer_1"])
    assert "build=skipped" in finish(repo, "--no-git", "--mode", "workflow").stdout
