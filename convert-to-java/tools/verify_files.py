"""File and SORT scenarios for verify_vectors.py: one GnuCOBOL program per vector file."""
import json

ORG = {"sequential": "SEQUENTIAL", "line": "LINE SEQUENTIAL", "relative": "RELATIVE", "indexed": "INDEXED"}
READS = {"read", "read-next", "read-prev", "read-key", "read-alt", "read-at"}


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def layout(v):
    """Record fields cut at the key boundaries: [(name, offset, length)]."""
    n = v["record"]
    cuts = {0, n}
    for off, ln, *_ in [v["key"]] if v.get("key") else []:
        cuts |= {off, off + ln}
    for off, ln, *_ in v.get("alt") or []:
        cuts |= {off, off + ln}
    c = sorted(cuts)
    return [(f"P{i}", a, b - a) for i, (a, b) in enumerate(zip(c, c[1:]))]


def field(v, i, off, ln):
    return next(f"{name}-{i:03d}" for name, a, b in layout(v) if a == off and b == ln)


def files_program(vectors) -> str:
    sel, fd, ws, proc = [], [], [], []
    for i, v in enumerate(vectors):
        n = f"{i:03d}"
        org = v["org"]
        access = "SEQUENTIAL" if org in ("sequential", "line") else "DYNAMIC"
        s = [f"SELECT F{n} ASSIGN TO {q('F' + n + '.DAT')}", f"ORGANIZATION IS {ORG[org]}", f"ACCESS MODE IS {access}"]
        if org == "indexed":
            s.append(f"RECORD KEY IS {field(v, i, *v['key'])}")
            for off, ln, dup in v.get("alt") or []:
                s.append(f"ALTERNATE RECORD KEY IS {field(v, i, off, ln)}" + (" WITH DUPLICATES" if dup else ""))
        if org == "relative":
            s.append(f"RELATIVE KEY IS RK{n}")
            ws.append(f"01 RK{n} PIC 9(4).")
        s.append(f"FILE STATUS IS S{n}.")
        sel.append(" ".join(s))
        if v.get("variable"):
            fd.append(f"FD F{n} RECORD VARYING FROM 1 TO {v['record']} CHARACTERS DEPENDING ON L{n}.")
            ws.append(f"01 L{n} PIC 9(4) COMP.")
        else:
            fd.append(f"FD F{n}.")
        fd += [f"01 R{n}."] + [f"   05 {name}-{n} PIC X({ln})." for name, _, ln in layout(v)]
        ws.append(f"01 S{n} PIC XX.")
        for st in v["steps"]:
            op = st[0]
            if op == "open":
                proc.append(f"OPEN {st[1].upper()} F{n}")
            elif op == "close":
                proc.append(f"CLOSE F{n}")
            elif op == "write-len":
                proc += [f"MOVE {st[1]} TO L{n}", f"MOVE {q(st[2])} TO R{n}", f"WRITE R{n}"]
            elif op == "write":
                proc += [f"MOVE {q(st[1])} TO R{n}", f"WRITE R{n}"]
            elif op == "rewrite":
                proc += [f"MOVE {q(st[1])} TO R{n}", f"REWRITE R{n}"]
            elif op == "delete":
                proc += [f"MOVE {q(st[1])} TO {field(v, i, *v['key'])}", f"DELETE F{n} RECORD"]
            elif op == "read":
                proc.append(f"READ F{n}")
            elif op == "read-next":
                proc.append(f"READ F{n} NEXT")
            elif op == "read-prev":
                proc.append(f"READ F{n} PREVIOUS")
            elif op == "read-key":
                k = field(v, i, *v["key"])
                proc += [f"MOVE {q(st[1])} TO {k}", f"READ F{n} KEY IS {k}"]
            elif op == "read-alt":
                off, ln, _ = v["alt"][st[1]]
                k = field(v, i, off, ln)
                proc += [f"MOVE {q(st[2])} TO {k}", f"READ F{n} KEY IS {k}"]
            elif op == "start":
                k = field(v, i, *v["key"])
                rel = {">=": "NOT LESS THAN", ">": "GREATER THAN", "=": "EQUAL TO"}[st[1]]
                proc += [f"MOVE {q(st[2])} TO {k}", f"START F{n} KEY IS {rel} {k}"]
            elif op == "write-at":
                proc += [f"MOVE {st[1]} TO RK{n}", f"MOVE {q(st[2])} TO R{n}", f"WRITE R{n}"]
            elif op == "read-at":
                proc += [f"MOVE {st[1]} TO RK{n}", f"READ F{n}"]
            else:
                raise SystemExit(f"unknown step {st}")
            if op in READS:
                proc.append(f"DISPLAY X'01' S{n} X'01' R{n} X'01'")
            else:
                proc.append(f"DISPLAY X'01' S{n}")
    return "\n".join(["IDENTIFICATION DIVISION.", "PROGRAM-ID. FILES.", "ENVIRONMENT DIVISION.",
                      "INPUT-OUTPUT SECTION.", "FILE-CONTROL.", *sel, "DATA DIVISION.", "FILE SECTION.", *fd,
                      "WORKING-STORAGE SECTION.", *ws, "PROCEDURE DIVISION.", *proc, "STOP RUN."]) + "\n"


def files_actual(vectors, out: bytes, workdir) -> list:
    res, pos = [], 0
    for i, v in enumerate(vectors):
        statuses, records = [], []
        for st in v["steps"]:
            assert out[pos:pos + 1] == b"\x01", (i, st, out[pos:pos + 30])
            statuses.append(out[pos + 1:pos + 3].decode())
            pos += 3
            if st[0] in READS:
                end = pos + 1 + v["record"]
                records.append(out[pos + 1:end].decode("latin-1"))
                pos = end + 1
            else:
                records.append(None)
            assert out[pos:pos + 1] == b"\n", (i, st, out[pos:pos + 30])
            pos += 1
        r = {"statuses": statuses, "records": records}
        if v["org"] in ("sequential", "line"):
            f = workdir / f"F{i:03d}.DAT"
            r["file_hex"] = f.read_bytes().hex().upper() if f.exists() else None
        res.append(r)
    return res


def sort_program(vectors) -> str:
    sel, fd, proc = [], [], []
    for i, v in enumerate(vectors):
        n = f"{i:03d}"
        sel += [f"SELECT I{n} ASSIGN TO {q('I' + n + '.DAT')} ORGANIZATION IS SEQUENTIAL.",
                f"SELECT O{n} ASSIGN TO {q('O' + n + '.DAT')} ORGANIZATION IS SEQUENTIAL.",
                f"SELECT W{n} ASSIGN TO {q('W' + n + '.TMP')}."]
        fd += [f"FD I{n}.", f"01 IR{n} PIC X({v['record']}).", f"FD O{n}.", f"01 OR{n} PIC X({v['record']}).",
               f"SD W{n}.", f"01 WR{n}."]
        cuts = sorted({0, v["record"]} | {k[0] for k in v["keys"]} | {k[0] + k[1] for k in v["keys"]})
        names = {}
        for j, (a, b) in enumerate(zip(cuts, cuts[1:])):
            pic = next((k[3] for k in v["keys"] if k[0] == a and k[1] == b - a and len(k) > 3), f"PIC X({b - a})")
            fd.append(f"   05 K{j}-{n} {pic}.")
            names[(a, b - a)] = f"K{j}-{n}"
        on = " ".join(f"ON {'ASCENDING' if k[2] == 'asc' else 'DESCENDING'} KEY {names[(k[0], k[1])]}" for k in v["keys"])
        proc.append(f"SORT W{n} {on} WITH DUPLICATES IN ORDER USING I{n} GIVING O{n}")
    return "\n".join(["IDENTIFICATION DIVISION.", "PROGRAM-ID. SORTS.", "ENVIRONMENT DIVISION.",
                      "INPUT-OUTPUT SECTION.", "FILE-CONTROL.", *sel, "DATA DIVISION.", "FILE SECTION.", *fd,
                      "PROCEDURE DIVISION.", *proc, "STOP RUN."]) + "\n"


def sort_inputs(vectors, workdir):
    for i, v in enumerate(vectors):
        (workdir / f"I{i:03d}.DAT").write_bytes("".join(v["input"]).encode("latin-1"))


def sort_actual(vectors, workdir) -> list:
    out = []
    for i, v in enumerate(vectors):
        data = (workdir / f"O{i:03d}.DAT").read_bytes().decode("latin-1")
        out.append({"output": [data[k:k + v["record"]] for k in range(0, len(data), v["record"])]})
    return out
