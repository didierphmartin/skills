"""Check the evidence citations of an app-map report (stdlib only; runs in Pyodide).

Usage: python check_report.py /scratch/report.md

Prints JSON: {"cited_ids": [...], "malformed": [...], "evidence_call": {"ids": [...]}}
  cited_ids      every ev: token in the report, in order of first appearance, once each
  malformed      tokens that are not a real codemap evidence id (ev: + 12 lowercase hex),
                 e.g. ev:514 built from a line number
  evidence_call  the well-formed ids, ready for codemap's evidence tool (200 ids per call)
Exit 0 = every citation is well formed, 1 = at least one is malformed, 2 = the file could not be read.
"""
import json
import re
import sys

TOKEN = re.compile(r"(?<![A-Za-z0-9_])ev:[A-Za-z0-9_\-]*", re.IGNORECASE)
WELL_FORMED = re.compile(r"^ev:[0-9a-f]{12}$")


def check(text: str) -> dict:
    cited = list(dict.fromkeys(TOKEN.findall(text)))
    malformed = [t for t in cited if not WELL_FORMED.match(t)]
    good = [t for t in cited if WELL_FORMED.match(t)]
    return {"cited_ids": cited, "malformed": malformed, "evidence_call": {"ids": good}}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(json.dumps({"error": "usage: check_report.py <report.md>"}))
        return 2
    try:
        with open(argv[0], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(json.dumps({"error": f"cannot read {argv[0]}: {e}"}))
        return 2
    out = check(text)
    print(json.dumps(out, indent=1))
    return 1 if out["malformed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
