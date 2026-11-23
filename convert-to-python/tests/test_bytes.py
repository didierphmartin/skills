"""Records and unit storage generated as byte views (phase 2 brief §2) on the CardDemo export: no "Not generated"
line for a phase 4 item, the whole project imports, and the views read and write the bytes as the original does."""
import subprocess
import sys

import pytest

import helpers  # noqa: F401  (puts scripts/ on the path)
from helpers import run
import core_common as common
import target_lang as T

sys.path.insert(0, str(helpers.SKILL.parent / "convert-to-java" / "tests"))
import phase4  # noqa: E402  (the scope is the Java suite's helper)

pytestmark = pytest.mark.skipif(not phase4.CARDDEMO.is_dir(), reason="no CardDemo export")


@pytest.fixture(scope="module")
def planned(tmp_path_factory):
    repo = tmp_path_factory.mktemp("cd") / "repo"
    p = run("plan.py", "--model", phase4.CARDDEMO, "--repo", repo, "--mode", "chat", "--start", "none", check=0)
    return repo, p.stdout


def test_no_not_generated_line_for_a_phase4_item(planned):
    _, out = planned
    ids = phase4.scope(common.load_model(str(phase4.CARDDEMO)))
    assert [x for x in out.splitlines() if x.startswith("Not generated") and phase4.in_scope(x, ids)] == []


def test_the_generated_project_compiles_and_imports(planned):
    assert T.compile_check(planned[0]) == ("ok", [])


VIEWS = """
from decimal import Decimal
from {pkg}.app.cbact01c_storage import Cbact01cStorage
from {pkg}.types.account_record import AccountRecord

s = Cbact01cStorage()
assert s.end_of_file == "N" and s.two_bytes_binary == 0
s.two_bytes_alpha.two_bytes_left, s.two_bytes_alpha.two_bytes_right = "A", "B"
assert s.two_bytes_binary == 0x4142  # PIC 9(4) BINARY read whole (16706: more digits than its PICTURE)
s.two_bytes_binary = 0x0D0A  # 3338, within the PICTURE: stored alike under every TRUNC mode
assert (s.two_bytes_alpha.two_bytes_left, s.two_bytes_alpha.two_bytes_right) == (chr(13), chr(10))
s.ws_reissue_date = "2022-07-18"
assert s.ws_acct_reissue_date.area().string() == "2022-07-18"
a = AccountRecord()
assert a.to_bytes() == bytes(AccountRecord.LENGTH)
a.acct_curr_bal = Decimal("-1234567.89")
assert a.area().slice(12, 12).string() == "00012345678R"
b = AccountRecord()
b.from_bytes(a.to_bytes())
assert b.acct_curr_bal == Decimal("-1234567.89") and b == a
c = a.copy()
c.acct_curr_bal = 1
assert a.acct_curr_bal == Decimal("-1234567.89")
k = AccountRecord(acct_id=12)
assert k.acct_id == 12 and k.area().slice(0, 11).string() == "00000000012"
print("views ok")
"""


def test_views_behave_as_the_original_storage(planned):
    repo, _ = planned
    pkg = common.load_state(repo)[0]["package"]
    p = subprocess.run([sys.executable, "-c", VIEWS.format(pkg=pkg)], cwd=repo, capture_output=True, text=True,
                       env={"PYTHONPATH": str(repo / "src"), "PATH": "/usr/bin:/bin"})
    assert p.returncode == 0 and "views ok" in p.stdout, p.stderr[-3000:]


def test_project_has_a_dockerfile_and_ci_without_host_paths_or_keys(planned):
    repo, _ = planned
    for rel in ("Dockerfile", ".dockerignore", ".github/workflows/build.yml"):
        text = (repo / rel).read_text()
        assert "/Users/" not in text and "/home/" not in text and "KEY" not in text.upper().replace("KEYS", "")
        assert "TOKEN" not in text.upper() and "SECRET" not in text.upper()
    assert "pytest" in (repo / "Dockerfile").read_text()


def test_a_provided_routine_is_wired_in_place_of_its_stub(planned):
    import json
    repo, _ = planned
    gen = json.loads((repo / ".convert/generated.json").read_text())
    entry = next(v for v in gen.values() if v.get("kind") == "blocker" and v["source_ids"] == ["prog:COBDATFT"])
    assert entry.get("provided", "").endswith("CobdatftProvided")
    m = common.load_model(str(repo / ".convert/model"))
    import pystart
    w = pystart.Wiring(m, T.make_ctx(common.load_state(repo)[0]["package"], m), {}, {})
    built = w.build("prog:CBACT01C")
    assert "CobdatftProvided()" in built and "CobdatftStub" not in built
    out = run("finish.py", "--repo", repo, "--mode", "chat", "--no-git", "--no-build").stdout
    assert "Blocker provided: prog:COBDATFT" in out


VIA_PROVIDED = """
from {pkg}.blockers.cobdatft import CobdatftProvided
from {pkg}.support.ref import Ref
from {pkg}.types.codatecn_rec import CodatecnRec
from {pkg}.runtime.cobol.move import set_text
r = CodatecnRec()
set_text(r.area().slice(0, 1), "1")
set_text(r.area().slice(1, 20), "20220718")
set_text(r.area().slice(21, 1), " ")
CobdatftProvided().call(Ref(r))
assert r.area().slice(22, 10).string() == "2022-07-18", r.area().bytes()
print("provided ok")
"""


def test_the_provided_routine_works_on_the_generated_record(planned):
    import subprocess
    repo, _ = planned
    pkg = common.load_state(repo)[0]["package"]
    p = subprocess.run([sys.executable, "-c", VIA_PROVIDED.format(pkg=pkg)], cwd=repo, capture_output=True, text=True,
                       env={"PYTHONPATH": str(repo / "src"), "PATH": "/usr/bin:/bin"})
    assert "provided ok" in p.stdout, p.stderr[-2000:]


CONDITIONS = """
import inspect
from {pkg}.app import cbstm03a_storage as mod

def classes(c):
    yield c
    for v in vars(c).values():
        if inspect.isclass(v):
            yield from classes(v)

owner = next(c for c in classes(mod.Cbstm03aStorage) if "is_null_ucb" in vars(c))
from {pkg}.runtime.cobol import Area
x = owner(Area.of(owner.LENGTH))
x.ucb_addr = "ABC"
assert not x.is_null_ucb()
x.set_null_ucb()
assert x.is_null_ucb() and x.ucb_addr == "\\x00\\x00\\x00", repr(x.ucb_addr)
print("conditions ok")
"""


def test_a_condition_on_a_figurative_value_compares_bytes(planned):
    import subprocess
    repo, _ = planned
    pkg = common.load_state(repo)[0]["package"]
    p = subprocess.run([sys.executable, "-c", CONDITIONS.format(pkg=pkg)], cwd=repo, capture_output=True, text=True,
                       env={"PYTHONPATH": str(repo / "src"), "PATH": "/usr/bin:/bin"})
    assert "conditions ok" in p.stdout, p.stderr[-2000:]
