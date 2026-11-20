from __future__ import annotations

from decimal import Decimal


class Account:
    """A customer account. Balance is kept to the cent. Variables of this type share the object (by reference)."""

    def __init__(self, id: str, balance: Decimal) -> None:
        self._id = id
        self.balance = balance

    @property
    def id(self) -> str:
        return self._id
