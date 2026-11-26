"""Slice 3's job runner, batch data sets and batch window (design D4-D8), on CardDemo's report job: CORPT00C writes the
TRANREPT job to the internal reader queue JOBS; the runner reads it with the design's procedures (TRANREPT, REPROC),
unloads TRANSACT with IDCAMS REPRO, filters and sorts it with DFSORT, and runs the converted batch program CBTRN03C
(conftest.CARDDEMO_BATCH_PY). Data from the written cases (conftest.CARDDEMO_CASES): CORPT00C's enter-monthly (the 17
JOBS records at its clock) and the batch case CBTRN03C/report (its inputs: the posted transactions of
CBTRN02C/post-daily, sorted by hand as the SORT step would; its TRANREPT and stdout). IDCAMS's control member
CNTL(REPROCT) comes from the CardDemo sources (conftest.CARDDEMO_SRC). Some tests also run on the DATABASE_URL database
(MySQL 8 / Postgres 16) when it is set (the `database` fixture).
"""
import json

import pytest

from conftest import CARDDEMO_CASES, CARDDEMO_SRC, DESIGNS, case
from test_slice3_api import run_on

RESOURCES = json.loads((DESIGNS["carddemo"] / "resources.json").read_text())
JOB = RESOURCES["jobs"][0]
REPORT = CARDDEMO_CASES / "CBTRN03C" / "report"
POSTED = CARDDEMO_CASES / "CBTRN02C" / "post-daily" / "out" / "TRANFILE"
TOKEN = "window-token-0123456789"
JULY = "2022/07/18 20:00:00"


def inputs(tmp_path):
    """The files the tests load: TRANSACT's records (the posted transactions; their FILLER, X'00' as GnuCOBOL left
    it, blank: a text column holds no X'00'), the cross-reference, the transaction types and categories, IDCAMS's
    control member. CardDemo's member as shipped (`reproct_shipped`) starts its comments with `/*` in column 1,
    outside IDCAMS's default margins (2-72): IDCAMS reads the rest of those lines as commands, and the job ends
    jcl_error (test_idcams_margins_follow_the_parm). The runs load `reproct`: the member's command lines only (its
    REPRO, as written), the control member a site would load for the job (a data question for the controller)."""
    for p in (REPORT / "case.json", POSTED, CARDDEMO_SRC / "ctl" / "REPROCT.ctl"):
        if not p.is_file():
            pytest.skip(f"{p} is not there (set CARDDEMO_CASES / CARDDEMO_SRC)")
    data = POSTED.read_bytes()
    recs = [data[i:i + 350] for i in range(0, len(data), 351)]
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "transact.dat").write_bytes(b"".join(r[:330] + b" " * 20 for r in recs))
    shipped = (CARDDEMO_SRC / "ctl" / "REPROCT.ctl").read_text(encoding="latin-1").split("\n")
    (tmp_path / "reproct.txt").write_text("\n".join(ln for ln in shipped if ln.strip() and not ln.startswith("/*"))
                                          + "\n", encoding="latin-1")
    return {"transact": str(tmp_path / "transact.dat"), "xref": str(REPORT / "in" / "cardxref.txt"),
            "trantype": str(REPORT / "in" / "trantype.txt"), "trancatg": str(REPORT / "in" / "trancatg.txt"),
            "reproct": str(tmp_path / "reproct.txt"), "reproct_shipped": str(CARDDEMO_SRC / "ctl" / "REPROCT.ctl")}


HELPERS = """
import os, subprocess as _sp, sys as _sys, threading
from batch import runner as _runner, datasets as _datasets


def load(*args):
    p = _sp.run([_sys.executable, "scripts/load.py", *args], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout.strip()


def load_all(f, catalog=("TRANTYPE", "TRANCATG", "REPROCT"), tables=True):
    if tables:
        load("load", "--store", "file:TRANSACT", "--file", f["transact"], "--form", "fixed")
        load("load", "--store", "file:CCXREF", "--file", f["xref"], "--form", "lines")
    if "TRANTYPE" in catalog:
        load("dataset", "--dsn", "AWS.M2.CARDDEMO.TRANTYPE.VSAM.KSDS", "--file", f["trantype"], "--form", "lines",
             "--lrecl", "60", "--key", "0,2")
    if "TRANCATG" in catalog:
        load("dataset", "--dsn", "AWS.M2.CARDDEMO.TRANCATG.VSAM.KSDS", "--file", f["trancatg"], "--form", "lines",
             "--lrecl", "60", "--key", "0,6")
    if "REPROCT" in catalog:
        load("dataset", "--dsn", "AWS.M2.CARDDEMO.CNTL(REPROCT)", "--file", f["reproct"], "--form", "lines",
             "--lrecl", "80")


def wait(jid, headers, client=None, timeout=300):
    c = client or api
    end = time.time() + timeout
    while True:
        j = c.get("/jobs/" + jid, headers=headers).json()
        if j.get("status") != "running" or time.time() > end:
            return j
        time.sleep(0.1)


def output(jid, dd, headers, client=None):
    r = (client or api).get("/jobs/" + jid + "/output/" + dd, headers=headers)
    return [r.status_code, r.content.decode("latin-1")]


def codes(j):
    return [s["condition_code"] for s in j["steps"]]


def submit(body, headers=None, client=None):
    r = (client or api).post("/jobs/transaction_report", headers=headers or U, json=body)
    return [r.status_code, r.json()]
"""


def codes(j):
    return [s["condition_code"] for s in j["steps"]]


def env(tmp_path, clock="2026/11/22 09:08:07", **more):
    return {"DATA_DIR": str(tmp_path / "var"), "RUNTIME_CLOCK": clock, **more}


def run(venv, project, database, tmp_path, body, **more):
    return run_on(venv, project, database, HELPERS + body, env=env(tmp_path, **more))


# --------------------------------------------------------------------------- the report job


def test_the_report_job_runs_end_to_end(venv, carddemo_jobs, tmp_path, database):
    """CORPT00C (enter-monthly, at its clock) submits the job: the program's message and the job's id; the runner gets
    the 17 records the case expects on JOBS and runs REPRO, SORT and CBTRN03C (condition codes 0; November 2026 holds
    no transaction: an empty report). The same submission at 2022-07-18 (July 2022, the batch case's window) gives
    CBTRN03C/report's TRANREPT byte for byte, and its DISPLAY output (SYSOUT) is the case's stdout (the records'
    FILLER blank, as loaded)."""
    c = case("CORPT00C", "enter-monthly")
    f = inputs(tmp_path)
    got = run(venv, carddemo_jobs, database, tmp_path, f"""
load_all({f!r})
out["nov"] = submit({{"monthly": "X"}})
jid = out["nov"][1]["job_id"]
out["nov_job"] = wait(jid, U)
out["records"] = [r.hex().upper() for r in _runner.get().store.records(jid)]
out["nov_report"] = output(jid, "TRANREPT", U)
os.environ["RUNTIME_CLOCK"] = {JULY!r}
july = TestClient(main.create_app(), raise_server_exceptions=False)
out["jul"] = submit({{"monthly": "X"}}, client=july)
jid = out["jul"][1]["job_id"]
out["jul_job"] = wait(jid, U, client=july)
out["jul_report"] = output(jid, "TRANREPT", U, client=july)
out["jul_sysout"] = output(jid, "STEP10.STEP10R.SYSOUT", U, client=july)
out["jul_sort"] = output(jid, "STEP10.STEP05R.SYSOUT", U, client=july)
out["listed"] = [j["id"] for j in july.get("/jobs", headers=U).json()["jobs"]]
""")
    assert got["nov"][0] == 200 and got["nov"][1]["message"] == c["expect"]["map_output"]["ERRMSG"].rstrip()
    assert got["records"] == [x.upper() for x in c["expect"]["queues"]["JOBS"]]
    assert got["nov_job"]["status"] == "ended" and got["nov_job"]["error"] is None
    assert codes(got["nov_job"]) == ["0", "0", "0"]
    assert [s["name"] for s in got["nov_job"]["steps"]] == [s["name"] for s in JOB["steps"]]
    assert got["nov_report"] == [200, ""]
    assert got["jul"][0] == 200 and got["jul"][1]["message"] == "Monthly report submitted for printing ..."
    assert got["jul_job"]["status"] == "ended" and codes(got["jul_job"]) == ["0", "0", "0"]
    assert got["jul_report"] == [200, (REPORT / "out" / "TRANREPT").read_bytes().decode("latin-1")]
    stdout = (REPORT / "out" / "stdout").read_bytes().replace(b"\0" * 20, b" " * 20)
    assert got["jul_sysout"] == [200, stdout.decode("latin-1")]
    assert "ICE054I 0 RECORDS - IN: 262, OUT: 262" in got["jul_sort"][1]
    assert got["listed"] == [got["jul"][1]["job_id"], got["nov"][1]["job_id"]]      # newest first
    assert got["jul_job"]["outputs"][-1] == {"dd": "TRANREPT", "step": "STEP10.STEP10R"}


def test_sort_include_and_symnames_match_the_hand_made_input(venv, carddemo_jobs, tmp_path):
    """The SORT step of the design's procedure (its SYSIN, its SYMNAMES with the window 2022-07-01..2022-07-31 the
    batch case was made with) on the posted transactions (unsorted, in transaction id order) gives the batch case's
    hand-made transact-sorted.txt: the INCLUDE on the processing date, the card number (ZD) ascending, ties in input
    order."""
    inputs(tmp_path)
    proc = next(p for p in JOB["procs"] if any(s["name"] == "SYMNAMES" for s in p["statements"]))
    sym = next(s["data"] for s in proc["statements"] if s["name"] == "SYMNAMES")
    sym = [ln.replace("C'2022-01-01'", "C'2022-07-01'").replace("C'2022-07-06'", "C'2022-07-31'") for ln in sym]
    sysin = next(s["data"] for s in proc["statements"] if s["name"] == "SYSIN" and s.get("data"))
    want = [ln.ljust(350) for ln in (REPORT / "in" / "transact-sorted.txt").read_bytes().decode("latin-1")
            .split("\n")[:-1]]
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, f"""
from batch import utilities as _u
data = open({str(POSTED)!r}, "rb").read()
recs = [data[i:i + 350] for i in range(0, len(data), 351)]
cc, sorted_, lines = _u.dfsort([ln.encode("latin-1") for ln in {sysin!r}], [ln.encode("latin-1") for ln in {sym!r}],
                               _datasets.Dataset(lrecl=350, records=recs), _runner.get().platform)
out["cc"], out["lines"] = cc, lines
out["sorted"] = [r.decode("latin-1") for r in sorted_.records]
""")
    assert got["cc"] == 0
    assert got["sorted"] == want
    assert "ICE054I 0 RECORDS - IN: 262, OUT: 262" in got["lines"]


def test_a_reversed_range_gives_an_empty_report(venv, carddemo_jobs, tmp_path):
    """A custom range whose start is after its end (CORPT00C checks each date, not their order): the job runs, the
    SORT's INCLUDE keeps no record, CBTRN03C writes an empty TRANREPT; every condition code 0."""
    f = inputs(tmp_path)
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, f"""
load_all({f!r})
out["r"] = submit({{"custom": "X", "sdtmm": "07", "sdtdd": "31", "sdtyyyy": "2022", "edtmm": "07", "edtdd": "01",
                   "edtyyyy": "2022"}})
jid = out["r"][1]["job_id"]
out["job"] = wait(jid, U)
out["records"] = [r.decode("latin-1").rstrip() for r in _runner.get().store.records(jid)]
out["sortout"] = output(jid, "SORTOUT", U)
out["report"] = output(jid, "TRANREPT", U)
out["sort"] = output(jid, "STEP10.STEP05R.SYSOUT", U)
""", clock=JULY)
    assert got["r"][0] == 200 and got["r"][1]["message"] == "Custom report submitted for printing ..."
    assert "2022-07-31 2022-07-01" in got["records"]
    assert got["job"]["status"] == "ended" and codes(got["job"]) == ["0", "0", "0"]
    assert got["sortout"] == [200, ""] and got["report"] == [200, ""]
    assert "ICE054I 0 RECORDS - IN: 262, OUT: 0" in got["sort"][1]


def test_an_unsupported_statement_ends_the_job_with_a_jcl_error(venv, carddemo_jobs, tmp_path):
    """A statement outside the subset (COND on the EXEC, an IF) ends the job jcl_error naming the statement and the
    reason, no step run. The online submission still answers as the program does when its job cannot run: a data
    set missing from the catalog (IDCAMS's control member, P11) is a jcl_error naming it; one missing at the last
    step leaves the earlier steps' generations cataloged and makes none for the step that did not run (nothing
    half-written)."""
    c = case("CORPT00C", "enter-monthly")
    f = inputs(tmp_path)
    records = [bytes.fromhex(x) for x in c["expect"]["queues"]["JOBS"]]
    cond = [r.decode("latin-1").replace("EXEC PROC=TRANREPT ", "EXEC PROC=TRANREPT,COND=(4,LT)").encode("latin-1")
            for r in records]
    with_if = records[:5] + [b"// IF RC = 0 THEN".ljust(80)] + records[5:]
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, f"""
load_all({f!r}, catalog=("TRANTYPE", "TRANCATG"))
r = _runner.get()
for name, recs in (("cond", {[x.hex() for x in cond]!r}), ("if", {[x.hex() for x in with_if]!r})):
    jid = r.submit("transaction_report", [bytes.fromhex(x) for x in recs], "USER0001")
    out[name] = wait(jid, U)
out["online"] = submit({{"monthly": "X"}})
out["missing"] = wait(out["online"][1]["job_id"], U)
load_all({f!r}, catalog=("REPROCT",), tables=False)
cat = _datasets.Catalog(r.catalog.root)
cat.delete("AWS.M2.CARDDEMO.TRANCATG.VSAM.KSDS")
out["late"] = wait(submit({{"monthly": "X"}})[1]["job_id"], U)
out["gens"] = {{b: cat.generations(b) for b in ("AWS.M2.CARDDEMO.TRANSACT.BKUP", "AWS.M2.CARDDEMO.TRANSACT.DALY",
                                               "AWS.M2.CARDDEMO.TRANREPT")}}
""", clock=JULY)
    assert got["cond"]["status"] == "jcl_error" and "COND" in got["cond"]["error"]["reason"]
    assert "EXEC PROC=TRANREPT,COND=(4,LT)" in got["cond"]["error"]["statement"]
    assert got["if"]["status"] == "jcl_error" and got["if"]["error"]["reason"].startswith("the IF statement")
    assert codes(got["cond"]) == codes(got["if"]) == [None, None, None]
    assert got["online"][0] == 200 and got["online"][1]["message"] == "Monthly report submitted for printing ..."
    assert got["missing"]["status"] == "jcl_error" and codes(got["missing"]) == [None, None, None]
    assert got["missing"]["error"]["statement"].startswith("procedure REPROC")
    assert "AWS.M2.CARDDEMO.CNTL(REPROCT) is not in the catalog" in got["missing"]["error"]["reason"]
    assert got["late"]["status"] == "jcl_error" and codes(got["late"]) == ["0", "0", None]
    assert "AWS.M2.CARDDEMO.TRANCATG.VSAM.KSDS is not in the catalog" in got["late"]["error"]["reason"]
    assert got["gens"] == {"AWS.M2.CARDDEMO.TRANSACT.BKUP": [1], "AWS.M2.CARDDEMO.TRANSACT.DALY": [1],
                           "AWS.M2.CARDDEMO.TRANREPT": []}


# --------------------------------------------------------------------------- a job that writes a store, the window

# A job of the test's own (no CardDemo job writes a store): IDCAMS REPRO from a catalog data set into the
# cross-reference KSDS, which is the online store file:CCXREF.
LOAD_JOB = {"name": "load_xref", "queue": "JOBS", "procs": [],
            "steps": [{"name": "STEP1", "run": "utility:repro"}],
            "datasets": [{"dsn": "TEST.XREF.SEQ", "bind": "catalog"},
                         {"dsn": "AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS", "bind": "store:file:CCXREF"}]}
LOAD_JCL = ["//LOADX JOB 'LOAD XREF',CLASS=A", "//STEP1 EXEC PGM=IDCAMS", "//SYSPRINT DD SYSOUT=*",
            "//IN DD DISP=SHR,DSN=TEST.XREF.SEQ", "//OUT DD DISP=OLD,", "//   DSN=AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS",
            "//SYSIN DD *", "  REPRO INFILE(IN) OUTFILE(OUT)", "/*", "/*EOF"]
WINDOW = """
r = _runner.get()
r.jobs[%(name)r] = %(job)r
xref = [ln.ljust(50)[:50].encode("latin-1") for ln in open(%(xref)r, encoding="latin-1").read().split("\\n") if ln]
r.catalog.write("TEST.XREF.SEQ", _datasets.Dataset(lrecl=50, records=xref))
ADMIN = {"Authorization": "Bearer %(token)s"}


def window(action, client=None):
    w = (client or api).post("/admin/batch-window", headers=ADMIN, json={"action": action})
    return [w.status_code, w.json()]


def submit_load():
    return r.submit(%(name)r, [ln.ljust(80).encode("latin-1") for ln in %(jcl)r], "USER0001")
"""


def window_body(f):
    return WINDOW % {"name": LOAD_JOB["name"], "job": LOAD_JOB, "xref": f["xref"], "token": TOKEN, "jcl": LOAD_JCL}


def test_a_job_that_writes_a_store_is_held_for_the_window(venv, carddemo_jobs, tmp_path, database):
    """A REPRO into a KSDS that is an online store waits, held, outside a batch window; the window's start (POST
    /admin/batch-window) drains, closes the API (503 maintenance while it is closed) and runs it: its records go into
    the table at the step's end; after the window ends the API is open again and the rows are there."""
    f = inputs(tmp_path)
    got = run(venv, carddemo_jobs, database, tmp_path, window_body(f) + """
jid = submit_load()
out["before"] = wait(jid, U)
out["rows_before"] = len(rows("file:CCXREF"))
out["start"] = window("start")
out["during"] = [api.get("/jobs", headers=U).status_code, api.get("/jobs", headers=U).json()]
out["status"] = window("status")
out["rows_during"] = len(rows("file:CCXREF"))
out["end"] = window("end")
out["after"] = api.get("/jobs/" + jid, headers=U).json()
out["rows"] = rows("file:CCXREF")
out["sysprint"] = output(jid, "SYSPRINT", U)
""", BATCH_WINDOW_TOKEN=TOKEN)
    assert got["before"]["status"] == "held" and got["rows_before"] == 0
    assert got["start"][0] == 200 and got["start"][1]["state"] == "closed"
    assert got["start"][1]["ran"] == [got["after"]["id"]]
    assert got["during"] == [503, {"error": "maintenance",
                                   "message": "The application is closed for batch processing. Please try again "
                                              "later."}]
    assert got["status"][1]["state"] == "closed" and got["rows_during"] == 50
    assert got["end"][0] == 200 and got["end"][1]["state"] == "open"
    assert got["after"]["status"] == "ended" and codes(got["after"]) == ["0"]
    xref = [ln for ln in (REPORT / "in" / "cardxref.txt").read_text(encoding="latin-1").split("\n") if ln]
    assert sorted(r["XREF-CARD-NUM"] for r in got["rows"]) == sorted(ln[:16] for ln in xref)
    assert "IDC0005I NUMBER OF RECORDS PROCESSED WAS 50" in got["sysprint"][1]


def test_window_start_drains_in_flight_requests_then_answers_503(venv, carddemo_jobs, tmp_path):
    """The start waits for the request in flight (it ends 200, before the start answers), then every request is 503
    maintenance (GET /openapi.yaml and the window endpoint aside) until the end. A request still in flight past
    BATCH_DRAIN_SECONDS: the start fails (409 window_not_started) and the API stays open. Without BATCH_WINDOW_TOKEN
    the endpoint is off (404); a wrong token is 401."""
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, """
ADMIN = {"Authorization": "Bearer %s"}
out["off"] = api.post("/admin/batch-window", headers=ADMIN, json={"action": "status"}).status_code
os.environ["BATCH_WINDOW_TOKEN"] = "%s"


class Slow(Spy):
    def __init__(self, seconds):
        super().__init__()
        self.seconds = seconds

    def run(self, call):
        time.sleep(self.seconds)
        stamps["slow_done"] = time.time()
        return {"message": "done", "job_id": None}


def admin(client, action):
    w = client.post("/admin/batch-window", headers=ADMIN, json={"action": action})
    stamps[action + "_done"] = time.time()
    return [w.status_code, w.json()]


stamps, res = {}, {}
app = main.create_app(adapter=Slow(1.5))
c1 = TestClient(app, raise_server_exceptions=False)
c2 = TestClient(app, raise_server_exceptions=False)
out["wrong"] = c2.post("/admin/batch-window", headers={"Authorization": "Bearer nope"},
                       json={"action": "status"}).status_code
t = threading.Thread(target=lambda: res.__setitem__("slow", c1.post("/jobs/transaction_report", headers=U,
                                                                     json={"monthly": "X"})))
t.start()
time.sleep(0.3)
out["start"] = admin(c2, "start")
t.join()
out["slow"] = [res["slow"].status_code, res["slow"].json()]
out["order"] = stamps["slow_done"] <= stamps["start_done"]
closed = c1.get("/jobs", headers=U)
out["closed"] = [closed.status_code, closed.json()]
out["doc"] = c1.get("/openapi.yaml").status_code
out["end"] = admin(c2, "end")
out["open"] = c1.get("/jobs", headers=U).status_code

os.environ["BATCH_DRAIN_SECONDS"] = "1"
app = main.create_app(adapter=Slow(3))
c1 = TestClient(app, raise_server_exceptions=False)
c2 = TestClient(app, raise_server_exceptions=False)
t = threading.Thread(target=lambda: res.__setitem__("slow", c1.post("/jobs/transaction_report", headers=U,
                                                                     json={"monthly": "X"})))
t.start()
time.sleep(0.3)
out["timeout"] = admin(c2, "start")
out["still_open"] = c2.get("/jobs", headers=U).status_code
t.join()
out["slow2"] = res["slow"].status_code
""" % (TOKEN, TOKEN))
    assert got["off"] == 404 and got["wrong"] == 401
    assert got["start"][0] == 200 and got["start"][1]["state"] == "closed"
    assert got["slow"] == [200, {"message": "done", "job_id": None}] and got["order"] is True
    assert got["closed"] == [503, {"error": "maintenance", "message": "The application is closed for batch "
                                                                    "processing. Please try again later."}]
    assert got["doc"] == 200
    assert got["end"][1]["state"] == "open" and got["open"] == 200
    assert got["timeout"][0] == 409 and got["timeout"][1]["code"] == "window_not_started"
    assert got["still_open"] == 200 and got["slow2"] == 200


def test_window_end_runs_nothing_twice_and_reopens(venv, carddemo_jobs, tmp_path):
    """The operator's command (`python -m app.batch window start|end|status`) runs the held job once; a second
    window runs nothing (the job ended: its records are not loaded twice); each end opens the API again."""
    f = inputs(tmp_path)
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, window_body(f) + """
def command(action):
    p = _sp.run([_sys.executable, "-m", "app.batch", "window", action], capture_output=True, text=True)
    return [p.returncode, json.loads(p.stdout) if p.stdout.startswith("{") else p.stdout + p.stderr]


jid = submit_load()
out["held"] = wait(jid, U)["status"]
out["start1"] = command("start")
out["closed"] = api.get("/jobs", headers=U).status_code
out["status"] = command("status")
out["end1"] = command("end")
out["start2"] = window("start")
out["end2"] = window("end")
out["job"] = api.get("/jobs/" + jid, headers=U).json()
out["open"] = api.get("/jobs", headers=U).status_code
out["rows"] = len(rows("file:CCXREF"))
""", BATCH_WINDOW_TOKEN=TOKEN)
    assert got["held"] == "held"
    assert got["start1"][0] == 0, got["start1"]
    assert got["start1"][0] == 0 and got["start1"][1]["state"] == "closed" and got["start1"][1]["ran"] == [
        got["job"]["id"]]
    assert got["closed"] == 503 and got["status"][1]["state"] == "closed"
    assert got["end1"][1]["state"] == "open"
    assert got["start2"][1]["ran"] == [] and got["end2"][1]["state"] == "open"
    assert got["job"]["status"] == "ended" and codes(got["job"]) == ["0"]
    assert got["open"] == 200 and got["rows"] == 50


# --------------------------------------------------------------------------- who sees which job


def test_jobs_are_listed_for_their_owner_only(venv, carddemo_jobs, tmp_path):
    """D5: GET /jobs lists the caller's own submissions; another user's job (its status, its outputs) is 404 as one
    that does not exist; the administrator, whom the menus do not offer the report, is 403."""
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, """
mine = submit({"monthly": "X"})[1]["job_id"]
theirs = submit({"yearly": "X"}, headers=U2)[1]["job_id"]
wait(mine, U), wait(theirs, U2)
out["u"] = [j["id"] for j in api.get("/jobs", headers=U).json()["jobs"]]
out["u2"] = [j["id"] for j in api.get("/jobs", headers=U2).json()["jobs"]]
out["peek"] = [api.get("/jobs/" + theirs, headers=U).status_code,
               api.get("/jobs/" + theirs + "/output/SYSPRINT", headers=U).status_code,
               api.get("/jobs/" + theirs, headers=U2).status_code]
out["admin"] = api.get("/jobs", headers=A).status_code
out["nobody"] = api.get("/jobs").status_code
out["ids"] = [mine, theirs]
""")
    mine, theirs = got["ids"]
    assert got["u"] == [mine] and got["u2"] == [theirs]
    assert got["peek"] == [404, 404, 200]
    assert got["admin"] == 403 and got["nobody"] == 401


# --------------------------------------------------------------------------- fix round 1: margins, PARM, lock, rerun, env

OWN = """
r = _runner.get()
ADMIN = {"Authorization": "Bearer %s"}


def define(name, steps, datasets):
    r.jobs[name] = {"name": name, "queue": "JOBS", "procs": [], "steps": steps,
                    "datasets": [{"dsn": d, "bind": b} for d, b in datasets]}


def submit_jcl(name, lines):
    return r.submit(name, [ln.ljust(80).encode("latin-1") for ln in lines], "USER0001")


def window(action):
    w = api.post("/admin/batch-window", headers=ADMIN, json={"action": action})
    return [w.status_code, w.json()]


def catalog_lines(dsn, path, lrecl):
    data = [ln.ljust(lrecl)[:lrecl].encode("latin-1") for ln in open(path, encoding="latin-1").read().split("\\n")
            if ln]
    r.catalog.write(dsn, _datasets.Dataset(lrecl=lrecl, records=data))
""" % TOKEN


def test_idcams_margins_follow_the_parm(venv, carddemo_jobs, tmp_path):
    """IDCAMS reads its SYSIN between the default margins 2 and 72 (z/OS DFSMS Access Method Services Commands): CardDemo's
    control member as shipped, whose comments start with `/*` in column 1, ends the job jcl_error naming its first
    line; the same member under PARM='MARGINS(1 72)' runs. Any other PARM on IDCAMS, and any PARM on DFSORT, is a
    jcl_error at submission (nothing run)."""
    f = inputs(tmp_path)
    copy = ["//CP JOB 'COPY'", "//STEP1 EXEC PGM=IDCAMS{parm}", "//SYSPRINT DD SYSOUT=*",
            "//FILEIN DD DISP=SHR,DSN=TEST.XREF.SEQ", "//FILEOUT DD DISP=(NEW,CATLG,DELETE),DSN=TEST.XREF.OUT{n},",
            "// DCB=(LRECL=50,RECFM=FB)", "//SYSIN DD DISP=SHR,DSN=TEST.CNTL(COPY)", "/*EOF"]
    sort = ["//SR JOB 'SORT'", "//STEP1 EXEC PGM=SORT,PARM='EQUALS'", "//SYSOUT DD SYSOUT=*",
            "//SORTIN DD DISP=SHR,DSN=TEST.XREF.SEQ", "//SORTOUT DD DISP=(NEW,CATLG,DELETE),DSN=TEST.XREF.OUT3",
            "//SYSIN DD *", "  SORT FIELDS=(1,16,CH,A)", "/*", "/*EOF"]
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, OWN + f"""
define("copy", [{{"name": "STEP1", "run": "utility:repro"}}],
       [("TEST.XREF.SEQ", "catalog"), ("TEST.CNTL(COPY)", "catalog")] +
       [("TEST.XREF.OUT" + n, "catalog") for n in ("1", "2", "4")])
define("sort", [{{"name": "STEP1", "run": "utility:sort"}}], [("TEST.XREF.SEQ", "catalog"), ("TEST.XREF.OUT3", "catalog")])
catalog_lines("TEST.XREF.SEQ", {f["xref"]!r}, 50)
catalog_lines("TEST.CNTL(COPY)", {f["reproct_shipped"]!r}, 80)
lines = {copy!r}
for key, parm, n in (("default", "", "1"), ("margins", ",PARM='MARGINS(1 72)'", "2"),
                     ("graphics", ",PARM='GRAPHICS(CHAIN(PN))'", "4")):
    jid = submit_jcl("copy", [ln.replace("{{parm}}", parm).replace("{{n}}", n) for ln in lines])
    out[key] = wait(jid, U)
out["sort"] = wait(submit_jcl("sort", {sort!r}), U)
out["copied"] = len(r.catalog.read("TEST.XREF.OUT2").records)
out["not_made"] = [r.catalog.exists("TEST.XREF.OUT" + n) for n in ("1", "4")]
""")
    d = got["default"]
    assert d["status"] == "jcl_error" and codes(d) == [None], d
    assert d["error"]["statement"].startswith("STEP1.SYSIN line 1: * Copyright"), d["error"]
    assert "not in the job runner's subset" in d["error"]["reason"]
    assert got["margins"]["status"] == "ended" and codes(got["margins"]) == ["0"] and got["copied"] == 50
    g = got["graphics"]
    assert g["status"] == "jcl_error" and "MARGINS(left right)" in g["error"]["reason"] and codes(g) == [None]
    assert got["sort"]["status"] == "jcl_error" and "PARM" in got["sort"]["error"]["reason"]
    assert got["not_made"] == [False, False]


def test_jobs_run_one_at_a_time_across_runners(venv, carddemo_jobs, tmp_path):
    """Two runners (as two backend processes sharing DATA_DIR) and the backend's own worker take the two jobs at
    once: the run lock makes them run one after the other (their runs do not overlap), each takes a generation of
    its own (none written over), and both reports are the batch case's."""
    f = inputs(tmp_path)
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, f"""
load_all({f!r})
d = _runner.get().data_dir
records = [bytes.fromhex(x) for x in {[x for x in case("CORPT00C", "enter-monthly")["expect"]["queues"]["JOBS"]]!r}]
records = [x.replace(b"2026-11-01", b"2022-07-01").replace(b"2026-11-30", b"2022-07-31") for x in records]
r1, r2 = _runner.Runner(d), _runner.Runner(d)
ids = [r1.submit("transaction_report", records, "USER0001") for _ in range(2)]
ts = [threading.Thread(target=x.run_next) for x in (r1, r2)]
[t.start() for t in ts]
[t.join() for t in ts]
jobs = [wait(i, U) for i in ids]
out["codes"] = [codes(j) for j in jobs]
out["ran"] = sorted(_runner.get().store.load(i)["ran"] for i in ids)
out["gens"] = {{b: r1.catalog.generations(b) for b in ("AWS.M2.CARDDEMO.TRANSACT.BKUP",
                                                     "AWS.M2.CARDDEMO.TRANSACT.DALY", "AWS.M2.CARDDEMO.TRANREPT")}}
out["reports"] = [output(i, "TRANREPT", U)[1] for i in ids]
""", clock=JULY)
    assert got["codes"] == [["0", "0", "0"], ["0", "0", "0"]]
    (a0, a1), (b0, b1) = got["ran"]
    assert a1 <= b0, got["ran"]                        # the second run started after the first ended
    assert got["gens"] == {"AWS.M2.CARDDEMO.TRANSACT.BKUP": [1, 2], "AWS.M2.CARDDEMO.TRANSACT.DALY": [1, 2],
                           "AWS.M2.CARDDEMO.TRANREPT": [1, 2]}
    want = (REPORT / "out" / "TRANREPT").read_bytes().decode("latin-1")
    assert got["reports"] == [want, want]


def test_a_held_job_runs_again_from_its_first_step(venv, carddemo_jobs, tmp_path, database):
    """A job that unloads a store and loads it back (REPRO REPLACE) is held at its second step: its first step's
    generation and outputs are undone. A record changed online while it waits is read again when the window runs the
    job from its first step: the change stays (an older read is never written back)."""
    f = inputs(tmp_path)
    jcl = ["//RF JOB 'REFRESH'", "//STEP1 EXEC PGM=IDCAMS", "//SYSPRINT DD SYSOUT=*",
           "//XIN DD DISP=SHR,DSN=AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS",
           "//XOUT DD DISP=(NEW,CATLG,DELETE),DSN=TEST.XREF.BKUP(+1),", "// DCB=(LRECL=50,RECFM=FB)",
           "//SYSIN DD *", "  REPRO INFILE(XIN) OUTFILE(XOUT)", "/*",
           "//STEP2 EXEC PGM=IDCAMS", "//SYSPRINT DD SYSOUT=*", "//BIN DD DISP=SHR,DSN=TEST.XREF.BKUP(+1)",
           "//XST DD DISP=OLD,DSN=AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS",
           "//SYSIN DD *", "  REPRO INFILE(BIN) OUTFILE(XST) REPLACE", "/*", "/*EOF"]
    got = run(venv, carddemo_jobs, database, tmp_path, OWN + f"""
load("load", "--store", "file:CCXREF", "--file", {f["xref"]!r}, "--form", "lines")
define("refresh", [{{"name": "STEP1", "run": "utility:repro"}}, {{"name": "STEP2", "run": "utility:repro"}}],
       [("AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS", "store:file:CCXREF"), ("TEST.XREF.BKUP", "catalog")])
jid = submit_jcl("refresh", {jcl!r})
held = wait(jid, U)
out["held"] = [held["status"], codes(held), held["outputs"], r.catalog.generations("TEST.XREF.BKUP")]
out["err"] = held["error"]
from data import schema as _s
from sqlalchemy.orm import Session as _S
e = _s.entities()["file:CCXREF"]
first = rows("file:CCXREF")[0]
with _S(_s.engine()) as s:
    st = _datasets.StoreWriter(s, e)
    rec = [x for x in _datasets.export_store(s, e).records][0]
    changed = rec[:16] + b"999999999" + rec[25:]
    st.replace(changed)
    s.commit()
out["start"] = window("start")
out["end"] = window("end")
done = api.get("/jobs/" + jid, headers=U).json()
out["done"] = [done["status"], codes(done), r.catalog.generations("TEST.XREF.BKUP")]
out["row"] = [x for x in rows("file:CCXREF") if x["XREF-CARD-NUM"] == first["XREF-CARD-NUM"]][0]["XREF-CUST-ID"]
out["count"] = len(rows("file:CCXREF"))
""", BATCH_WINDOW_TOKEN=TOKEN)
    assert got["held"] == ["held", [None, None], [], []], got["err"]
    assert got["start"][1]["ran"] == [got["start"][1]["ran"][0]] and got["end"][1]["state"] == "open"
    assert got["done"] == ["ended", ["0", "0"], [1]]
    assert got["row"] == "999999999" and got["count"] == 50


def test_every_step_runs_and_keeps_what_it_wrote_whatever_the_condition_codes(venv, carddemo_jobs, tmp_path):
    """P24, z/OS without COND: a REPRO into a key-sequenced data set that already holds one of its keys ends with
    condition code 8 (IDC3316I) and keeps the 49 records it inserted (VSAM is not transactional); the next step
    runs, and reads them."""
    f = inputs(tmp_path)
    jcl = ["//DUP JOB 'DUP'", "//STEP1 EXEC PGM=IDCAMS", "//SYSPRINT DD SYSOUT=*",
           "//IN DD DISP=SHR,DSN=TEST.XREF.SEQ", "//KS DD DISP=OLD,DSN=TEST.XREF.KSDS",
           "//SYSIN DD *", "  REPRO INFILE(IN) OUTFILE(KS)", "/*",
           "//STEP2 EXEC PGM=IDCAMS", "//SYSPRINT DD SYSOUT=*", "//KS DD DISP=SHR,DSN=TEST.XREF.KSDS",
           "//OUT DD DISP=(NEW,CATLG,DELETE),DSN=TEST.XREF.COPY,", "// DCB=(LRECL=50,RECFM=FB)",
           "//SYSIN DD *", "  REPRO INFILE(KS) OUTFILE(OUT)", "/*", "/*EOF"]
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, OWN + f"""
define("dup", [{{"name": "STEP1", "run": "utility:repro"}}, {{"name": "STEP2", "run": "utility:repro"}}],
       [("TEST.XREF.SEQ", "catalog"), ("TEST.XREF.KSDS", "catalog"), ("TEST.XREF.COPY", "catalog")])
catalog_lines("TEST.XREF.SEQ", {f["xref"]!r}, 50)
first = r.catalog.read("TEST.XREF.SEQ").records[0]
r.catalog.write("TEST.XREF.KSDS", _datasets.Dataset(lrecl=50, records=[first], org="indexed", key=(0, 16)))
done = wait(submit_jcl("dup", {jcl!r}), U)
out["job"] = [done["status"], codes(done), done["error"]]
out["ksds"] = len(r.catalog.read("TEST.XREF.KSDS").records)
out["copy"] = len(r.catalog.read("TEST.XREF.COPY").records)
out["sysprint"] = output(done["id"], "STEP1.SYSPRINT", U)[1]
""")
    assert got["job"] == ["ended", ["8", "0"], None], got["job"]
    assert "IDC3316I" in got["sysprint"]
    assert got["ksds"] == 50 and got["copy"] == 50


def test_a_held_job_finds_the_data_sets_its_earlier_steps_deleted_or_rewrote(venv, carddemo_jobs, tmp_path,
                                                                             database):
    """Outside a window, step 1 copies TEST.SRC over the existing TEST.KEEP and deletes TEST.SRC (DISP=(OLD,DELETE));
    step 2 writes a store, so the job is held: both data sets are put back as they were (from the job's undo/
    folder). The window runs the job from its first step, which finds its input: the job ends, TEST.KEEP holds
    TEST.SRC's records and TEST.SRC is gone."""
    f = inputs(tmp_path)
    jcl = ["//MV JOB 'MOVE'", "//STEP1 EXEC PGM=IDCAMS", "//SYSPRINT DD SYSOUT=*",
           "//SRC DD DISP=(OLD,DELETE),DSN=TEST.SRC", "//KEEP DD DISP=OLD,DSN=TEST.KEEP",
           "//SYSIN DD *", "  REPRO INFILE(SRC) OUTFILE(KEEP)", "/*",
           "//STEP2 EXEC PGM=IDCAMS", "//SYSPRINT DD SYSOUT=*", "//IN DD DISP=SHR,DSN=TEST.XREF.SEQ",
           "//XST DD DISP=OLD,DSN=AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS",
           "//SYSIN DD *", "  REPRO INFILE(IN) OUTFILE(XST)", "/*", "/*EOF"]
    got = run(venv, carddemo_jobs, database, tmp_path, OWN + f"""
define("move", [{{"name": "STEP1", "run": "utility:repro"}}, {{"name": "STEP2", "run": "utility:repro"}}],
       [("TEST.SRC", "catalog"), ("TEST.KEEP", "catalog"), ("TEST.XREF.SEQ", "catalog"),
        ("AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS", "store:file:CCXREF")])
catalog_lines("TEST.XREF.SEQ", {f["xref"]!r}, 50)
src = [(b"SOURCE RECORD %02d" % i).ljust(50) for i in range(3)]
r.catalog.write("TEST.SRC", _datasets.Dataset(lrecl=50, records=src))
r.catalog.write("TEST.KEEP", _datasets.Dataset(lrecl=50, records=[b"OLD".ljust(50)]))
jid = submit_jcl("move", {jcl!r})
held = wait(jid, U)
read = lambda n: [x.decode() for x in r.catalog.read(n).records] if r.catalog.exists(n) else None
out["held"] = [held["status"], codes(held), read("TEST.SRC"), read("TEST.KEEP"),
               (r.store.dir(jid) / "undo").exists()]
out["start"] = window("start")
out["end"] = window("end")
done = api.get("/jobs/" + jid, headers=U).json()
out["done"] = [done["status"], codes(done), done["error"], read("TEST.SRC"), read("TEST.KEEP"),
               (r.store.dir(jid) / "undo").exists(), len(rows("file:CCXREF"))]
""", BATCH_WINDOW_TOKEN=TOKEN)
    src = [f"SOURCE RECORD {i:02d}".ljust(50) for i in range(3)]
    assert got["held"] == ["held", [None, None], src, ["OLD".ljust(50)], False], got["held"]
    assert got["start"][0] == 200 and got["end"][1]["state"] == "open"
    assert got["done"] == ["ended", ["0", "0"], None, None, src, False, 50], got["done"]


def test_a_step_running_too_long_is_stopped_and_named(venv, carddemo_jobs, tmp_path):
    """BATCH_STEP_SECONDS: a program step still running past it is stopped; the job ends with an error naming the
    step and the setting, the step without a condition code."""
    f = inputs(tmp_path)
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, f"""
load_all({f!r})
import subprocess
real = subprocess.run
def slow(args, **kw):
    if args[1:] == ["-m", "batch.step"]:
        args = [args[0], "-c", "import time; time.sleep(30)"]
    return real(args, **kw)
_runner.subprocess.run = slow
jid = submit({{"monthly": "X"}})[1]["job_id"]
done = wait(jid, U)
out["job"] = [done["status"], codes(done), done["error"]]
""", clock=JULY, BATCH_STEP_SECONDS="1")
    status, cc, error = got["job"]
    assert status == "ended" and cc == ["0", "0", None], got["job"]
    assert error["statement"] == "STEP10.STEP10R"
    assert "ran longer than 1 seconds (BATCH_STEP_SECONDS): it was stopped" in error["reason"]


def test_a_window_start_that_fails_or_dies_leaves_the_api_open(venv, carddemo_jobs, tmp_path):
    """A start whose held jobs cannot run (the runner fails) opens the API again and fails; a start whose process died
    while it drained (its state left `draining`) never closed the API: it reads as open."""
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, """
from batch import window as _window
w = _window.Window(_runner.get().data_dir)
def broken():
    raise RuntimeError("the runner broke")
try:
    w.start(1, broken)
except RuntimeError as e:
    out["failed"] = str(e)
out["after_failure"] = [w.status()["state"], api.get("/jobs", headers=U).status_code]
gone = _sp.Popen([_sys.executable, "-c", "pass"])
gone.wait()
(w.root / "window.json").write_text(json.dumps({"state": "draining", "since": "then", "pid": gone.pid}))
out["after_death"] = [w.status()["state"], api.get("/jobs", headers=U).status_code]
""")
    assert got["failed"] == "the runner broke"
    assert got["after_failure"] == ["open", 200]
    assert got["after_death"] == ["open", 200]


def test_a_step_sees_none_of_the_backends_secrets(venv, carddemo_jobs, tmp_path):
    """A program step's process gets PATH, the locale, its DDs, its spec and the clock; never JWT_SECRET,
    BATCH_WINDOW_TOKEN, DATABASE_URL or another setting of the backend."""
    got = run(venv, carddemo_jobs, f"sqlite:///{tmp_path / 'app.db'}", tmp_path, """
env = _runner.step_environment({**os.environ, "BATCH_WINDOW_TOKEN": "tok", "SOME_SECRET": "x"},
                               {"IN": "/tmp/in"}, "/tmp/step.json", "2022/07/18 20:00:00")
p = _sp.run([_sys.executable, "-c", "import os, json; print(json.dumps(sorted(os.environ)))"], env=env,
            capture_output=True, text=True)
out["seen"] = json.loads(p.stdout)
out["values"] = {k: env[k] for k in ("DD_IN", "BATCH_STEP", "RUNTIME_CLOCK")}
out["had"] = [k in os.environ for k in ("JWT_SECRET", "DATABASE_URL", "DATA_DIR")]
""")
    assert got["had"] == [True, True, True]
    for k in ("JWT_SECRET", "BATCH_WINDOW_TOKEN", "DATABASE_URL", "DATA_DIR", "SOME_SECRET"):
        assert k not in got["seen"], k
    assert got["values"] == {"DD_IN": "/tmp/in", "BATCH_STEP": "/tmp/step.json", "RUNTIME_CLOCK": "2022/07/18 20:00:00"}
