"""runtime_api.py — write runtimes/<language>/java/API.md: the public API of the runtime pack, from its sources
(a developer tool; tests/test_runtime.py fails when API.md is not current).

  python tools/runtime_api.py [--check]
"""
import re
import sys
from pathlib import Path

RUNTIMES = Path(__file__).resolve().parent.parent / "runtimes"


def doc_before(lines, i):
    """The Javadoc text just above line i, on one line."""
    j = i - 1
    while j >= 0 and lines[j].strip().startswith("@"):
        j -= 1
    if j < 0 or not lines[j].strip().endswith("*/"):
        return ""
    k = j
    while k >= 0 and "/**" not in lines[k]:
        k -= 1
    text = " ".join(x.strip().lstrip("/*").rstrip("*/").strip() for x in lines[k:j + 1])
    return re.sub(r"\s+", " ", text).strip()


def api(src: Path) -> list:
    lines = src.read_text().splitlines()
    out = []
    for i, line in enumerate(lines):
        s = line.strip()
        m = re.match(r"public (final |abstract )?(class|enum|record) (\w+)", s)
        if m and line.startswith(("public", "    public")):
            head = s.split("{")[0].strip()
            d = doc_before(lines, i)
            out.append(f"\n### {head}" + (f"\n{d}" if d else ""))
            continue
        if s.startswith("public ") and "(" in s and not s.startswith("public final class") and "{" in s or \
                (s.startswith("public ") and s.endswith(";") and "(" in s):
            sig = s.split("{")[0].rstrip(";").strip()
            sig = re.sub(r"^public ", "", sig)
            d = doc_before(lines, i)
            out.append(f"- `{sig}`" + (f" — {d}" if d else ""))
    return out


def render(lang: str) -> str:
    pack = RUNTIMES / lang / "java"
    parts = [f"# Runtime `runtime.{lang}` (Java)", "",
             "Generated from the sources by tools/runtime_api.py. Converted code calls these; it never re-implements",
             "them. Package: `<base package>.runtime." + lang + "`."]
    for f in sorted(pack.glob("*.java")):
        parts += api(f)
    return "\n".join(parts) + "\n"


def main(argv=None) -> int:
    check = "--check" in (argv or sys.argv[1:])
    stale = []
    for d in sorted(p for p in RUNTIMES.iterdir() if (p / "java").is_dir()):
        target = d / "java" / "API.md"
        text = render(d.name)
        if not target.exists() or target.read_text() != text:
            stale.append(target)
            if not check:
                target.write_text(text)
    print(("stale: " if check else "written: ") + ", ".join(map(str, stale)) if stale else "API.md current")
    return 1 if (check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
