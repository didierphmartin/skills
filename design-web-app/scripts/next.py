#!/usr/bin/env python3
"""The judgment bundle of the next screen program (see judgment.py).

    next.py --model <export dir> --design <dir> [--program <unit id>]

Prints JSON. "status": "BUNDLE" (one program: its source, evidence, screens, COMMAREA fields, its draft entries,
the questions its answer settles and those left for the review, and an answer template; references/answer.md is
the answer's contract), or "ALL_DONE" (every program has its answer placed: the drafts go to the review).
--program asks for that program's bundle (exit 1 when its answer is already placed or it is not asked about).
Exit 0 · 1 refused · 2 unreadable (`design: ...` / `model: ...`).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judgment  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", help="the codemap model export folder")
    ap.add_argument("--design", help="the design folder (drafts in <design>/draft)")
    ap.add_argument("--program", help="the unit id of the program whose bundle to print")
    a = ap.parse_args(argv)
    missing = [f"--{k}" for k in ("model", "design") if not getattr(a, k)]
    if missing:
        print(f"NEED_SETTINGS: {', '.join(missing)}")
        return 2
    try:
        d = judgment.Design(a.design, a.model)
        placed = d.placed()
    except judgment.Unreadable as e:
        print(f"design: {e}" if not str(e).startswith("model:") else str(e))
        return 2
    programs = d.programs()
    if a.program:
        if a.program not in programs:
            print(f"REFUSED: {a.program} is no program the drafts ask about")
            return 1
        if a.program in placed:
            print(f"REFUSED: the answer for {a.program} is already placed")
            return 1
        todo = [a.program]
    else:
        todo = [p for p in programs if p not in placed]
    if not todo:
        print(json.dumps({"status": "ALL_DONE", "programs": len(programs),
                          "open_questions": len(d.D["questions"])}, indent=1))
        return 0
    print(json.dumps(d.bundle(todo[0]), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
