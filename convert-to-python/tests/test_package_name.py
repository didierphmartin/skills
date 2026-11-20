import pytest

from helpers import COBOL2, run


@pytest.mark.parametrize("pkg", ["379abc", "class", "a.b", "a-b"])
def test_plan_refuses_an_invalid_package(tmp_path, pkg):
    p = run("plan.py", "--model", COBOL2, "--repo", tmp_path / "r", "--package", pkg, "--start", "none",
            "--mode", "workflow", check=1)
    assert "REFUSED" in p.stdout + p.stderr and pkg in p.stdout + p.stderr


def test_plan_accepts_a_valid_package(tmp_path):
    run("plan.py", "--model", COBOL2, "--repo", tmp_path / "r", "--package", "intcalc_py", "--start", "none",
        "--mode", "workflow", check=0)
