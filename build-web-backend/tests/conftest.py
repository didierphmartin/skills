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


CONVERT = SKILL.parent / "convert-to-python"


def data_package(root, collation="cp037", name="conv_data"):
    """A converted package with real record codecs: tests/fixtures/project/conv_data (handlers.py RECORDS, two
    record types as convert-to-python writes them) plus convert-to-python's runtime and support/keyed_store.py
    (copied from the skill beside this one); PROFILE's collation set to `collation`."""
    import shutil
    if not (CONVERT / "runtimes" / "cobol" / "python").is_dir():
        pytest.skip("convert-to-python is not beside this skill (its runtime gives the record codecs)")
    pkg = root / name
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "templates", "*.md")
    shutil.copytree(FIX / "project" / "conv_data", pkg, ignore=ignore)
    (pkg / "runtime").mkdir()
    (pkg / "runtime" / "__init__.py").write_text("")
    shutil.copytree(CONVERT / "runtimes" / "cobol" / "python", pkg / "runtime" / "cobol", ignore=ignore)
    (pkg / "support").mkdir()
    for f in ("__init__.py", "keyed_store.py"):
        shutil.copy2(CONVERT / "scripts" / "templates" / "support" / f, pkg / "support" / f)
    h = pkg / "handlers.py"
    h.write_text(h.read_text().replace("{'encoding': 'cp037', 'collation': 'cp037'}",
                                       f"{{'encoding': 'cp037', 'collation': {collation!r}}}"))
    return pkg


@pytest.fixture(scope="session")
def data_built(tmp_path_factory):
    """The login application's backend over a package with real record codecs, under the zos profile (cp037
    collation) and the aix one (byte order)."""
    import build
    out = {}
    for profile, collation in (("zos", "cp037"), ("aix", None)):
        root = tmp_path_factory.mktemp(f"data-{profile}")
        pkg = data_package(root / "src", collation)
        code = build.main(["--design", str(DESIGNS["carddemo"]), "--project", str(pkg), "--out",
                           str(root / "backend")])
        assert code == 0
        out[profile] = root / "backend"
    return out




@pytest.fixture(params=["sqlite", "env"])
def database(request, tmp_path):
    """A database URL: a fresh SQLite file, and the DATABASE_URL database (MySQL 8 from templates/python/
    compose.yaml, or Postgres 16) when that variable is set; its tables are dropped by each test."""
    if request.param == "sqlite":
        return f"sqlite:///{tmp_path / 'app.db'}"
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set: no MySQL 8 / Postgres 16 run (start one with `docker compose -f "
                    "templates/python/compose.yaml up -d` and set DATABASE_URL="
                    "mysql+pymysql://app:app@127.0.0.1:3306/app)")
    return url
