from decimal import Decimal

from converted_example_cobol_interest.app.intcalc import Intcalc
from converted_example_cobol_interest.app.intcalc_storage import IntcalcStorage
from converted_example_cobol_interest.blockers.auditlog import RecordingAuditlog
from converted_example_cobol_interest.support.commit import InMemoryCommit
from converted_example_cobol_interest.support.keyed_store import InMemoryKeyedStore
from converted_example_cobol_interest.types.acct_record import AcctRecord


class World:
    def __init__(self):
        self.file = InMemoryKeyedStore(AcctRecord.copy)
        self.commit = InMemoryCommit()

    def account(self, ident, balance, rate):
        r = AcctRecord()
        r.acct_id = ident
        r.acct_balance = Decimal(balance)
        r.acct_rate = Decimal(rate)
        self.file.put(r.acct_id, r)

    def run(self, ident):
        ca = IntcalcStorage.Dfhcommarea()
        ca.ca_acct_id = ident
        Intcalc(self.file, self.commit, RecordingAuditlog()).run(ca)
        return ca


def test_commits_at_return():
    # covers: transaction:prog:INTCALC#0000-MAIN:0
    w = World()
    w.account("A1", "1234.56", "0.0125")
    ca = w.run("A1")
    assert ca.ca_result == "OK"
    assert ca.ca_new_balance == Decimal("1235.85")
    assert w.file.get("A1        ").acct_balance == Decimal("1235.85")
    assert w.commit.points == ["commit"]


def test_record_lock_is_released_on_every_path():
    # covers: resource:prog:INTCALC#1000-READ-ACCOUNT:0
    w = World()
    w.account("A1", "1234.56", "0.0125")                  # rewritten: REWRITE releases the lock
    w.run("A1")
    assert not w.file.any_locked()
    w.account("A2", "999999999.99", "1.2000")             # size error: no rewrite, released at RETURN
    assert w.run("A2").ca_result == "OV"
    assert not w.file.any_locked()
    assert w.file.get("A2        ").acct_balance == Decimal("999999999.99")
    assert w.run("NOPE").ca_result == "NF"                # not found: nothing locked
    assert not w.file.any_locked()
