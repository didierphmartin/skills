"""COBOL intrinsic functions (FUNCTION NUMVAL, NUMVAL-C, TEST-NUMVAL, TEST-NUMVAL-C, INTEGER-OF-DATE, DATE-OF-INTEGER,
INTEGER-OF-DAY, DAY-OF-INTEGER, TEST-DATE-YYYYMMDD, TRIM, UPPER-CASE, LOWER-CASE, REVERSE, MOD, REM, CURRENT-DATE) as
IBM COBOL for AIX 5.1 defines them ("AIX LR": COBOL for AIX V5.1 Language Reference SC27-5403-00,
https://publibfp.dhe.ibm.com/epubs/pdf/c2754030.pdf, chapter 22; "AIX PG": the Programming Guide SC27-5404-00,
https://publibfp.dhe.ibm.com/epubs/pdf/c2754040.pdf). TRIM, TEST-NUMVAL, TEST-NUMVAL-C and TEST-DATE-YYYYMMDD are not in
COBOL for AIX 5.1: they follow Enterprise COBOL for z/OS 6.4 (Micro Focus has them too). A result IBM leaves undefined
raises RuntimeRefusal naming the function and the argument. Converted code calls these; it never re-implements them.
These are IBM COBOL rules (COBOL for AIX 5.1; z/OS 6.4 where marked); GnuCOBOL is the oracle the recorded cases
run on; Micro Focus COBOL's rule applies where the platform profile's dialect is "mf" and a function says so. The
defaults of locale, arith and dialect are the run's platform profile's (profiles.current(): `locale`, `arith`,
`dialect`); an argument given explicitly wins."""
from __future__ import annotations

import datetime as _dt
from decimal import ROUND_DOWN, ROUND_FLOOR, Context, Decimal

from . import clock as _clock
from . import profiles as _profiles
from .cics import RuntimeRefusal

_WIDE = Context(prec=200)
_DAY_ZERO = _dt.date(1600, 12, 31).toordinal()  # integer date 1 is 1601-01-01
_LAST_DAY = 3067671  # 9999-12-31
_DIGITS = "0123456789"  # ASCII only: str.isdigit() would take "²" or "٣"
_MAX_DIGITS = {"compat": 18, "extend": 31}


def _refuse(function: str, argument, why: str):
    raise RuntimeRefusal(f"FUNCTION {function}({argument!r}): {why}")


def _max_digits(function: str, arith: str | None) -> int:
    if arith is None:
        arith = _profiles.current()["arith"]
    if arith not in _MAX_DIGITS:
        _refuse(function, arith, 'arith must be "compat" or "extend" (the ARITH compiler option)')
    return _MAX_DIGITS[arith]


# Micro Focus' NUMVAL-C page, which would say whether it takes cr/db in lower case; it could not be fetched (HTTP 403,
# 2026-11-23), so lower case is refused under dialect "mf" too rather than guessed.
_MF_NUMVAL_C = "https://www.microfocus.com/documentation/visual-cobol/VC23/EclWin/HRLHLHPDF711.html"


class _LowerSign(Exception):
    """A trailing cr / db not in upper case (NUMVAL-C, TEST-NUMVAL-C)."""


def _dialect(function: str, dialect: str | None) -> str:
    d = _profiles.current()["dialect"] if dialect is None else dialect
    if d not in ("ibm", "mf"):
        _refuse(function, d, 'dialect must be "ibm" or "mf" (the platform profile\'s COBOL dialect)')
    return d


def _scan_c(function: str, s: str, currency: str, decimal_comma: bool, arith, dialect):
    """_scan for NUMVAL-C / TEST-NUMVAL-C: a trailing CR or DB written in lower (or mixed) case is refused. IBM (AIX LR
    p. 523) shows them in upper case only; Micro Focus' page could not be fetched, so under dialect "mf" too the case
    is refused, never accepted by guess."""
    d = _dialect(function, dialect)
    try:
        return _scan(s, currency, decimal_comma, _max_digits(function, arith), lower_sign=True)
    except _LowerSign:
        why = ("IBM COBOL shows CR and DB in upper case only (AIX LR p. 523)" if d == "ibm" else
               f"whether Micro Focus COBOL accepts it is on its NUMVAL-C page ({_MF_NUMVAL_C}), which could not be "
               f"fetched: refused, not guessed")
        _refuse(function, s, f"CR / DB in lower case: {why}")


def _scan(s: str, currency: str | None, decimal_comma: bool, max_digits: int, lower_sign: bool = False):
    """(position of the first character in error, 0 when none, or len + 1 when the text is incomplete; sign; digits;
    count of fraction digits) for the NUMVAL (currency None) or NUMVAL-C argument formats of AIX LR."""
    point, group = (",", ".") if decimal_comma else (".", ",")
    n, i = len(s), 0
    sign = 0           # 0 none, 1 leading, 2 trailing
    negative = False
    cs_seen = False
    digits, frac, ndig = [], None, 0  # frac: count of digits after the point, None before a point
    state = "before"   # before: ahead of the number; int, comma, point, frac: in it; after: behind it
    while i < n:
        c = s[i]
        if c == " ":
            if state == "comma" or (state == "point" and not digits):
                return i + 1, 0, "", 0
            if state in ("int", "point", "frac"):
                state = "after"
            i += 1
            continue
        if state == "before":
            if c in "+-" and sign == 0 and not cs_seen:
                sign, negative = 1, c == "-"
                i += 1
                continue
            if currency and not cs_seen and s.startswith(currency, i):
                cs_seen = True
                i += len(currency)
                continue
        if c in _DIGITS:
            if state in ("after", "signed"):
                return i + 1, 0, "", 0
            ndig += 1
            if ndig > max_digits:
                return i + 1, 0, "", 0
            digits.append(c)
            if state == "point":
                state, frac = "frac", 1
            elif state == "frac":
                frac += 1
            else:
                state = "int"
            i += 1
            continue
        if c == point and state in ("before", "int"):
            state, frac = "point", 0
            i += 1
            continue
        if c == group and currency is not None and state == "int":
            state = "comma"
            i += 1
            continue
        if state in ("int", "point", "frac", "after") and sign == 0 and (state != "point" or digits):
            if c in "+-":
                sign, negative = 2, c == "-"
                state = "signed"
                i += 1
                continue
            if lower_sign and s[i:i + 2].upper() in ("CR", "DB") and s[i:i + 2] not in ("CR", "DB"):
                raise _LowerSign(i)
            if c in "CD":
                if i + 1 == n:
                    return n + 1, 0, "", 0
                if s[i + 1] != ("R" if c == "C" else "B"):
                    return i + 2, 0, "", 0
                sign, negative = 2, True
                state = "signed"
                i += 2
                continue
        return i + 1, 0, "", 0
    if not digits or state == "comma":
        return n + 1, 0, "", 0
    return 0, negative, "".join(digits), frac or 0


def _value(function: str, s: str, currency: str | None, decimal_comma: bool, arith, dialect=None) -> Decimal:
    if currency is None:
        err, negative, digits, frac = _scan(s, None, decimal_comma, _max_digits(function, arith))
    else:
        err, negative, digits, frac = _scan_c(function, s, currency, decimal_comma, arith, dialect)
    if err:
        _refuse(function, s, f"not a valid argument (first character in error at position {err})")
    v = Decimal(int(digits)).scaleb(-frac, context=_WIDE)
    return -v if negative and v else v


def _currency(currency: str) -> str:
    if not currency or currency != currency.strip(" ") or any(c in currency for c in "0123456789+-.,"):
        _refuse("NUMVAL-C", currency, "the currency string must not hold digits, + - . , or leading/trailing spaces")
    return currency


def numval(s: str, *, decimal_comma: bool = False, arith: str | None = None) -> Decimal:
    """FUNCTION NUMVAL: the exact Decimal value of `s` (AIX LR p. 522). Format 1 [sp][+|-][sp]number[sp], format 2
    [sp]number[sp][+|-|CR|DB][sp]; number is digits[.[digits]] or .digits; digits ASCII 0-9 only; CR/DB upper case as
    AIX LR shows them; decimal_comma: DECIMAL-POINT IS COMMA. At most 18 digits (arith="compat", IBM's default ARITH
    option) or 31 ("extend"); arith None: the platform profile's. IBM returns a floating-point approximation (AIX PG p. 104: long float under COMPAT, exact
    to 15 digits only; 128-bit under EXTEND); this returns the exact value, which differs from IBM's above 15 digits
    under COMPAT. Text in no valid format (embedded spaces, all spaces, other characters) has no result defined:
    RuntimeRefusal."""
    return _value("NUMVAL", s, None, decimal_comma, arith)


def numval_c(s: str, currency: str = "$", *, decimal_comma: bool = False, arith: str | None = None,
             dialect: str | None = None) -> Decimal:
    """FUNCTION NUMVAL-C: the exact Decimal value of `s` (AIX LR p. 523-524). As NUMVAL, plus at most one currency
    string (case sensitive; argument-2, default "$" the program's default currency sign) after a leading sign or at
    the start, and grouping commas between integer digits (periods under decimal_comma). Same floating-point note and
    RuntimeRefusal as numval. No group size is enforced (IBM states none). An empty currency string or one IBM forbids
    (digits, + - . , or edge spaces) is refused too. A trailing cr / db in lower case is refused under either dialect
    (dialect None: the platform profile's): IBM shows upper case only, and Micro Focus' page could not be fetched."""
    return _value("NUMVAL-C", s, _currency(currency), decimal_comma, arith, dialect)


def test_numval(s: str, *, decimal_comma: bool = False, arith: str | None = None) -> int:
    """FUNCTION TEST-NUMVAL (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4,
    https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-test-numval): 0 when `s` is a valid NUMVAL argument;
    else the 1-based position of the first character in error (after embedded spaces: the next non-space, "0 1" -> 3;
    the 19th digit under arith="compat", the 32nd under "extend"); len(s) + 1 when `s` is empty, all spaces or
    incomplete (" +.")."""
    return _scan(s, None, decimal_comma, _max_digits("TEST-NUMVAL", arith))[0]


def test_numval_c(s: str, currency: str = "$", *, decimal_comma: bool = False, arith: str | None = None,
                  dialect: str | None = None) -> int:
    """FUNCTION TEST-NUMVAL-C (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4,
    https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-test-numval-c): as test_numval, for the NUMVAL-C
    argument formats; a trailing cr / db in lower case is refused, as by numval_c."""
    return _scan_c("TEST-NUMVAL-C", s, _currency(currency), decimal_comma, arith, dialect)[0]


def _integer(function: str, v) -> int:
    """v as an int: an int or an integral finite Decimal; anything else (a fraction, a float, text, a bool) refused."""
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    if isinstance(v, Decimal) and v.is_finite() and v == v.to_integral_value():
        return int(v)
    _refuse(function, v, "the argument must be an integer")


def _date(function: str, yyyymmdd: int) -> _dt.date:
    y, md = divmod(_integer(function, yyyymmdd), 10000)
    m, d = divmod(md, 100)
    if not (1600 < y <= 9999 and 0 < m < 13):
        _refuse(function, yyyymmdd, "not a date YYYYMMDD with year 1601-9999 and month 01-12")
    try:
        return _dt.date(y, m, d)
    except ValueError:
        _refuse(function, yyyymmdd, "the day is not valid for the month and year")


def _from_integer(function: str, n: int) -> _dt.date:
    i = _integer(function, n)
    if not 1 <= i <= _LAST_DAY:
        _refuse(function, n, f"the integer date must be 1 to {_LAST_DAY} (1601-01-01 to 9999-12-31)")
    return _dt.date.fromordinal(_DAY_ZERO + i)


def integer_of_date(yyyymmdd: int) -> int:
    """FUNCTION INTEGER-OF-DATE (AIX LR p. 512-513): days since 1600-12-31 of the date YYYYMMDD. AIX LR defines no
    result for a year outside 1601-9999, a month outside 1-12, a day not in the month or a non-integer: RuntimeRefusal."""
    return _date("INTEGER-OF-DATE", yyyymmdd).toordinal() - _DAY_ZERO


def date_of_integer(n: int) -> int:
    """FUNCTION DATE-OF-INTEGER (AIX LR p. 506-507): the date YYYYMMDD of integer date n (1 = 1601-01-01). AIX LR's
    valid range is 1 to 3,067,671; outside it, or a non-integer argument: RuntimeRefusal."""
    t = _from_integer("DATE-OF-INTEGER", n)
    return t.year * 10000 + t.month * 100 + t.day


def integer_of_day(yyyyddd: int) -> int:
    """FUNCTION INTEGER-OF-DAY (AIX LR p. 513): days since 1600-12-31 of the Julian date YYYYDDD. A year outside
    1601-9999, a day not in the year or a non-integer argument has no result defined: RuntimeRefusal."""
    y, ddd = divmod(_integer("INTEGER-OF-DAY", yyyyddd), 1000)
    if not 1600 < y <= 9999 or not 0 < ddd <= (366 if _leap(y) else 365):
        _refuse("INTEGER-OF-DAY", yyyyddd, "not a date YYYYDDD with year 1601-9999 and a day of that year")
    return _dt.date(y, 1, 1).toordinal() + ddd - 1 - _DAY_ZERO


def day_of_integer(n: int) -> int:
    """FUNCTION DAY-OF-INTEGER (AIX LR p. 509): the Julian date YYYYDDD of integer date n (1 = 1601-01-01). AIX LR's
    valid range is 1 to 3,067,671; outside it, or a non-integer argument: RuntimeRefusal."""
    t = _from_integer("DAY-OF-INTEGER", n)
    return t.year * 1000 + t.timetuple().tm_yday


def _leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def test_date_yyyymmdd(v: int) -> int:
    """FUNCTION TEST-DATE-YYYYMMDD (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4,
    https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-test-date-yyyymmdd): 0 valid; 1 when v < 16010000 or
    v > 99999999 (year); 2 when MOD(v, 10000) < 100 or > 1299 (month); 3 when the day is 0 or past the month's end. IBM:
    argument-1 "Must be an integer"; anything else is refused."""
    v = _integer("TEST-DATE-YYYYMMDD", v)
    if v < 16010000 or v > 99999999:
        return 1
    if not 100 <= v % 10000 <= 1299:
        return 2
    y, m, d = v // 10000, v // 100 % 100, v % 100
    last = (31, 29 if _leap(y) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[m - 1]
    return 0 if 1 <= d <= last else 3


def trim(s: str, mode: str = "both") -> str:
    """FUNCTION TRIM [LEADING | TRAILING] (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4,
    https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-trim): `s` without its leading and/or trailing spaces
    (only spaces, not tabs); all spaces or empty -> "". mode: "both", "leading" or "trailing"."""
    if mode == "both":
        return s.strip(" ")
    if mode == "leading":
        return s.lstrip(" ")
    if mode == "trailing":
        return s.rstrip(" ")
    _refuse("TRIM", mode, 'mode must be "both", "leading" or "trailing"')


_UPPER = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _c_locale(function: str, locale: str | None) -> None:
    if locale is None:
        locale = _profiles.current()["locale"]
    if locale != "C":
        _refuse(function, locale, 'only the C locale is implemented (a-z/A-Z); the runtime locale changes the mapping')


def upper_case(s: str, *, locale: str | None = None) -> str:
    """FUNCTION UPPER-CASE: a-z become A-Z, every other character is kept. AIX LR p. 532: the conversion "is based on
    the specification of character attributes in the applicable runtime locale"; the C locale (a-z only) is the
    documented assumption here, as Enterprise COBOL for z/OS 6.4 does "regardless of the code page"
    (https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-upper-case). locale None: the platform profile's.
    Any other locale is refused. A
    zero-length value (TRIM of all spaces) gives "": it has no character to convert (IBM's "at least one character
    position" is a rule on the declared operand; GnuCOBOL, the oracle, gives the empty result too)."""
    _c_locale("UPPER-CASE", locale)
    return s.translate(_UPPER)


def lower_case(s: str, *, locale: str | None = None) -> str:
    """FUNCTION LOWER-CASE: A-Z become a-z, every other character is kept (AIX LR p. 516: by the runtime locale; the
    C locale is the documented assumption, as for upper_case). Any other locale is refused. A zero-length value gives
    "" (as for upper_case)."""
    _c_locale("LOWER-CASE", locale)
    return s.translate(_LOWER)


def reverse(s: str) -> str:
    """FUNCTION REVERSE (AIX LR p. 529): the characters of `s` in reverse order ("ABC" -> "CBA"). A zero-length value
    gives "" (as for upper_case)."""
    return s[::-1]


def _number(function: str, a, b) -> tuple[Decimal, Decimal]:
    """Both arguments as Decimal: ints or finite Decimals only (a float is refused, never expanded from binary; text,
    bool and None too); argument-2 not zero."""
    for v in (a, b):
        if isinstance(v, bool) or not isinstance(v, (int, Decimal)) or (isinstance(v, Decimal) and not v.is_finite()):
            _refuse(function, (a, b), "the arguments must be numbers (int or Decimal)")
    a, b = Decimal(a), Decimal(b)
    if b == 0:
        _refuse(function, (a, b), "argument-2 must not be zero")
    return a, b


def mod(a, b) -> Decimal:
    """FUNCTION MOD (AIX LR p. 520): a - b * INTEGER(a / b), INTEGER the greatest integer not above (floor):
    MOD(-11, 5) = 4, MOD(11, -5) = -4. Both arguments must be integers and b not zero, else RuntimeRefusal."""
    a, b = _number("MOD", a, b)
    if a != a.to_integral_value() or b != b.to_integral_value():
        _refuse("MOD", (a, b), "both arguments must be integers")
    q = _WIDE.divide(a, b).to_integral_value(rounding=ROUND_FLOOR, context=_WIDE)
    return _WIDE.subtract(a, _WIDE.multiply(b, q))


def rem(a, b) -> Decimal:
    """FUNCTION REM (AIX LR p. 528): a - b * INTEGER-PART(a / b), INTEGER-PART truncating toward zero:
    REM(-11, 5) = -1. b zero: RuntimeRefusal."""
    a, b = _number("REM", a, b)
    q = _WIDE.divide(a, b).to_integral_value(rounding=ROUND_DOWN, context=_WIDE)
    return _WIDE.subtract(a, _WIDE.multiply(b, q))


def current_date() -> str:
    """FUNCTION CURRENT-DATE (AIX LR p. 505-506): YYYYMMDDhhmmsscc±hhmm, 21 characters. The same function as
    clock.current_date (one implementation): frozen clock -> hundredths 00 and offset +0000 (what the GnuCOBOL oracle
    prints under COB_CURRENT_DATE); real clock -> the hundredths and the real local offset."""
    return _clock.current_date()
