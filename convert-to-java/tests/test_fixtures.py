import json

from helpers import COBOL2, JAVA2, read_json
import variants


def test_02_fixtures_carry_runnable_and_tests():
    m = read_json(COBOL2 / "model.json")
    assert m["schema_version"] == "0.2"
    assert m["entry_points"][0]["unit"] == "prog:INTCALC"
    assert read_json(JAVA2 / "model.json")["tests"] == ["cls:com.example.bank.TransferServiceTest"]


def test_runnable_variant_without_start_routine(tmp_path):
    d = variants.runnable(JAVA2, tmp_path, "cls:com.example.bank.TransferService", runnable="yes",
                          run_as="main method", start="main", entry=None)
    m = read_json(d / "model.json")
    ep = [e for e in m["entry_points"] if e["unit"] == "cls:com.example.bank.TransferService"]
    assert ep == [{"unit": "cls:com.example.bank.TransferService", "runnable": "yes", "run_as": "main method",
                   "starts": [{"routine": None, "start": "main"}]}]
    u = read_json(d / m["files"]["units"]["cls:com.example.bank.TransferService"])
    assert u["runnable"] == "yes" and "entry" not in u["interface"]
    assert read_json(JAVA2 / "model.json") != m          # the fixture itself is untouched
