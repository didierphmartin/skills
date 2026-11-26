"""A small, deterministic reader of a COBOL program's PROCEDURE DIVISION, for discovery.

The codemap model gives commands, store effects, fields and keys, but not the statements between them. Discovery
needs three facts the statements hold: which value is moved where (MOVE, STRING ... INTO), which values are compared
(IF / WHEN conditions), and under which condition a command stands (IF / ELSE / EVALUATE nesting). This module reads
them from the item source text of the export (`items/*.json` -> `source`), with the line numbers of the source file.

It reads only what it recognises and never guesses: an operand it cannot resolve to a data name of the unit is left
out (the caller works from what is resolved). Nothing here knows an application.
"""
import re

FIGURATIVE = {"SPACE", "SPACES", "ZERO", "ZEROS", "ZEROES", "LOW-VALUE", "LOW-VALUES", "HIGH-VALUE",
              "HIGH-VALUES", "QUOTE", "QUOTES", "NULL", "NULLS"}
# words that start a statement or a clause and so end a list of operands
VERBS = {"ACCEPT", "ADD", "CALL", "CANCEL", "CLOSE", "COMPUTE", "CONTINUE", "DELETE", "DISPLAY", "DIVIDE", "ELSE",
         "END-EVALUATE", "END-IF", "END-PERFORM", "END-STRING", "END-EXEC", "EVALUATE", "EXEC", "EXIT", "GO",
         "GOBACK", "IF", "INITIALIZE", "INSPECT", "MOVE", "MULTIPLY", "OPEN", "PERFORM", "READ", "RETURN", "REWRITE",
         "SEARCH", "SET", "START", "STOP", "STRING", "SUBTRACT", "UNSTRING", "WHEN", "WRITE", "THEN", "NOT",
         "AND", "OR", "TO", "FROM", "INTO", "GIVING", "DELIMITED", "BY", "WITH", "POINTER", "ON", "OVERFLOW",
         "END-ADD", "END-COMPUTE", "END-SUBTRACT", "END-MULTIPLY", "END-DIVIDE", "END-SEARCH", "END-UNSTRING",
         "END-CALL", "END-READ", "END-WRITE", "END-REWRITE", "END-DELETE", "END-START", "OTHER", "TRUE", "FALSE",
         "ALSO", "THRU", "THROUGH", "UNTIL", "VARYING", "TIMES", "IS", "EQUAL", "EQUALS", "GREATER", "LESS", "THAN"}

_TOKEN = re.compile(r"""
    (?P<lit>'(?:[^']|'')*'|"(?:[^"]|"")*")
  | (?P<num>[+-]?\d+(?:\.\d+)?(?![A-Za-z0-9-]))
  | (?P<word>[A-Za-z0-9][A-Za-z0-9-]*)
  | (?P<sym>>=|<=|[()=<>:.,+*/-])
""", re.X)


def source_format(unit):
    """`fixed` (sequence area, indicator column 7, code to column 72), `variable` or `free` (Micro Focus), from the
    unit's compile directives (SOURCEFORMAT)."""
    for d in unit.get("directives") or []:
        m = re.search(r'SOURCEFORMAT\s*\(?\s*["\']?(\w+)', d.get("text", ""), re.I)
        if m:
            fmt = m.group(1).lower()
            return fmt if fmt in ("free", "variable") else "fixed"
    return "fixed"


def _strip_inline_comment(code):
    """Drop a `*>` comment, outside literals."""
    quote = None
    for i, ch in enumerate(code):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif code.startswith("*>", i):
            return code[:i]
    return code


def in_place(parts, own=None):
    """The source parts in the program's text order. A part of another file than `own` (the unit's own file: a
    copybook a COPY statement brings into the PROCEDURE DIVISION) stands right after the part of the own file the
    item lists before it, and each of its lines takes the line of that COPY statement (the line the model gives the
    copybook's paragraphs), so that line numbers stay those of the program's file. Without `own`, the parts are
    ordered by their first line."""
    if not own:
        return sorted(parts, key=lambda p: p["lines"][0])
    anchored, anchor = [], None
    for part in parts:
        if part.get("file", own) == own:
            anchor = (part, [])
            anchored.append(anchor)
        elif anchor is not None:
            anchor[1].append(part)
    out = []
    for part, brought in sorted(anchored, key=lambda a: a[0]["lines"][0]):
        out.append(part)
        if brought:
            rows = part["text"].split("\n")
            at = next((part["lines"][0] + i for i in range(len(rows) - 1, -1, -1)
                       if re.search(r"\bCOPY\b", rows[i][6:72] if len(rows[i]) > 6 else rows[i], re.I)),
                      part["lines"][1])
            out += [{**b, "at": at} for b in brought]
    return out


def code_lines(parts, fmt, own=None):
    """[(line number, code text)] of the source parts [{lines: [first, last], text}], comments and directives
    dropped, the sequence and indicator areas removed; `own`: the unit's own file (a copybook's lines take the line
    of its COPY statement, see in_place)."""
    out = []
    for part in in_place(parts, own):
        at = part.get("at")
        for n, raw in enumerate(part["text"].split("\n"), start=part["lines"][0]):
            n = at or n
            if fmt == "free":
                s = raw.lstrip()
                if raw[:1] in ("*", "/", "$") or s.startswith("*>") or s.startswith("$"):
                    continue
                code = raw
            else:
                if len(raw) < 7:
                    continue
                ind = raw[6]
                if ind in "*/$" or raw[7:].lstrip().startswith("$") and fmt == "variable":
                    continue
                if raw.lstrip().startswith("$"):
                    continue
                code = raw[7:72] if fmt == "fixed" else raw[7:]
                if ind == "-" and out:  # continuation: joins the previous line (literals continued)
                    prev_n, prev = out[-1]
                    cont = code.lstrip()
                    if cont[:1] in "'\"":
                        cont = cont[1:]
                        prev = prev.rstrip()
                        if prev[-1:] in "'\"":
                            prev = prev[:-1]
                    out[-1] = (prev_n, prev + cont)
                    continue
            out.append((n, _strip_inline_comment(code)))
    return out


def tokens(lines):
    """[(kind, text, line)]: kind is lit (a literal, quotes removed, doubled quotes undone), num, word (upper case)
    or sym."""
    out = []
    for n, code in lines:
        for m in _TOKEN.finditer(code):
            kind = m.lastgroup
            text = m.group(kind)
            if kind == "lit":
                q = text[0]
                text = text[1:-1].replace(q + q, q)
            elif kind == "word":
                text = text.upper()
            out.append((kind, text, n))
    return out


def procedure(toks):
    """The tokens after `PROCEDURE DIVISION [USING ...] .`"""
    for i in range(len(toks) - 1):
        if toks[i][1] == "PROCEDURE" and toks[i + 1][1] == "DIVISION":
            j = i + 2
            while j < len(toks) and toks[j][1] != ".":
                j += 1
            return toks[j + 1:]
    return []


def special_names(toks):
    """The numeric notation the program's SPECIAL-NAMES paragraph states (before the PROCEDURE DIVISION):
    {"currency": text or None, "decimal_point": "," or None, "lines": [line numbers of the clauses]} for `CURRENCY
    [SIGN] [IS] <literal>` (the first one: the sign a PICTURE's currency symbol stands for) and `DECIMAL-POINT [IS]
    COMMA`; None when the program has no SPECIAL-NAMES paragraph."""
    out, i, seen = {"currency": None, "decimal_point": None, "lines": []}, 0, False
    while i < len(toks):
        text = toks[i][1]
        if text == "PROCEDURE" and i + 1 < len(toks) and toks[i + 1][1] == "DIVISION":
            break
        if text == "SPECIAL-NAMES":
            seen = True
            out["lines"].append(toks[i][2])
        elif seen and text == "CURRENCY" and out["currency"] is None:
            j = i + 1
            while j < len(toks) and toks[j][1] in ("SIGN", "IS"):
                j += 1
            if j < len(toks) and toks[j][0] == "lit":
                out["currency"] = toks[j][1]
                out["lines"].append(toks[i][2])
        elif seen and text == "DECIMAL-POINT":
            j = i + 1
            if j < len(toks) and toks[j][1] == "IS":
                j += 1
            if j < len(toks) and toks[j][1] == "COMMA":
                out["decimal_point"] = ","
                out["lines"].append(toks[i][2])
        i += 1
    return out if seen else None


class Scan:
    """The statements of one program that discovery reads, resolved to the unit's field ids by `resolve(name,
    qualifiers) -> id or None`.

    - moves: [(line, source, [target ids])]; source is ("lit", text), ("fig", word), ("id", field id) or
      ("fn", [field ids]) (a FUNCTION over fields); STRING ... INTO gives ("string", [("lit", text) | ("id", id) | ("fid", id)]) (`fid`: a FUNCTION over one
      field, e.g. TRIM: shown as that field, no value flow of its own).
    - sets: [(line, [names])] for `SET name [name]... TO TRUE` (condition names, upper case, unresolved: an 88
      level is no data name).
    - compares: [(line, id, id)] for `A = B`, `A NOT = B` (both data names).
    - slices: [(line, (source id, refmod), [(target id, refmod)])] for each MOVE from a data name, where refmod is
      None or the reference modification `(start:length)` as two token lists (`length` [] when left out): which
      bytes of a field a MOVE reads or writes (DFHCOMMAREA(LENGTH OF X + 1:...)).
    - execs: [(line, [words], guards)] for each EXEC ... END-EXEC; guards is the list of enclosing conditions, each
      {"kind": "if", "cond": [tokens], "branch": "then" | "else"} or {"kind": "when", "subject": [tokens],
      "cond": [tokens]}.
    - adds: [(line, amount, [target ids])] for `ADD <integer> TO <data name>...` (a counter stepped by a constant).
    - arms: {(n, branch): {"kind": "if" | "else" | "when", "subject": [tokens] or None, "conds": [[tokens], ...]}}:
      the condition of each IF branch (`if` for THEN; `else`: the branch runs when that condition is false) and of
      each EVALUATE WHEN body (the conditions of the WHENs sharing it, in order), keyed as `branches` numbers them.
    - branches: {line: ((n, branch), ...)}: the IF / ELSE / WHEN branches the line's first statement stands in, n
      numbering each IF and EVALUATE; `exclusive(a, b)` says two lines stand in different branches of one of them.
    """

    def __init__(self, toks, resolve):
        self.t = toks
        self.resolve = resolve
        self.moves, self.compares, self.execs = [], [], []
        self.sets = []      # [(line, [condition names])] for SET <condition name>... TO TRUE
        self.slices = []    # [(line, (source id, refmod), [(target id, refmod)])] for MOVE <data name> TO ...
        self.adds = []      # [(line, amount, [target ids])] for ADD <integer> TO ...
        self.arms = {}      # {(n, branch): {kind, subject, conds}}
        self.branches = {}
        self._walk()

    def in_arm(self, line, arm):
        """The statement at `line` stands in the branch `arm` ((n, branch), as `arms` keys them)."""
        return arm in self.branches.get(line, ())

    def exclusive(self, a, b):
        """Lines a and b stand in different branches of one IF or EVALUATE (both cannot run in one pass)."""
        ga, gb = dict(self.branches.get(a, ())), dict(self.branches.get(b, ()))
        return any(n in gb and gb[n] != br for n, br in ga.items())

    # -- operands
    def _refmod(self, i, end):
        """The reference modification of the data name at t[i:end] (`name [OF q]... (start:length)`):
        (start tokens, length tokens), or None (no `(... : ...)` at depth 1)."""
        j = i + 1
        while j < end:
            if self.t[j][1] == "(":
                depth, k, colon = 1, j + 1, None
                while k < end and depth:
                    depth += {"(": 1, ")": -1}.get(self.t[k][1], 0)
                    if depth == 1 and self.t[k][1] == ":" and colon is None:
                        colon = k
                    k += 1
                if colon is not None:
                    return ([x[1] for x in self.t[j + 1:colon]], [x[1] for x in self.t[colon + 1:k - 1]])
                j = k
            else:
                j += 1
        return None

    def _ident(self, i):
        """(field id or None, next index) for `name [( ... )] [OF|IN name]...`; (None, i) when no data name."""
        if i >= len(self.t) or self.t[i][0] != "word" or self.t[i][1] in VERBS or self.t[i][1] in FIGURATIVE:
            return None, i
        name = self.t[i][1]
        i += 1
        quals = []
        while True:
            if i < len(self.t) and self.t[i][1] == "(":
                depth, i = 1, i + 1
                while i < len(self.t) and depth:
                    depth += {"(": 1, ")": -1}.get(self.t[i][1], 0)
                    i += 1
            elif i + 1 < len(self.t) and self.t[i][1] in ("OF", "IN") and self.t[i + 1][0] == "word":
                quals.append(self.t[i + 1][1])
                i += 2
            else:
                break
        return self.resolve(name, quals), i

    def _operand(self, i):
        """(source, next index) of a MOVE / STRING operand."""
        kind, text, _ = self.t[i]
        if kind == "lit":
            return ("lit", text), i + 1
        if kind == "num":
            return ("num", text), i + 1
        if kind == "word" and text in FIGURATIVE:
            return ("fig", text), i + 1
        if kind == "word" and text == "ALL" and i + 1 < len(self.t):
            return ("fig", "ALL"), i + 2
        if kind == "word" and text == "FUNCTION" and i + 1 < len(self.t):
            i += 2
            ids = []
            if i < len(self.t) and self.t[i][1] == "(":
                depth, i = 1, i + 1
                while i < len(self.t) and depth:
                    if self.t[i][1] == "(":
                        depth += 1
                        i += 1
                    elif self.t[i][1] == ")":
                        depth -= 1
                        i += 1
                    else:
                        fid, j = self._ident(i)
                        if fid:
                            ids.append(fid)
                        i = max(j, i + 1)
            return ("fn", ids), i
        fid, j = self._ident(i)
        if j > i:
            return (("id", fid) if fid else ("unknown", text)), j
        return ("unknown", text), i + 1

    def _targets(self, i):
        out = []
        while i < len(self.t) and self.t[i][0] == "word" and self.t[i][1] not in VERBS:
            fid, j = self._ident(i)
            if j == i:
                break
            if fid:
                out.append(fid)
            i = j
            if i < len(self.t) and self.t[i][1] == ",":
                i += 1
        return out, i

    def _condition(self, i):
        """The tokens of a condition, up to the first statement verb."""
        start = i
        while i < len(self.t):
            kind, text, _ = self.t[i]
            if kind == "word" and text in VERBS - {"NOT", "AND", "OR", "TRUE", "FALSE", "OTHER", "THRU", "THROUGH",
                                                   "ALSO", "IS", "EQUAL", "EQUALS", "GREATER", "LESS", "THAN",
                                                   "TO"}:
                break
            if text == ".":
                break
            i += 1
        cond = self.t[start:i]
        self._compares(cond)
        if i < len(self.t) and self.t[i][1] == "THEN":
            i += 1
        return cond, i

    def _compares(self, cond):
        j = 0
        while j < len(cond):
            a, k = self._ident_in(cond, j)
            if a is not None:
                m = k
                if m < len(cond) and cond[m][1] == "IS":
                    m += 1
                if m < len(cond) and cond[m][1] == "NOT":
                    m += 1
                if m < len(cond) and cond[m][1] in ("=", "EQUAL", "EQUALS"):
                    m += 1
                    if m < len(cond) and cond[m][1] == "TO":
                        m += 1
                    b, n = self._ident_in(cond, m)
                    if b is not None:
                        self.compares.append((cond[j][2], a, b))
                        j = n
                        continue
                j = max(k, j + 1)
            else:
                j += 1

    def _ident_in(self, toks, j):
        saved = self.t
        self.t = toks
        try:
            fid, k = self._ident(j)
        finally:
            self.t = saved
        return (fid if k > j else None), k

    # -- statements
    def _walk(self):
        t, i, guards = self.t, 0, []
        serial = 0
        while i < len(t):
            kind, text, line = t[i]
            if line not in self.branches:
                self.branches[line] = tuple((g["n"], g["branch"]) for g in guards if "n" in g)
            if text == ".":
                guards = []
                i += 1
            elif text == "EXEC":
                j = i + 1
                while j < len(t) and t[j][1] != "END-EXEC":
                    j += 1
                self.execs.append((line, [x[1] for x in t[i + 1:j]], [dict(g) for g in guards]))
                i = j + 1
            elif text == "MOVE" and i + 1 < len(t):
                src, j = self._operand(i + 1)
                if j < len(t) and t[j][1] == "TO":
                    src_rm = self._refmod(i + 1, j) if src[0] == "id" else None
                    k = j + 1
                    targets, j = self._targets(j + 1)
                    self.moves.append((line, src, targets))
                    if src[0] == "id" and src[1]:
                        sliced = []
                        while k < j:        # each target's own span: its name up to the next one's
                            fid, n = self._ident(k)
                            if n == k:
                                break
                            if fid:
                                sliced.append((fid, self._refmod(k, n)))
                            k = n + (1 if n < j and t[n][1] == "," else 0)
                        self.slices.append((line, (src[1], src_rm), sliced))
                i = max(j, i + 1)
            elif text == "SET":
                names, j = [], i + 1
                while j < len(t) and t[j][0] == "word" and t[j][1] not in VERBS:
                    names.append(t[j][1])
                    j += 1
                    while j < len(t) and t[j][1] in (",", "OF", "IN") and j + 1 < len(t):
                        j += 2 if t[j][1] in ("OF", "IN") else 1
                if names and j + 1 < len(t) and t[j][1] == "TO" and t[j + 1][1] == "TRUE":
                    self.sets.append((line, names))
                    j += 2
                i = max(j, i + 1)
            elif text == "STRING":
                parts, j = [], i + 1
                while j < len(t) and not (t[j][0] != "lit" and t[j][1] in ("INTO", ".")):
                    if t[j][1] == "DELIMITED":
                        j += 2 if j + 1 < len(t) and t[j + 1][1] != "BY" else 3
                        continue
                    src, k = self._operand(j)
                    if src[0] == "fn" and len(src[1]) == 1:
                        src = ("fid", src[1][0])     # a FUNCTION over one field (TRIM, UPPER-CASE): its value
                    if src[0] in ("lit", "id", "fid"):
                        parts.append(src)
                    j = max(k, j + 1)
                if j < len(t) and t[j][1] == "INTO":
                    targets, j = self._targets(j + 1)
                    self.moves.append((line, ("string", parts), targets))
                i = max(j, i + 1)
            elif text == "ADD" and i + 2 < len(t) and t[i + 1][0] == "num" and t[i + 2][1] == "TO":
                targets, j = self._targets(i + 3)
                if not re.fullmatch(r"[+-]?\d+", t[i + 1][1]):
                    targets = []
                if targets:
                    self.adds.append((line, int(t[i + 1][1]), targets))
                i = max(j, i + 1)
            elif text == "IF":
                cond, i = self._condition(i + 1)
                serial += 1
                guards.append({"kind": "if", "cond": cond, "branch": "then", "n": serial})
                self.arms[(serial, "then")] = {"kind": "if", "subject": None, "conds": [cond]}
                self.arms[(serial, "else")] = {"kind": "else", "subject": None, "conds": [cond]}
            elif text == "ELSE":
                for g in reversed(guards):
                    if g["kind"] == "if" and g["branch"] == "then":
                        g["branch"] = "else"
                        break
                i += 1
            elif text == "END-IF":
                for k in range(len(guards) - 1, -1, -1):
                    if guards[k]["kind"] == "if":
                        del guards[k:]
                        break
                i += 1
            elif text == "EVALUATE":
                subject, i = self._condition(i + 1)
                serial += 1
                guards.append({"kind": "evaluate", "subject": subject, "cond": None, "n": serial, "branch": 0})
            elif text == "WHEN":
                start = i
                cond, i = self._condition(i + 1)
                for k in range(len(guards) - 1, -1, -1):
                    if guards[k]["kind"] in ("evaluate", "when"):
                        g = guards[k]
                        # WHEN a WHEN b (no statement between) share one body: one branch
                        shared = g["kind"] == "when" and g.get("end") == start
                        del guards[k:]
                        guards.append({"kind": "when", "subject": g["subject"], "cond": cond, "n": g["n"],
                                       "branch": g["branch"] + (0 if shared else 1), "end": i})
                        arm = self.arms.setdefault((g["n"], guards[-1]["branch"]),
                                                   {"kind": "when", "subject": g["subject"], "conds": []})
                        arm["conds"].append(cond)
                        break
            elif text == "END-EVALUATE":
                for k in range(len(guards) - 1, -1, -1):
                    if guards[k]["kind"] in ("evaluate", "when"):
                        del guards[k:]
                        break
                i += 1
            else:
                i += 1


def condition_words(cond):
    """The bare words of a condition (`IF NAME` -> ["NAME"], `IF NOT NAME` -> ["NOT", "NAME"])."""
    return [x[1] for x in cond]
