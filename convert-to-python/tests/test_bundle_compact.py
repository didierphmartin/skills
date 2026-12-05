"""A bundle's generated classes are listed compactly: the methods every field and record class has are folded away
(python-target.md names them) and a description repeated across the classes is written once, in generated_notes."""
from helpers import SCRIPTS  # noqa: F401  (puts the scripts on the path)
import core_next
import target_lang as T

DESC = "(a number assigned to it moves its digits, or edits them)"


def field(p, f, name, length=None):
    lines = [f"{p}{f.upper()}_LENGTH = {length}"] if length else []
    return lines + [f"{p}{f}: str {DESC}", f"{p}display_{f}() -> str", f"{p}{f}_area() -> Area (its bytes)",
                    f"{p}initialize_{f}(replacing=None) -> None (INITIALIZE of {name})"]


def record(p, c):
    return [f"{p}{c}: {c}(field=value, ...) -> new bytes (X'00', then initial values), then those fields set",
            f"{p}{c}: {c}(area) -> a view over existing bytes",
            f"{p}{c}: initialize(replacing=None) -> None (INITIALIZE by IBM's rules; replacing: {{category: value}})",
            f"{p}{c}: area() -> Area", f"{p}{c}: to_bytes() -> bytes", f"{p}{c}: from_bytes(b) -> None",
            f"{p}{c}: copy() -> {c} (its own bytes)"]


def test_a_field_keeps_one_line_with_its_cobol_name_and_length():
    assert T.compact_api(field("", "ws_name", "WS-NAME", 8)) == [f"ws_name: str {DESC} [WS-NAME, length 8]"]


def test_a_field_without_initialize_or_length_keeps_its_line():
    api = [f"filler: str {DESC}", "display_filler() -> str", "filler_area() -> Area (its bytes)"]
    assert T.compact_api(api) == [f"filler: str {DESC}"]


def test_a_record_class_keeps_one_line_for_its_standard_methods_where_they_stood():
    api = field("Grp: ", "a", "A", 1) + record("", "Grp") + ["grp: Grp (a view of its bytes; assignment copies the bytes)"]
    assert T.compact_api(api) == [f"Grp: a: str {DESC} [A, length 1]", "Grp: record class [standard record methods]",
                                  "grp: Grp (a view of its bytes; assignment copies the bytes)"]


def test_a_line_in_another_form_is_kept_as_it_is():
    api = ["ws_total: Decimal", "add_total(x) -> None", "display_other() -> str", "rows: list[Row] (0-based, 5 elements)"]
    assert T.compact_api(api) == api


def test_the_python_target_states_how_to_read_the_compact_lines():
    assert "display_<f>()" in T.API_LEGEND and "standard record methods" in T.API_LEGEND


def test_descriptions_repeated_across_classes_are_written_once_in_notes():
    gen = {"a.A": {"kind": "type", "api": [f"f{i}: str {DESC} [F{i}]" for i in range(6)]},
           "b.B": {"kind": "type", "api": [f"g{i}: str {DESC}" for i in range(6)] + ["once: X (said once)"]}}
    out, notes = core_next.compact_generated(gen, None, repeat=10)
    assert notes == {"†1": DESC[1:-1]}
    assert out["a.A"]["api"][0] == "f0: str †1 [F0]"
    assert out["b.B"]["api"][0] == "g0: str †1"
    assert out["b.B"]["api"][-1] == "once: X (said once)"
    assert gen["a.A"]["api"][0].endswith("[F0]") and DESC in gen["a.A"]["api"][0]  # the generated record is unchanged


def test_without_a_target_hook_only_the_descriptions_are_marked():
    gen = {"a.A": {"kind": "type", "api": [f"getF{i}() -> String (said often)" for i in range(3)]}}
    out, notes = core_next.compact_generated(gen, None, repeat=3)
    assert out["a.A"]["api"] == [f"getF{i}() -> String †1" for i in range(3)] and notes == {"†1": "said often"}


def test_an_item_bundle_says_only_the_loop_statuses_end_the_loop(tmp_path):
    """A workflow model stopped with a bundle in hand ("given budget constraints"): the bundle says what ends it."""
    import json
    from helpers import COBOL2, run
    repo = tmp_path / "repo"
    run("plan.py", "--model", COBOL2, "--repo", repo, "--mode", "workflow", check=0)
    b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
    assert list(b)[:2] == ["status", "then"]
    assert all(s in b["then"] for s in ("next.py", "ALL_DONE", "WAITING", "BUDGET_REACHED", "no other budget"))


def _next_bundle(tmp_path, *extra):
    import json
    from helpers import COBOL2, run
    repo = tmp_path / "repo"
    run("plan.py", "--model", COBOL2, "--repo", repo, "--mode", "workflow", check=0)
    first = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
    args = ["--item", first["item"]["id"]] if extra else []
    return json.loads(run("next.py", "--repo", repo, "--mode", "workflow", *args, check=0).stdout)


def test_next_item_has_no_then(tmp_path):
    """With --item the caller drives the loop: the bundle must not tell the agent to call next.py again."""
    b = _next_bundle(tmp_path, "item")
    assert b["status"] == "ITEM" and "then" not in b


def test_next_without_item_keeps_then(tmp_path):
    assert "then" in _next_bundle(tmp_path)
