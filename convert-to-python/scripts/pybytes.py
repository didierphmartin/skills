"""Record classes and unit storage as views over bytes (an Area of the source language's runtime pack): every
item, whatever overlays it, reads and writes its own bytes through a Field of the runtime, so overlaid views, group
moves and the bytes of a file record are exact. Used when the model gives a byte layout and the skill has a runtime
pack for the source language; pygen's value classes otherwise. Same property names and Python types as pygen,
plus area(), to_bytes(), from_bytes(b) and copy(); tables are sequences (rec.table[i])."""
import json
import re

import core_layout as L
from pygen import (FILL_KINDS, CondValue, _Scope, _is_number, _not_text, cond_problem, cond_values, py_class, py_ident,
                   py_type, Imports, Unmapped)


def _pstr(v) -> str:
    return json.dumps(str(v), ensure_ascii=False)


def _literal(text: str):
    """('text', s) | ('number', s) | ('fill', byte) | ('zero', None) | ('all', s) | None, from an initial value."""
    s = str(text).strip()
    u = s.upper()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        return "text", s[1:-1].replace(s[0] * 2, s[0])
    if u in ("SPACE", "SPACES"):
        return "fill", 0x20
    if u in ("ZERO", "ZEROS", "ZEROES"):
        return "zero", None
    if u in ("LOW-VALUE", "LOW-VALUES"):
        return "fill", 0x00
    if u in ("HIGH-VALUE", "HIGH-VALUES"):
        return "fill", 0xFF
    if u in ("QUOTE", "QUOTES"):
        return "fill", 0x22
    if u.startswith("X'") and s.endswith("'") and len(s) > 3:
        try:
            return "hex", bytes.fromhex(s[2:-1])
        except ValueError:
            return None
    if u.startswith("ALL ") and len(s) > 5 and s[4] in "'\"" and s[-1] == s[4]:
        return "all", s[5:-1]
    if _is_number(s):
        return "number", s
    return None


def _kind(t) -> str:
    k = t.get("t")
    return "number" if k == "decimal" else "int" if k == "int" else "text"


_FILL = {"SPACES": 0x20, "LOW-VALUES": 0x00, "HIGH-VALUES": 0xFF, "QUOTES": 0x22}


def _cv_bytes(c: CondValue, length: int, group: bool = False):
    """The bytes an item (a whole group when `group`) of `length` holds for a condition value, by its kind: a literal
    its characters padded with spaces (a group: None when longer), a figurative constant, ALL and X'..' filling it, a
    number its characters (a group is alphanumeric: None). None when the bytes are not determined: a range, kind
    other, NULLS (no byte of its own), a character with no single byte."""
    if c.thru is not None or c.kind == "other":
        return None
    try:
        if c.kind == "literal":
            b = c.text.encode("latin-1")
            return None if group and len(b) > length else b[:length].ljust(length, b" ")
        if c.kind == "figurative":
            if c.text == "ZERO":
                return b"0" * length
            return bytes([_FILL[c.text]]) * length if c.text in _FILL else None
        if c.kind == "all":
            p = bytes.fromhex(c.text) if c.of == "hex" else c.text.encode("latin-1")
            return (p * (length // len(p) + 1))[:length] if p else None
        if c.kind == "hex":
            h = bytes.fromhex(c.text)
            return None if (group and len(h) > length) or not h else h[:length].ljust(length, b" ")
        if c.kind == "number":
            return None if group else c.text.encode("latin-1")[:length].ljust(length, b" ")
    except (UnicodeEncodeError, ValueError):
        return None
    return None


def _group_value_bytes(c: CondValue, length: int):
    """The bytes a whole group of `length` bytes holds for a condition value (None: not determined, see _cv_bytes)."""
    return _cv_bytes(c, length, group=True)


def _has_fill(cvs) -> bool:
    """A value that is bytes, not characters: a figurative constant, X'..' or ALL '<x>'."""
    return any(c.kind in FILL_KINDS for c in cvs)


def _cond_bytes(cvs, length: int, k: str):
    """The bytes of each condition value of an elementary item of kind `k`, or None when one has no determined bytes:
    figurative constants, X'..' and ALL fill the item; on a text item a literal is its characters padded with spaces
    (leading spaces kept). A number or text on a numeric item is a value, not bytes: None."""
    out = []
    for c in cvs:
        if k != "text" and c.kind in ("literal", "number"):
            return None
        b = _cv_bytes(c, length)
        if b is None:
            return None
        out.append(b)
    return out


def _numeric_zero(cvs, k):
    """On a numeric item ZERO is the value 0 (in the item's encoding), not the characters '0'."""
    if k not in ("decimal", "int"):
        return cvs
    return [CondValue("0", "number", shown=c.shown) if c.kind == "figurative" and c.text == "ZERO" and c.thru is None
            else c for c in cvs]


def _comment(cvs) -> str:
    return ", ".join(json.dumps(c.shown, ensure_ascii=False) for c in cvs)


def _filler(n) -> bool:
    """An item named FILLER (or with no name): IBM's INITIALIZE leaves elementary FILLER items alone."""
    return (n.name or "").upper() in ("FILLER", "")


class _Class:
    """One generated class body; `var` is the expression holding its bytes (self._area, or a storage slot)."""

    def __init__(self, name, ctx, notes, imp, var="self._area", scope=None, enclosing=()):
        self.name, self.ctx, self.notes, self.imp, self.var = name, ctx, notes, imp, var
        self.enclosing = set(enclosing) | {name}
        self.scope = scope or _Scope(name)
        self.scope.used |= self.enclosing | {"area", "to_bytes", "from_bytes", "LENGTH", "initialize", "_initialize_check"}
        self.consts, self.props, self.nested, self.init, self.api, self.fields = [], [], [], [], [], []
        self.items = []      # terms of _INIT_ITEMS: INITIALIZE's receiving items, in the order of definition
        self.init_calls = []  # initialize() of members with their own storage (a named type without an offset)
        self.init_checks = []  # their _initialize_check(), run before any byte is written
        self.own_term = None  # the last elementary item's own _INIT_ITEMS term, as a method reads it
        self.member_init = True  # each elementary member gets initialize_<item>() (storage_class does its own)
        self.paths = {}     # field id -> {"area": expression of its bytes, "value": of its value | None}, from the owner

    def field_const(self, n):
        c = self.scope.take("_F_" + py_ident(n.name).upper())
        self.consts.append(f"    {c} = Field({_pstr(n.type.get('source_type') or '')}, {n.offset}, {n.length})")
        return c

    def initial(self, n, target, value, const=None, k=None):
        lit = _literal(value)
        if lit is None:
            self.notes.append(f"initial {value!r} of {n.id}: not a literal this generator knows; set it by hand")
            return
        kind, v = lit
        if kind == "fill":
            self.init.append(f"        {target}.fill(0x{v:02X})")
        elif kind == "all":
            self.init.append(f"        _t = {target}; _p = {_pstr(v)}.encode('latin-1')")
            self.init.append(f"        _t.set_bytes((_p * (len(_t) // len(_p) + 1))[:len(_t)])")
        elif kind == "zero":
            if const and k != "text":
                self.init.append(f"        self.{const}.set({self.var}, 0)")
            else:
                self.init.append(f"        {target}.fill(0x30)")
        elif kind == "text" and const:
            self.init.append(f"        self.{const}.set({self.var}, {_pstr(v)})")
        elif kind == "number" and const:
            self.imp.need("decimal", "Decimal")
            self.init.append(f"        self.{const}.set({self.var}, Decimal({_pstr(v)}))")

    def elementary(self, n):
        t, k = n.type, n.type.get("t")
        ident = self.scope.take(py_ident(n.name))
        if not t.get("source_type") or n.length is None or k not in ("decimal", "int", "text"):
            self.raw(n, ident)
            return
        c = self.field_const(n)
        if not _filler(n):
            self.items.append(f"({c},)")
            self.own_term = f"(self.{c},)"
        up = ident.upper()
        if k == "decimal" and t.get("precision") is not None:
            self.consts += [f"    {up}_PRECISION = {t['precision']}", f"    {up}_SCALE = {t.get('scale') or 0}"]
            self.api += [f"{up}_PRECISION = {t['precision']}", f"{up}_SCALE = {t.get('scale') or 0}"]
        if k == "text" and t.get("length"):
            self.consts.append(f"    {up}_LENGTH = {t['length']}")
            self.api.append(f"{up}_LENGTH = {t['length']}")
        if k == "decimal":
            self.imp.need("decimal", "Decimal")
            ann, get = "Decimal", "number"
        elif k == "int":
            ann, get = "int", "int_value"
        else:
            ann, get = "str", "text"
        v = self.var
        self.props += [f"    # {n.name}: {t.get('source_type')} (offset {n.offset}, {n.length} bytes)",
                       "    @property", f"    def {ident}(self) -> {ann}:", f"        return self.{c}.{get}({v})",
                       f"    @{ident}.setter", f"    def {ident}(self, v) -> None:", f"        self.{c}.set({v}, v)",
                       f"    def display_{ident}(self) -> str:", f"        return self.{c}.display({v})"]
        aname = self.scope.take_extra(f"{ident}_area")
        self.props += [f"    def {aname}(self) -> Area:", f"        return self.{c}.area({v})"]
        self.api += [f"{ident}: {ann}" + (" (a number assigned to it moves its digits, or edits them)" if k == "text" else ""),
                     f"display_{ident}() -> str", f"{aname}() -> Area (its bytes)"]
        self.paths[n.id] = {"area": f"{aname}()", "value": ident}
        self.fields.append(ident)
        if n.source.get("initial") is not None:
            self.initial(n, f"self.{c}.area({v})", n.source["initial"], c, k)
        self.cond_const = c
        self.conditions(n, ident, k)

    def _cond_values(self, n, cnd, k):
        """The condition's values (ZERO on a numeric item as 0), or None after a note: no values, kind other, a range."""
        cvs = _numeric_zero(cond_values(cnd.get("values")), k)
        if not cvs:
            self.notes.append(f"condition {cnd['name']} on {n.id} has no values: not generated")
            return None
        why = cond_problem(cvs)
        if why:
            self.notes.append(f"condition {cnd['name']} on {n.id}: values {_comment(cvs)}: {why}: write it by hand")
            return None
        return cvs

    def _not_plain(self, n, cnd, cvs):
        self.notes.append(f"condition {cnd['name']} on {n.id}: values {_comment(cvs)} are not plain literals of its "
                          f"type: write it by hand")

    def conditions(self, n, ident, k):
        for cnd in n.source.get("conditions") or []:
            cvs = self._cond_values(n, cnd, k)
            if cvs is None:
                continue
            bs = _cond_bytes(cvs, n.length, k) if _has_fill(cvs) else None
            if bs is not None:
                cid = self.scope.take(py_ident(cnd["name"]))
                c = self.cond_const
                self.props += [f"    # condition {cnd['name']}: {_comment(cvs)} (compared as bytes)",
                               f"    def is_{cid}(self) -> bool:",
                               f"        return self.{c}.area({self.var}).bytes() in ({', '.join(repr(b) for b in bs)},)",
                               f"    def set_{cid}(self) -> None:",
                               f"        self.{c}.area({self.var}).set_bytes({bs[0]!r})"]
                self.api += [f"is_{cid}() -> bool", f"set_{cid}() -> None"]
                continue
            if k == "text" and not any(_not_text(c) for c in cvs):
                lits = [_pstr(c.text[:n.length].ljust(n.length)) for c in cvs]
                first = _pstr(cvs[0].text)
            elif k in ("decimal", "int") and all(c.kind == "number" and _is_number(c.text) for c in cvs):
                self.imp.need("decimal", "Decimal")
                lits = [f"Decimal({_pstr(c.text)})" for c in cvs]
                first = lits[0]
            else:
                self._not_plain(n, cnd, cvs)
                continue
            cid = self.scope.take(py_ident(cnd["name"]))
            self.props += [f"    # condition {cnd['name']}: {_comment(cvs)}",
                           f"    def is_{cid}(self) -> bool:", f"        return self.{ident} in ({', '.join(lits)},)",
                           f"    def set_{cid}(self) -> None:", f"        self.{ident} = {first}"]
            self.api += [f"is_{cid}() -> bool", f"set_{cid}() -> None"]

    def dropped_conditions(self, n, why):
        for cnd in n.source.get("conditions") or []:
            self.notes.append(f"condition {cnd['name']} on {n.id}: {why}: write it by hand")

    def whole_conditions(self, n, area, length, sig="", arg="", where="group"):
        """is_/set_ for the conditions of a group (or of each occurrence of a table of groups) from its whole bytes."""
        for cnd in n.source.get("conditions") or []:
            cvs = self._cond_values(n, cnd, "text")
            if cvs is None:
                continue
            bs = [_group_value_bytes(c, length) for c in cvs]
            if any(b is None for b in bs):
                self._not_plain(n, cnd, cvs)
                continue
            cid = self.scope.take(py_ident(cnd["name"]))
            self.props += [f"    # condition {cnd['name']} on {where} {n.name}: {_comment(cvs)} "
                           f"(compared as its {length} bytes)",
                           f"    def is_{cid}(self{sig}) -> bool:",
                           f"        return {area}.bytes() in ({', '.join(repr(b) for b in bs)},)",
                           f"    def set_{cid}(self{sig}) -> None:",
                           f"        {area}.set_bytes({bs[0]!r})"]
            self.api += [f"is_{cid}({arg}) -> bool", f"set_{cid}({arg}) -> None"]

    def table_conditions(self, n, ident, el, const=None):
        """Conditions on a table's item hold for each occurrence: is_/set_ take the 0-based occurrence. A figurative
        constant or X'..' value compares and writes the occurrence's bytes (as conditions() does for one item)."""
        conds = n.source.get("conditions") or []
        if not conds:
            return
        sig, arg = ", i: int", "i"
        if el.kind == "group":
            self.whole_conditions(n, f"self.{ident}[i].area()", el.length, sig, arg, "table")
            return
        k = el.type.get("t")
        for cnd in conds:
            cvs = self._cond_values(n, cnd, k)
            if cvs is None:
                continue
            bs = _cond_bytes(cvs, el.length, k) if const and _has_fill(cvs) else None
            if bs is not None:
                cid = self.scope.take(py_ident(cnd["name"]))
                occ = f"self.{const}.at({el.length} * self.{ident}._check(i)).area({self.var})"
                self.props += [f"    # condition {cnd['name']} on table {n.name}: {_comment(cvs)} "
                               f"(compared as the occurrence's bytes)",
                               f"    def is_{cid}(self{sig}) -> bool:",
                               f"        return {occ}.bytes() in ({', '.join(repr(b) for b in bs)},)",
                               f"    def set_{cid}(self{sig}) -> None:",
                               f"        {occ}.set_bytes({bs[0]!r})"]
                self.api += [f"is_{cid}({arg}) -> bool", f"set_{cid}({arg}) -> None"]
                continue
            if k == "text" and not any(_not_text(c) for c in cvs):
                lits = [_pstr(c.text[:el.length].ljust(el.length)) for c in cvs]
                first = _pstr(cvs[0].text)
            elif k in ("decimal", "int") and all(c.kind == "number" and _is_number(c.text) for c in cvs):
                self.imp.need("decimal", "Decimal")
                lits = [f"Decimal({_pstr(c.text)})" for c in cvs] if k == "decimal" else [str(int(c.text)) for c in cvs]
                first = lits[0]
            else:
                self._not_plain(n, cnd, cvs)
                continue
            cid = self.scope.take(py_ident(cnd["name"]))
            self.props += [f"    # condition {cnd['name']} on table {n.name}: {_comment(cvs)}",
                           f"    def is_{cid}(self{sig}) -> bool:", f"        return self.{ident}[i] in ({', '.join(lits)},)",
                           f"    def set_{cid}(self{sig}) -> None:", f"        self.{ident}[i] = {first}"]
            self.api += [f"is_{cid}({arg}) -> bool", f"set_{cid}({arg}) -> None"]

    def refuse_init(self, n, why):
        """An item INITIALIZE would set but this class cannot: initialize() refuses (a Refused entry)."""
        self.own_term = f"(_Refused({_pstr(f'{n.name} ({n.id}): {why}')}),)"
        self.items.append(self.own_term)

    def raw(self, n, ident):
        self.dropped_conditions(n, "no typed view of this item")
        if n.kind != "ref" and not _filler(n):
            self.refuse_init(n, f"{n.type.get('source_type') or n.type.get('t')} has no typed view in this runtime")
        if n.length is None:
            if n.kind == "ref":
                self.init.append(f"        self.{ident}: object = None")
                self.api.append(f"{ident}: object (a reference; no bytes in this storage)")
                self.fields.append(ident)
                return
            self.notes.append(f"field {n.id}: no byte length in the model: not generated")
            return
        self.props += [f"    # {n.name}: {n.type.get('source_type') or n.type.get('t')} — raw bytes",
                       f"    def {ident}_area(self) -> Area:", f"        return {self.var}.slice({n.offset}, {n.length})"]
        self.api.append(f"{ident}_area() -> Area (offset {n.offset}, {n.length} bytes)")
        self.paths[n.id] = {"area": f"{ident}_area()", "value": None}

    def group(self, n):
        cname = self.scope.take(py_class(n.name))
        sub = _Class(cname, self.ctx, self.notes, self.imp, enclosing=self.enclosing)
        sub.members(n.children)
        if n.source.get("initial") is not None:
            sub.initial(n, "self._area", n.source["initial"])
        self.nested.append(sub.render(n.length))
        self.api += [f"{cname}: {x}" for x in sub.api]
        return cname, sub

    def initialize_member(self, n):
        """initialize_<item>(): INITIALIZE of one elementary member through this class's bytes (IBM's rules)."""
        m = self.scope.take_extra(f"initialize_{py_ident(n.name)}")
        self.props += [f"    def {m}(self, replacing: dict | None = None) -> None:",
                       f'        """INITIALIZE {n.name} (runtime initialize, IBM\'s rules)."""',
                       f"        _initialize({self.var}, {self.own_term}, replacing)"]
        self.api.append(f"{m}(replacing=None) -> None (INITIALIZE of {n.name})")

    def owner(self) -> str:
        return f"type(self)"

    def member(self, n):
        mark = len(self.items)
        self.own_term = None
        self._member(n)
        if self.member_init and n.kind == "elementary" and self.own_term:
            self.initialize_member(n)
        if n.overlays:
            del self.items[mark:]   # IBM: an item overlaying another, and everything under it, is not a receiver

    def _member(self, n):
        if n.kind == "elementary":
            self.elementary(n)
        elif n.kind == "group":
            cname, sub = self.group(n)
            ident = self.scope.take(py_ident(n.name))
            v = self.var
            self.props += [f"    # {n.name} (offset {n.offset}, {n.length} bytes)", "    @property",
                           f"    def {ident}(self) -> {self.name}.{cname}:",
                           f"        return {self.owner()}.{cname}({v}.slice({n.offset}, {n.length}))",
                           f"    @{ident}.setter", f"    def {ident}(self, x) -> None:",
                           f"        {v}.slice({n.offset}, {n.length}).move_from(x.area())"]
            self.api.append(f"{ident}: {cname} (a view of its bytes; assignment copies the bytes)")
            self.whole_conditions(n, f"{v}.slice({n.offset}, {n.length})", n.length)
            self.fields.append(ident)
            self.paths[n.id] = {"area": f"{ident}.area()", "value": None}
            for fid, x in sub.paths.items():
                self.paths[fid] = {"area": f"{ident}.{x['area']}", "value": x["value"] and f"{ident}.{x['value']}"}
            if sub.init:
                self.init.append(f"        {self.owner()}.{cname}({v}.slice({n.offset}, {n.length}))._init()")
            self.items.append(f"_occurs({cname}._INIT_ITEMS, {n.offset}, 1, 0)")
        elif n.kind == "array":
            self.array(n)
        elif n.kind == "named":
            self.named(n)
        else:
            self.raw(n, self.scope.take(py_ident(n.name)))

    def array(self, n):
        el, cnt = n.element, n.count
        ident = self.scope.take(py_ident(n.name))
        if el is None or el.length is None or not cnt:
            self.notes.append(f"field {n.id}: a table without a count or element length: not generated")
            self.refuse_init(n, "a table without a count or element length")
            return
        v = self.var
        mark = len(self.items)
        if el.kind == "group":
            cname, sub = self.group(el)
            self.props += [f"    # {n.name}: {cnt} occurrences of {el.length} bytes", "    @property",
                           f"    def {ident}(self) -> Table:",
                           f"        return Table({v}, {n.offset}, {cnt}, {el.length}, view={self.owner()}.{cname})"]
            self.api.append(f"{ident}: Table of {cname} ({cnt}, 0-based; [i] is a view, [i] = x copies)")
            self.table_conditions(n, ident, el)
            if sub.init:
                self.init.append(f"        for _e in self.{ident}:")
                self.init.append(f"            _e._init()")
            self.items.append(f"_occurs({cname}._INIT_ITEMS, {n.offset}, {cnt}, {el.length})")
        else:
            if not el.type.get("source_type"):
                self.notes.append(f"field {n.id}: a table of items with no source text: not generated")
                if not _filler(n):
                    self.refuse_init(n, "a table of items with no source text")
                return
            el.offset = n.offset
            c = self.field_const(el)
            if not _filler(n):
                self.items.append(f"_occurs(({c},), 0, {cnt}, {el.length})")
            kind = _kind(el.type)
            self.props += [f"    # {n.name}: {cnt} occurrences of {el.length} bytes", "    @property",
                           f"    def {ident}(self) -> Table:",
                           f"        return Table({v}, {n.offset}, {cnt}, {el.length}, field=self.{c}, kind={kind!r})"]
            self.api.append(f"{ident}: Table of {kind} ({cnt}, 0-based)")
            self.table_conditions(n, ident, el, c)
            init = el.source.get("initial") or n.source.get("initial")
            if init is not None:
                lit = _literal(init)
                if lit and lit[0] in ("text", "number", "zero"):
                    if lit[0] == "number":
                        self.imp.need("decimal", "Decimal")
                    val = (_pstr(lit[1]) if lit[0] == "text" else f"Decimal({_pstr(lit[1])})" if lit[0] == "number"
                           else ("0" if kind != "text" else _pstr("0" * el.length)))
                    self.init.append(f"        for _i in range({cnt}):")
                    self.init.append(f"            self.{c}.at(_i * {el.length}).set({v}, {val})")
                elif lit and lit[0] == "fill":
                    self.init.append(f"        {v}.slice({n.offset}, {n.length}).fill(0x{lit[1]:02X})")
        if n.type.get("count") is None and n.type.get("max") is not None:
            del self.items[mark:]
            self.refuse_init(n, "a variable-length table (its count is another item's value): IBM's text is ambiguous "
                                   "here (identifier-1 'can contain the DEPENDING phrase', yet INITIALIZE cannot "
                                   "'initialize a variable-length item'), so it is refused")
        self.fields.append(ident)

    def named(self, n, view=False):
        """A field of a named type: a view at its offset (or, `view`, over the item it overlays), else its own."""
        try:
            ann = py_type(n.type, self.ctx, self.imp)
        except Unmapped as e:
            self.notes.append(f"field {n.id}: {e}")
            return None
        ident = self.scope.take(py_ident(n.name))
        v = self.var
        self.dropped_conditions(n, "a field of a named type has no literal view")
        self.paths[n.id] = {"area": f"{ident}.area()", "value": None, "type": n.type.get("ref")}
        if n.source.get("offset") is not None or view:
            self.items.append(f"_occurs(getattr({ann}, '_INIT_ITEMS', "
                              f"(_Refused({_pstr(f'{n.name} ({n.id}): {ann} has no _INIT_ITEMS')}),)), {n.offset}, 1, 0)")
            self.props += [f"    # {n.name}: {n.type.get('source_type', '')} (offset {n.offset})", "    @property",
                           f"    def {ident}(self) -> {ann}:", f"        return {ann}({v}.slice({n.offset}, {ann}.LENGTH))",
                           f"    @{ident}.setter", f"    def {ident}(self, x) -> None:",
                           f"        {v}.slice({n.offset}, {ann}.LENGTH).move_from(x.area())"]
        else:
            self.init.append(f"        self._{ident} = {ann}()")
            self.init_calls.append(f"        self._{ident}.initialize(replacing)")
            self.init_checks.append(f"        self._{ident}._initialize_check(replacing)")
            self.props += [f"    # {n.name}: {n.type.get('source_type', '')}", "    @property",
                           f"    def {ident}(self) -> {ann}:", f"        return self._{ident}",
                           f"    @{ident}.setter", f"    def {ident}(self, x) -> None:",
                           f"        self._{ident}.area().move_from(x.area())"]
        self.api.append(f"{ident}: {ann} (assignment copies the bytes)")
        self.fields.append(ident)
        return ident

    def members(self, nodes):
        self.scope.reserve(nodes)
        for n in nodes:
            self.member(n)

    def render(self, length, no_layout=None):
        """The class; `no_layout`: why the model gives the record no layout (its area is then the runtime's NoLayout,
        refusing any use, and no initial value is written)."""
        name = self.name
        out = [f"class {name}:", f'    """{name}: a view over its bytes (generated from the model\'s layout)."""']
        if length is not None:
            out.append(f"    LENGTH = {length}")
        out += self.consts + [f"    _FIELDS = {tuple(self.fields)!r}", ""]
        for s in self.nested:
            out += ["    " + x if x else x for x in s.splitlines()] + [""]
        out += [f"    _INIT_ITEMS = {' + '.join(self.items) or '()'}", ""]
        new = (f"Area.of(self.LENGTH)" if length is not None else "Area.of(0)")
        start = ([f"        self._area = NoLayout({json.dumps(no_layout)})"] if no_layout else
                 [f"        self._area = {new} if area is None else area", "        if area is None:",
                  "            self._init()"])
        out += ["    def __init__(self, area: Area | None = None, **values: object) -> None:"] + start + [
                "        for k, v in values.items():", "            if k not in self._FIELDS:",
                f"                raise TypeError(f\"{name}() has no field {{k!r}}; fields: {{', '.join(self._FIELDS)}}\")",
                "            setattr(self, k, v)", "",
                "    def _init(self) -> None:", '        """The initial values, as the model states them."""'] + \
            (self.init or ["        pass"]) + [
                "", "    def _initialize_check(self, replacing: dict | None = None) -> None:",
                "        _check(self._INIT_ITEMS, replacing)"] + self.init_checks + [
                "    def initialize(self, replacing: dict | None = None) -> None:",
                '        """INITIALIZE of this item by IBM\'s rules (runtime initialize over _INIT_ITEMS); a refusal comes '
                'before any byte changes."""'] + \
            (["        self._initialize_check(replacing)"] if self.init_calls else []) + \
            ["        _initialize(self._area, self._INIT_ITEMS, replacing)"] + self.init_calls + [
                "", "    def area(self) -> Area:", "        return self._area",
                "    def to_bytes(self) -> bytes:", "        return self._area.bytes()",
                "    def from_bytes(self, b: bytes) -> None:",
                "        self._area.set_bytes(bytes(b[:len(self._area)]).ljust(len(self._area), b'\\0'))",
                f"    def copy(self) -> {name}:", "        return type(self)(Area.wrap(self._area.bytes()))",
                "    def __eq__(self, other: object) -> bool:",
                "        return type(other) is type(self) and other.to_bytes() == self.to_bytes()",
                "    def __repr__(self) -> str:", f"        return f\"{name}({{self._area.bytes()!r}})\"", ""] + self.props
        self.api += [f"{name}(field=value, ...) -> new bytes (X'00', then initial values), then those fields set",
                     f"{name}(area) -> a view over existing bytes",
                     "initialize(replacing=None) -> None (INITIALIZE by IBM's rules; replacing: {category: value})",
                     "area() -> Area", "to_bytes() -> bytes",
                     "from_bytes(b) -> None", f"copy() -> {name} (its own bytes)"]
        return "\n".join(out)


def _type_length(ctx, n):
    """Bytes of an item: its layout length, else (a named type) the type's length in the model."""
    if n.length is not None:
        return n.length
    if n.kind == "named":
        return (ctx.model.types.get(n.type.get("ref")) or {}).get("length")
    return None


def _fits(ctx, n, s) -> bool:
    """An overlay of a named type fits the bytes of the item it overlays."""
    mine, base = _type_length(ctx, n), _type_length(ctx, s.base)
    return mine is not None and base is not None and mine <= base


def _module(header, imp, runtime, code):
    lines = [header, "from __future__ import annotations", ""] + imp.render() + \
        [f"from {runtime} import Area, Field, Table"] + \
        ([f"from {runtime}.area import NoLayout"] if "NoLayout(" in code else []) + [
         f"from {runtime}.initialize import Refused as _Refused, check as _check, initialize as _initialize, "
         f"occurrences as _occurs"]
    return "\n".join(lines) + "\n\n\n" + code + "\n"


def no_layout(ctx) -> dict:
    """{record id: why}: the records the model gives no layout for (the units' unresolved facts of type `binary size`:
    a unit's top-level item or a type), whose bytes the generated code never lays out by another size."""
    out = {}
    for u in ctx.model.units.values():
        for x in u.get("unresolved") or []:
            if x.get("type") == "binary size" and x.get("expr"):
                out.setdefault(x["expr"], f"{x['expr']}: {x.get('reason') or 'binary size'}")
    return out


def record_class(name, t, module, header, ctx, runtime, paths=None):
    """A record type as a byte view. Returns (source, api, notes); `paths` (a dict) gets each field's expressions.
    A type the model gives no layout for (no_layout) gets no LENGTH and its views refuse any use (runtime NoLayout)."""
    notes, imp = [], Imports()
    c = _Class(name, ctx, notes, imp)
    nodes = [L.node(f) for f in t.get("fields") or []]
    c.members(nodes)
    if paths is not None:
        paths.update(c.paths)
    why = no_layout(ctx).get(t.get("id"))
    code = c.render(None if why else (t.get("length") or L._extent(nodes)), no_layout=why)
    if why:
        notes.append(f"type {t.get('id')}: no layout under the platform profile: its views refuse any use")
    imp.lines.discard(f"from {module} import {name}")
    return _module(header, imp, runtime, code), c.api, notes


def storage_class(name, fields, module, header, ctx, runtime, paths=None):
    """A unit's storage: one Area per top-level item; the items that overlay it are views over the same bytes.
    `paths` (a dict) gets each field's expressions from the storage object (field_paths)."""
    notes, imp = [], Imports()
    scope = _Scope(name)
    scope.used |= {name}
    consts, props, nested, init, api, slots = [], [], [], [], [], []
    storage = L.storage(fields)
    scope.reserve([n for s in storage for n in [s.base] + s.overlays])
    unlaid = no_layout(ctx)
    for s in storage:
        var = None
        why = unlaid.get(s.base.id)
        if why and s.base.kind not in ("named", "ref"):     # no layout: its bytes refuse any use, no initial value
            var = "self._" + scope.take(py_ident(s.base.name) + "_bytes")
            slots.append(f"        {var} = NoLayout({json.dumps(why)})")
            notes.append(f"field {s.base.id}: no layout under the platform profile: its views refuse any use")
        elif s.length is not None and s.base.kind not in ("named", "ref"):
            var = "self._" + scope.take(py_ident(s.base.name) + "_bytes")
            slots.append(f"        {var} = Area.of({s.length})")
        for n in [s.base] + s.overlays:
            c = _Class(name, ctx, notes, imp, var=var or "self._area", scope=scope)
            c.owner = lambda: name
            c.member_init = False
            if n is s.base and n.kind == "named":
                ident = c.named(n)
                var = f"self._{ident}.area()" if ident and n.source.get("offset") is None else None
            elif var is None:
                c.raw(n, scope.take(py_ident(n.name)))
            elif n.kind == "named":
                if _fits(ctx, n, s):
                    c.named(n, view=True)
                else:
                    notes.append(f"field {n.id}: overlays {s.base.id} but is longer (or of no known length): "
                                 f"not generated")
            else:
                c.member(n)
                if n.kind == "elementary" and c.own_term:
                    c.initialize_member(n)
            consts += c.consts
            props += c.props
            if paths is not None:
                paths.update(c.paths)
            nested += c.nested
            api += c.api
            if n is s.base and not why:
                init += c.init
    out = [f"class {name}:", f'    """{name}: the unit\'s storage, as views over its bytes (generated)."""'] + consts + [""]
    for s in nested:
        out += ["    " + x if x else x for x in s.splitlines()] + [""]
    out += ["    def __init__(self) -> None:", '        """New storage: X\'00\' bytes, then the initial values."""'] + \
        slots + init + ["        pass", ""] + props
    api.append(f"{name}() -> new storage")
    imp.lines.discard(f"from {module} import {name}")
    return _module(header, imp, runtime, "\n".join(out)), api, notes


def field_paths(ctx, fields=None, t=None) -> dict:
    """{field id: {"area": ..., "value": ... | None[, "type": type id]}}: how generated code reaches each item of a
    unit's storage (`fields`) or of a record type (`t`), relative to the storage or record object: the expression of
    its bytes (an Area) and, for an elementary item, of its value. The same names the generated classes have."""
    out = {}
    if t is not None:
        record_class("X", t, "m", "", ctx, "rt", out)
    else:
        storage_class("X", fields or [], "m", "", ctx, "rt", out)
    return out
