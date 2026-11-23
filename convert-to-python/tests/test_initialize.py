"""INITIALIZE by IBM's rules (COBOL for AIX 5.1, "INITIALIZE statement rules"): the runtime's `initialize` over a
list of elementary items, and the `initialize()` / `_INIT_ITEMS` pybytes generates on every record and group class.
Small generic fixtures; the generator tests run without the CardDemo export (tests/test_bytes.py needs it)."""
import importlib.util
import shutil
import subprocess
import sys
from decimal import Decimal

import pytest

from helpers import COBOL2, SKILL
import core_common as common
import pybytes
import pygen

RUNTIME = SKILL / "runtimes" / "cobol" / "python"


def _load_runtime():
    spec = importlib.util.spec_from_file_location("init_rt", RUNTIME / "__init__.py",
                                                  submodule_search_locations=[str(RUNTIME)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["init_rt"] = mod
    spec.loader.exec_module(mod)
    return mod


rt = _load_runtime()
from init_rt import Area, Field  # noqa: E402
from init_rt.cics import RuntimeRefusal  # noqa: E402
from init_rt.initialize import SPACE, ZERO, initialize  # noqa: E402


# ----------------------------------------------------------------------------------------------- the runtime


def _four():
    """A PIC X(3), N PIC S9(3)V99 COMP-3, E PIC ZZ9.99, Z PIC 9(2): 14 bytes."""
    return [Field("PIC X(3)", 0, 3), Field("PIC S9(3)V99 COMP-3", 3, 3), Field("PIC ZZ9.99", 6, 6),
            Field("PIC 9(2)", 12, 2)]


def test_initialize_sets_categories():
    a = Area.wrap(b"\xff" * 14)
    A, N, E, Z = items = _four()
    initialize(a, items)
    assert A.text(a) == "   "
    assert N.number(a) == 0
    assert E.display(a) == "  0.00"
    assert Z.number(a) == 0


def test_initialize_replacing_only_named_categories():
    a = Area.wrap(b"ABC" + b"\x00" * 11)
    A, N, E, Z = items = _four()
    E.set(a, Decimal("12.5"))
    initialize(a, items, {"numeric": 7})
    assert N.number(a) == 7 and Z.number(a) == 7
    assert A.text(a) == "ABC"
    assert E.display(a) == " 12.50"


def test_initialize_replacing_by_figurative_and_text():
    a = Area.wrap(b"\x00" * 7)
    X, N = Field("PIC X(4)", 0, 4), Field("PIC 9(3)", 4, 3)
    initialize(a, [X, N], {"alphanumeric": ZERO, "numeric": ZERO})
    assert a.bytes() == b"0000000"
    initialize(a, [X, N], {"alphanumeric": "AB", "numeric": "12"})
    assert X.text(a) == "AB  " and N.number(a) == 12
    initialize(a, [X], {"alphanumeric": SPACE})
    assert X.text(a) == "    "


def test_replacing_a_numeric_by_space_is_refused():
    a = Area.wrap(b"\x00" * 3)
    with pytest.raises(RuntimeRefusal, match="SPACE"):
        initialize(a, [Field("PIC 9(3)", 0, 3)], {"numeric": SPACE})


def test_alphabetic_is_its_own_category():
    a = Area.wrap(b"ABCDE")
    L, X = Field("PIC A(2)", 0, 2), Field("PIC X(3)", 2, 3)
    initialize(a, [L, X], {"alphanumeric": "Q"})
    assert a.bytes() == b"ABQ  "
    initialize(a, [L, X], {"alphabetic": "Z"})
    assert a.bytes() == b"Z Q  "
    initialize(a, [L, X])
    assert a.bytes() == b"     "


def test_edited_category_comes_from_the_picture():
    """X or A in an edited picture: alphanumeric-edited (insertion of B, 0 and / applies); else numeric-edited."""
    a = Area.wrap(b"\xff" * 11)
    AE, NE = Field("PIC XX/XX", 0, 5), Field("PIC Z,ZZ9", 5, 5)
    initialize(a, [AE, NE])
    assert AE.text(a) == "  /  " and NE.text(a) == "    0"
    initialize(a, [AE, NE], {"alphanumeric-edited": "ABCD"})
    assert AE.text(a) == "AB/CD" and NE.text(a) == "    0"
    initialize(a, [AE, NE], {"numeric-edited": 1234})
    assert AE.text(a) == "AB/CD" and NE.text(a) == "1,234"


def test_index_and_pointer_items_are_not_touched():
    a = Area.wrap(b"\x01\x02\x03\x04\x05\x06\x07\x08ZZ")
    initialize(a, [Field("USAGE INDEX", 0, 4), Field("POINTER", 4, 4), Field("PIC X(2)", 8, 2)])
    assert a.bytes() == b"\x01\x02\x03\x04\x05\x06\x07\x08  "


def test_unsupported_categories_are_refused_before_any_change():
    a = Area.wrap(b"ZZ\x00\x00\x00\x00")
    with pytest.raises(RuntimeRefusal, match="national"):
        initialize(a, [Field("PIC X(2)", 0, 2), Field("PIC N(2)", 2, 4)])
    assert a.bytes() == b"ZZ\x00\x00\x00\x00"
    with pytest.raises(RuntimeRefusal, match="COMP-1"):
        initialize(a, [Field("COMP-1", 2, 4)])
    # not a receiver under this REPLACING: no refusal
    initialize(a, [Field("PIC X(2)", 0, 2), Field("PIC N(2)", 2, 4)], {"alphanumeric": "Q"})
    assert a.bytes()[:2] == b"Q "


def test_unknown_replacing_category_is_refused():
    with pytest.raises(RuntimeRefusal, match="replacing"):
        initialize(Area.of(2), [Field("PIC X(2)", 0, 2)], {"text": "A"})


# ----------------------------------------------------------------------------------------------- generated classes


def X(name, n=1, **kw):
    return {"id": f"u#{name}", "name": name, "type": {"t": "text", "length": n, "fixed": True,
                                                      "source_type": f"PIC X({n})"}, "length": n, **kw}


def N9(name, digits=1, **kw):
    return {"id": f"u#{name}", "name": name, "type": {"t": "decimal", "precision": digits, "scale": 0,
                                                      "signed": False, "storage": "zoned",
                                                      "source_type": f"PIC 9({digits})"}, "length": digits, **kw}


def group(name, fields, **kw):
    return {"id": f"u#{name}", "name": name, "type": {"t": "record", "fields": fields}, **kw}


def table(name, of, count, **kw):
    return {"id": f"u#{name}", "name": name, "type": {"t": "array", "count": count, "of": of}, **kw}


def bytes_module(tmp_path, fields):
    shutil.copytree(RUNTIME, tmp_path / "rt")
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    src, api, notes = pybytes.record_class("Rec", {"t": "record", "fields": fields}, "b.rec", "# h", ctx, "rt")
    (tmp_path / "rec.py").write_text(src)
    return src, api, notes


def run_py(tmp_path, code):
    p = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin"})
    assert p.returncode == 0, p.stderr[-2000:]
    return p.stdout


def test_initialize_skips_filler_and_redefines(tmp_path):
    """IBM: elementary FILLER and every item under a REDEFINES are not receivers; each occurrence of a table is."""
    g = group("G", [X("A", 2), X("FILLER", 2), X("B", 2), X("BR", 2, overlays="u#B"), table("T", N9("T")["type"], 3)])
    bytes_module(tmp_path, [g])
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0xFF); r.initialize(); print(r.to_bytes())\n"
                           "r.area().fill(0xFF); r.g.initialize(); print(r.to_bytes())")
    assert out.split("\n")[:2] == [repr(b"  \xff\xff  000"), repr(b"  \xff\xff  000")]


def test_children_of_a_filler_group_are_initialized(tmp_path):
    """IBM excludes elementary FILLER items only: the named items of a FILLER group are receivers."""
    g = group("FILLER", [X("A", 2), X("FILLER", 1)], offset=0)
    bytes_module(tmp_path, [g, X("C", 1, offset=3)])
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0xFF); r.initialize(); print(r.to_bytes())")
    assert out.strip() == repr(b"  \xff ")


def test_redefines_group_is_skipped_but_has_its_own_initialize(tmp_path):
    base = group("BASE", [N9("D", 4)], offset=0)
    alt = group("ALT", [X("P", 2), X("Q", 2)], offset=0, overlays="u#BASE")
    bytes_module(tmp_path, [base, alt])
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0xFF); r.initialize(); print(r.to_bytes())\n"
                           "r.alt.initialize(); print(r.to_bytes())")
    assert out.split("\n")[:2] == ["b'0000'", "b'    '"]


def test_generated_class_initialize(tmp_path):
    tg = table("TG", group("TGE", [X("P"), N9("Q", 2)])["type"], 2, offset=5)
    src, api, notes = bytes_module(tmp_path, [X("A", 3, offset=0), N9("Z", 2, offset=3), tg,
                                              group("H", [X("K", 2)], offset=11)])
    assert "initialize(replacing=None) -> None" in " ".join(api)
    out = run_py(tmp_path, "from rec import Rec\nfrom rt.initialize import initialize\n"
                           "r = Rec(); r.area().fill(0xFF); r.initialize({'numeric': 5}); a = r.to_bytes()\n"
                           "s = Rec(); s.area().fill(0xFF); initialize(s.area(), Rec._INIT_ITEMS, {'numeric': 5})\n"
                           "print(a == s.to_bytes(), len(Rec._INIT_ITEMS)); print(a)\n"
                           "r.initialize(); print(r.to_bytes())")
    assert out.split("\n")[:3] == ["True 7", repr(b"\xff\xff\xff05\xff05\xff05\xff\xff"), repr(b"   00 00 00  ")]


def test_index_and_pointer_items_are_not_receivers(tmp_path):
    ix = {"id": "u#IX", "name": "IX", "type": {"t": "int", "bits": 32, "signed": True, "source_type": "USAGE INDEX"},
          "length": 4, "offset": 0}
    ptr = {"id": "u#P", "name": "P", "type": {"t": "ref", "to": {"t": "unknown"}, "nullable": True,
                                              "source_type": "POINTER"}, "length": 4, "offset": 4}
    src, _, notes = bytes_module(tmp_path, [ix, ptr, X("A", 1, offset=8)])
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0xFF); r.initialize(); print(r.to_bytes())")
    assert out.strip() == repr(b"\xff" * 8 + b" ")


def test_variable_length_table_refuses(tmp_path):
    """IBM: INITIALIZE cannot initialize a variable-length item (a group with OCCURS DEPENDING ON)."""
    odo = {"id": "u#T", "name": "T", "type": {"t": "array", "max": 3, "count_from": {"field": "u#CNT"},
                                              "of": N9("T")["type"]}}
    src, _, notes = bytes_module(tmp_path, [group("G", [N9("CNT", 1), odo])])
    out = run_py(tmp_path, "from rec import Rec\nfrom rt.cics import RuntimeRefusal\nr = Rec(); r.area().fill(0xFF)\n"
                           "try:\n    r.initialize()\nexcept RuntimeRefusal as e:\n    print('refused', 'variable-length' in str(e))\n"
                           "print(r.to_bytes())")
    assert out.split("\n")[:2] == ["refused True", repr(b"\xff" * 4)]


def test_item_with_no_typed_view_refuses(tmp_path):
    fl = {"id": "u#F", "name": "F", "type": {"t": "float", "bits": 32, "source_type": "COMP-1"}, "length": 4, "offset": 1}
    bytes_module(tmp_path, [X("A", 1, offset=0), fl])
    out = run_py(tmp_path, "from rec import Rec\nfrom rt.cics import RuntimeRefusal\nr = Rec(); r.area().fill(0xFF)\n"
                           "try:\n    r.initialize()\nexcept RuntimeRefusal as e:\n    print('refused', 'F' in str(e))\n"
                           "print(r.to_bytes())")
    assert out.split("\n")[:2] == ["refused True", repr(b"\xff" * 5)]


def test_a_field_named_initialize_does_not_hide_the_method(tmp_path):
    src, api, notes = bytes_module(tmp_path, [X("INITIALIZE", 2)])
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0xFF); r.initialize(); "
                           "print(r.to_bytes(), [n for n in Rec._FIELDS])")
    assert out.strip() == "b'  ' ['initialize_2']"


# ----------------------------------------------------------------------------------------------- fix round 1


def test_national_and_dbcs_usage_are_refused():
    """USAGE NATIONAL / DISPLAY-1 come from the description, not only the picture: refused, no byte changed."""
    a = Area.wrap(b"\xff" * 6)
    with pytest.raises(RuntimeRefusal, match="national"):
        initialize(a, [Field("PIC 9(3) USAGE NATIONAL", 0, 6)])
    with pytest.raises(RuntimeRefusal, match="dbcs"):
        initialize(a, [Field("PIC X(4) USAGE DISPLAY-1", 0, 4)])
    assert a.bytes() == b"\xff" * 6
    # a national numeric item is of category numeric: REPLACING ALPHANUMERIC does not make it a receiver
    initialize(a, [Field("PIC 9(3) USAGE NATIONAL", 0, 6)], {"alphanumeric": "A"})
    assert a.bytes() == b"\xff" * 6


def test_non_integer_number_to_alphanumeric_is_refused():
    a = Area.wrap(b"\xff" * 4)
    X4 = Field("PIC X(4)", 0, 4)
    for v in (Decimal("1.5"),):
        with pytest.raises(RuntimeRefusal, match="integer"):
            initialize(a, [X4], {"alphanumeric": v})
    assert a.bytes() == b"\xff" * 4
    initialize(a, [X4], {"alphanumeric": 3})
    assert X4.text(a) == "3   "
    initialize(a, [X4], {"alphanumeric": Decimal("12")})
    assert X4.text(a) == "12  "
    AE = Field("PIC XX/X", 0, 4)
    with pytest.raises(RuntimeRefusal, match="integer"):
        initialize(a, [AE], {"alphanumeric-edited": Decimal("0.5")})


def test_floating_point_under_replacing_numeric_is_refused():
    a = Area.wrap(b"\xff" * 6)
    items = [Field("PIC X(2)", 0, 2), Field("COMP-1", 2, 4)]
    with pytest.raises(RuntimeRefusal, match="floating-point"):
        initialize(a, items, {"numeric": 1})
    assert a.bytes() == b"\xff" * 6
    initialize(a, items, {"alphanumeric": "Q"})
    assert a.bytes() == b"Q " + b"\xff" * 4


def test_invalid_numeric_text_is_refused():
    a = Area.wrap(b"\xff" * 3)
    N = Field("PIC 9(3)", 0, 3)
    for v in ("1A", "", "1.5", "-2"):
        with pytest.raises(RuntimeRefusal, match="numeric"):
            initialize(a, [N], {"numeric": v})
    assert a.bytes() == b"\xff" * 3
    initialize(a, [N], {"numeric": "12"})
    assert N.number(a) == 12


def test_storage_class_initializes_each_top_level_elementary_item(tmp_path):
    shutil.copytree(RUNTIME, tmp_path / "rt")
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    fields = [X("A", 2), N9("B", 3), X("BR", 3, overlays="u#B"), X("FILLER", 1), group("G", [X("K", 1)])]
    src, api, notes = pybytes.storage_class("Ws", fields, "b.ws", "# h", ctx, "rt")
    (tmp_path / "ws.py").write_text(src)
    assert "initialize_filler" not in src
    assert {"initialize_a(replacing=None) -> None", "initialize_b(replacing=None) -> None",
            "initialize_br(replacing=None) -> None"} <= {x.split(" (")[0] for x in api}
    out = run_py(tmp_path, "from ws import Ws\ns = Ws()\nfor a in (s._a_bytes, s._b_bytes): a.fill(0xFF)\n"
                           "s.initialize_a(); s.initialize_b({'alphanumeric': 'Z'}); print(s.a, s._b_bytes.bytes())\n"
                           "s.initialize_b(); print(s._b_bytes.bytes()); s.initialize_br(); print(s._b_bytes.bytes())\n"
                           "s.g.initialize(); print(s.g.k == ' ')")
    assert out.split("\n")[:4] == ["   b'\\xff\\xff\\xff'", "b'000'", "b'   '", "True"]


def test_named_member_refusal_leaves_every_byte_unchanged(tmp_path):
    shutil.copytree(RUNTIME, tmp_path / "rt")
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    ctx.names["t:INNER"] = "inner.Inner"
    fl = {"id": "u#F", "name": "F", "type": {"t": "float", "bits": 32, "source_type": "COMP-1"}, "length": 4,
          "offset": 1}
    isrc, _, _ = pybytes.record_class("Inner", {"t": "record", "fields": [X("I", 1, offset=0), fl]}, "inner", "# h",
                                      ctx, "rt")
    (tmp_path / "inner.py").write_text(isrc)
    named = {"id": "u#IN", "name": "IN", "type": {"t": "named", "ref": "t:INNER"}}
    src, _, _ = pybytes.record_class("Rec", {"t": "record", "fields": [X("A", 2, offset=0), named]}, "rec", "# h",
                                     ctx, "rt")
    (tmp_path / "rec.py").write_text(src)
    assert "\n\n    def area(self) -> Area:" in src
    out = run_py(tmp_path, "from rec import Rec\nfrom rt.cics import RuntimeRefusal\nr = Rec(); r.area().fill(0xFF)\n"
                           "r.in_.area().fill(0xFF)\n"
                           "try:\n    r.initialize()\nexcept RuntimeRefusal as e:\n    print('refused')\n"
                           "print(r.to_bytes(), r.in_.to_bytes())")
    assert out.split("\n")[:2] == ["refused", repr(b"\xff\xff") + " " + repr(b"\xff" * 5)]


# ----------------------------------------------------------------------------------------------- final review


def test_record_and_group_classes_initialize_each_elementary_member(tmp_path):
    """INITIALIZE of an elementary item inside a record or group: a generated initialize_<item>() on its class, as
    storage has for its top-level items (no private _F_ constant needed); FILLER has none."""
    g = group("G", [X("K", 2, offset=5), N9("M", 2, offset=7), X("FILLER", 1, offset=9)], offset=5)
    src, api, notes = bytes_module(tmp_path, [X("A", 2, offset=0), N9("B", 3, offset=2), g])
    assert "initialize_filler" not in src
    names = {x.split(" (")[0] for x in api}
    assert {"initialize_a(replacing=None) -> None", "initialize_b(replacing=None) -> None",
            "G: initialize_k(replacing=None) -> None", "G: initialize_m(replacing=None) -> None"} <= names
    out = run_py(tmp_path, "from rec import Rec\nr = Rec(); r.area().fill(0xFF)\n"
                           "r.initialize_a(); print(r.to_bytes())\n"
                           "r.initialize_b({'numeric': 7}); print(r.to_bytes())\n"
                           "r.g.initialize_k({'numeric': 1}); r.g.initialize_m(); print(r.to_bytes())\n"
                           "r.g.initialize_k({'alphanumeric': 'Q'}); print(r.to_bytes())")
    assert out.split("\n")[:4] == [repr(b"  " + b"\xff" * 8), repr(b"  007" + b"\xff" * 5),
                                   repr(b"  007\xff\xff00\xff"), repr(b"  007Q 00\xff")]


def test_storage_group_members_have_their_initialize(tmp_path):
    shutil.copytree(RUNTIME, tmp_path / "rt")
    ctx = pygen.TypeCtx("b", common.load_model(COBOL2))
    src, api, notes = pybytes.storage_class("Ws", [group("G", [X("K", 1), N9("M", 2)])], "b.ws", "# h", ctx, "rt")
    (tmp_path / "ws.py").write_text(src)
    assert "initialize_g(" not in src
    out = run_py(tmp_path, "from ws import Ws\ns = Ws(); s.g.area().fill(0xFF); s.g.initialize_m()\n"
                           "print(s.g.area().bytes())")
    assert out.strip() == repr(b"\xff00")


def test_float_bool_and_non_finite_replacing_values_are_refused():
    """A REPLACING number is an int or a finite Decimal (as intrinsic takes them): a float (binary, NaN, inf), a
    bool or None is refused before any byte changes, never expanded."""
    a = Area.wrap(b"\xff" * 7)
    items = [Field("PIC X(4)", 0, 4), Field("PIC 9(3)", 4, 3)]
    for cat in ("numeric", "alphanumeric"):
        for v in (1.0, 1.5, float("nan"), float("inf"), Decimal("NaN"), Decimal("Infinity"), True, None):
            with pytest.raises(RuntimeRefusal, match="int or a finite Decimal"):
                initialize(a, items, {cat: v})
    assert a.bytes() == b"\xff" * 7
    initialize(a, items, {"numeric": Decimal("12"), "alphanumeric": 7})
    assert a.bytes() == b"7   012"
