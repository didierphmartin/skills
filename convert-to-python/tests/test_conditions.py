"""Conditions (COBOL 88-levels) on groups, tables and overlays: generated from the item's bytes, or a note; never
dropped silently. Small generic fixtures; both generators (pybytes with a byte layout, pygen without)."""
import shutil
import subprocess
import sys

import pytest

from helpers import COBOL2, SKILL
import core_common as common
import pybytes
import pygen

RUNTIME = SKILL / "runtimes" / "cobol" / "python"


def X(name, n=1, **kw):
    return {"id": f"u#{name}", "name": name, "type": {"t": "text", "length": n, "fixed": True,
                                                      "source_type": f"PIC X({n})"}, "length": n, **kw}


def group(name, fields, **kw):
    return {"id": f"u#{name}", "name": name, "type": {"t": "record", "fields": fields}, **kw}


def table(name, of, count, **kw):
    return {"id": f"u#{name}", "name": name, "type": {"t": "array", "count": count, "of": of}, **kw}


def cond(name, *values):
    return {"name": name, "values": list(values)}


def bytes_module(tmp_path, fields, length=None):
    shutil.copytree(RUNTIME, tmp_path / "rt")
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    t = {"t": "record", "fields": fields}
    src, api, notes = pybytes.record_class("Rec", t, "b.rec", "# h", ctx, "rt")
    (tmp_path / "rec.py").write_text(src)
    return src, notes


def run_py(tmp_path, code):
    p = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin"})
    assert p.returncode == 0, p.stderr[-2000:]
    return p.stdout


def test_group_condition_compares_group_bytes(tmp_path):
    g = group("G", [X("A"), X("B")], conditions=[cond("G-OK", "YN"), cond("G-SP", "SPACES")])
    src, notes = bytes_module(tmp_path, [g])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec()\nr.area().fill(0x20)\nprint(r.is_g_sp(), r.is_g_ok())\n"
                           "r.g.a = 'Y'; r.g.b = 'N'\nprint(r.is_g_ok(), r.is_g_sp())\n"
                           "r.set_g_sp(); print(r.to_bytes())\nr.set_g_ok(); print(r.to_bytes())")
    assert out.split("\n")[:4] == ["True False", "True False", "b'  '", "b'YN'"]


def test_group_condition_value_is_padded(tmp_path):
    g = group("G", [X("A", 2), X("B", 2)], conditions=[cond("G-AB", "'AB'")])
    bytes_module(tmp_path, [g])
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.set_g_ab(); print(r.to_bytes(), r.is_g_ab())")
    assert out.strip() == "b'AB  ' True"


def test_group_condition_range_or_number_is_noted(tmp_path):
    g = group("G", [X("A", 2)], conditions=[cond("G-R", "'AA' THRU 'ZZ'"), cond("G-N", "12")])
    src, notes = bytes_module(tmp_path, [g])
    assert "is_g_r" not in src and "is_g_n" not in src
    assert sum("write it by hand" in n for n in notes) == 2


def test_table_condition_takes_the_occurrence(tmp_path):
    t = table("T", X("E", 2)["type"], 3, conditions=[cond("T-ON", "ON")])
    tg = table("TG", group("TGE", [X("P"), X("Q")])["type"], 2, conditions=[cond("TG-YY", "YY")])
    bytes_module(tmp_path, [t, tg])
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.set_t_on(1); r.set_tg_yy(0)\n"
                           "print(r.is_t_on(0), r.is_t_on(1), r.is_tg_yy(0), r.is_tg_yy(1))")
    assert out.strip() == "False True True False"


def test_group_condition_on_pygen_is_noted():
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    g = group("G", [X("A"), X("B")], conditions=[cond("G-OK", "YN")])
    src, _, notes = pygen.record_class("Rec", [g], "b.rec", "# h", ctx)
    assert "is_g_ok" not in src
    assert "condition G-OK on group u#G: write it by hand (no byte layout)" in notes


def fixture_fields():
    ov = group("OV", [X("OA"), X("OB")], overlays="u#E", conditions=[cond("OV-C", "AB")])
    return [X("E", 2, conditions=[cond("E-C", "A")]),
            group("G", [X("A"), X("B")], conditions=[cond("G-C", "YN")]),
            table("T", X("TE", 2)["type"], 2, conditions=[cond("T-C", "ON")]),
            ov,
            X("N", 2, conditions=[cond("N-R", "'AA' THRU 'ZZ'")])]


NAMES = ["E-C", "G-C", "T-C", "OV-C", "N-R"]


def test_every_condition_is_generated_or_noted_pygen():
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    src, _, notes = pygen.record_class("Rec", fixture_fields(), "b.rec", "# h", ctx)
    for n in NAMES:
        assert f"def is_{n.lower().replace('-', '_')}(" in src or any(f"condition {n} " in x for x in notes), n


def test_every_condition_is_generated_or_noted_bytes(tmp_path):
    src, notes = bytes_module(tmp_path, fixture_fields())
    for n in NAMES:
        assert f"def is_{n.lower().replace('-', '_')}(" in src or any(f"condition {n} " in x for x in notes), n
