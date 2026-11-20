from decimal import Decimal

from converted_example_cobol_interest.app.intcalc import Intcalc
from converted_example_cobol_interest.blockers.auditlog import RecordingAuditlog
from converted_example_cobol_interest.support.commit import InMemoryCommit
from converted_example_cobol_interest.support.keyed_store import InMemoryKeyedStore
from converted_example_cobol_interest.types.acct_record import AcctRecord


def make():
    audit = RecordingAuditlog()
    return Intcalc(InMemoryKeyedStore(AcctRecord.copy), InMemoryCommit(), audit), audit


def account(balance, rate):
    r = AcctRecord()
    r.acct_id = "A1"
    r.acct_balance = Decimal(balance)
    r.acct_rate = Decimal(rate)
    return r


def test_interest_is_rounded_half_up():
    # covers: behavior:prog:INTCALC#2000-ADD-INTEREST:rounding
    unit, _ = make()
    unit.ws.acct_record = account("120.00", "0.0005")            # 120.00 * 0.0005 / 12 = 0.005
    unit.add_interest()
    assert unit.ws.ws_interest == Decimal("0.01")                # truncation would give 0.00
    assert unit.ws.acct_record.acct_balance == Decimal("120.01")
    assert unit.ws.is_ws_ok()


def test_size_error_keeps_the_balance():
    # covers: behavior:prog:INTCALC#2000-ADD-INTEREST:overflow
    unit, _ = make()
    unit.ws.acct_record = account("999999999.99", "1.2000")
    unit.add_interest()
    assert unit.ws.acct_record.acct_balance == Decimal("999999999.99")
    assert unit.ws.is_ws_overflow()
    assert unit.ws.dfhcommarea.ca_result == "OV"


def test_history_and_audit_call():
    unit, audit = make()
    unit.ws.acct_record = account("1234.56", "0.0125")           # 1.286 -> 1.29
    unit.add_interest()
    r = unit.ws.acct_record
    assert r.acct_hist_count == Decimal("1")
    assert r.acct_hist[0].acct_hist_amount == Decimal("1.29")
    assert len(audit.calls) == 1
