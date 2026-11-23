"""runtime_api.py — write runtimes/<language>/python/API.md: the public API of the runtime pack, from its sources
(a developer tool; tests/test_runtime.py fails when API.md is not current).

  python tools/runtime_api.py [--check]
"""
import ast
import sys
from pathlib import Path

RUNTIMES = Path(__file__).resolve().parent.parent / "runtimes"


def first_line(node) -> str:
    d = ast.get_docstring(node) or ""
    return " ".join(d.split())


def sig(fn) -> str:
    a = ast.unparse(fn.args)
    r = f" -> {ast.unparse(fn.returns)}" if fn.returns else ""
    return f"{fn.name}({a}){r}"


def api(src: Path) -> list:
    tree = ast.parse(src.read_text())
    out = [f"\n### module `{src.stem}`" + (f"\n{first_line(tree)}" if first_line(tree) else "")]
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and not n.name.startswith("_"):
            out.append(f"- `{sig(n)}`" + (f" — {first_line(n)}" if first_line(n) else ""))
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and not n.target.id.startswith("_"):
            out.append(f"- `{n.target.id}: {ast.unparse(n.annotation)}`")
        elif isinstance(n, ast.ClassDef) and not n.name.startswith("_"):
            bases = ", ".join(ast.unparse(b) for b in n.bases)
            out.append(f"- class `{n.name}{'(' + bases + ')' if bases else ''}`" + (f" — {first_line(n)}" if first_line(n) else ""))
            for m in n.body:
                if isinstance(m, ast.FunctionDef) and (not m.name.startswith("_") or m.name == "__init__"):
                    out.append(f"  - `{sig(m)}`" + (f" — {first_line(m)}" if first_line(m) else ""))
                elif isinstance(m, ast.AnnAssign) and isinstance(m.target, ast.Name):
                    out.append(f"  - `{m.target.id}: {ast.unparse(m.annotation)}`")
    return out


def render(lang: str) -> str:
    pack = RUNTIMES / lang / "python"
    parts = [f"# Runtime `runtime.{lang}` (Python)", "",
             "Generated from the sources by tools/runtime_api.py. Converted code calls these; it never re-implements",
             f"them. Package: `<package>.runtime.{lang}` (import names from it, e.g. `from <package>.runtime.{lang} "
             "import Area, Field`)."]
    init = pack / "__init__.py"
    if init.exists() and first_line(ast.parse(init.read_text())):
        parts += ["", first_line(ast.parse(init.read_text()))]
    for f in sorted(pack.glob("*.py")):
        if f.name != "__init__.py":
            parts += api(f)
    return "\n".join(parts) + "\n"


def main(argv=None) -> int:
    check = "--check" in (argv or sys.argv[1:])
    stale = []
    for d in sorted(p for p in RUNTIMES.iterdir() if (p / "python").is_dir()):
        target = d / "python" / "API.md"
        text = render(d.name)
        if not target.exists() or target.read_text() != text:
            stale.append(target)
            if not check:
                target.write_text(text)
    print(("stale: " if check else "written: ") + ", ".join(map(str, stale)) if stale else "API.md current")
    return 1 if (check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
