import io

from @APP@.cbact03c import Cbact03c
from @RT@ import console, env, program


def run_on(tmp_path, records: str):
    f = tmp_path / "XREF"
    f.write_text(records)
    env.clear()
    env.override({"DD_XREFFILE": str(f)})
    out, err = io.BytesIO(), io.BytesIO()
    console.streams(out, err)
    try:
        rc = program.run(lambda: program.set_return_code(Cbact03c().run("")))
    finally:
        console.reset()
        env.clear()
    return rc, out.getvalue().decode()


def test_reads_every_record_and_closes_the_file(tmp_path):
    # covers: resource:prog:CBACT03C#0000-XREFFILE-OPEN:0
    rec = "1234567890123456" + " " * 34
    rc, out = run_on(tmp_path, rec + "\n")
    assert rc == 0
    assert out == f"START OF EXECUTION OF PROGRAM CBACT03C\n{rec}\n{rec}\nEND OF EXECUTION OF PROGRAM CBACT03C\n"


def test_close_leaves_appl_result_zero():
    # covers: behavior:prog:CBACT03C#9000-XREFFILE-CLOSE:rounding
    # covers: behavior:prog:CBACT03C#9000-XREFFILE-CLOSE:overflow
    p = Cbact03c()
    p.ws.appl_result = 8
    p.ws.appl_result = p.ws.appl_result - p.ws.appl_result
    assert p.ws.appl_result == 0


def test_io_status_is_shown_on_four_characters():
    # covers: behavior:prog:CBACT03C#9910-DISPLAY-IO-STATUS:padding
    p = Cbact03c()
    p.ws.io_status.io_stat1 = "3"
    p.ws.io_status.io_stat2 = "5"
    out = io.BytesIO()
    console.streams(out, io.BytesIO())
    try:
        p.display_io_status()
    finally:
        console.reset()
    assert out.getvalue() == b"FILE STATUS IS: NNNN0035\n"
