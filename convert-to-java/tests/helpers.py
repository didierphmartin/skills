"""Shared test helpers: paths to the example exports and the scripts."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
FIXTURES = HERE / "fixtures"
COBOL = FIXTURES / "cobol-interest" / "export"
JAVA = FIXTURES / "java-transfer" / "export"
ANSWERS = FIXTURES / "answers"
COBOL2 = FIXTURES / "0.2" / "cobol-interest" / "export"
JAVA2 = FIXTURES / "0.2" / "java-transfer" / "export"

sys.path.insert(0, str(SCRIPTS))


def copy_export(src: Path, tmp: Path) -> Path:
    dst = tmp / ("model-" + src.parent.name)
    shutil.copytree(src, dst)
    return dst


def run(script: str, *argv, check=None):
    """Run a skill script the way run_skill_script does: a fresh interpreter."""
    p = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, argv)],
                       capture_output=True, text=True)
    if check is not None:
        assert p.returncode == check, f"exit {p.returncode}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}"
    return p


def answer(name: str) -> Path:
    return ANSWERS / name


def read_json(p: Path):
    return json.loads(Path(p).read_text())


def build_answer(name: str, out_dir: Path, mutate=None) -> Path:
    """Inline the {"file": ...} references of a fixture answer and write it as one answer.json."""
    d = ANSWERS / name
    a = json.loads((d / "answer.json").read_text())

    def inline(o):
        if isinstance(o, dict):
            if set(o) == {"file"}:
                return (d / o["file"]).read_text()
            return {k: inline(v) for k, v in o.items()}
        if isinstance(o, list):
            return [inline(v) for v in o]
        return o
    a = inline(a)
    if mutate:
        mutate(a)
    out = Path(out_dir) / f"{name}.answer.json"
    out.write_text(json.dumps(a))
    return out
