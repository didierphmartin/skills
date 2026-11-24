"""A record codemap gives no layout under the platform profile (P1c final fix I3): under numbers.binary_size "mf"
(Micro Focus without IBMCOMP) a record holding a binary item whose size differs from IBM's keeps no offsets, and the
unit has an unresolved `binary size` fact naming it. The converter never lays it out with IBM's sizes: the fact is a
blocker the answer must report, and the generated storage refuses any use of that record's bytes (a group MOVE,
file, COMMAREA or queue bytes included) while the unit's other items work.

Fixture tests/fixtures/txseries/binsize: BIN01C (WS-REC holds PIC 99 COMP: IBM 2 bytes, Micro Focus 1) and the
copybook record BIN-REC (PIC 9(5) COMP: IBM 4, Micro Focus 3), exported by codemap-java with `profile: aix`. A
compile directive the plug-in does not apply (I5) is the same kind of blocker."""
import subprocess
import sys

from helpers import FIXTURES, run
import core_common as common
import target_lang as T
from core_obligations import obligations

EXPORT = FIXTURES / "txseries" / "binsize" / "export"


def obls(m):
    return {o["id"]: o for o in obligations(m, m.items["item:prog:BIN01C"], {}, "none", T)}


def test_the_export_names_the_records_without_layout():
    m = common.load_model(EXPORT)
    assert m.platform_profile()["numbers"]["binary_size"] == "mf"
    assert [(u["type"], u["expr"]) for u in m.units["prog:BIN01C"]["unresolved"]] == [
        ("binary size", "prog:BIN01C#WS-REC"), ("binary size", "cpy:BINREC")]


def test_binary_size_and_compile_directive_facts_must_be_reported():
    m = common.load_model(EXPORT)
    o = [x for x in obls(m).values() if x["category"] == "unresolved"]
    assert len(o) == 2 and all(x["must_report"] is True for x in o)
    assert "WS-REC" in o[0]["text"] and "BIN-REC" in o[1]["text"]
    m.items["item:prog:BIN01C"]["unresolved"] = [
        {"type": "compile directive", "expr": "NOTRUNC", "reason": "not applied", "evidence": []},
        {"type": "platform value", "expr": "DFHX", "reason": "no number", "evidence": []}]
    by = {x["text"].split(":")[0]: x for x in obls(m).values() if x["category"] == "unresolved"}
    assert by["unresolved compile directive"]["must_report"] is True
    assert not by["unresolved platform value"].get("must_report")      # reported as before, no change


CHECK = """
from {pkg}.app.bin01c_storage import Bin01cStorage
from {pkg}.types.bin_rec import BinRec
from {pkg}.runtime.cobol.cics import RuntimeRefusal
ws = Bin01cStorage()
ws.ws_out = "ABCDEF"
assert ws.ws_out == "ABCDEF" and ws.ws_whole == 0            # the items with a layout work
for use in (lambda: ws.ws_rec.ws_n, lambda: ws.ws_rec.area().bytes(), lambda: ws.ws_rec.to_bytes(),
            lambda: BinRec().br_n, lambda: ws.bin_rec.br_x, lambda: ws.bin_rec.to_bytes(),
            lambda: setattr(ws, "ws_rec", ws.ws_rec)):
    try:
        use()
    except RuntimeRefusal as e:
        assert "binary size" in str(e) or "no layout" in str(e), e
    else:
        raise AssertionError("a record without a layout was used")
print("refused ok")
"""


def test_the_generated_storage_refuses_a_record_without_layout(tmp_path):
    repo = tmp_path / "repo"
    p = run("plan.py", "--model", EXPORT, "--repo", repo, "--mode", "chat", "--start", "none", check=0)
    assert p.returncode == 0, p.stdout + p.stderr
    pkg = common.load_state(repo)[0]["package"]
    assert "LENGTH = 4" not in (repo / "src" / pkg / "types" / "bin_rec.py").read_text()     # IBM's size: never
    p = subprocess.run([sys.executable, "-c", CHECK.format(pkg=pkg)], cwd=repo, capture_output=True, text=True,
                       env={"PYTHONPATH": str(repo / "src"), "PATH": "/usr/bin:/bin"})
    assert p.returncode == 0 and "refused ok" in p.stdout, p.stdout + p.stderr[-3000:]
