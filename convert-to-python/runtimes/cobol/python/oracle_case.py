"""Runs a converted program on a recorded case of the original (case.json, in/, out/ as the oracle records them) and
compares: exit status, stdout, stderr and each output file byte for byte (indexed files in unloaded form). Each
file's DD resolves to a work path through DD_<dd>; the clock is frozen at the case's clock.

A request case (case.json `kind: cics`, written from the source or recorded) runs one task through the request
handlers' run (run_cics) and is compared with its `expect` (compare_cics): {"kind": "cics", "origin": "written" |
"recorded", "program", "source" (the program's source file), "transid", "request": {"commarea": hex, "aid",
"map_input": {field: text}, "termid" (optional: the terminal id, EIBTRMID)}, "clock": ISO date-time, "stores": {store
id: {"key": the field holding the record key, "before": [rows], "after": [rows]}}, "ts" (optional: the temporary
storage queues, {name: {"before": queue (left out: no such queue), "after": queue | null (no such queue; left out: as
before)}}, a queue being its items [hex] or {"items": [hex], "read": the item last retrieved, by any task (the
position READQ TS NEXT goes on from; 0 or left out: none before the run; after it, compared only when given)};
every queue after the run must be listed), "td" (optional: the transient data queues defined, with their
records before the run, {name: [hex]}; after it they are `expect.queues`), "expect": {"screen", "map_output" (only the
fields listed; null: not sent), "attributes" (likewise), "cursor", "message", "next", "commarea": hex, "abend",
"queues": {name: [hex]}}, "notes":
the source lines the case walks, "profile" (optional): a built-in profile's name ("zos", "aix": the whole platform
profile) or {"encoding", "collation"} over the application's}. Rows map the record's field names
(as the model names them, "ACCT-ID") to values: text, numbers as exact decimal strings."""
from __future__ import annotations

import contextlib
import datetime as _dt
import inspect
import io
import json
import tempfile
from pathlib import Path
from typing import NamedTuple

from . import clock as _clock
from . import console, env
from . import profiles as _profiles
from .cics import InMemoryTsQueues
from .cobol_file import Key, unloaded
from .program import exit_status


class Result(NamedTuple):
    rc: int
    stdout: bytes
    stderr: bytes
    files: dict


def records(data: bytes, length: int, form: str = "lines") -> list:
    """Text cut into records: "lines" (a CR before LF dropped, short lines padded with spaces) or "unloaded"
    (each record exactly `length` bytes then a LF)."""
    if form == "unloaded":
        return [data[i:i + length] for i in range(0, len(data) - length + 1, length + 1)]
    lines = data.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    out = []
    for ln in lines:
        ln = ln[:-1] if ln.endswith(b"\r") else ln
        if len(ln) > length:
            raise ValueError(f"a line of {len(ln)} bytes for records of {length}")
        out.append(ln.ljust(length, b" "))
    return out


def _input(case_dir: Path, f: dict) -> bytes:
    """The bytes of an input file as the program reads it: built from text (load_from) or copied as it is."""
    if not f.get("load_from"):
        return (case_dir / f["path"]).read_bytes()
    recs = records((case_dir / f["load_from"]).read_bytes(), f["record_length"], f.get("load_form", "lines"))
    lf = b"" if f.get("organization") == "sequential" else b"\n"
    return b"".join(r + lf for r in recs)


def run(case_dir, entry, profile: dict | None = None) -> Result:
    """Runs entry(parm) -> RETURN-CODE on the case in case_dir, in a fresh work folder. profile: the platform profile
    the program runs under (the batch launcher's PROFILE; None: the run's, profiles.current()). A case recorded under
    another TRUNC (case.json `trunc`, the option the oracle compiled it with) than the profile's numbers.trunc is
    refused: its binary results are not the application's."""
    case_dir = Path(case_dir)
    c = json.loads((case_dir / "case.json").read_text())
    trunc = (_profiles.resolve(profile) if profile is not None else _profiles.current())["numbers"]["trunc"]
    if c.get("trunc") is not None and c["trunc"] != trunc:
        from .cics import RuntimeRefusal
        raise RuntimeRefusal(f"{case_dir.name}: recorded under TRUNC {c['trunc']!r}, the platform profile says "
                             f"{trunc!r}: re-record the case with the profile's trunc")
    work = Path(tempfile.mkdtemp(prefix="oracle-case"))
    values = {}
    for f in c.get("files") or []:
        p = work / f["dd"]
        values["DD_" + f["dd"]] = str(p)
        if f.get("role", "in") == "out":
            p.unlink(missing_ok=True)
            continue
        p.write_bytes(_input(case_dir, f))
    if c.get("clock"):
        values["RUNTIME_CLOCK"] = c["clock"]
    values.update({k: str(v) for k, v in (c.get("env") or {}).items()})
    out, err = io.BytesIO(), io.BytesIO()
    env.clear()
    env.override(values)
    console.streams(out, err)
    try:
        rc = entry(c.get("parm") or "")
    finally:
        console.reset()
        env.clear()
    got = {}
    for f in c.get("files") or []:
        if f.get("role", "in") == "in":
            continue
        p = work / f["dd"]
        if p.exists():
            got[f["dd"]] = (unloaded(p, f["record_length"], Key(f["key"][0], f["key"][1]))
                            if f.get("organization") == "indexed" else p.read_bytes())
    return Result(exit_status(rc), out.getvalue(), err.getvalue(), got)


def _diff(diffs: list, name: str, expected: Path, got: bytes) -> None:
    if not expected.exists():
        diffs.append(f"expected {name} missing")
        return
    want = expected.read_bytes()
    if want == got:
        return
    i = next((k for k in range(min(len(want), len(got))) if want[k] != got[k]), min(len(want), len(got)))
    line = want[:i].count(b"\n") + 1
    w = want[max(0, i - 20):i + 40].decode("latin-1").replace("\n", "\\n")
    g = got[max(0, i - 20):i + 40].decode("latin-1").replace("\n", "\\n") if i < len(got) else "<end>"
    diffs.append(f"{name}: differs at byte {i} (line {line}, {len(want)} bytes expected, {len(got)} got): "
                 f"expected …{w}… got …{g}…")


def compare(case_dir, r: Result) -> list:
    """The differences from the recorded run (empty when identical)."""
    case_dir = Path(case_dir)
    out, diffs = case_dir / "out", []
    rc = out / "rc"
    if not rc.exists():
        diffs.append("expected rc missing")
    elif int(rc.read_text().strip()) != r.rc:
        diffs.append(f"rc: expected {rc.read_text().strip()}, got {r.rc}")
    _diff(diffs, "stdout", out / "stdout", r.stdout)
    _diff(diffs, "stderr", out / "stderr", r.stderr)
    for f in json.loads((case_dir / "case.json").read_text()).get("files") or []:
        if f.get("role", "in") == "in":
            continue
        got = r.files.get(f["dd"])
        if got is None:
            diffs.append(f"{f['dd']}: not written")
        else:
            _diff(diffs, f["dd"], out / f["dd"], got)
    return diffs


# --------------------------------------------------------------------------- request (CICS) cases

CICS_KEYS = {"kind", "origin", "program", "source", "transid", "request", "clock", "stores", "expect", "notes",
             "profile", "ts", "td"}
EXPECT_KEYS = {"screen", "map_output", "attributes", "cursor", "message", "next", "commarea", "abend", "queues"}
ORIGINS = ("written", "recorded")
# The default platform profile: z/OS (text in code page 037, keys in EBCDIC order). The handlers' PROFILE or a case's
# `profile` says otherwise for another platform (an ASCII one: "aix", or {"encoding": "latin-1", "collation": None}).
ZOS = {"encoding": "cp037", "collation": "cp037"}


def case_profile(profile: dict | None, case: dict | str | None) -> dict:
    """The whole platform profile a request case runs under: the case's built-in profile when it names one, else the
    application's (profile: the handlers' PROFILE; default zos; one with only encoding and collation, from handlers
    generated before schema 0.7, is read over zos) with the case's {encoding, collation} over it."""
    if isinstance(case, str):
        return _profiles.builtin(case)
    base = _profiles.builtin("zos")
    base.update(profile or {})
    base.update(case or {})
    return base


class CicsRun(NamedTuple):
    """A request case run: the task's Result (cics.Result), each store's records after it ({key: record bytes}),
    and the record types of the stores (rows.Record), to read the rows back."""
    result: object
    stores: dict
    records: dict


def _hex(problems, where, v) -> None:
    if not isinstance(v, str):
        problems.append(f"{where}: a hex string (\"\" for none)")
        return
    try:
        bytes.fromhex(v)
    except ValueError:
        problems.append(f"{where}: not hex: {v[:40]!r}")


def _ts_queue(q):
    """(items, read) of a case's TS queue: [hex], or {"items": [hex], "read": n}; (None, None) for neither."""
    if isinstance(q, list):
        return q, None
    if isinstance(q, dict) and isinstance(q.get("items"), list) and set(q) <= {"items", "read"}:
        return q["items"], q.get("read")
    return None, None


def check_cics(c: dict) -> list:
    """The problems of a request case's shape (empty when it can run): its keys, the request, stores and expect."""
    probs = []
    if not isinstance(c, dict):
        return ["case.json: an object"]
    probs += [f"unknown key {k!r} (keys: {', '.join(sorted(CICS_KEYS))})" for k in sorted(set(c) - CICS_KEYS)]
    if c.get("kind") != "cics":
        probs.append("kind: \"cics\"")
    if c.get("origin") not in ORIGINS:
        probs.append(f"origin: one of {', '.join(ORIGINS)}")
    for k in ("program", "source", "notes"):
        if not isinstance(c.get(k), str) or not c.get(k):
            probs.append(f"{k}: a non-empty string")
    if not isinstance(c.get("transid", ""), str) or len(c.get("transid", "")) > 4:
        probs.append("transid: at most 4 characters")
    req = c.get("request")
    if not isinstance(req, dict):
        probs.append("request: an object {commarea, aid, map_input}")
        req = {}
    _hex(probs, "request.commarea", req.get("commarea", ""))
    if not isinstance(req.get("aid"), str):
        probs.append("request.aid: the attention key (ENTER, PF3, CLEAR, ...)")
    if not isinstance(req.get("termid", ""), str) or len(req.get("termid", "")) > 4:
        probs.append("request.termid: at most 4 characters")
    mi = req.get("map_input", {})
    if not isinstance(mi, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in mi.items()):
        probs.append("request.map_input: {field: text}")
    if c.get("clock") is not None:
        try:
            _dt.datetime.fromisoformat(c["clock"])
        except (TypeError, ValueError):
            probs.append("clock: an ISO date and time")
    for sid, s in (c.get("stores") or {}).items():
        if not isinstance(s, dict) or set(s) - {"key", "before", "after"}:
            probs.append(f"stores.{sid}: {{key, before: [rows], after: [rows]}}")
            continue
        rows = list(s.get("before") or []) + list(s.get("after") or [])
        if not all(isinstance(r, dict) for r in rows):
            probs.append(f"stores.{sid}: rows are objects {{field: value}}")
        elif rows and not all(s.get("key") in r for r in rows):
            probs.append(f"stores.{sid}: key: the field each row holds the record key in")
    ts = c.get("ts") or {}
    for q, s in (ts.items() if isinstance(ts, dict) else [("", None)]):
        if not isinstance(s, dict) or set(s) - {"before", "after"}:
            probs.append(f"ts.{q}: {{before: queue, after: queue | null}}")
            continue
        for k in ("before", "after"):
            if s.get(k) is None:
                continue
            items, read = _ts_queue(s[k])
            if items is None:
                probs.append(f"ts.{q}.{k}: [hex] or {{items: [hex], read: n}}")
                continue
            for n, x in enumerate(items):
                _hex(probs, f"ts.{q}.{k}[{n}]", x)
            if read is not None and not (isinstance(read, int) and not isinstance(read, bool)
                                         and 0 <= read <= len(items)):
                probs.append(f"ts.{q}.{k}.read: an item number of the queue (0 to {len(items)})")
    td = c.get("td") or {}
    for q, items in (td.items() if isinstance(td, dict) else [("", None)]):
        if not isinstance(items, list):
            probs.append(f"td.{q}: [hex]")
            continue
        for n, x in enumerate(items):
            _hex(probs, f"td.{q}[{n}]", x)
    exp = c.get("expect")
    if not isinstance(exp, dict):
        probs.append("expect: an object")
        exp = {}
    probs += [f"expect: unknown key {k!r} (keys: {', '.join(sorted(EXPECT_KEYS))})" for k in sorted(set(exp) - EXPECT_KEYS)]
    if exp.get("commarea") is not None:
        _hex(probs, "expect.commarea", exp["commarea"])
    for k in ("map_output", "attributes"):
        v = exp.get(k, {})
        if not isinstance(v, dict) or (k == "attributes" and not all(x is None or isinstance(x, dict)
                                                                      for x in v.values())):
            probs.append(f"expect.{k}: {{field: " + ("text | null}" if k == "map_output" else
                                                      "{attr, color} | null}"))
    if not isinstance(exp.get("queues", {}), dict):
        probs.append("expect.queues: {queue: [hex]}")
    for q, items in (exp.get("queues") or {}).items():
        for n, x in enumerate(items if isinstance(items, list) else [None]):
            _hex(probs, f"expect.queues.{q}[{n}]", x)
    prof = c.get("profile") or {}
    if isinstance(prof, str):
        if prof not in _profiles.DATA["profiles"]:
            probs.append(f"profile: a built-in profile ({', '.join(_profiles.DATA['profiles'])}) or "
                         f"{{encoding, collation}}")
    elif not isinstance(prof, dict) or set(prof) - {"encoding", "collation"}:
        probs.append("profile: a built-in profile name or {encoding, collation}")
    return probs


def _case(case_dir) -> dict:
    return json.loads((Path(case_dir) / "case.json").read_text(encoding="utf-8"))


class _Stores(dict):
    """The case's stores; a store the case does not list is created empty when the program needs it."""

    def __init__(self, new):
        super().__init__()
        self._new = new

    def __missing__(self, sid):
        self[sid] = s = self._new()
        return s


def run_cics(case_dir, run, records: dict, new_store, profile: dict | None = None) -> CicsRun:
    """Runs the request case in case_dir: its stores' `before` rows loaded into new_store(collation=...) stores (keys
    and records as bytes, through records: store id -> rows.Record), then run(program, commarea=, aid=, map_input=,
    stores=, transid=, clock=, encoding=) (the handlers' run), the runtime clock frozen at the case's clock for the
    run (as the batch runner freezes it), and profile= the whole platform profile when run takes it; termid=, ts= (an
    InMemoryTsQueues holding the case's `ts` before) and td= (the case's `td`) when the case gives them (run must
    take them). profile: the application's platform profile (the handlers' PROFILE; default z/OS); the case's
    `profile` decides over it (case_profile)."""
    c = _case(case_dir)
    probs = check_cics(c)
    if probs:
        raise ValueError(f"{case_dir}: " + "; ".join(probs))
    prof = case_profile(profile, c.get("profile"))
    stores = _Stores(lambda: new_store(collation=prof["collation"]))
    for sid, s in (c.get("stores") or {}).items():
        st = stores[sid]
        for row in s.get("before") or []:
            rec = _record(records, sid)
            st.put(rec.key(row, s["key"]), rec.to_bytes(row))
    req = c["request"]
    when = _dt.datetime.fromisoformat(c["clock"]) if c.get("clock") else None
    params = inspect.signature(run).parameters
    more = {"profile": prof} if "profile" in params else {}
    if req.get("termid"):
        more["termid"] = req["termid"]
    if c.get("ts") is not None:
        before = {q: _ts_queue(s["before"]) for q, s in c["ts"].items() if s.get("before") is not None}
        more["ts"] = InMemoryTsQueues({q: [bytes.fromhex(x) for x in items] for q, (items, _r) in before.items()},
                                      read={q: r for q, (_i, r) in before.items() if r})
    if c.get("td") is not None:
        more["td"] = {q: [bytes.fromhex(x) for x in items] for q, items in c["td"].items()}
    missing = sorted(set(more) - set(params))
    if missing:
        raise ValueError(f"{case_dir}: the case gives {', '.join(missing)}; the handlers' run does not take it "
                         f"(regenerate them)")
    with _clock.frozen(when) if when else contextlib.nullcontext():     # FUNCTION CURRENT-DATE, ACCEPT FROM DATE/TIME too
        result = run(c["program"], commarea=bytes.fromhex(req.get("commarea") or ""), aid=req["aid"],
                     map_input=dict(req.get("map_input") or {}), stores=stores, transid=c.get("transid") or "",
                     clock=(lambda: when) if when else None, encoding=prof["encoding"], **more)
    return CicsRun(result, {sid: dict(s.records) for sid, s in stores.items()}, records)


def _record(records: dict, sid: str):
    try:
        return records[sid]
    except KeyError:
        raise ValueError(f"{sid}: no record type for its rows (the model gives the store no record)") from None


def _text(v):
    return v.rstrip(" ") if isinstance(v, str) else v


def compare_cics(case_dir, r: CicsRun) -> list:
    """The differences from the case's `expect` (empty when equal). Only the keys `expect` lists are compared (an
    abend always is: none expected when not listed); map_output and attributes compare only the fields listed (null:
    not sent), text without its trailing spaces; each listed store's records after the run against its `after` rows
    (its `before` rows when it has none): the same keys, and the fields each row lists; a store the case does not
    list must stay empty."""
    c, res, diffs = _case(case_dir), r.result, []
    exp = c.get("expect") or {}

    def same(name, want, got):
        if want != got:
            diffs.append(f"{name}: expected {want!r}, got {got!r}")
    for k in ("screen", "cursor", "next"):
        if k in exp:
            same(k, exp[k], getattr(res, k))
    same("abend", exp.get("abend"), res.abend)
    if "message" in exp:
        same("message", _text(exp["message"]), _text(res.message))
    if "commarea" in exp:
        want = bytes.fromhex(exp["commarea"] or "")
        if want != res.commarea:
            i = next((n for n in range(min(len(want), len(res.commarea))) if want[n] != res.commarea[n]),
                     min(len(want), len(res.commarea)))
            diffs.append(f"commarea: differs at byte {i} ({len(want)} bytes expected, {len(res.commarea)} got): "
                         f"expected {want[i:i + 16].hex().upper()}… got {res.commarea[i:i + 16].hex().upper()}…")
    for f, want in (exp.get("map_output") or {}).items():
        got = res.map_output.get(f)
        if want is None:
            if got is not None:
                diffs.append(f"map_output.{f}: expected not sent, got {got!r}")
        elif got is None:
            diffs.append(f"map_output.{f}: expected {want!r}, not sent")
        else:
            same(f"map_output.{f}", _text(want), _text(got))
    for f, want in (exp.get("attributes") or {}).items():
        got = res.attributes.get(f) or {}
        if want is None:
            if got:
                diffs.append(f"attributes.{f}: expected not sent, got {got!r}")
            continue
        for k, v in want.items():
            same(f"attributes.{f}.{k}", v.upper() if isinstance(v, str) else v, got.get(k))
    if c.get("ts") is not None:
        want, reads = {}, {}
        for q, s in c["ts"].items():
            queue = s["after"] if "after" in s else s.get("before")
            if queue is not None:
                items, read = _ts_queue(queue)
                want[q] = [x.upper() for x in items]
                if "after" in s and read is not None:
                    reads[q] = read             # the position after the run: compared only when the case gives it
        got = res.ts
        if got is None:
            diffs.append("ts: the run's queue store gives no snapshot")
        else:
            same("ts", want, {q: [x.hex().upper() for x in g["items"]] for q, g in got.items()})
            for q, read in reads.items():
                if q in got:
                    same(f"ts.{q}.read", read, got[q]["read"])
    if "queues" in exp:
        same("queues", {q: [x.upper() for x in items] for q, items in exp["queues"].items()},
             {q: [x.hex().upper() for x in items] for q, items in res.queues.items()})
    listed = c.get("stores") or {}
    for sid, s in listed.items():
        rows = s["after"] if "after" in s else s.get("before") or []
        got = r.stores.get(sid) or {}
        rec = _record(r.records, sid) if rows or got else None
        want = {rec.key(row, s["key"]): row for row in rows}
        for k in sorted(set(got) - set(want)):
            diffs.append(f"{sid}: record {k.decode('latin-1')!r} not expected after the run")
        for k, row in want.items():
            if k not in got:
                diffs.append(f"{sid}: record {k.decode('latin-1')!r} missing after the run")
                continue
            for name, v in row.items():
                if not rec.same(got[k], name, v):
                    diffs.append(f"{sid}: record {k.decode('latin-1')!r} {name}: expected {v!r}, got "
                                 f"{_text(rec.value(got[k], name))!r}")
    for sid, got in r.stores.items():
        if sid not in listed and got:
            diffs.append(f"{sid}: {len(got)} record(s) written; the case lists no such store")
    return diffs
