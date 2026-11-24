"""Shared fixtures: the approved designs (checked in), a converted package, the generated project's venv.

tests/fixtures/design/<app>/ holds design-web-app's approved output for its two test applications (the final
documents, decisions.json with approved_hash, openapi.yaml), as design-web-app's approve.py writes them from its
own fixtures (tests/test_build_app.py::test_fixtures_are_design_web_apps_approval regenerates and compares them).

The generated project needs FastAPI and the rest of templates/python/requirements.txt: one venv per test session
in a temp dir (`<python> -m venv`, <python> = $BUILD_WEB_PYTHON or the interpreter running the suite; pip needs the
network). The generated app is then driven in that venv by small scripts (TestClient), whose JSON output the tests
assert.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
FIX = SKILL / "tests" / "fixtures"
DESIGNS = {"carddemo": FIX / "design" / "carddemo", "orders-list": FIX / "design" / "orders-list"}
sys.path.insert(0, str(SKILL / "scripts"))

SECRET = "test-secret-0123456789abcdef0123456789abcdef"


@pytest.fixture(scope="session")
def venv(tmp_path_factory):
    """The generated project's interpreter, with its pinned requirements installed once per session."""
    root = tmp_path_factory.mktemp("venv")
    base = os.environ.get("BUILD_WEB_PYTHON") or sys.executable
    p = subprocess.run([base, "-m", "venv", str(root / "v")], capture_output=True, text=True)
    if p.returncode:
        pytest.fail(f"BLOCKED: venv: {p.stderr[-2000:]}")
    py = root / "v" / "bin" / "python"
    p = subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r",
                        str(SKILL / "templates" / "python" / "requirements.txt")], capture_output=True, text=True)
    if p.returncode:
        pytest.fail(f"BLOCKED: pip install of the generated project's requirements: {p.stderr[-3000:]}")
    return py


def make_package(root, name):
    """A converted package as convert-to-python lays one out (src/<package>/ with handlers.py); its programs are
    not run here (the adapter is a protocol in these tests)."""
    pkg = root / name
    (pkg / "runtime").mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "handlers.py").write_text("PROGRAMS = {}\n")
    (pkg / "runtime" / "__init__.py").write_text("")
    (pkg / "__pycache__").mkdir()
    (pkg / "__pycache__" / "handlers.cpython-312.pyc").write_bytes(b"\0")
    return pkg


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """Each application's backend, generated once per session."""
    import build
    out = {}
    for app, design in DESIGNS.items():
        root = tmp_path_factory.mktemp(f"built-{app}")
        pkg = make_package(root / "src", app.replace("-", "_") + "_app")
        code = build.main(["--design", str(design), "--project", str(pkg), "--out", str(root / "backend")])
        assert code == 0
        out[app] = root / "backend"
    return out


def drive(venv, project, body, env=None):
    """Runs `body` (Python) in the venv inside the generated project, after a prelude giving `client(spy)`, `Spy`
    and `out` (a dict printed as JSON at the end); returns that dict."""
    prelude = (
        "import json, sys, time\n"
        "sys.path.insert(0, '.')\n"
        "from fastapi.testclient import TestClient\n"
        "from app import main, auth, errors, adapter, settings\n"
        "class Spy:\n"
        "    def __init__(self, result=None, raises=None):\n"
        "        self.calls, self.result, self.raises = [], result if result is not None else {}, raises\n"
        "    def run(self, call):\n"
        "        self.calls.append(call)\n"
        "        if self.raises is not None:\n"
        "            raise self.raises\n"
        "        return self.result\n"
        "def client(spy):\n"
        "    return TestClient(main.create_app(adapter=spy), raise_server_exceptions=False)\n"
        "out = {}\n"
    )
    code = prelude + body + "\nprint('@@OUT@@' + json.dumps(out, default=str))\n"
    e = {**os.environ, "JWT_SECRET": SECRET, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    p = subprocess.run([str(venv), "-c", code], cwd=project, capture_output=True, text=True, env=e)
    assert p.returncode == 0 and "@@OUT@@" in p.stdout, p.stdout[-3000:] + p.stderr[-5000:]
    return json.loads(p.stdout.split("@@OUT@@", 1)[1])
