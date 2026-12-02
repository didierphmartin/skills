"""A design of the page variant (a Java source: forms with `layout: page`, operations with `call`) is refused until
the Java backend exists (design-web-app spec §8), before any other setting is read."""
import json
import shutil

import pytest

import build
from conftest import DESIGNS


@pytest.mark.parametrize("variant", ["page_form", "call_operation"])
def test_page_variant_refused(variant, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(DESIGNS["orders-list"], design)
    name = "screens.json" if variant == "page_form" else "resources.json"
    doc = json.loads((design / name).read_text())
    if variant == "page_form":
        doc["forms"][0]["layout"] = "page"
    else:
        doc["resources"][0]["operations"][0]["call"] = {"unit": "cls:a.B", "routine": "cls:a.B#f()"}
    (design / name).write_text(json.dumps(doc))
    capsys.readouterr()
    code = build.main(["--design", str(design), "--project", str(tmp_path / "nowhere"), "--out", str(tmp_path / "o")])
    assert code == 0
    assert capsys.readouterr().out.splitlines() == ["SKIPPED: page variant (Java source) not supported yet (P4)"]
    assert not (tmp_path / "o").exists()
