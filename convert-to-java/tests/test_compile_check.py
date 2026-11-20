"""place.py compiles the project with the answer in place before accepting it (phase 2 brief §3)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import JAVA, SCRIPTS, build_answer, run
import core_common as common
import target_lang as T

PKG = "converted/example_java_transfer/com/example/bank"
TEST = f"src/test/java/{PKG}/AccountTest.java"
needs_javac = pytest.mark.skipif(not (common.which("javac") or os.environ.get("JAVA_HOME")), reason="no javac")


def setup(tmp_path):
    repo = tmp_path / "repo"
    run("plan.py", "--model", JAVA, "--repo", repo, check=0)
    return repo


def place(repo, ans, env=None):
    return subprocess.run([sys.executable, str(SCRIPTS / "place.py"), "--repo", str(repo), "-i", str(ans),
                           "--mode", "workflow"], capture_output=True, text=True, env=env)


def item1(tmp_path, mutate=None):
    return build_answer("item_java-transfer_1", tmp_path, mutate)


@needs_javac
def test_correct_answer_compiles(tmp_path):
    repo = setup(tmp_path)
    p = place(repo, item1(tmp_path))
    assert p.returncode == 0, p.stdout + p.stderr
    assert "compile=ok" in p.stdout


@needs_javac
def test_missing_import_in_a_test_is_rejected_and_nothing_is_placed(tmp_path):
    repo = setup(tmp_path)

    def bad(a):
        a["tests"] = [{"path": TEST, "text": (
            "package converted.example_java_transfer.com.example.bank;\n\n"
            "import org.junit.jupiter.api.Test;\n\n"
            "class AccountTest {\n    @Test\n    void m() { Map<String, Object> m = new HashMap<>(); }\n}\n")}]
    p = place(repo, item1(tmp_path, bad))
    assert p.returncode == 1, p.stdout
    assert f"compile: {TEST}:7: cannot find symbol" in p.stdout
    assert not (repo / TEST).exists()
    assert not (repo / f"src/main/java/{PKG}/Account.java").exists()
    assert common.done_items(repo) == {}


@needs_javac
def test_undefined_name_is_rejected(tmp_path):
    repo = setup(tmp_path)

    def bad(a):
        c = a["code"][0]
        i = c["text"].rindex("}")
        c["text"] = c["text"][:i] + "    void f() { undefinedThing(); }\n}\n"
    p = place(repo, item1(tmp_path, bad))
    assert p.returncode == 1 and "undefinedThing" in p.stdout


@needs_javac
def test_a_package_starting_with_a_digit_does_not_compile(tmp_path):
    repo = setup(tmp_path)
    d = repo / "src/main/java/converted/379427eccae7"
    d.mkdir(parents=True)
    (d / "X.java").write_text("package converted.379427eccae7;\n\nclass X {}\n")
    state, errs = T.compile_check(repo)
    assert state == "failed" and any("379427eccae7" in e for e in errs)


def test_no_compiler_is_skipped_not_failed(tmp_path):
    repo = setup(tmp_path)
    env = {k: v for k, v in os.environ.items() if k != "JAVA_HOME"}
    env["PATH"] = str(Path(sys.executable).parent)
    p = place(repo, item1(tmp_path), env=env)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "compile=skipped" in p.stdout


@needs_javac
def test_a_rejected_answer_restores_only_what_it_wrote(tmp_path):
    repo = setup(tmp_path)
    outside = tmp_path / "shared"
    outside.mkdir()
    (outside / "keep.txt").write_text("not the converter's")
    (repo / "shared").symlink_to(outside, target_is_directory=True)
    (repo / "NOTES.md").write_text("the user's notes")

    def bad(a):
        a["tests"] = [{"path": TEST, "text": "package converted.example_java_transfer.com.example.bank;\n\n"
                       "class AccountTest { void m() { Map<String, Object> m = null; } }\n"}]
    p = place(repo, item1(tmp_path, bad))
    assert p.returncode == 1, p.stdout + p.stderr
    assert (repo / "shared").is_symlink() and (outside / "keep.txt").read_text() == "not the converter's"
    assert (repo / "NOTES.md").read_text() == "the user's notes"
    assert not (repo / TEST).exists() and common.done_items(repo) == {}
