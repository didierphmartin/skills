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


def test_table_condition_figurative_compares_bytes(tmp_path):
    """SPACES, LOW-VALUES and X'..' on a table of text items are bytes of each occurrence, not the word as text."""
    t = table("T", X("E", 6)["type"], 2,
              conditions=[cond("T-EMPTY", "SPACES"), cond("T-LOW", "LOW-VALUES"), cond("T-NUL", "X'00'")])
    src, notes = bytes_module(tmp_path, [t])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0x20)\n"
                           "print(r.is_t_empty(0), r.is_t_low(0), r.is_t_nul(0))\n"
                           "r.set_t_low(1); print(r.to_bytes(), r.is_t_low(1), r.is_t_nul(1), r.is_t_empty(0))\n"
                           "r.set_t_nul(0); print(r.to_bytes())\n"
                           "r.set_t_empty(1); print(r.to_bytes())\n"
                           "try:\n    r.is_t_empty(2)\nexcept IndexError:\n    print('IndexError')")
    assert out.split("\n")[:5] == ["True False False",
                                   "b'      \\x00\\x00\\x00\\x00\\x00\\x00' True False True",
                                   "b'\\x00     \\x00\\x00\\x00\\x00\\x00\\x00'",
                                   "b'\\x00           '", "IndexError"]


def test_group_condition_bad_hex_or_unencodable_value_is_noted(tmp_path):
    """A malformed X'..' or a value with no single-byte encoding has no determined bytes: a note, not a guess."""
    g = group("G", [X("A", 3)], conditions=[cond("G-X", "X'ZZ'"), cond("G-E", "é€")])
    src, notes = bytes_module(tmp_path, [g])
    assert "is_g_x" not in src and "is_g_e" not in src
    assert any("condition G-X " in n for n in notes) and any("condition G-E " in n for n in notes)


def test_condition_value_all_fills_item_and_group(tmp_path):
    """VALUE ALL '<x>' (as the model now exports it) fills the whole item or group, never padded text."""
    e = X("E", 5, offset=0, conditions=[cond("E-STARS", "ALL '*'")])
    g = group("G", [X("A", 2, offset=5), X("B", 2, offset=7)], offset=5, length=4,
              conditions=[cond("G-DASH", "ALL '-='")])
    t = table("T", X("TE", 3)["type"], 2, offset=9, length=6, conditions=[cond("T-STARS", "ALL '*'")])
    src, notes = bytes_module(tmp_path, [e, g, t])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0x20)\n"
                           "print(r.is_e_stars(), r.is_g_dash(), r.is_t_stars(1))\n"
                           "r.set_e_stars(); r.set_g_dash(); r.set_t_stars(1); print(r.to_bytes())\n"
                           "print(r.is_e_stars(), r.is_g_dash(), r.is_t_stars(0), r.is_t_stars(1))")
    assert out.split("\n")[:3] == ["False False False", "b'*****-=-=   ***'", "True True False True"]


def test_condition_value_all_or_figurative_on_pygen_is_noted():
    """Without a byte layout a figurative constant, ALL '<x>' or X'..' is not text: a note, never padded text."""
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    e = X("E", 5, conditions=[cond("E-STARS", "ALL '*'"), cond("E-SP", "SPACES"), cond("E-HX", "X'00'"),
                              cond("E-OK", "Y")])
    src, _, notes = pygen.record_class("Rec", [e], "b.rec", "# h", ctx)
    assert "is_e_ok" in src
    for n in ("E-STARS", "E-SP", "E-HX"):
        assert f"is_{n.lower().replace('-', '_')}" not in src
        assert any(f"condition {n} " in x for x in notes), n


def test_elementary_condition_malformed_hex_is_noted(tmp_path):
    """X'ZZ' on an elementary item or a table has no determined bytes: a note, not the text X'ZZ'."""
    e = X("E", 5, offset=0, conditions=[cond("E-X", "X'ZZ'")])
    t = table("T", X("TE", 3)["type"], 2, offset=5, length=6, conditions=[cond("T-X", "X'ZZ'")])
    src, notes = bytes_module(tmp_path, [e, t])
    assert "is_e_x" not in src and "is_t_x" not in src
    assert any("condition E-X " in n for n in notes) and any("condition T-X " in n for n in notes)


def test_zero_condition_on_packed_item_is_its_value(tmp_path):
    """ZERO on a numeric item is the value 0 in the item's encoding (packed here), not the characters '0'."""
    p = {"id": "u#P", "name": "P", "offset": 0, "length": 2, "conditions": [cond("P-NONE", "ZERO")],
         "type": {"t": "decimal", "precision": 3, "scale": 0, "storage": "packed",
                  "source_type": "PIC S9(3) COMP-3"}}
    t = table("T", {"t": "decimal", "precision": 3, "scale": 0, "storage": "packed",
                  "source_type": "PIC S9(3) COMP-3"}, 2,
              offset=2, length=4, conditions=[cond("T-NONE", "ZEROES")])
    src, notes = bytes_module(tmp_path, [p, t])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0x30)\n"
                           "r.set_p_none(); r.set_t_none(1); print(r.to_bytes()[:2], r.to_bytes()[4:])\n"
                           "print(r.is_p_none(), r.is_t_none(1))")
    assert out.split("\n")[:2] == ["b'\\x00\\x0c' b'\\x00\\x0c'", "True True"]


def test_condition_mixing_text_and_figurative_compares_bytes(tmp_path):
    """88 X VALUES '0' ' ' LOW-VALUES (raw text and a figurative constant together): each value's bytes, on an
    item and on a table occurrence; LOW-VALUES is X'00', never the letter L."""
    e = X("E", 1, offset=0, conditions=[cond("E-OK", "0", " ", "LOW-VALUES")])
    t = table("T", X("TE", 1)["type"], 2, offset=1, length=2, conditions=[cond("T-BLANK", " ", "LOW-VALUES")])
    src, notes = bytes_module(tmp_path, [e, t])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().set_bytes(b'L L')\n"
                           "print(r.is_e_ok(), r.is_t_blank(0), r.is_t_blank(1))\n"
                           "r.area().set_bytes(b'\\x00\\x00 '); print(r.is_e_ok(), r.is_t_blank(0), r.is_t_blank(1))\n"
                           "r.set_e_ok(); r.set_t_blank(0); print(r.to_bytes())")
    assert out.split("\n")[:3] == ["False True False", "True True True", "b'0  '"]


# --------------------------------------------------------------------------- value kinds (schema 0.7)


def V(text, kind, **kw):
    return {"text": text, "kind": kind, **kw}


@pytest.mark.parametrize("space,blank", [(" 5", "SPACES"), (V(" 5", "literal"), V("SPACES", "figurative"))],
                         ids=["0.6", "0.7"])
def test_mixed_condition_keeps_leading_spaces(tmp_path, space, blank):
    """88 E VALUES ' 5' SPACES: the literal keeps its leading space (b' 5 '), never read as the number 5."""
    e = X("E", 3, offset=0, conditions=[cond("E-OK", space, blank)])
    src, notes = bytes_module(tmp_path, [e])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.set_e_ok(); print(r.to_bytes())\n"
                           "r.area().set_bytes(b'5  '); print(r.is_e_ok())\n"
                           "r.area().set_bytes(b'   '); print(r.is_e_ok())")
    assert out.split("\n")[:3] == ["b' 5 '", "False", "True"], out


def test_quoted_spaces_is_text_not_the_figurative_constant(tmp_path):
    """'SPACES' (six letters, kind literal) and SPACES (the figurative constant) are different values."""
    e = X("E", 6, offset=0, conditions=[cond("E-WORD", V("SPACES", "literal")),
                                        cond("E-BLANK", V("SPACE", "figurative"))])
    src, notes = bytes_module(tmp_path, [e])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.set_e_word(); print(r.to_bytes(), r.is_e_blank())\n"
                           "r.set_e_blank(); print(r.to_bytes(), r.is_e_word())")
    assert out.split("\n")[:2] == ["b'SPACES' False", "b'      ' False"]
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    src, _, notes = pygen.record_class("Rec", [e], "b.rec", "# h", ctx)
    assert "is_e_word" in src and "is_e_blank" not in src            # the constant needs bytes: a note
    assert any("condition E-BLANK " in n for n in notes)


def test_value_kinds_fill_and_number(tmp_path):
    """hex, ALL X'..', ZEROES (normalised) and a number on a numeric item, each by its kind."""
    e = X("E", 4, offset=0, conditions=[cond("E-HX", V("00FF", "hex")), cond("E-ALL", V("2A", "all", of="hex")),
                                        cond("E-ALLC", V("-=", "all")), cond("E-Z", V("ZEROES", "figurative"))])
    p = {"id": "u#P", "name": "P", "offset": 4, "length": 2, "conditions": [
        cond("P-NONE", V("ZERO", "figurative")), cond("P-FIVE", V("5", "number"))],
         "type": {"t": "decimal", "precision": 3, "scale": 0, "storage": "packed", "source_type": "PIC S9(3) COMP-3"}}
    src, notes = bytes_module(tmp_path, [e, p])
    assert notes == []
    out = run_py(tmp_path, "from rec import Rec\nr = Rec()\n"
                           "r.set_e_hx(); print(r.to_bytes()[:4])\nr.set_e_all(); print(r.to_bytes()[:4])\n"
                           "r.set_e_allc(); print(r.to_bytes()[:4])\nr.set_e_z(); print(r.to_bytes()[:4])\n"
                           "r.set_p_five(); print(r.p, r.is_p_five(), r.is_p_none())")
    assert out.split("\n")[:5] == ["b'\\x00\\xff  '", "b'****'", "b'-=-='", "b'0000'", "5 True False"]


def test_other_kind_and_range_are_noted(tmp_path):
    """kind other (a name, ALL before a name, Z'..') is never generated; a range (thru) is a note as before."""
    e = X("E", 2, offset=0, conditions=[cond("E-O", V("WS-C", "other")),
                                        cond("E-R", V("AA", "literal", thru=V("ZZ", "literal"))),
                                        cond("E-OK", V("AB", "literal"))])
    g = group("G", [X("A", 2, offset=2)], offset=2, length=2, conditions=[cond("G-O", V("ALL WS-C", "other"))])
    src, notes = bytes_module(tmp_path, [e, g])
    assert "is_e_ok" in src
    for n in ("E-O", "E-R", "G-O"):
        assert f"is_{n.lower().replace('-', '_')}(" not in src
        assert any(f"condition {n} " in x for x in notes), (n, notes)
    assert any("condition E-O " in x and "other" in x for x in notes), notes
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    src, _, notes = pygen.record_class("Rec", [e], "b.rec", "# h", ctx)
    assert "is_e_ok" in src and "is_e_o(" not in src and "is_e_r(" not in src
    assert any("condition E-O " in x for x in notes) and any("condition E-R " in x for x in notes)
