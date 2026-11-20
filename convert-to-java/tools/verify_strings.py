"""STRING, UNSTRING, INSPECT and clock scenarios for verify_vectors.py."""
OPS = {"string", "unstring", "tally", "replace", "convert"}


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _bounds(v) -> str:
    out = ""
    if v.get("before") is not None:
        out += f" BEFORE INITIAL {q(v['before'])}"
    if v.get("after") is not None:
        out += f" AFTER INITIAL {q(v['after'])}"
    return out


def program(vectors) -> str:
    ws, proc = [], []
    for i, v in enumerate(vectors):
        n = f"{i:03d}"
        op = v["op"]
        if op == "string":
            ws += [f"01 T{n} PIC X({v['into']}) VALUE {q(v['init'])}.", f"01 P{n} PIC 99 VALUE {v['pointer']}.",
                   f"01 O{n} PIC X VALUE 'N'."]
            parts = " ".join(f"{q(t)} DELIMITED BY {'SIZE' if d == 'size' else q(d)}" for t, d in v["parts"])
            proc += [f"STRING {parts} INTO T{n} WITH POINTER P{n} ON OVERFLOW MOVE 'Y' TO O{n} END-STRING",
                     f"DISPLAY X'01' T{n} X'01' P{n} X'01' O{n}"]
        elif op == "unstring":
            ws += [f"01 S{n} PIC X({len(v['source'])}) VALUE {q(v['source'])}.", f"01 P{n} PIC 99 VALUE {v['pointer']}.",
                   f"01 L{n} PIC 99 VALUE 0.", f"01 O{n} PIC X VALUE 'N'."]
            into = []
            for j, w in enumerate(v["targets"]):
                ws += [f"01 T{n}-{j} PIC X({w}) VALUE ALL '.'.", f"01 D{n}-{j} PIC X(3) VALUE '...'.",
                       f"01 C{n}-{j} PIC 99 VALUE 0."]
                into.append(f"T{n}-{j} DELIMITER IN D{n}-{j} COUNT IN C{n}-{j}")
            dl = " OR ".join(("ALL " if a else "") + q(d) for d, a in v["delims"])
            proc.append(f"UNSTRING S{n} DELIMITED BY {dl} INTO {' '.join(into)} WITH POINTER P{n} TALLYING IN L{n} "
                        f"ON OVERFLOW MOVE 'Y' TO O{n} END-UNSTRING")
            shown = " ".join(f"X'01' T{n}-{j} X'01' D{n}-{j} X'01' C{n}-{j}" for j in range(len(v["targets"])))
            proc.append(f"DISPLAY {shown} X'01' P{n} X'01' L{n} X'01' O{n}")
        elif op == "tally":
            ws += [f"01 T{n} PIC X({len(v['text'])}) VALUE {q(v['text'])}.", f"01 N{n} PIC 99 VALUE 0."]
            what = "CHARACTERS" if v["mode"] == "CHARACTERS" else f"{v['mode']} {q(v['what'])}"
            proc += [f"INSPECT T{n} TALLYING N{n} FOR {what}{_bounds(v)}", f"DISPLAY X'01' N{n}"]
        elif op == "replace":
            ws.append(f"01 T{n} PIC X({len(v['text'])}) VALUE {q(v['text'])}.")
            what = "CHARACTERS" if v["mode"] == "CHARACTERS" else f"{v['mode']} {q(v['what'])}"
            proc += [f"INSPECT T{n} REPLACING {what} BY {q(v['by'])}{_bounds(v)}", f"DISPLAY X'01' T{n}"]
        elif op == "convert":
            ws.append(f"01 T{n} PIC X({len(v['text'])}) VALUE {q(v['text'])}.")
            proc += [f"INSPECT T{n} CONVERTING {q(v['from'])} TO {q(v['to'])}{_bounds(v)}", f"DISPLAY X'01' T{n}"]
    return "\n".join(["IDENTIFICATION DIVISION.", "PROGRAM-ID. STRS.", "DATA DIVISION.", "WORKING-STORAGE SECTION.",
                      *ws, "PROCEDURE DIVISION.", *proc, "STOP RUN."]) + "\n"


def actual(vectors, out: bytes) -> list:
    lines = out.decode("latin-1").split("\n")
    res = []
    for v, line in zip(vectors, lines):
        f = line.split("\x01")[1:]
        op = v["op"]
        if op == "string":
            res.append({"result": f[0], "pointer_after": int(f[1]), "overflow": f[2] == "Y"})
        elif op == "unstring":
            k = len(v["targets"])
            res.append({"results": [f[3 * j] for j in range(k)], "delimiters": [f[3 * j + 1] for j in range(k)],
                        "counts": [int(f[3 * j + 2]) for j in range(k)], "pointer_after": int(f[3 * k]),
                        "tally": int(f[3 * k + 1]), "overflow": f[3 * k + 2] == "Y"})
        elif op == "tally":
            res.append({"count": int(f[0])})
        else:
            res.append({"result": f[0]})
    return res


def clock_program() -> str:
    return "\n".join([
        "IDENTIFICATION DIVISION.", "PROGRAM-ID. CLK.", "DATA DIVISION.", "WORKING-STORAGE SECTION.",
        "01 D6 PIC 9(6).", "01 D8 PIC 9(8).", "01 Y5 PIC 9(5).", "01 Y7 PIC 9(7).", "01 T8 PIC 9(8).", "01 W1 PIC 9.",
        "PROCEDURE DIVISION.",
        "ACCEPT D6 FROM DATE", "ACCEPT D8 FROM DATE YYYYMMDD", "ACCEPT Y5 FROM DAY", "ACCEPT Y7 FROM DAY YYYYDDD",
        "ACCEPT T8 FROM TIME", "ACCEPT W1 FROM DAY-OF-WEEK",
        "DISPLAY X'01' FUNCTION CURRENT-DATE X'01' D6 X'01' D8 X'01' Y5 X'01' Y7 X'01' T8 X'01' W1",
        "STOP RUN."]) + "\n"


def clock_actual(out: bytes) -> dict:
    f = out.decode("latin-1").strip("\n").split("\x01")[1:]
    return {"current_date": f[0], "date": f[1], "date8": f[2], "day": f[3], "day8": f[4], "time": f[5],
            "day_of_week": f[6]}
