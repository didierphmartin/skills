"""The platform profile (model.json `platform_profile`, schema 0.7) in the runtime: its copy of codemap-java's
profiles and TXSeries command data, the profile a run uses (profiles.use / current), the COBOL rules it sets
(intrinsic defaults: locale, arith, dialect) and the CICS flavour data Cics applies (never-raised conditions, ignored
options, ASSIGN's fixed values, program definitions)."""
import importlib.util
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from helpers import SKILL

CODEMAP = Path(os.environ.get("CODEMAP_JAVA", "/Applications/XAMPP/xamppfiles/htdocs/codemap-java"))
TXSERIES = CODEMAP / "plugins" / "cobol" / "cics_txseries.json"
PACK = SKILL / "runtimes" / "cobol" / "python"


def _load_runtime():
    spec = importlib.util.spec_from_file_location("prof_rt", PACK / "__init__.py", submodule_search_locations=[str(PACK)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["prof_rt"] = mod
    spec.loader.exec_module(mod)
    return mod


rt = _load_runtime()
from prof_rt import cics as C, dfh, intrinsic as F, profiles as P  # noqa: E402
from prof_rt.area import Area  # noqa: E402

DATA = json.loads((PACK / "profiles.json").read_text(encoding="utf-8"))
FORM_KEYS = ("writes", "ignored", "txseries_unsupported", "option_reasons", "platform_option_reasons", "never_raised")


# --------------------------------------------------------------------------- the copy of codemap-java's data

@pytest.mark.skipif(not TXSERIES.exists(), reason=f"{TXSERIES} is absent: the copy cannot be checked")
def test_quirks_match_codemap():
    d = json.loads(TXSERIES.read_text(encoding="utf-8"))
    tx = DATA["txseries"]
    assert tx["never_raised"] == d["never_raised"]
    assert tx["assign_fixed"] == d["assign_fixed"]
    assert tx["reasons"] == d["reasons"]
    want = {n: {k: f[k] for k in FORM_KEYS if f.get(k)} for n, f in d["forms"].items()}
    assert tx["forms"] == {n: e for n, e in want.items() if e}
    assert tx["forms"]["WRITE"]["ignored"] == ["MASSINSERT"]
    assert "EOF" in tx["never_raised"]["conditions"]


@pytest.mark.skipif(not TXSERIES.exists(), reason=f"{TXSERIES} is absent: the copy cannot be checked")
def test_codemap_marks_what_the_runtime_does_not_build():
    """I1: codemap's command table says what this converter runs: a tier-1 form whose family the runtime's commands
    table does not have carries the reason not_built (a blocker in order.json), every other tier-1 form is in the
    commands table; an option the commands table writes is never marked option_not_built."""
    d = json.loads(TXSERIES.read_text(encoding="utf-8"))
    built = json.loads((PACK / "commands.json").read_text(encoding="utf-8"))["commands"]
    tier1 = {n: f for n, f in d["forms"].items() if f["tier"] == 1}
    assert {n for n, f in tier1.items() if f.get("reason") == "not_built"} == set(tier1) - set(built)
    assert {n for n, f in tier1.items() if not f.get("reason")} <= set(built)
    for name, variants in built.items():
        written = set()
        for v in variants:
            written |= {o for o, _ in v.get("args") or []} | set(v.get("options") or {}) | set(v.get("store") or [])
            written |= {v[k] for k in ("program", "when") if v.get(k)}
        marked = {o for o, r in (tier1[name].get("option_reasons") or {}).items() if r == "option_not_built"}
        assert not marked & written, (name, marked & written)


@pytest.mark.skipif(not (CODEMAP / "model" / "profiles").is_dir(), reason="codemap-java's profiles are absent")
@pytest.mark.parametrize("name", ["zos", "aix"])
def test_builtin_profiles_match_codemap(name):
    p = json.loads((CODEMAP / "model" / "profiles" / f"{name}.json").read_text(encoding="utf-8"))
    p.pop("_notes", None)
    assert DATA["profiles"][name] == p


# --------------------------------------------------------------------------- the profile of a run

def test_default_profile_is_zos():
    p = P.current()
    assert p["name"] == "zos" and p["encoding"] == "cp037" and p["cics"] == "cics-ts" and p["dialect"] == "ibm"
    assert p["source"] == "default"


def test_use_sets_the_profile_for_the_block():
    with P.use("aix") as p:
        assert P.current() is p and p["cics"] == "txseries" and p["dialect"] == "mf"
    assert P.current()["name"] == "zos"


def test_each_thread_has_its_own_profile():
    """A server runs requests at once: the profile one thread runs under is never seen by another."""
    import threading
    seen, ready, done = {}, threading.Barrier(2), threading.Barrier(2)

    def worker(name):
        with P.use(name):
            ready.wait()                       # both are inside their use() at the same time
            seen[name] = P.current()["name"]
            done.wait()
    ts = [threading.Thread(target=worker, args=(n,)) for n in ("zos", "aix")]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert seen == {"zos": "zos", "aix": "aix"} and P.current()["name"] == "zos"


def test_a_profile_missing_a_key_or_with_an_unknown_value_is_refused():
    bad = dict(P.builtin("zos"))
    del bad["locale"]
    with pytest.raises(C.RuntimeRefusal, match="locale"):
        P.resolve(bad)
    with pytest.raises(C.RuntimeRefusal, match="dialect"):
        P.resolve(dict(P.builtin("zos"), dialect="acu"))
    with pytest.raises(C.RuntimeRefusal, match="vms"):
        P.resolve("vms")


def test_a_builtin_profile_with_its_defaults_is_read_and_summarised():
    """I6: model.json records a built-in profile as `source: builtin` with the key paths its file labels as
    defaults (`defaults`): the runtime accepts both, and finish's summary names the defaults, so they never pass as
    the application's stated platform."""
    import target_lang as T
    prof = {**P.builtin("aix"), "source": "builtin", "defaults": ["dialect", "numbers.sign"]}
    assert P.resolve(prof)["defaults"] == ["dialect", "numbers.sign"]
    with pytest.raises(C.RuntimeRefusal, match="defaults"):
        P.resolve({**prof, "defaults": "dialect"})
    line = T.profile_summary(prof, None)
    assert line.startswith("platform profile: aix (codemap's built-in aix profile, in model.json): ")
    assert "defaults (not stated for the application): dialect, numbers.sign" in line and "defaults [" not in line
    assert T.profile_summary({**prof, "source": "file"}, None).startswith("platform profile: aix (model.json): ")
    assert "defaults" not in T.profile_summary({k: v for k, v in prof.items() if k != "defaults"}, None)


# --------------------------------------------------------------------------- COBOL rules from the profile

def test_intrinsic_defaults_follow_the_profile():
    big = "1" * 20                                  # 20 digits: past ARITH(COMPAT)'s 18, within EXTEND's 31
    with pytest.raises(C.RuntimeRefusal):
        F.numval(big)
    with P.use(dict(P.builtin("zos"), arith="extend")):
        assert F.numval(big) == Decimal(big)
        assert F.numval_c("$" + big) == Decimal(big)
        assert F.test_numval(big) == 0
    with P.use(dict(P.builtin("zos"), locale="en_US")):
        with pytest.raises(C.RuntimeRefusal, match="en_US"):
            F.upper_case("a")
        with pytest.raises(C.RuntimeRefusal, match="en_US"):
            F.lower_case("A")
        assert F.upper_case("a", locale="C") == "A"     # an explicit argument wins


@pytest.mark.parametrize("profile", ["zos", "aix"])
@pytest.mark.parametrize("text", ["12cr", "12db", "12Cr", "$1,234.50cR"])
def test_numval_c_lower_case_sign_is_refused_under_both_dialects(profile, text):
    """IBM shows CR and DB in upper case; Micro Focus' page could not be fetched (HTTP 403), so lower case is refused
    under both dialects rather than guessed, by NUMVAL-C and TEST-NUMVAL-C alike."""
    with P.use(profile):
        with pytest.raises(C.RuntimeRefusal, match="lower case"):
            F.numval_c(text)
        with pytest.raises(C.RuntimeRefusal, match="lower case"):
            F.test_numval_c(text)
    with pytest.raises(C.RuntimeRefusal, match="could not be fetched"):
        F.numval_c(text, dialect="mf")
    assert F.numval_c("12CR", dialect="mf") == Decimal("-12")
    with pytest.raises(C.RuntimeRefusal, match="dialect"):
        F.numval_c("1", dialect="acu")


# --------------------------------------------------------------------------- CICS flavour


def task(profile=None, **kw):
    return C.Cics(commarea=b"", aid="ENTER", map_input={}, transid="T1", layouts={}, profile=profile, **kw)


class Prog:
    def __init__(self, t, body):
        self.t, self.body = t, body

    def run(self):
        self.body(self.t)


def test_encoding_comes_from_the_profile():
    assert task().encoding == "cp037" and task("aix").encoding == "latin-1"
    assert task("aix", encoding="cp037").encoding == "cp037"      # an explicit code page wins
    with P.use("aix"):
        assert task().profile["name"] == "aix"                     # none given: the run's profile


def test_never_raised_condition_is_inert():
    """HANDLE CONDITION EOF registers nothing under txseries (TXSeries never raises it), so the condition, should it
    occur, is not branched to; under cics-ts the label is registered and taken."""
    went = []
    for prof, want in (("aix", ["refused"]), ("zos", ["label"])):
        t = task(prof)
        t.handle_condition(eof=lambda: went.append("label"))
        assert t.raises("EOF") is (prof == "zos")
        assert ("EOF" in t.handled()) is (prof == "zos")
        went.clear()
        try:
            t._respond("EOF")                 # the mechanism: only a condition with a label branches
        except C._Branch as b:
            b.label()
        except C.RuntimeRefusal:
            went.append("refused")
        assert went == want, prof
    with pytest.raises(C.RuntimeRefusal, match="NOSUCH"):
        task().handle_condition(nosuch=lambda: None)


def test_ignored_option_is_ignored():
    """WRITE MASSINSERT: TXSeries ignores it (the WRITE page), so the record is written as without it; under cics-ts
    mass insert is a mode this runtime does not implement: refused, never ignored by guess."""
    ks = _keyed_store()
    t = task("aix")
    rec, key = Area.wrap(b"K1DATA"), Area.wrap(b"K1")
    assert t.ignored("WRITE", "MASSINSERT") and not t.ignored("WRITE", "FROM")
    t.write(ks, from_=rec, ridfld=key, massinsert=True)
    assert ks.read(b"K1").record == b"K1DATA"
    with pytest.raises(C.RuntimeRefusal, match="MASSINSERT"):
        task("zos").write(_keyed_store(), from_=rec, ridfld=key, massinsert=True)


def test_assign_fixed_values_under_txseries():
    t = task("aix")
    gchars, opclass = Area.wrap(b"\xff\xff"), Area.wrap(b"\xff" * 3)
    t.assign(gchars=gchars, opclass=opclass)
    assert gchars.bytes() == b"\x00\x00" and opclass.bytes() == b"\x00\x00\x00"
    with pytest.raises(C.RuntimeRefusal, match="OPCLASS"):
        task("zos").assign(opclass=Area.wrap(b"\xff" * 3))
    with pytest.raises(C.RuntimeRefusal, match="OPCLASS"):
        t.assign(opclass=Area.wrap(b"\xff"))        # shorter than the value


def test_xctl_dispatches_through_program_definitions():
    defs = {"PAYMNT": {"program": "PAYROLL"}, "TWO": {"program": None, "conflict": ["prog:A", "prog:B"]},
            "GONE": {"program": None}}
    t = task("aix", programs=frozenset({"PAYROLL", "GONE"}), definitions=defs)
    r = C.run_task(lambda x: Prog(x, lambda c: c.xctl("PAYMNT")), t)
    assert r.next == {"program": "PAYROLL"}
    # a definition naming no indexed program: the program is not available, PGMIDERR (abend AEI0, as an XCTL to a
    # program the model does not know), even when a program of the definition's own name is known
    t = task("aix", programs=frozenset({"PAYROLL", "GONE"}), definitions=defs)
    assert C.run_task(lambda x: Prog(x, lambda c: c.xctl("GONE")), t).abend == "AEI0"
    t = task("aix", programs=frozenset({"PAYROLL", "GONE"}), definitions=defs)
    went = []
    t.handle_condition(pgmiderr=lambda: went.append("label"))
    C.run_task(lambda x: Prog(x, lambda c: c.xctl("GONE")), t)
    assert went == ["label"] and t.inquire_program("GONE") == dfh.RESP["PGMIDERR"]
    t = task("aix", programs=frozenset({"PAYROLL"}), definitions=defs)
    with pytest.raises(C.RuntimeRefusal, match="prog:A"):
        C.run_task(lambda x: Prog(x, lambda c: c.xctl("TWO")), t)
    t = task("aix", programs=frozenset({"PAYROLL"}), definitions=defs)
    assert t.inquire_program("PAYMNT") == dfh.RESP["NORMAL"]


def _keyed_store():
    spec = importlib.util.spec_from_file_location(
        "ks_prof", SKILL / "scripts" / "templates" / "support" / "keyed_store.py")
    mod = sys.modules.get("ks_prof")
    if mod is None:
        mod = sys.modules["ks_prof"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod.InMemoryKeyedStore()
