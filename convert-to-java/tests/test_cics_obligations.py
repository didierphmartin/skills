"""Platform commands of a request-run program (export 0.6) on the Java target: the Java runtime does not provide them
yet, so every command obligation and the request entry say so and go to `reported`; no call is rendered."""
import pytest

from helpers import SKILL
import core_common as common
import target_lang
from core_obligations import obligations

CICS = SKILL.parent / "convert-to-python" / "tests" / "fixtures" / "cics" / "export"
UNIT = "prog:COACT00C"
pytestmark = pytest.mark.skipif(not CICS.is_dir(), reason="no convert-to-python fixture beside this skill")


def test_java_reports_cics():
    m = common.load_model(CICS)
    o = {x["id"]: x for x in obligations(m, m.items[f"item:{UNIT}"], {}, "cli", target_lang)}
    cmds = [x for k, x in o.items() if k.startswith("cics:")]
    assert len(cmds) == 7
    for x in cmds:
        assert "not provided yet" in x["text"] and "`reported`" in x["text"]
        assert "call" not in x and not x["test_required"]
    assert f"cics:{UNIT}#3000-READ-ACCOUNT:54" in o
    entry = o[f"cics-entry:{UNIT}"]
    assert "`reported`" in entry["text"] and "signature" not in entry
    assert f"entry:{UNIT}" not in o
    assert not hasattr(target_lang, "render_cics")
