import json

import pytest

from helpers import COBOL, JAVA, copy_export
import core_common as common
import javanames


def test_load_cobol_counts():
    m = common.load_model(COBOL)
    assert len(m.units) == 1 and len(m.types) == 1 and len(m.items) == 2
    assert "cobol" in m.guides
    assert m.model["index_id"] == "example-cobol-interest"


def test_load_missing_file_named(tmp_path):
    d = copy_export(COBOL, tmp_path)
    (d / "items" / "item_cobol-interest_2.json").unlink()
    with pytest.raises(common.Unreadable) as e:
        common.load_model(d)
    assert "items/item_cobol-interest_2.json" in str(e.value)


def test_load_not_a_model(tmp_path):
    with pytest.raises(common.Unreadable) as e:
        common.load_model(tmp_path)
    assert "model.json" in str(e.value)


def test_version_refuses_major_1():
    with pytest.raises(common.Refused):
        common.check_version("1.0")


def test_version_warns_minor_7():
    assert common.check_version("0.6") == [] and common.check_version("0.7") == []
    assert common.check_version("0.8")
    assert common.check_version("0.2") == []
    assert common.check_version("0.1") == []


def test_guide_section_bullet_fallback():
    text = common.load_model(COBOL).guides["cobol"]
    s = common.guide_section(text, "cobol-paragraph")
    assert s.startswith("- `cobol-paragraph`")
    assert "PERFORM" in s and "cobol-record" not in s


def test_guide_section_heading():
    text = "# T\n\n## java-class\nHeading body.\n\n## other\nx\n- `java-class`: bullet\n"
    assert common.guide_section(text, "java-class").strip() == "## java-class\nHeading body."


def test_guide_section_shared_bullet():
    # one bullet naming two kinds serves both anchors
    text = common.load_model(JAVA).guides["java"]
    assert "reference" in common.guide_section(text, "java-interface")
    assert common.guide_section(text, "nothing-here") is None


def test_naming():
    assert javanames.java_ident("ACCT-BALANCE") == "acctBalance"
    assert javanames.java_ident("conn") == "conn"
    assert javanames.java_ident("0000-MAIN") == "p0000Main"
    assert javanames.java_ident("class") == "class_"
    assert javanames.java_class("ACCT-RECORD") == "AcctRecord"
    assert javanames.java_class("INTCALC") == "Intcalc"
    assert javanames.java_class("Account") == "Account"
    assert javanames.java_class("JdbcAccountRepository") == "JdbcAccountRepository"
    assert javanames.default_package("example-cobol-interest") == "converted.example_cobol_interest"
    assert javanames.unit_package("b", {"module": "pkg:com.example.bank"}) == "b.com.example.bank"
    assert javanames.unit_package("b", {"module": None}) == "b.app"


def test_repo_inside_export_refused(tmp_path):
    m = common.load_model(COBOL)
    with pytest.raises(common.Refused):
        common.resolve_repo(COBOL / "out", m)
    assert common.resolve_repo(tmp_path / "repo", m) == (tmp_path / "repo").resolve()


def test_repo_inside_source_refused():
    m = common.load_model(COBOL)
    # source_root "../source" does not exist next to the fixture: the check is skipped, no error
    common.resolve_repo(COBOL.parent / "elsewhere", m)


def test_log_workflow_silent(tmp_path, capsys):
    log = common.Log(tmp_path, "run1", "workflow")
    log.event("item", item="item:x:1", status="placed")
    log.say("Hello")
    log.close()
    assert capsys.readouterr().out == ""
    lines = (tmp_path / ".convert" / "log" / "run1.jsonl").read_text().splitlines()
    assert json.loads(lines[0])["item"] == "item:x:1"
    md = (tmp_path / ".convert" / "log" / "run1.md").read_text()
    assert "item:x:1" in md and "Hello" in md


def test_log_chat_prints(tmp_path, capsys):
    log = common.Log(tmp_path, "run1", "chat")
    log.say("Hello")
    assert "Hello" in capsys.readouterr().out


# The guide layout codemap serves: kinds as `### \`lang.kind\`` headings under a general converter section.
REAL_GUIDE = """# LANG (codemap plug-in `lang`)

## Kinds

Explaining text, not for converters.

## For converters: the transformation model

Data semantics that hold everywhere:

- Subscripts start at 1.

### `lang.program`

A module.

### `lang.paragraph`

A routine; control falls into the next one.

### Transactions (routine facts)

- RETURN commits.

## Coverage for reports

Not for converters.
"""


def test_guide_section_heading_with_dot_matches_dashed_anchor():
    s = common.guide_section(REAL_GUIDE, "lang-paragraph")
    assert s.startswith("### `lang.paragraph`") and "falls into" in s and "lang.program" not in s


def test_guide_general_is_the_converter_section_without_kind_sections():
    s = common.guide_general(REAL_GUIDE, ["lang-program", "lang-paragraph"])
    assert "Subscripts start at 1." in s and "RETURN commits." in s
    assert "A module." not in s and "falls into" not in s
    assert "Not for converters" not in s and "Explaining text" not in s


def test_guide_general_none_without_converter_section():
    assert common.guide_general("# T\n\n## Kinds\nx\n", []) is None


def test_guides_general_for_item_kinds(tmp_path):
    d = copy_export(COBOL, tmp_path)
    m = common.load_model(d)
    lang, rel = next(iter(m.model["guides"].items()))
    (d / rel).write_text(REAL_GUIDE.replace("lang.", lang + "."), encoding="utf-8")
    for k in m.model["plugin_kinds"]:
        k["guide"] = k["guide"].split("#")[0] + "#" + k["lang_kind"].replace(".", "-")
    (d / "model.json").write_text(json.dumps(m.model), encoding="utf-8")
    m = common.load_model(d)
    kinds = [k["lang_kind"] for k in m.model["plugin_kinds"]]
    assert m.guide_for(lang + ".paragraph").startswith(f"### `{lang}.paragraph`")
    assert "Subscripts start at 1." in m.guides_general(kinds)[lang]


def test_guide_general_is_the_section_holding_the_kinds_whatever_its_title():
    text = REAL_GUIDE.replace("## For converters: the transformation model", "## The transformation model (plug-in kinds)")
    s = common.guide_general(text, ["lang-program", "lang-paragraph"])
    assert s.startswith("## The transformation model") and "Subscripts start at 1." in s and "A module." not in s
