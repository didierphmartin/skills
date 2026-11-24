"""COBOL runtime: storage, numeric codecs, arithmetic, MOVE and editing, CICS and the intrinsic functions. Its rules are
IBM COBOL's (COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4 where a function is marked), checked against GnuCOBOL
(-std=ibm -fsign=EBCDIC) as the oracle the recorded cases run on; Micro Focus COBOL's where the platform profile's
dialect is "mf" and a function says so. The platform profile of a run (profiles: code page, CICS flavour, locale,
ARITH, number storage) is the application's, from model.json; numbers are stored as its `numbers` say (num: sign,
TRUNC, COMP-5), checked against GnuCOBOL's matching modes (vectors/numbers.json)."""
from . import cics, clock, console, dfh, env, initialize, intrinsic, oracle_case, platform, profiles, program, provided, rows, sql, strings
from .area import Area
from .cobol_file import CobolFile, Key
from .arith import Result, fit, store, store_on_size_error
from .field import Field
from .table import Table
from .edited import format_edited, edited_value
from .move import move, move_number, move_text, set_text
from .num import get, set_value
from .pic import Pic

__all__ = ["cics", "dfh", "profiles", "initialize", "intrinsic", "rows", "Field", "Table", "oracle_case", "provided", "clock", "console", "platform", "program", "sql", "strings", "env", "CobolFile", "Key", "Area", "Pic", "Result", "fit", "store", "store_on_size_error", "format_edited", "edited_value",
           "move", "move_number", "move_text", "set_text", "get", "set_value"]
