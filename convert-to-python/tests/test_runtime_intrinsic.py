"""The runtime's intrinsic functions (module `intrinsic`): NUMVAL and NUMVAL-C, their TEST- forms, the integer-date
functions, TEST-DATE-YYYYMMDD, TRIM, UPPER-CASE, LOWER-CASE, REVERSE, MOD, REM and CURRENT-DATE, on IBM's documented
examples and on the cases the brief names. Every value here comes from the IBM page the function's docstring cites."""
import datetime as dt
import importlib.util
import sys
from decimal import Decimal

import pytest

from helpers import SKILL


def _load_runtime():
    pack = SKILL / "runtimes" / "cobol" / "python"
    spec = importlib.util.spec_from_file_location("intr_rt", pack / "__init__.py", submodule_search_locations=[str(pack)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["intr_rt"] = mod
    spec.loader.exec_module(mod)
    return mod


rt = _load_runtime()
from intr_rt import clock, intrinsic as F  # noqa: E402
from intr_rt.cics import RuntimeRefusal  # noqa: E402


# --- NUMVAL / TEST-NUMVAL --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, value", [
    (" -12.5 ", "-12.5"), ("12.5-", "-12.5"), ("- 1234.5678", "-1234.5678"),  # the last: IBM Programming Guide
    ("+7", "7"), ("5.", "5"), (".5", "0.5"), ("  42  ", "42"), ("12.50 CR", "-12.50"), ("3DB", "-3"),
    ("1 +", "1"), ("0", "0"), ("-0", "0"),
])
def test_numval(text, value):
    assert F.numval(text) == Decimal(value)


def test_numval_is_exact_beyond_fifteen_digits():
    assert F.numval("123456789012345678") == Decimal("123456789012345678")
    assert F.numval("1234567890123456789012345678901", arith="extend") == Decimal("1234567890123456789012345678901")


@pytest.mark.parametrize("text", ["1 2", "²", "12A", "", "   ", " +.", "+1-", "1,000", "12cr", "1.2.3", "--1",
                                  "1234567890123456789"])
def test_numval_refuses_invalid_text(text):
    with pytest.raises(RuntimeRefusal, match="NUMVAL"):
        F.numval(text)


def test_numval_decimal_point_is_comma():
    assert F.numval("12,5-", decimal_comma=True) == Decimal("-12.5")
    assert F.test_numval("12.5", decimal_comma=True) == 3


@pytest.mark.parametrize("text, pos", [
    ("12A", 3), ("0 1", 3), ("", 1), ("   ", 4), (" +.", 4), ("+1-", 3), ("²", 1), ("1 2", 3), ("12C", 4),
    ("12CX", 4), (" -12.5 ", 0), ("12.5-", 0), ("1234567890123456789", 19),
])
def test_test_numval(text, pos):
    assert F.test_numval(text) == pos


def test_test_numval_extend_counts_to_31_digits():
    assert F.test_numval("1" * 31, arith="extend") == 0
    assert F.test_numval("1" * 32, arith="extend") == 32
    with pytest.raises(RuntimeRefusal):
        F.test_numval("1", arith="other")


# --- NUMVAL-C / TEST-NUMVAL-C ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, value", [
    ("$1,234.50CR", "-1234.50"), (" $12,345.67CR", "-12345.67"),  # the second: IBM Programming Guide
    ("- $ 1,000", "-1000"), ("$.5", "0.5"), ("1,2,3", "123"), ("  99  ", "99"), ("+$5", "5"),
])
def test_numval_c(text, value):
    assert F.numval_c(text) == Decimal(value)


def test_numval_c_currency_string():
    assert F.numval_c("CHF 1.234,50", currency="CHF", decimal_comma=True) == Decimal("1234.50")
    assert F.test_numval_c("chf 1", currency="CHF") == 1  # matching is case sensitive
    with pytest.raises(RuntimeRefusal, match="NUMVAL-C"):
        F.numval_c("1", currency="")


@pytest.mark.parametrize("text", ["$$1", "1,", ",1", "1,.5", "$", "1 $", "1.2,3"])
def test_numval_c_refuses_invalid_text(text):
    with pytest.raises(RuntimeRefusal, match="NUMVAL-C"):
        F.numval_c(text)


@pytest.mark.parametrize("text, pos", [("$1,234.50CR", 0), ("0 1", 3), ("$$1", 2), ("1,", 3), (",1", 1), ("", 1)])
def test_test_numval_c(text, pos):
    assert F.test_numval_c(text) == pos


def test_numval_c_refuses_a_currency_ibm_forbids():
    for cs in ("1", " $", "+", "."):
        with pytest.raises(RuntimeRefusal, match="NUMVAL-C"):
            F.numval_c("1", currency=cs)


# --- Dates -----------------------------------------------------------------------------------------------------------

def test_integer_of_date():
    assert F.integer_of_date(16010101) == 1
    assert F.integer_of_date(99991231) == 3067671
    assert F.date_of_integer(F.integer_of_date(20241231)) == 20241231
    assert F.date_of_integer(1) == 16010101 and F.date_of_integer(3067671) == 99991231


def test_integer_of_day():
    assert F.integer_of_day(1601001) == 1
    assert F.integer_of_day(2024366) == F.integer_of_date(20241231)
    assert F.day_of_integer(F.integer_of_date(20240301)) == 2024061


@pytest.mark.parametrize("call, arg", [
    ("integer_of_date", 16001231), ("integer_of_date", 20230229), ("integer_of_date", 20231301),
    ("integer_of_date", 100000101), ("date_of_integer", 0), ("date_of_integer", 3067672),
    ("integer_of_day", 2023366), ("integer_of_day", 1600001), ("integer_of_day", 2023000),
    ("day_of_integer", 0), ("day_of_integer", -5),
])
def test_dates_refuse_out_of_range(call, arg):
    with pytest.raises(RuntimeRefusal, match=call.upper().replace("_", "-") + r".*" + str(arg)):
        getattr(F, call)(arg)


@pytest.mark.parametrize("v, code", [
    (20230229, 3), (20231301, 2), (20240229, 0), (16010101, 0), (99991231, 0), (16001231, 1), (100000101, 1),
    (20230001, 2), (20230100, 3), (20230431, 3), (19000229, 3), (20000229, 0),
])
def test_test_date_yyyymmdd(v, code):
    assert F.test_date_yyyymmdd(v) == code


@pytest.mark.parametrize("call", ["integer_of_date", "date_of_integer", "integer_of_day", "day_of_integer",
                                  "test_date_yyyymmdd"])
@pytest.mark.parametrize("arg", [Decimal("20240101.7"), 20240101.0, "20240101", Decimal("NaN"), True])
def test_dates_refuse_a_non_integer_argument(call, arg):
    with pytest.raises(RuntimeRefusal, match=call.upper().replace("_", "-")):
        getattr(F, call)(arg)


def test_dates_take_an_integral_decimal():
    assert F.integer_of_date(Decimal("16010101")) == 1
    assert F.date_of_integer(Decimal("1.0")) == 16010101


# --- Text ------------------------------------------------------------------------------------------------------------

def test_trim():
    assert F.trim("   ") == ""
    assert F.trim("") == ""
    assert F.trim(" Hello, world! ") == "Hello, world!"  # IBM's examples
    assert F.trim(" Hello, world! ", "leading") == "Hello, world! "
    assert F.trim(" Hello, world! ", "trailing") == " Hello, world!"
    assert F.trim("\tx\t ") == "\tx\t"  # spaces only
    with pytest.raises(RuntimeRefusal, match="TRIM"):
        F.trim("x", "middle")


def test_case_and_reverse():
    assert F.upper_case("aé1z") == "Aé1Z"
    assert F.lower_case("AÉ1Z") == "aÉ1z"
    assert F.reverse("ABC") == "CBA"  # IBM's example
    assert F.reverse("JOHNSON   ") == "   NOSNHOJ"
    assert F.upper_case("aé1z", locale="C") == "Aé1Z"
    for fn, name in ((F.upper_case, "UPPER-CASE"), (F.lower_case, "LOWER-CASE")):
        with pytest.raises(RuntimeRefusal, match=name + ".*fr_FR"):
            fn("abc", locale="fr_FR")


def test_case_and_reverse_of_a_zero_length_value_is_empty():
    """Ruling R10: a zero-length value (TRIM of all spaces) has no character to convert: the result is "" (IBM's
    "at least one character" is a rule on the declared operand). GnuCOBOL 3.2 prints [] for
    UPPER-CASE(TRIM(all spaces)), LOWER-CASE and REVERSE alike, with LENGTH 0."""
    for fn in (F.upper_case, F.lower_case, F.reverse):
        assert fn("") == ""
        assert fn(F.trim("     ")) == ""


# --- MOD / REM -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("a, b, m", [(11, 5, 1), (-11, 5, 4), (11, -5, -4), (-11, -5, -1)])  # IBM's table
def test_mod(a, b, m):
    assert F.mod(a, b) == m and isinstance(F.mod(a, b), Decimal)


def test_mod_refuses():
    with pytest.raises(RuntimeRefusal, match="MOD"):
        F.mod(1, 0)
    with pytest.raises(RuntimeRefusal, match="MOD"):
        F.mod(Decimal("1.5"), 1)


@pytest.mark.parametrize("a, b", [(1.5, 1), (7, 2.0), ("7", 2), ("x", 2), (7, None), (Decimal("Inf"), 2), (True, 1)])
def test_mod_and_rem_refuse_floats_and_text(a, b):
    for fn, name in ((F.mod, "MOD"), (F.rem, "REM")):
        with pytest.raises(RuntimeRefusal, match=name):
            fn(a, b)


def test_rem():
    assert F.rem(-11, 5) == -1
    assert F.rem(11, -5) == 1
    assert F.rem(Decimal("7.5"), 2) == Decimal("1.5")
    assert F.rem(Decimal("-7.5"), 2) == Decimal("-1.5")
    with pytest.raises(RuntimeRefusal, match="REM"):
        F.rem(1, 0)


# --- CURRENT-DATE ----------------------------------------------------------------------------------------------------

def test_current_date_is_clock_current_date_frozen():
    with clock.frozen(dt.datetime(2026, 11, 23, 10, 20, 30, 450000)):
        assert F.current_date() == "2026112310203000+0000" == clock.current_date()


def test_current_date_real_clock_gives_hundredths_and_offset(monkeypatch):
    monkeypatch.delenv("RUNTIME_CLOCK", raising=False)
    monkeypatch.delenv("COB_CURRENT_DATE", raising=False)
    monkeypatch.setattr(rt.env, "_OVERRIDES", {})
    v = F.current_date()
    assert len(v) == 21 and v[:16].isascii() and v[:16].isdecimal()
    assert v[16] in "+-" and v[17:].isascii() and v[17:].isdecimal()
    assert v[:8] == dt.date.today().strftime("%Y%m%d") or v[:8] == (dt.date.today() - dt.timedelta(days=1)).strftime("%Y%m%d")
