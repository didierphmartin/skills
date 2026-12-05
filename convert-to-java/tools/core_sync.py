"""tools/core_sync.py — copy this skill's core_*.py files to every sibling convert-to-*/scripts/ (a developer tool).

  python tools/core_sync.py [--check]   (run it with the interpreter that runs the tests)

The core is identical in every converter skill (test_core_in_sync.py fails otherwise): edit it in one skill, run
this script from that skill, and run every skill's tests. The runtime test vectors (runtimes/<language>/vectors/)
are shared the same way. --check only lists the files that differ (exit 1 if any).
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "scripts"  # the skill's scripts (this tool is in tools/)


def siblings():
    return [d / "scripts" for d in sorted(HERE.parent.parent.glob("convert-to-*")) if d / "scripts" != HERE
            and (d / "scripts").is_dir()]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Copy the converter core to the sibling skills")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    core = sorted(HERE.glob("core_*.py"))  # noqa-target (the skill's own scripts)
    differ = []
    for dst in siblings():
        for f in core:
            target = dst / f.name
            if not target.exists() or target.read_bytes() != f.read_bytes():
                differ.append(target)
                if not a.check:
                    target.write_bytes(f.read_bytes())
        for extra in dst.glob("core_*.py"):  # noqa-target
            if not (HERE / extra.name).exists():
                differ.append(extra)
                if not a.check:
                    extra.unlink()
        for vec in sorted([*HERE.parent.glob("runtimes/*/vectors/*.json"), *HERE.parent.glob("runtimes/*/platform.json")]):
            target = dst.parent / vec.relative_to(HERE.parent)
            if not target.exists() or target.read_bytes() != vec.read_bytes():
                differ.append(target)
                if not a.check:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(vec.read_bytes())
    for d in differ:
        print(("differs: " if a.check else "copied: ") + str(d))
    if not differ:
        print("core in sync" if siblings() else "no sibling converter skill")
    return 1 if (a.check and differ) else 0


if __name__ == "__main__":
    sys.exit(main())
