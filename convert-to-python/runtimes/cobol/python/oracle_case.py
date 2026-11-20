"""Runs a converted program on a recorded case of the original (case.json, in/, out/ as the oracle records them) and
compares: exit status, stdout, stderr and each output file byte for byte (indexed files in unloaded form). Each
file's DD resolves to a work path through DD_<dd>; the clock is frozen at the case's clock."""
from __future__ import annotations

import io
import json
import tempfile
from pathlib import Path
from typing import NamedTuple

from . import console, env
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


def run(case_dir, entry) -> Result:
    """Runs entry(parm) -> RETURN-CODE on the case in case_dir, in a fresh work folder."""
    case_dir = Path(case_dir)
    c = json.loads((case_dir / "case.json").read_text())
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
