"""place.py checks the project with the answer in place before accepting it (phase 2 brief §3): every file
compiles, no function uses a name defined nowhere, each module imports, and the tests compile."""
from helpers import JAVA2, build_answer, run
import core_common as common
import target_lang as T

MOD = "src/converted_example_java_transfer/com/example/bank/account.py"
TEST = "tests/com/example/bank/test_account.py"


def setup(tmp_path):
    repo = tmp_path / "repo"
    run("plan.py", "--model", JAVA2, "--repo", repo, "--start", "none", "--mode", "workflow", check=0)
    return repo


def place(repo, tmp_path, mutate=None, check=None):
    return run("place.py", "--repo", repo, "-i", build_answer("item_java-transfer_1", tmp_path, mutate),
               "--mode", "workflow", check=check)


def test_correct_answer_compiles(tmp_path):
    repo = setup(tmp_path)
    p = place(repo, tmp_path, check=0)
    assert "compile=ok" in p.stdout


def test_name_without_its_import_in_a_test_is_rejected_and_nothing_is_placed(tmp_path):
    repo = setup(tmp_path)

    def bad(a):
        a["tests"] = [{"path": TEST, "text": "def test_m():\n    assert Decimal('1') == 1\n"}]
    p = place(repo, tmp_path, bad, check=1)
    assert f"compile: {TEST}:2: name 'Decimal' is not defined" in p.stdout
    assert not (repo / TEST).exists() and not (repo / MOD).exists()
    assert common.done_items(repo) == {}


def test_undefined_name_in_a_method_is_rejected(tmp_path):
    repo = setup(tmp_path)

    def bad(a):
        a["code"][0]["text"] += "\n    def f(self) -> None:\n        undefined_thing()\n"
    p = place(repo, tmp_path, bad, check=1)
    assert "undefined_thing" in p.stdout


def test_module_that_fails_on_import_is_rejected(tmp_path):
    repo = setup(tmp_path)

    def bad(a):
        a["code"][0]["text"] += "\nimport no_such_module_anywhere\n"
    p = place(repo, tmp_path, bad, check=1)
    assert "no_such_module_anywhere" in p.stdout


def test_names_from_builtins_star_imports_and_globals_are_fine(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text(
        "from os.path import *\nX = 1\n\ndef f():\n    return len(join('a', 'b')) + X + g()\n\ndef g():\n    return 0\n")
    assert T.compile_check(tmp_path) == ("ok", [])
