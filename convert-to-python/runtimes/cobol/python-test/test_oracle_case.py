"""CBACT03C written by hand on the runtime, as a conversion would, run on the oracle's recorded case."""
import os
import shutil
from pathlib import Path

import pytest

from rt.runtime.cobol import Area, CobolFile, Field, Key, console, oracle_case, platform, program
from rt.runtime.cobol.cobol_file import INPUT
from rt.runtime.cobol.move import set_text

ORACLE = Path(os.environ.get("ORACLE_ROOT", "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle"))


class Cbact03c:
    def __init__(self):
        self.xref = CobolFile.indexed("XREFFILE", 50, Key(0, 16))
        self.fd_rec, self.card_xref_record = Area.of(50), Area.of(50)
        self.xref_status, self.io_status = Area.of(2), Area.of(2)
        self.appl, self.appl_result = Area.of(4), Field("PIC S9(9) COMP", 0, 4)
        self.end_of_file = "N"

    def run(self, parm: str) -> int:
        console.display("START OF EXECUTION OF PROGRAM CBACT03C")
        self.open()
        while self.end_of_file != "Y":
            if self.end_of_file == "N":
                self.get_next()
                if self.end_of_file == "N":
                    console.display(self.card_xref_record)
        self.close()
        console.display("END OF EXECUTION OF PROGRAM CBACT03C")
        return program.return_code()

    def get_next(self):
        set_text(self.xref_status, self.xref.read(self.fd_rec))
        if self.xref_status.string() == "00":
            self.card_xref_record.move_from(self.fd_rec)
            self.appl_result.set(self.appl, 0)
            console.display(self.card_xref_record)
        else:
            self.appl_result.set(self.appl, 16 if self.xref_status.string() == "10" else 12)
        if self.appl_result.int_value(self.appl) == 0:
            return
        if self.appl_result.int_value(self.appl) == 16:
            self.end_of_file = "Y"
        else:
            console.display("ERROR READING XREFFILE")
            self.abend()

    def open(self):
        set_text(self.xref_status, self.xref.open(INPUT))
        if self.xref_status.string() != "00":
            console.display("ERROR OPENING XREFFILE")
            self.abend()

    def close(self):
        set_text(self.xref_status, self.xref.close())
        if self.xref_status.string() != "00":
            console.display("ERROR CLOSING XREFFILE")
            self.abend()

    def abend(self):
        console.display("ABENDING PROGRAM")
        platform.CEE3ABD(999, 0)


def cbact03c(parm: str) -> int:
    return program.run(lambda: program.set_return_code(Cbact03c().run(parm)))


def case(name="xref") -> Path:
    p = ORACLE / "cases" / "carddemo" / "CBACT03C" / name
    if not p.is_dir():
        pytest.skip(f"no oracle case {p}")
    return p


def test_hand_converted_cbact03c_matches_the_oracle():
    c = case()
    assert oracle_case.compare(c, oracle_case.run(c, cbact03c)) == []


def test_a_case_recorded_under_another_trunc_is_refused(tmp_path):
    import json
    from rt.runtime.cobol import profiles
    from rt.runtime.cobol.cics import RuntimeRefusal
    c = case()
    assert json.loads((c / "case.json").read_text())["trunc"] == "std"      # the zos profile's
    assert oracle_case.compare(c, oracle_case.run(c, cbact03c, profile="zos")) == []
    bin_profile = {**profiles.builtin("zos"), "numbers": {**profiles.builtin("zos")["numbers"], "trunc": "bin"}}
    with pytest.raises(RuntimeRefusal, match="TRUNC 'std'"):
        oracle_case.run(c, cbact03c, profile=bin_profile)


def test_one_changed_expected_byte_is_one_difference(tmp_path):
    c = case()
    copy = tmp_path / "xref"
    shutil.copytree(c, copy)
    out = bytearray((copy / "out/stdout").read_bytes())
    out[40] = ord("8") if out[40] == ord("9") else ord("9")
    (copy / "out/stdout").write_bytes(bytes(out))
    d = oracle_case.compare(copy, oracle_case.run(copy, cbact03c))
    assert len(d) == 1 and d[0].startswith("stdout: differs at byte 40"), d


def test_records_from_text_are_padded_and_cr_dropped():
    assert oracle_case.records(b"AB\r\nCDE\n", 4) == [b"AB  ", b"CDE "]
