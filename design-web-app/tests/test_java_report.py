"""report.py on the page variant (Java source): spec §8. Drafts are read until approval, final documents after."""
import json
import re
from html import escape
import shutil
import sys

import pytest

from conftest import SKILL
from test_java_approve import APPS, APP_NAME, approved, decide_by_rules, judged, quiet  # noqa: F401

sys.path.insert(0, str(SKILL / "scripts"))
import report  # noqa: E402

LINE = re.compile(r"^REPORT: (\S.*) \((\d+) forms, (\d+) questions, (\d+) open\)$")


def check(design, model):
    code, text = quiet(report.main, ["--model", str(model), "--design", str(design)])
    assert code == 0, text
    m = LINE.match(text.strip())
    assert m, text
    html = (design / "report.html").read_text()
    return m, html


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_report_java_draft(key, judged, tmp_path):  # noqa: F811
    design = tmp_path / "design"
    shutil.copytree(judged[key], design)
    m, html = check(design, APPS[key][0])
    draft = json.loads((design / "draft" / "screens.json").read_text())
    res = json.loads((design / "draft" / "resources.json").read_text())
    dec = json.loads((design / "decisions.json").read_text())
    assert int(m[2]) == len(draft["forms"]) and int(m[3]) == len(dec["questions"])
    assert int(m[4]) == len([q for q in dec["questions"] if q["answer"] is None])
    assert 'class="screen3270"' not in html.split("</style>", 1)[1]
    assert not re.search(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""", html) and "<script" not in html
    assert "drafts: not approved" in html
    for f in draft["forms"]:
        assert f'id="form-{f["name"]}"' in html
    for r in res["resources"]:
        for o in r["operations"]:
            if o.get("call"):
                assert o["call"]["routine"] in html, (r["name"], o["name"])
                assert f'id="op-{r["name"]}.{o["name"]}"' in html


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_report_java_final(key, judged, tmp_path):  # noqa: F811
    design, closed, code, out = approved(judged, key, tmp_path)
    assert code == 0, out
    m, html = check(design, APPS[key][0])
    S = json.loads((design / "screens.json").read_text())
    R = json.loads((design / "resources.json").read_text())
    assert int(m[2]) == len(S["forms"])
    assert "<span class=\"pill done\">approved</span>" in html
    assert 'class="screen3270"' not in html.split("</style>", 1)[1]
    assert not re.search(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""", html) and "<script" not in html
    for f in S["forms"]:
        assert f'id="form-{f["name"]}"' in html
        for fld in f["fields"]:
            assert escape(fld["element"]) in html
    for r in R["resources"]:
        for o in r["operations"]:
            assert o["call"]["routine"] in html
            if o["call"].get("interface"):
                assert o["call"]["interface"] in html
            if o["call"].get("session"):
                assert "session" in html
            if o.get("endpoint"):
                assert o["endpoint"]["path"] in html


def test_report_cobol_labels(tmp_path):
    """The map variant keeps its table headers (COBOL lines, program)."""
    import discover
    fx = SKILL / "tests" / "fixtures" / "carddemo"
    design = tmp_path / "design"
    code, out = quiet(discover.main, ["--model", str(fx / "model"), "--project", str(fx / "project"),
                                      "--design", str(design)])
    assert code == 0, out
    code, out = quiet(report.main, ["--model", str(fx / "model"), "--project", str(fx / "project"),
                                    "--design", str(design)])
    assert code == 0, out
    html = (design / "report.html").read_text()
    assert "<th>COBOL lines</th>" in html and "<th>program</th>" in html
    assert "source lines" not in html and "service method" not in html
