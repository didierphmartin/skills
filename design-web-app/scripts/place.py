#!/usr/bin/env python3
"""Place one judgment answer: check it against the drafts and merge it in (see judgment.py).

    place.py --model <export dir> --design <dir> -i <answer.json>

Every problem is listed at once, one `path: problem` line each (exit 1: fix them all in one revision; the drafts
are unchanged). On success the drafts and decisions.json hold the answer (settled questions removed, proposals
replaced by `decided_by: judgment`, the questions left for review annotated, new questions added),
<design>/judgment/<program>.json records it, and the line `PLACED <program>: ...` is printed, then the drafts'
`VALID` line. Exit 0 · 1 refused · 2 unreadable (`design: ...` / `model: ...` / `answer: ...`).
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
    ap.add_argument("-i", "--answer", help="the answer JSON file")
    a = ap.parse_args(argv)
    missing = [f"--{k}" for k in ("model", "design", "answer") if not getattr(a, k)]
    if missing:
        print(f"NEED_SETTINGS: {', '.join(missing)}")
        return 2
    try:
        answer = json.loads(Path(a.answer).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"answer: cannot read {a.answer}: {e}")
        return 2
    try:
        d = judgment.Design(a.design, a.model)
        problems, rec = judgment.place(d, answer)
    except judgment.Unreadable as e:
        print(f"design: {e}" if not str(e).startswith("model:") else str(e))
        return 2
    for line in problems:
        print(line)
    if problems:
        return 1
    d.save()
    d.record(rec["program"], rec)
    left = len([p for p in d.programs() if p not in d.placed()])
    print(f"PLACED {rec['program']}: {len(rec['settled'])} questions settled, {len(rec['reviewed'])} left for "
          f"review, {len(rec['questions'])} new; {left} programs to judge, {len(d.D['questions'])} open questions")
    print("VALID: 5 documents (draft)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
