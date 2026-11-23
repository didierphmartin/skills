"""The target module gives everything the core calls, and the core names no target."""
import re

from helpers import SCRIPTS

CONTRACT = ["NAME", "COMMENT", "SKILL", "BUILD_NAME", "CONTRACT", "TEST_ROOT", "TEST_SUFFIX", "CASES_DIR",
            "check_imports", "code_tokens", "key_type", "ENTRY_SIGNATURE", "STORES_FILE", "BUILD_DIRS", "check_package", "compile_check", "runtime_info", "BATCH_SIGNATURE", "batch", "ident", "type_name", "default_package", "make_ctx", "unit_file", "test_dir", "storage_fqn",
            "skeleton", "code_template", "test_file", "check_members", "check_code", "test_path_rule",
            "support_path_rule", "equivalence_answer", "scaffold", "generate", "support_api", "assemble_text",
            "equivalence_test", "scaffold_paths", "start_points", "wiring", "build"]


def test_target_module_has_the_contract():
    import target_lang
    missing = [n for n in CONTRACT if not hasattr(target_lang, n)]
    assert not missing, missing


def test_core_names_no_target():
    bad = re.compile(r"java|python|mvn|maven|pytest|junit|spring|\.py\"", re.I)
    for f in sorted(SCRIPTS.glob("core_*.py")):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if bad.search(line) and "noqa-target" not in line:
                raise AssertionError(f"{f.name}:{n}: {line.strip()}")
