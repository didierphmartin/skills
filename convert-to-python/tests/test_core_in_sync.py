"""The core_*.py files are the same in every convert-to-* skill (tools/core_sync.py copies them)."""
from helpers import SCRIPTS

SKILLS = SCRIPTS.parent.parent


def core_files(skill_dir):
    return {p.name: p.read_bytes() for p in (skill_dir / "scripts").glob("core_*.py")}


def test_this_skill_has_a_core():
    assert {"core_common.py", "core_obligations.py", "core_plan.py", "core_next.py", "core_place.py",
            "core_finish.py"} <= set(core_files(SCRIPTS.parent))


def test_core_identical_in_every_converter():
    mine = core_files(SCRIPTS.parent)
    for other in sorted(SKILLS.glob("convert-to-*")):
        if other == SCRIPTS.parent:
            continue
        theirs = core_files(other)
        assert set(theirs) == set(mine), f"{other.name}: core files differ in names"
        for name in mine:
            assert theirs[name] == mine[name], f"{other.name}/scripts/{name} differs: run tools/core_sync.py"
        assert (other / "tools" / "core_sync.py").read_bytes() == (SCRIPTS.parent / "tools" / "core_sync.py").read_bytes()


def vectors(skill_dir):
    return {str(p.relative_to(skill_dir)): p.read_bytes()
            for p in [*skill_dir.glob("runtimes/*/vectors/*.json"), *skill_dir.glob("runtimes/*/platform.json")]}


def test_runtime_vectors_identical_in_every_converter():
    mine = vectors(SCRIPTS.parent)
    for other in sorted(SKILLS.glob("convert-to-*")):
        if other != SCRIPTS.parent:
            assert vectors(other) == mine, f"{other.name}: runtime vectors differ: run tools/core_sync.py"
