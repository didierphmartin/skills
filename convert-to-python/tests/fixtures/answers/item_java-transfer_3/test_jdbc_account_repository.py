from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from converted_example_java_transfer.com.example.bank.account import Account
from converted_example_java_transfer.com.example.bank.jdbc_account_repository import JdbcAccountRepository


@pytest.fixture
def engine():
    e = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with e.begin() as c:
        c.execute(text("CREATE TABLE ACCOUNT (ID VARCHAR(20) PRIMARY KEY, BALANCE DECIMAL(15,2))"))
        c.execute(text("INSERT INTO ACCOUNT VALUES ('A', '100.00')"))
    return e


def test_find_and_save(engine):
    repo = JdbcAccountRepository(engine)
    a = repo.find("A")
    assert a.balance == Decimal("100.00")
    assert repo.find("missing") is None
    a.balance = Decimal("42.50")
    repo.save(a)
    assert repo.find("A").balance == Decimal("42.50")


def test_database_failure_is_a_runtime_error(engine):
    # covers: raise:cls:com.example.bank.JdbcAccountRepository#find(String):0
    # covers: handle:cls:com.example.bank.JdbcAccountRepository#find(String):0
    with engine.begin() as c:
        c.execute(text("DROP TABLE ACCOUNT"))
    repo = JdbcAccountRepository(engine)
    with pytest.raises(RuntimeError):
        repo.find("A")
    with pytest.raises(RuntimeError):
        repo.save(Account("A", Decimal(1)))
