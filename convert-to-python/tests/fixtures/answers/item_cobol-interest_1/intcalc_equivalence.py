"""Runs INTCALC on one recorded case: COMMAREA CA-ACCT-ID in; CA-RESULT, CA-NEW-BALANCE and file:ACCTFILE out."""
from decimal import Decimal

from converted_example_cobol_interest.app.intcalc import Intcalc
from converted_example_cobol_interest.app.intcalc_storage import IntcalcStorage
from converted_example_cobol_interest.blockers.auditlog import RecordingAuditlog
from converted_example_cobol_interest.support.commit import InMemoryCommit
from converted_example_cobol_interest.support.equivalence import EquivalenceCase, EquivalenceResult
from converted_example_cobol_interest.support.keyed_store import InMemoryKeyedStore
from converted_example_cobol_interest.types.acct_record import AcctRecord


def record(m):
    r = AcctRecord()
    r.acct_id = str(m["ACCT-ID"])
    r.acct_balance = Decimal(str(m["ACCT-BALANCE"]))
    r.acct_rate = Decimal(str(m["ACCT-RATE"]))
    if "ACCT-HIST-COUNT" in m:
        r.acct_hist_count = Decimal(str(m["ACCT-HIST-COUNT"]))
    return r


def row(r):
    return {"ACCT-ID": r.acct_id, "ACCT-BALANCE": str(r.acct_balance), "ACCT-RATE": str(r.acct_rate),
            "ACCT-HIST-COUNT": str(r.acct_hist_count)}


def run(case: EquivalenceCase) -> EquivalenceResult:
    file = InMemoryKeyedStore(AcctRecord.copy)
    keys = []
    for m in (case.stores or {}).get("file:ACCTFILE", {}).get("before", []):
        r = record(m)
        file.put(r.acct_id, r)
        keys.append(r.acct_id)
    ca = IntcalcStorage.Dfhcommarea()
    ca.ca_acct_id = str(case.inputs.get("COMMAREA CA-ACCT-ID"))
    raised = None
    try:
        Intcalc(file, InMemoryCommit(), RecordingAuditlog()).run(ca)
    except Exception as e:  # what was raised is compared by its class name
        raised = type(e).__name__
    out = {"COMMAREA CA-RESULT": ca.ca_result, "COMMAREA CA-NEW-BALANCE": str(ca.ca_new_balance)}
    return EquivalenceResult(outputs=out, stores_after={"file:ACCTFILE": [row(file.get(k)) for k in keys]},
                             raised=raised)
