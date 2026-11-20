"""Shared test helpers: paths to the example exports, the scripts, and the Python that runs generated projects."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
FIXTURES = HERE / "fixtures"
COBOL2 = FIXTURES / "0.2" / "cobol-interest" / "export"
JAVA2 = FIXTURES / "0.2" / "java-transfer" / "export"
ANSWERS = FIXTURES / "answers"
# The interpreter that runs a generated project's tests (Python 3.12 with pytest, fastapi, httpx, sqlalchemy).
PROJECT_PY = os.environ.get("CONVERT_PYTHON") or str(Path.home() / "tools/py312-convert/bin/python")

sys.path.insert(0, str(SCRIPTS))


def project_python():
    return PROJECT_PY if Path(PROJECT_PY).exists() else None


def run(script: str, *argv, check=None, env=None):
    """Run a skill script the way run_skill_script does: a fresh interpreter."""
    p = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, argv)], capture_output=True, text=True,
                       env=env)
    if check is not None:
        assert p.returncode == check, f"exit {p.returncode}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}"
    return p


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
