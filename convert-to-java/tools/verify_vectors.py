"""verify_vectors.py — check the runtime test vectors against GnuCOBOL (a developer tool; needs `cobc`).

  python tools/verify_vectors.py [--fix] [files...]   (default: runtimes/cobol/vectors/*.json)

Each vector file becomes one COBOL program (cobc -x -free -std=ibm -fsign=EBCDIC, as the oracle compiles), one
section per vector; the program prints what GnuCOBOL computes and this tool compares it with the vector. GnuCOBOL
is the authority: --fix rewrites the expected values with GnuCOBOL's (review the diff before committing).
A vector with "numbers" ({"sign", "trunc", "comp5", "binary_size"}: a platform profile's number storage) is compiled
in GnuCOBOL's matching mode instead, from the oracle's one table of them (ORACLE_ROOT/gnucobol_modes.json, default
codemap-java's oracle folder): a value GnuCOBOL has no mode for (trunc opt, comp5 big) is refused, and comp5
"little" needs a little-endian host (GnuCOBOL stores COMP-5 in the host's order).
Exit 0 all agree · 1 differences · 2 cobc missing or a program does not compile.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_files as vf  # noqa: E402
import verify_strings as vs  # noqa: E402

HERE = Path(__file__).resolve().parent
VECTORS = HERE.parent / "runtimes" / "cobol" / "vectors"
MARK = b"\x01"
ORACLE = ["-std=ibm", "-fsign=EBCDIC"]
ORACLE_ROOT = Path(os.environ.get("ORACLE_ROOT", "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle"))


def modes() -> dict:
    """The oracle's table of GnuCOBOL options per number storage mode (gnucobol_modes.json)."""
    f = ORACLE_ROOT / "gnucobol_modes.json"
    if not f.is_file():
        raise SystemExit(f"{f} not found: set ORACLE_ROOT to codemap-java's oracle folder")
    return json.loads(f.read_text(encoding="utf-8"))


def flags(v) -> list:
    """GnuCOBOL's options for a vector: the oracle's, or the mode of its "numbers" (sign first: it gives -std)."""
    n = v.get("numbers")
    if not n:
        return ORACLE
    m, out = modes(), []
    for key in ("sign", "trunc", "binary_size", "comp5"):
        f = m[key][n[key]]
        if f is None:
            raise SystemExit(f"{key} {n[key]!r}: GnuCOBOL has no matching mode (no vector can be generated)")
        out += f
    if n["comp5"] != sys.byteorder:
        raise SystemExit(f"comp5 {n['comp5']!r}: GnuCOBOL stores COMP-5 in this host's order ({sys.byteorder})")
    return out


def size(pic: str) -> int:
    """Bytes of an elementary item, for the PICTURE strings the vectors use."""
    p = pic.upper().replace("PIC ", "", 1)
    usage = re.search(r"\b(COMP-3|COMP-4|COMP-5|COMP|BINARY|PACKED-DECIMAL)\b", p)
    body = re.sub(r"\b(COMP-3|COMP-4|COMP-5|COMP|BINARY|PACKED-DECIMAL|JUSTIFIED RIGHT|JUST RIGHT)\b", "", p).strip()
    body = re.sub(r"(.)\((\d+)\)", lambda m: m.group(1) * int(m.group(2)), body.split()[0])
    digits = sum(body.count(c) for c in "9")
    if usage and usage.group(1) in ("COMP-3", "PACKED-DECIMAL"):
        return digits // 2 + 1
    if usage:
        return 2 if digits <= 4 else 4 if digits <= 9 else 8
    n = len(body.replace("S", "").replace("V", ""))
    return n + body.count("CR") * 0 + body.count("DB") * 0


def lit(v: str) -> str:
    return v if not v.startswith(".") else "0" + v


def program(vectors) -> tuple:
    ws, proc = [], []
    for i, v in enumerate(vectors):
        n = f"{i:03d}"
        if v["op"] in ("set", "store", "format"):
            ws += [f"01 G{n}.", f"   05 T{n} {v['pic']}."]
            if v["op"] == "store":
                ws += [f"01 U{n} {v['pic']}.", f"01 E{n} PIC X VALUE 'N'.", f"01 D{n} PIC -(19)9.9(9)."]
                r = " ROUNDED" if v["rounded"] else ""
                proc += [f"COMPUTE T{n}{r} = {lit(v['value'])}",
                         f"COMPUTE U{n}{r} = {lit(v['value'])} ON SIZE ERROR MOVE 'Y' TO E{n} END-COMPUTE",
                         f"MOVE T{n} TO D{n}", f"DISPLAY X'01' D{n} X'01' E{n}"]
            else:
                proc += [f"MOVE {lit(v['value'])} TO T{n}", f"DISPLAY X'01' G{n} X'01'"]
        elif v["op"] == "get":
            k = len(v["hex"]) // 2
            ws += [f"01 S{n}X PIC X({k}) VALUE X'{v['hex']}'.", f"01 S{n} REDEFINES S{n}X {v['pic']}.",
                   f"01 D{n} PIC -(19)9.9(9)."]
            proc += [f"MOVE S{n} TO D{n}", f"DISPLAY X'01' D{n} X'01'"]
        elif v["op"] == "display":
            k = len(v["hex"]) // 2
            ws += [f"01 S{n}X PIC X({k}) VALUE X'{v['hex']}'.", f"01 S{n} REDEFINES S{n}X {v['pic']}."]
            proc += [f"DISPLAY X'01' S{n} X'01'"]
        elif v["op"] == "move":
            k = len(v["from_hex"]) // 2
            ws += [f"01 S{n}X PIC X({k}) VALUE X'{v['from_hex']}'.", f"01 S{n} REDEFINES S{n}X {v['from_pic']}.",
                   f"01 G{n}.", f"   05 T{n} {v['to_pic']}."]
            proc += [f"MOVE S{n} TO T{n}", f"DISPLAY X'01' G{n} X'01'"]
        else:
            raise SystemExit(f"unknown op {v['op']}")
    src = ["IDENTIFICATION DIVISION.", "PROGRAM-ID. VECTORS.", "DATA DIVISION.", "WORKING-STORAGE SECTION.",
           *ws, "PROCEDURE DIVISION.", *proc, "STOP RUN."]
    return "\n".join(src) + "\n"


def actual(vectors, out: bytes) -> list:
    """GnuCOBOL's value per vector, in the vector's own terms."""
    res, pos = [], 0
    for v in vectors:
        assert out[pos:pos + 1] == MARK, f"output out of step at {pos}: {out[pos:pos + 40]!r}"
        pos += 1
        if v["op"] == "display":
            end = out.index(MARK, pos)
            res.append({"text": out[pos:end].decode("latin-1")})
            pos = end + 1
        elif v["op"] == "get":
            end = out.index(MARK, pos)
            txt = out[pos:end].decode("ascii").strip()
            pos = end + 1
            from decimal import Decimal
            res.append({"value": str(Decimal(txt).normalize()) if Decimal(txt) != 0 else "0"})
        else:
            n = size(v["pic"] if v["op"] != "move" else v["to_pic"])
            raw = out[pos:pos + n]
            pos += n + 1
            if v["op"] == "store":
                pos -= n + 1
                end = out.index(MARK, pos)
                from decimal import Decimal
                val = Decimal(out[pos:end].decode("ascii").strip())
                flag = out[end + 1:end + 2].decode()
                pos = end + 2
                res.append({"result": str(val.normalize()) if val != 0 else "0", "size_error": flag == "Y"})
            elif v["op"] == "format":
                res.append({"text": raw.decode("latin-1")})
            else:
                res.append({"hex": raw.hex().upper()})
        assert out[pos:pos + 1] == b"\n", f"expected end of line at {pos}: {out[pos:pos + 20]!r}"
        pos += 1
    return res


def compare(v, a) -> list:
    from decimal import Decimal
    if v["op"] == "get":
        return [] if Decimal(v["value"]) == Decimal(a["value"]) else [("value", a["value"])]
    if v["op"] == "store":
        diffs = [] if v["size_error"] == a["size_error"] else [("size_error", a["size_error"])]
        return diffs + ([] if v["result"] != "?" and Decimal(v["result"]) == Decimal(a["result"]) else [("result", a["result"])])
    key = "text" if v["op"] in ("format", "display") else "hex"
    return [] if v[key] == a[key] else [(key, a[key])]


def report(f, vectors, got_all, kind, fix, bad):
    """Prints each difference from GnuCOBOL; with fix, rewrites the file with GnuCOBOL's values."""
    changed = False
    for v, got in zip(vectors, got_all):
        diffs = compare(v, got) if kind == "items" else [(k, val) for k, val in got.items() if v.get(k) != val]
        for key, val in diffs:
            bad += 1
            print(f"{f.name}: {json.dumps(v)}\n    GnuCOBOL {key} = {val!r}")
            if fix:
                v[key] = val
                changed = True
    if changed:
        f.write_text("[\n" + ",\n".join(" " + json.dumps(v) for v in vectors) + "\n]\n")
    return bad, changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--fix", action="store_true")
    a = ap.parse_args(argv)
    cobc = shutil.which("cobc")
    if not cobc:
        print("cobc not found")
        return 2
    bad = 0
    for f in [Path(x) for x in a.files] or sorted(VECTORS.glob("*.json")):
        vectors = json.loads(f.read_text())
        kind = ("files" if "org" in vectors[0] else "sort" if "keys" in vectors[0] else "clock" if "clock" in vectors[0]
                else "strings" if vectors[0].get("op") in vs.OPS else "items")
        if kind == "items" and any("numbers" in v for v in vectors):
            got_all = [None] * len(vectors)
            for mode in sorted({json.dumps(v.get("numbers")) for v in vectors}):
                idx = [i for i, v in enumerate(vectors) if json.dumps(v.get("numbers")) == mode]
                part = [vectors[i] for i in idx]
                with tempfile.TemporaryDirectory() as d:
                    wd = Path(d)
                    (wd / "v.cbl").write_text(program(part))
                    c = subprocess.run([cobc, "-x", "-free", *flags(part[0]), "-o", str(wd / "v"), str(wd / "v.cbl")],
                                       capture_output=True, text=True)
                    if c.returncode:
                        print(f"{f.name} ({mode}): does not compile\n{c.stderr}")
                        return 2
                    env = {k: v for k, v in os.environ.items() if not k.startswith(("COB_", "DD_"))}
                    out = subprocess.run([str(wd / "v")], capture_output=True, cwd=wd, env=env).stdout
                for i, got in zip(idx, actual(part, out)):
                    got_all[i] = got
            bad, changed = report(f, vectors, got_all, kind, a.fix, bad)
            continue
        with tempfile.TemporaryDirectory() as d:
            wd = Path(d)
            src = wd / "v.cbl"
            src.write_text({"files": vf.files_program, "sort": vf.sort_program, "items": program,
                            "strings": vs.program, "clock": lambda _: vs.clock_program()}[kind](vectors))
            c = subprocess.run([cobc, "-x", "-free", *ORACLE, "-o", str(wd / "v"), str(src)],
                               capture_output=True, text=True)
            if c.returncode:
                print(f"{f.name}: does not compile\n{c.stderr}")
                return 2
            if kind == "sort":
                vf.sort_inputs(vectors, wd)
            env = {k: v for k, v in os.environ.items() if not k.startswith(("COB_", "DD_"))}
            if kind == "clock":
                got_all = [vs.clock_actual(subprocess.run([str(wd / "v")], capture_output=True, cwd=wd,
                                                          env=dict(env, COB_CURRENT_DATE=v["clock"] + ".00+0000")).stdout)
                           for v in vectors]
            else:
                out = subprocess.run([str(wd / "v")], capture_output=True, cwd=wd, env=env).stdout
                got_all = (vf.files_actual(vectors, out, wd) if kind == "files" else
                           vf.sort_actual(vectors, wd) if kind == "sort" else
                           vs.actual(vectors, out) if kind == "strings" else actual(vectors, out))
        bad, changed = report(f, vectors, got_all, kind, a.fix, bad)
    print("all vectors agree with GnuCOBOL" if not bad else f"{bad} difference(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
