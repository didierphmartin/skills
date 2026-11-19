from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from in_memory_accounts import InMemoryAccounts
from converted_example_java_transfer.com.example.bank.insufficient_funds_exception import InsufficientFundsException
from converted_example_java_transfer.com.example.bank.transfer_service import TransferService


def test_amount_is_rounded_half_up_to_the_cent():
    # covers: behavior:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):rounding
    db = InMemoryAccounts().with_("A", "100.00").with_("B", "0.00")
    TransferService(db).transfer("A", "B", Decimal("10.005"))
    assert db.rows["A"] == Decimal("89.99")
    assert db.rows["B"] == Decimal("10.01")


def test_failures():
    db = InMemoryAccounts().with_("A", "5.00").with_("B", "0.00")
    s = TransferService(db)
    with pytest.raises(InsufficientFundsException):        # refusesATransferAboveTheBalance
        s.transfer("A", "B", Decimal("6"))
    with pytest.raises(ValueError):
        s.transfer("A", "X", Decimal(1))


def test_the_two_saves_are_not_one_transaction():
    # covers: transaction:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal):0
    db = InMemoryAccounts().with_("A", "100.00").with_("B", "0.00")
    db.fail_on_save = 2
    with pytest.raises(RuntimeError):
        TransferService(db).transfer("A", "B", Decimal(10))
    assert db.rows["A"] == Decimal("90.00")                  # first save kept, as in the old code
    assert db.rows["B"] == Decimal("0.00")


def test_one_transfer_at_a_time():
    # covers: concurrency:cls:com.example.bank.TransferService#transfer(String,String,BigDecimal)
    db = InMemoryAccounts().with_("A", "1000.00").with_("B", "0.00")
    s = TransferService(db)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: s.transfer("A", "B", Decimal(1)), range(200)))
    assert db.rows["A"] == Decimal("800.00")
    assert db.rows["B"] == Decimal("200.00")


def test_count():
    assert TransferService.count([1, 2, 3], lambda x: x > 1) == 2
