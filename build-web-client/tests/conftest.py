"""Shared fixtures: the approved designs, the generated clients, and their npm installs.

The designs are build-web-backend's checked-in fixtures (tests/fixtures/design/<app>/: design-web-app's approved
output for its test applications; build-web-backend's test_fixtures_are_design_web_apps_approval keeps them equal
to what approve.py writes), used by reference: CardDemo has a login form, the order list has none.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
DESIGN_FIX = SKILL.parent / "build-web-backend" / "tests" / "fixtures" / "design"
DESIGNS = {"carddemo": DESIGN_FIX / "carddemo", "orders-list": DESIGN_FIX / "orders-list"}
KEEPER = DESIGN_FIX / "keeper"
GATE = DESIGN_FIX / "gate"
sys.path.insert(0, str(SKILL / "scripts"))


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """Each application's client, generated once per session."""
    import build
    out = {}
    for app, design in DESIGNS.items():
        root = tmp_path_factory.mktemp(f"client-{app}")
        assert build.main(["--design", str(design), "--out", str(root / "client")]) == 0
        out[app] = root / "client"
    return out


def npm(project, *args, timeout=600):
    p = subprocess.run(["npm", *args], cwd=project, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr


@pytest.fixture(scope="session")
def installed(built):
    """The generated clients with their pinned packages installed (`npm ci` from the template's lockfile)."""
    if shutil.which("npm") is None:
        if os.environ.get("E2E_REQUIRED") == "1":
            pytest.fail("E2E_REQUIRED=1: npm is not installed: the generated projects are not built")
        pytest.skip("npm is not installed: the generated projects are not built")
    for app, project in built.items():
        code, out = npm(project, "ci", "--no-audit", "--no-fund")
        if code:
            pytest.fail(f"BLOCKED: npm ci of the {app} client: {out[-3000:]}")
    return built
