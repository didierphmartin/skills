import json

from helpers import COBOL, JAVA, copy_export, run, read_json


def plan(model, repo, *extra, check=0):
    return run("plan.py", "--model", model, "--repo", repo, *extra, check=check)


def test_plan_report_cobol(tmp_path):
    p = plan(COBOL, tmp_path / "repo")
    out = p.stdout
    assert "Model example-cobol-interest@example, schema 0.1" in out
    assert "Steps: 2" in out
    assert "prog:AUDITLOG" in out and "ev:00000000001f" in out
    assert "Unmapped: none" in out
    for k in ["cobol.cics-commarea", "cobol.paragraph", "cobol.program", "cobol.record", "cobol.redefines"]:
        assert f"{k} → " in out and "guide ✓" in out
    assert "missing" not in out


def test_plan_workflow_terse(tmp_path):
    p = plan(COBOL, tmp_path / "repo", "--mode", "workflow")
    lines = [x for x in p.stdout.splitlines() if x.strip()]
    assert len(lines) <= 3
    assert lines[0].startswith("PLAN ok steps=2 items=2 blockers=1 unmapped=0")
    log = list((tmp_path / "repo" / ".convert" / "log").glob("*.md"))
    assert log and "prog:AUDITLOG" in log[0].read_text()


def test_plan_refuses_v1(tmp_path):
    d = copy_export(COBOL, tmp_path)
    m = read_json(d / "model.json")
    m["schema_version"] = "1.0"
    (d / "model.json").write_text(json.dumps(m))
    p = plan(d, tmp_path / "repo", check=1)
    assert "REFUSED" in p.stdout


def test_plan_needs_settings(tmp_path):
    p = run("plan.py", "--repo", tmp_path / "r", check=1)
    assert "NEED_SETTINGS" in p.stdout and "--model" in p.stdout


def test_plan_unreadable_model(tmp_path):
    p = plan(tmp_path / "nothing", tmp_path / "repo", check=2)
    assert "model.json" in p.stdout


def test_plan_copies_model(tmp_path):
    repo = tmp_path / "repo"
    plan(COBOL, repo)
    assert (repo / ".convert" / "model" / "model.json").is_file()
    assert (repo / ".convert" / "model" / "items" / "item_cobol-interest_2.json").is_file()
    st = read_json(repo / ".convert" / "state.json")
    assert st["index_version"] == "example" and st["package"] == "converted.example_cobol_interest"


def test_plan_rerun_keeps_state(tmp_path):
    repo = tmp_path / "repo"
    plan(COBOL, repo)
    led = repo / ".convert" / "items" / "x.json"
    led.parent.mkdir(parents=True, exist_ok=True)
    led.write_text('{"item": "x", "bundle_hash": "h"}')     # placed by this converter: it has a bundle hash
    plan(COBOL, repo)
    assert led.exists()
    d = copy_export(COBOL, tmp_path)
    m = read_json(d / "model.json")
    m["index_version"] = "other"
    (d / "model.json").write_text(json.dumps(m))
    p = plan(d, repo, check=0)               # a new export of the same system: re-planned, unknown items dropped
    assert "Resumed from" in p.stdout and not led.exists()
    m["index_id"] = "another-system"
    (d / "model.json").write_text(json.dumps(m))
    p = plan(d, repo, check=1)
    assert "MODEL_CHANGED" in p.stdout


def test_scaffold_files(tmp_path):
    repo = tmp_path / "repo"
    plan(COBOL, repo)
    base = repo / "src/main/java/converted/example_cobol_interest"
    assert (repo / "pom.xml").read_text().count("<java.version>21</java.version>") == 1
    assert not (base / "Application.java").exists()          # 0.1 model: no entry points, a library
    for c in ["Decimals", "FixedText", "BlockerException", "KeyedStore", "InMemoryKeyedStore", "Commit", "Ref"]:
        src = (base / "support" / f"{c}.java").read_text()
        assert "package converted.example_cobol_interest.support;" in src and "@PKG@" not in src


def test_generated_cobol(tmp_path):
    repo = tmp_path / "repo"
    plan(COBOL, repo)
    base = repo / "src/main/java/converted/example_cobol_interest"
    rec = (base / "types" / "AcctRecord.java").read_text()
    assert rec.startswith("// convert-to-java: generated from cpy:ACCTREC; evidence ev:000000000001")
    assert (base / "app" / "IntcalcStorage.java").is_file()
    assert "BlockerException" in (base / "blockers" / "AuditlogStub.java").read_text()
    assert (repo / "src/test/java/converted/example_cobol_interest/blockers/RecordingAuditlog.java").is_file()
    gen = read_json(repo / ".convert" / "generated.json")
    assert gen["converted.example_cobol_interest.types.AcctRecord"]["source_ids"] == ["cpy:ACCTREC"]
    assert gen["converted.example_cobol_interest.blockers.Auditlog"]["kind"] == "blocker"
    assert gen["converted.example_cobol_interest.app.IntcalcStorage"]["kind"] == "storage"


def test_plan_java_example(tmp_path):
    repo = tmp_path / "repo"
    p = plan(JAVA, repo, "--package", "com.acme.conv")
    assert "Blockers: none" in p.stdout
    assert (repo / "src/main/java/com/acme/conv/support/Decimals.java").is_file()
    assert not (repo / "src/main/java/com/acme/conv/blockers").exists()


def test_plan_repo_inside_export_refused(tmp_path):
    d = copy_export(COBOL, tmp_path)
    p = plan(d, d / "out", check=1)
    assert "REFUSED" in p.stdout
