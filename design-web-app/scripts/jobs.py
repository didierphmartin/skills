"""Job submission (D4): what a screen program submits to the internal reader, read from the model export.

A program that WRITEQ TDs to an extrapartition transient data queue whose DD is the internal reader hands a job to
the operating system: each record it writes is an 80-byte JCL line. This module finds such queues, rebuilds the job
the program writes from its storage (the VALUE lines of the record its WRITEQ takes them from), reads the JCL of
that template and of the cataloged procedures it calls (the model's `definitions.proc`, as codemap's jcl plug-in
exports them), and says what each step runs and which data sets its DDs name. Nothing here knows an application:
every name comes from the model, the template or the converted batch project.

JCL read here (IBM, z/OS MVS JCL Reference): `//name operation operands`, columns 1-71; operands end at the first
blank outside apostrophes and split at commas outside apostrophes and parentheses; a statement whose operands end
with a comma continues on the next `//` line; `DD *` / `DD DATA` instream data up to `/*` (or the next `//` for
`DD *`); `/*EOF` ends what the internal reader reads; EXEC PGM= / PROC= / a positional procedure name; a DD named
`step.dd` overrides (or adds) the DD of that step of the procedure the preceding EXEC calls; symbolic parameters
`&NAME` / `&NAME.` take the EXEC's values, else the PROC statement's defaults.
"""
import ast
import re
from pathlib import Path

# The internal reader. A CICS extrapartition queue reaches it through its DD, and a DD goes to the internal reader
# when it is written `SYSOUT=(class,INTRDR)` (z/OS MVS JCL Reference, DD SYSOUT: writer-name INTRDR). A queue whose
# DD no JCL member of the model writes so is the internal reader only by a person's answer: discovery asks when a
# program writes a job to it (its first record a JOB statement, JOB_CARD).
JOB_CARD = re.compile(r"^//[A-Za-z@#$][A-Za-z0-9@#$]{0,7} +JOB(?: |$)")
# DFSORT is run as PGM=SORT or PGM=ICEMAN (DFSORT Application Programming Guide, "Invoking DFSORT with JCL").
SORT_PROGRAMS = {"SORT", "ICEMAN"}
IDCAMS = "IDCAMS"
# DDs that name program libraries, not data a step reads or writes (z/OS MVS JCL Reference, JOBLIB and STEPLIB DD)
LIBRARY_DDS = {"STEPLIB", "JOBLIB"}
# IDCAMS commands the job runner runs (z/OS DFSMS Access Method Services Commands, REPRO); anything else is refused
IDCAMS_SUBSET = {"REPRO"}
GENERATION = re.compile(r"\(([+-]?\d+)\)$")


class BatchError(Exception):
    pass


def batch_programs(folder):
    """The converted batch project's programs: the `PROGRAMS` list of its package's batch.py (convert-to-python's
    batch launcher), read as text (the file is parsed, never imported)."""
    path = Path(folder) / "batch.py"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise BatchError(f"cannot read {path}: {e.strerror}")
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        raise BatchError(f"cannot parse {path}: {e.msg} (line {e.lineno})")
    for node in tree.body:
        target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else \
            node.target if isinstance(node, ast.AnnAssign) else None
        if isinstance(target, ast.Name) and target.id == "PROGRAMS" and node.value is not None:
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                break
            if isinstance(value, (list, tuple, set, dict)) and all(isinstance(x, str) for x in value):
                return set(value)
            break
    raise BatchError(f"{path} has no PROGRAMS list of program names")


# ------------------------------------------------------------------------------------------- the queue

def _intrdr_dds(root):
    """DD names that the model's JCL members point at the internal reader (SYSOUT=(class,INTRDR))."""
    out = set()
    for kind in ("job", "proc"):
        for d in ((root.get("definitions") or {}).get(kind) or {}).values():
            for s in d.get("statements") or []:
                sysout = (s.get("operands") or {}).get("SYSOUT") or ""
                if s.get("kind") == "dd" and s.get("name") and \
                        any(x.strip().upper() == "INTRDR" for x in sysout.strip("()").split(",")[1:2]):
                    out.add(s["name"].upper())
    return out


def extrapartition_queues(root):
    """{queue name: definition} of the extrapartition TD queues the model defines."""
    out = {}
    for name, d in ((root.get("definitions") or {}).get("queue") or {}).items():
        a = d.get("attributes") or {}
        if a.get("queue_kind") == "td" and a.get("dest_type") == "extrapartition":
            out[name] = d
    return out


def submission_queues(root):
    """{queue name: definition} of the extrapartition TD queues whose DD a JCL member of the model points at the
    internal reader (SYSOUT=(class,INTRDR))."""
    readers = _intrdr_dds(root)
    return {name: d for name, d in extrapartition_queues(root).items()
            if str((d.get("attributes") or {}).get("ddname") or "").upper() in readers}


# ------------------------------------------------------------------------------------------- JCL text

def _field(text):
    """The operand field: up to the first blank outside apostrophes."""
    quote = False
    for i, ch in enumerate(text):
        if ch == "'":
            quote = not quote
        elif ch == " " and not quote:
            return text[:i]
    return text


def split_operands(text):
    """Operands split at commas outside apostrophes and parentheses: ({KEY: value}, [positional])."""
    parts, cur, depth, quote = [], "", 0, False
    for ch in text:
        if quote:
            cur += ch
            if ch == "'":
                quote = False
        elif ch == "'":
            quote = True
            cur += ch
        elif ch == "(":
            depth += 1
            cur += ch
        elif ch == ")":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        parts.append(cur)
    keys, pos = {}, []
    for p in parts:
        m = re.match(r"^([A-Z@#$][A-Z0-9@#$.]*)=(.*)$", p, re.S)
        if m:
            keys.setdefault(m.group(1), m.group(2))
        else:
            pos.append(p)
    return keys, pos


def read_jcl(records):
    """The statements of JCL records (text lines, numbered from 1) in the shape codemap's jcl plug-in exports:
    [{kind, name, step?, operands, positional, line}], instream DDs with `data`."""
    out, cur, instream = [], None, None
    for n, rec in enumerate(records, start=1):
        text = rec[:71].rstrip()
        if instream is not None:
            if text.startswith("/*") or (instream == "*" and text.startswith("//")):
                instream = None
                if text.startswith("/*") and not text.startswith("/*EOF"):
                    continue
            else:
                out[-1]["data"].append(text)
                continue
        if text.startswith("/*EOF"):
            out.append({"kind": "eof", "name": None, "operands": {}, "positional": [], "line": n})
            break
        if not text.startswith("//") or text.startswith("//*"):
            continue
        if cur is not None:                       # a continuation line: `//` then blanks, then operands
            cur["_text"] += _field(text[2:].lstrip())
            if not cur["_text"].endswith(","):
                instream = _finish(cur)
                cur = None
            continue
        body = text[2:]
        name = None
        if body and body[0] != " ":
            name, _, body = body.partition(" ")
        op, _, rest = body.strip().partition(" ")
        s = {"kind": op.lower() if op else "null", "name": name, "operands": {}, "positional": [], "line": n,
             "_text": _field(rest.strip())}
        if name and "." in name:
            s["step"], s["name"] = name.split(".", 1)
        out.append(s)
        if s["_text"].endswith(","):
            cur = s
            continue
        instream = _finish(s)
    if cur is not None:
        _finish(cur)
    return out


def _finish(s):
    """Split the statement's operands; for an instream DD, start its data: -> `*`, `DATA` or None."""
    s["operands"], s["positional"] = split_operands(s.pop("_text"))
    if s["kind"] == "dd" and any(p in ("*", "DATA") for p in s["positional"]):
        s["data"] = []
        return "DATA" if "DATA" in s["positional"] else "*"
    return None


def substitute(value, symbols):
    """`&NAME` / `&NAME.` replaced by the symbols' values; None when one has no value (absent, or None: a value
    passed down that had none where it was written) (`&&` temporary names are kept as written)."""
    missing = []

    def rep(m):
        v = symbols.get(m.group(1))
        if v is None:
            missing.append(m.group(1))
            return m.group(0)
        return v
    out = re.sub(r"(?<!&)&([A-Z@#$][A-Z0-9@#$]*)\.?", rep, value)
    return None if missing else out


def unquote(v):
    v = str(v)
    return v[1:-1].replace("''", "'") if len(v) >= 2 and v[0] == v[-1] == "'" else v


# ------------------------------------------------------------------------------------------- expansion

def _groups(statements):
    """[(exec statement, [the DD statements after it])] in order."""
    out = []
    for s in statements:
        if s.get("kind") == "exec":
            out.append((s, []))
        elif s.get("kind") == "dd" and out:
            out[-1][1].append(s)
    return out


def _called(s):
    """The procedure an EXEC calls (PROC= or a positional name), or None (an EXEC PGM=)."""
    ops = s.get("operands") or {}
    if "PGM" in ops:
        return None
    if "PROC" in ops:
        return ops["PROC"]
    pos = [p for p in s.get("positional") or [] if "=" not in p]
    return pos[0] if pos else None


def expand(statements, procs, symbols=None, prefix="", overrides=None, evidence=(), used=None, depth=0):
    """The program steps of a job or procedure, its procedures expanded: [{name (the step names from the job's,
    joined by '.'), pgm (None: the procedure could not be expanded), why, dds {ddname: [statements]}, dd_evidence
    {ddname: the evidence of the statement that overrode it}, symbols, evidence}]. `procs` is the model's
    definitions.proc; `used` collects the procedures expanded, in order."""
    symbols, overrides = dict(symbols or {}), overrides or {}
    used = used if used is not None else []
    steps = []
    for ex, dds in _groups(statements):
        name = ex.get("name") or f"#{ex.get('line')}"
        proc = _called(ex)
        if proc is None:
            own = {}
            last = None
            for d in dds:
                if d.get("step"):
                    continue
                if d.get("name"):
                    last = d["name"]
                    own[last] = [d]
                elif last:
                    own[last].append(d)          # a concatenation: the DD with no name after a named one
            cited = {}
            for dd, (d, ev) in (overrides.get(name) or {}).items():
                own[dd], cited[dd] = [d], ev
            steps.append({"name": prefix + name, "pgm": (ex.get("operands") or {}).get("PGM"), "why": None,
                          "dds": own, "dd_evidence": cited, "symbols": symbols, "evidence": list(evidence),
                          "exec": ex})
            continue
        d = procs.get(proc)
        if d is None or depth > 8:
            steps.append({"name": prefix + name, "pgm": None, "dds": {}, "dd_evidence": {}, "symbols": symbols,
                          "why": f"procedure {proc} is not in the model" if d is None else
                                 f"procedure {proc} calls procedures too deep", "evidence": list(evidence),
                          "exec": ex})
            continue
        if proc not in used:
            used.append(proc)
        inner = {}
        for dd in dds:
            if dd.get("step") and dd.get("name"):
                inner.setdefault(dd["step"], {})[dd["name"]] = (dd, list(evidence))
        values = {}
        for s in d.get("statements") or []:
            if s.get("kind") == "proc":
                values.update({k: unquote(v) for k, v in (s.get("operands") or {}).items()})
        # the EXEC's values are written in the caller's terms: its symbols are the caller's (a procedure calling
        # another passes its own values down); one with no value there stays without a value (None), so a data
        # set name using it is a question, never a name made up
        values.update({k: substitute(unquote(v), symbols) for k, v in (ex.get("operands") or {}).items()
                       if k != "PROC"})
        steps += expand(d.get("statements") or [], procs, values, prefix + name + ".", inner,
                        d.get("evidence") or [], used, depth + 1)
    return steps


# ------------------------------------------------------------------------------------------- what a step runs

def step_run(step, programs):
    """(run, why or None): `program:<name>` for a program of the converted batch project, `utility:repro` /
    `utility:sort` for the runner's utilities, else `refused:<reason>`. `why` asks the review: a refusal, or a
    utility whose commands the model does not hold (a proposal)."""
    pgm = step["pgm"]
    if pgm is None:
        return f"refused:{step['why']}", f"the step cannot be expanded: {step['why']}"
    if programs is not None and pgm in programs:
        return f"program:{pgm}", None
    if pgm in SORT_PROGRAMS:
        return "utility:sort", None
    if pgm == IDCAMS:
        sysin = (step["dds"].get("SYSIN") or [None])[0]
        if sysin is not None and sysin.get("data") is not None:
            verbs = {line.split()[0].upper() for line in sysin["data"] if line.strip() and
                     not line.strip().startswith("/*")}
            if verbs and verbs <= IDCAMS_SUBSET:
                return "utility:repro", None
            other = ", ".join(sorted(verbs - IDCAMS_SUBSET)) or "no command"
            return f"refused:IDCAMS {other} is outside the runner's subset (REPRO)", \
                f"its SYSIN holds {other}, outside the runner's IDCAMS subset (REPRO)"
        where = _dsn(sysin, step["symbols"]) if sysin is not None else None
        return "utility:repro", (f"its IDCAMS commands are in the data set {where or 'its SYSIN names'}, which the "
                                 f"model does not hold: REPRO is proposed (the job runner refuses any other command "
                                 f"when it reads them)")
    if programs is None:
        return (f"refused:{pgm} is not in the converted batch project (none given)",
                f"no converted batch project was given (--batch-project), so the program {pgm} cannot run")
    return (f"refused:{pgm} is not in the converted batch project",
            f"the program {pgm} is not in the converted batch project's PROGRAMS")


def _dsn(dd, symbols):
    ops = dd.get("operands") or {}
    v = ops.get("DSN") or ops.get("DSNAME")
    if v is None:
        return None
    return substitute(unquote(v), symbols)


def datasets(steps):
    """[(dsn, [statements], why or None)] of the data sets the steps' DDs name, in order, once each: a DD with DSN=
    (symbols substituted; a relative generation `(+1)` binds its base); instream, SYSOUT, DUMMY / NULLFILE,
    temporary (`&&`) and program library DDs name none. A name with a symbol that has no value is kept as written,
    with why."""
    out = {}
    for st in steps:
        for ddname, ds in st["dds"].items():
            if ddname in LIBRARY_DDS:
                continue
            for d in ds:
                ops, pos = d.get("operands") or {}, d.get("positional") or []
                raw = ops.get("DSN") or ops.get("DSNAME")
                if raw is None or "SYSOUT" in ops or any(p in ("*", "DATA", "DUMMY") for p in pos):
                    continue
                raw = unquote(raw)
                if raw.upper() == "NULLFILE" or raw.startswith("&&"):
                    continue
                v = substitute(raw, st["symbols"])
                why = None if v is not None else f"the name {raw} has a symbol with no value"
                name = GENERATION.sub("", v if v is not None else raw)
                e = out.setdefault(name, ([], why, []))
                e[0].append(d)
                e[2].extend(st["dd_evidence"].get(ddname) or st["evidence"])
    return [(name, stmts, why, ev) for name, (stmts, why, ev) in out.items()]


# ------------------------------------------------------------------------------------------- the template

def _initial(f):
    """The bytes a field's VALUE gives (None: no VALUE): a literal, SPACES, ZEROS, LOW-VALUES, HIGH-VALUES."""
    init = f.get("initial")
    if not isinstance(init, str):
        return None
    if len(init) >= 2 and init[0] == init[-1] and init[0] in "'\"":
        return init[1:-1].replace(init[0] * 2, init[0])
    fill = {"SPACE": " ", "SPACES": " ", "ZERO": "0", "ZEROS": "0", "ZEROES": "0", "LOW-VALUE": "\x00",
            "LOW-VALUES": "\x00", "HIGH-VALUE": "\xff", "HIGH-VALUES": "\xff"}.get(init.upper())
    return fill * (f.get("length") or 1) if fill else None


def template_lines(ex, record, length):
    """The records the template record's VALUE clauses lay out, `length` bytes each (its leaves placed at their
    offsets, unset bytes blank: what the program fills at run time, e.g. dates, is blank here)."""
    base = (ex.fields.get(record) or {}).get("offset") or 0
    size = (ex.fields.get(record) or {}).get("length") or 0
    buf = [" "] * size
    for fid, f, _ in ex.leaves(record):
        v = _initial(f)
        if v is None or f.get("offset") is None:
            continue
        at = f["offset"] - base
        v = v[:f.get("length") or len(v)].ljust(f.get("length") or len(v))
        buf[at:at + len(v)] = list(v)
    text = "".join(buf)
    return [text[i:i + length] for i in range(0, len(text), length)]


def template_record(ex, program, field):
    """The record whose VALUE lines a program writes out through `field` (the WRITEQ's FROM area): the field moved
    into it is an element of a table (OCCURS) whose record REDEFINES another record holding the lines (or holds
    them itself). -> (record id, [the fields on the way]) or (None, [])."""
    for src in sorted(program.sources(field) - {field}):
        chain, f = [src], src
        while f in ex.fields:
            over = ex.fields[f].get("overlays")
            if over:
                return over, list(dict.fromkeys(chain + [f]))
            parent = ex.parent.get(f)
            if parent not in ex.fields:
                break
            f = parent
            chain.append(f)
        top = chain[-1]
        if any(_initial(x) is not None for _, x, _ in ex.leaves(top)):
            return top, chain
    return None, []


def job_card(ex, program, field):
    """The JOB statement a program writes first through `field` (a WRITEQ's FROM area), from the template record
    whose VALUE lines it moves there: (the line, its evidence), or None when there is no such template or its first
    line is no JOB statement."""
    record, _ = template_record(ex, program, field)
    if record is None:
        return None
    length = (ex.fields.get(field) or {}).get("length") or 80
    lines = template_lines(ex, record, length)
    first = lines[0].rstrip() if lines else ""
    if not JOB_CARD.match(first):
        return None
    base = (ex.fields.get(record) or {}).get("offset") or 0
    ev = [x for _, f, _ in ex.leaves(record) if f.get("offset") is not None and f["offset"] - base < length
          and _initial(f) is not None for x in f.get("evidence") or []]
    return first, ev
