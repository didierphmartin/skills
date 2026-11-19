from helpers import COBOL2, JAVA2, run, read_json


def test_plan_cobol(tmp_path):
    repo = tmp_path / "repo"
    out = run("plan.py", "--model", COBOL2, "--repo", repo, "--start", "none", "--mode", "workflow", check=0).stdout
    assert out.startswith("PLAN ok")
    base = repo / "src/converted_example_cobol_interest"
    for f in ["types/acct_record.py", "app/intcalc_storage.py", "blockers/auditlog.py", "support/decimals.py",
              "__init__.py", "app/__init__.py"]:
        assert (base / f).is_file(), f
    py = (repo / "pyproject.toml").read_text()
    assert 'requires-python = ">=3.12"' in py and "fastapi" not in py
    first = (base / "types/acct_record.py").read_text().splitlines()[0]
    assert first.startswith("# convert-to-python: generated from cpy:ACCTREC")
    gen = read_json(repo / ".convert/generated.json")
    assert "converted_example_cobol_interest.app.intcalc_storage.IntcalcStorage" in gen


def test_plan_java_default_repo_name(tmp_path):
    out = run("plan.py", "--model", JAVA2, "--repo", tmp_path / "r", "--start", "none", check=0).stdout
    assert "converted_example_java_transfer" in out
