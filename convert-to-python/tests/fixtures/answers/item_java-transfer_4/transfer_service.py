from __future__ import annotations

import threading
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import TypeVar

from converted_example_java_transfer.com.example.bank.account_repository import AccountRepository
from converted_example_java_transfer.com.example.bank.insufficient_funds_exception import InsufficientFundsException

T = TypeVar("T")


class TransferService:
    """Moves money between accounts. Kept as in the model: one transfer at a time per instance (a lock), and no
    transaction around the two saves (none was declared)."""

    def __init__(self, accounts: AccountRepository) -> None:
        self.accounts = accounts
        self._lock = threading.Lock()

    def transfer(self, from_id: str, to_id: str, amount: Decimal) -> None:
        """Moves amount from one account to another; amounts are rounded half-up to the cent."""
        with self._lock:
            cents = Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            source = self.accounts.find(from_id)
            if source is None:
                raise ValueError(from_id)
            target = self.accounts.find(to_id)
            if target is None:
                raise ValueError(to_id)
            if source.balance < cents:
                raise InsufficientFundsException(from_id)
            source.balance = source.balance - cents
            target.balance = target.balance + cents
            self.accounts.save(source)
            self.accounts.save(target)

    @staticmethod
    def count(items: list[T], test: Callable[[T], bool]) -> int:
        return sum(1 for x in items if test(x))
