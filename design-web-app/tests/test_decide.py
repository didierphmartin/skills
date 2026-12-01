import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import decide  # noqa: E402


def design(tmp_path):
    doc = {"document": "decisions", "approved": False, "questions": [
        {"id": "application_name", "kind": "name", "document": "resources.json", "path": "", "question": "name?",
         "proposal": "carddemo", "answer": None},
        {"id": "bytes_x_filler", "kind": "other", "document": "entities.json", "path": "/entities/0",
         "question": "bytes?", "proposal": {"sql": "bytes", "length": 3}, "answer": None},
        {"id": "kept", "kind": "other", "document": "auth.json", "path": "", "question": "q", "proposal": 1,
         "answer": True}]}
    (tmp_path / "decisions.json").write_text(json.dumps(doc))
    return str(tmp_path)


def read(d):
    return json.loads((Path(d) / "decisions.json").read_text()), json.loads((Path(d) / "decisions-log.json").read_text())


def test_open_lists_only_unanswered(tmp_path, capsys):
    d = design(tmp_path)
    assert decide.main(["open", "--design", d]) == 0
    out = capsys.readouterr().out
    assert "OPEN: 2 of 3 questions" in out
    assert '"kept"' not in out


def test_answer_changes_and_logs_rule(tmp_path, capsys):
    d = design(tmp_path)
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", '"CardDemo"',
                        "--rule", "N1", "--why", "app_name setting"]) == 0
    doc, log = read(d)
    assert doc["questions"][0]["answer"] == "CardDemo"
    assert log == [{"id": "application_name", "kind": "name", "answer": "CardDemo", "rule": "N1",
                    "why": "app_name setting", "flagged": False, "accepted": False}]
    assert "changed, rule N1" in capsys.readouterr().out


def test_answer_needs_rule_why_and_json(tmp_path, capsys):
    d = design(tmp_path)
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "CardDemo",
                        "--rule", "N1", "--why", "w"]) == 1
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "true",
                        "--rule", "", "--why", "w"]) == 1
    assert decide.main(["answer", "--design", d, "--id", "nope", "--answer", "true", "--rule", "R", "--why", "w"]) == 1
    assert decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "null",
                        "--rule", "R", "--why", "w"]) == 1
    doc = json.loads((Path(d) / "decisions.json").read_text())
    assert doc["questions"][0]["answer"] is None


def test_close_flags_the_rest_and_approves(tmp_path, capsys):
    d = design(tmp_path)
    decide.main(["answer", "--design", d, "--id", "application_name", "--answer", "true", "--rule", "N1", "--why", "w"])
    assert decide.main(["close", "--design", d]) == 0
    doc, log = read(d)
    assert doc["approved"] is True and all(q["answer"] is not None for q in doc["questions"])
    assert doc["questions"][2]["answer"] is True                       # an answer already given is kept
    assert [e["id"] for e in log if e["flagged"]] == ["bytes_x_filler"]
    out = capsys.readouterr().out
    assert "DECIDED: 3 questions, 0 changed, 1 flagged, approved: true" in out and "FLAGGED: bytes_x_filler" in out


def test_bad_file_and_argv(tmp_path, capsys):
    assert decide.main(["open", "--design", str(tmp_path)]) == 1
    assert decide.main(["open"]) == 2
