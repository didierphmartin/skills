"""CICS values the CICS translator replaces with numbers or bytes: DFHRESP(name) condition numbers (RESP), the
DFHAID attention identifiers and the DFHBMSCA attribute, colour and highlight bytes. Each DFHAID / DFHBMSCA name
is a module constant without its DFH prefix (DFHENTER = ENTER, DFHPF3 = PF3, DFHBMPRF = BMPRF, DFHRED = RED), a
1-byte bytes value; AID and BMSCA map the same names to the same bytes. Values are the IBM bytes (EBCDIC) of
codemap-java's cobol plug-in catalog (plugins/cobol/platform.json, entries DFHAID, DFHBMSCA, DFHRESP), which cites
the CICS API reference and the 3270 Data Stream Programmer's Reference; a name the catalog gives no value has no
constant here (nothing is guessed)."""
from __future__ import annotations

# DFHAID
ENTER = b"\x7D"  # ENTER key
CLEAR = b"\x6D"  # CLEAR key
PA1 = b"\x6C"  # PA1 key
PA2 = b"\x6E"  # PA2 key
PA3 = b"\x6B"  # PA3 key
PF1 = b"\xF1"  # PF1 key
PF2 = b"\xF2"  # PF2 key
PF3 = b"\xF3"  # PF3 key
PF4 = b"\xF4"  # PF4 key
PF5 = b"\xF5"  # PF5 key
PF6 = b"\xF6"  # PF6 key
PF7 = b"\xF7"  # PF7 key
PF8 = b"\xF8"  # PF8 key
PF9 = b"\xF9"  # PF9 key
PF10 = b"\x7A"  # PF10 key
PF11 = b"\x7B"  # PF11 key
PF12 = b"\x7C"  # PF12 key
PF13 = b"\xC1"  # PF13 key
PF14 = b"\xC2"  # PF14 key
PF15 = b"\xC3"  # PF15 key
PF16 = b"\xC4"  # PF16 key
PF17 = b"\xC5"  # PF17 key
PF18 = b"\xC6"  # PF18 key
PF19 = b"\xC7"  # PF19 key
PF20 = b"\xC8"  # PF20 key
PF21 = b"\xC9"  # PF21 key
PF22 = b"\x4A"  # PF22 key
PF23 = b"\x4B"  # PF23 key
PF24 = b"\x4C"  # PF24 key
OPID = b"\xE6"  # OPERID or MSR
MSRE = b"\xE7"  # Extended (standard) MSR
TRIG = b"\x7F"  # Trigger field
PEN = b"\x7E"  # SELECTOR PEN or CURSOR SELECT key
CLRP = b"\x6A"  # CLEAR PARTITION key (not applicable to minimum function BMS)
STRF = b"\x88"  # Structured field pseudo-AID (not applicable to minimum function BMS)

AID: dict[str, bytes] = {n: globals()[n] for n in (
    "ENTER", "CLEAR", "PA1", "PA2", "PA3", *(f"PF{i}" for i in range(1, 25)), "OPID", "MSRE", "TRIG", "PEN", "CLRP",
    "STRF")}

# DFHBMSCA
BMASK = b"\xF0"  # Autoskip
BMUNP = b"\x40"  # Unprotected
BMUNN = b"\x50"  # Unprotected and numeric
BMPRO = b"\x60"  # Protected
BMBRY = b"\xC8"  # Bright
BMDAR = b"\x4C"  # Dark
BMFSE = b"\xC1"  # MDT set
BMPRF = b"\x61"  # Protected and MDT set
BMASF = b"\xF1"  # Autoskip and MDT set
BMASB = b"\xF8"  # Autoskip and bright
BMPSO = b"\x0E"  # Shift-out
BMPSI = b"\x0F"  # Shift-in
DFCOL = b"\x00"  # Default color
BLUE = b"\xF1"  # Blue
RED = b"\xF2"  # Red
PINK = b"\xF3"  # Pink
GREEN = b"\xF4"  # Green
TURQ = b"\xF5"  # Turquoise
YELLO = b"\xF6"  # Yellow
NEUTR = b"\xF7"  # Neutral
BLINK = b"\xF1"  # Blink
REVRS = b"\xF2"  # Reverse video
UNDLN = b"\xF4"  # Underscore
UNNOD = b"\x4D"  # Unprotected, nondisplay, nonprint, nondetectable, MDT
UNIMD = b"\xC9"  # Unprotected, intensify, light-pen detectable, MDT
UNNUM = b"\xD1"  # Unprotected, numeric, MDT
UNNUB = b"\xD8"  # Unprotected, numeric, intensify, light-pen detectable
UNINT = b"\xD9"  # Unprotected, numeric, intensify, light-pen detectable, MDT
UNNON = b"\x5D"  # Unprotected, numeric, nondisplay, nonprint, nondetectable, MDT
PROTI = b"\xE8"  # Protected, intensify, light-pen detectable
PROTN = b"\x6C"  # Protected, nondisplay, nonprint, nondetectable

BMSCA: dict[str, bytes] = {n: globals()[n] for n in (
    "BMASK", "BMUNP", "BMUNN", "BMPRO", "BMBRY", "BMDAR", "BMFSE", "BMPRF", "BMASF", "BMASB", "BMPSO", "BMPSI",
    "DFCOL", "BLUE", "RED", "PINK", "GREEN", "TURQ", "YELLO", "NEUTR", "BLINK", "REVRS", "UNDLN", "UNNOD", "UNIMD",
    "UNNUM", "UNNUB", "UNINT", "UNNON", "PROTI", "PROTN")}

# DFHRESP
RESP: dict[str, int] = {
    "NORMAL": 0, "ERROR": 1, "RDATT": 2, "WRBRK": 3, "EOF": 4, "EODS": 5, "EOC": 6, "INBFMH": 7, "NONVAL": 9,
    "NOSTART": 10, "TERMIDERR": 11, "FILENOTFOUND": 12, "NOTFND": 13, "DUPREC": 14, "DUPKEY": 15, "INVREQ": 16,
    "IOERR": 17, "NOSPACE": 18, "NOTOPEN": 19, "ENDFILE": 20, "ILLOGIC": 21, "LENGERR": 22, "SIGNAL": 24,
    "QBUSY": 25, "ITEMERR": 26, "PGMIDERR": 27, "TRANSIDERR": 28, "ENDDATA": 29, "EXPIRED": 31, "RETPAGE": 32,
    "RTEFAIL": 33, "RTESOME": 34, "TSIOERR": 35, "MAPFAIL": 36, "INVERRTERM": 37, "INVMPSZ": 38, "IGREQID": 39,
    "OVERFLOW": 40, "INVLDC": 41, "NOSTG": 42, "JIDERR": 43, "QIDERR": 44, "NOJBUFSP": 45, "DSSTAT": 46,
    "SELNERR": 47, "FUNCERR": 48, "UNEXPIN": 49, "NOPASSBKRD": 50, "NOPASSBKWR": 51, "SYSIDERR": 53,
    "ISCINVREQ": 54, "ENQBUSY": 55, "ENVDEFERR": 56, "IGREQCD": 57, "SESSIONERR": 58, "SYSBUSY": 59,
    "SESSBUSY": 60, "NOTALLOC": 61, "CBIDERR": 62, "INVPARTNSET": 64, "INVPARTN": 65, "PARTNFAIL": 66,
    "USERIDERR": 69, "NOTAUTH": 70, "VOLIDERR": 71, "SUPPRESSED": 72, "NOSPOOL": 80, "TERMERR": 81,
    "ROLLEDBACK": 82, "END": 83, "DISABLED": 84, "ALLOCERR": 85, "STRELERR": 86, "OPENERR": 87, "SPOLBUSY": 88,
    "SPOLERR": 89, "NODEIDERR": 90, "TASKIDERR": 91, "TCIDERR": 92, "DSNNOTFOUND": 93, "MODELIDERR": 95,
    "PARTNERIDERR": 97, "PROFILEIDERR": 98, "NETNAMEIDERR": 99, "LOCKED": 100, "UOWNOTFOUND": 102, "CHANGED": 105,
    "PROCESSBUSY": 106, "ACTIVITYBUSY": 107, "PROCESSERR": 108, "ACTIVITYERR": 109, "CONTAINERERR": 110,
    "EVENTERR": 111, "TOKENERR": 112, "NOTFINISHED": 113, "TIMERERR": 115, "SYMBOLERR": 116, "TEMPLATERR": 117,
    "CSDERR": 119, "DUPRES": 120, "RESUNAVAIL": 121, "CHANNELERR": 122, "CCSIDERR": 123, "TIMEDOUT": 124,
    "CODEPAGEERR": 125, "INCOMPLETE": 126, "APPNOTFOUND": 127, "BUSY": 128
}
