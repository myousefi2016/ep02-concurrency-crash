"""One prepaid wallet per database. All money is in integer cents."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

Stage = Literal["after_read", "after_debit", "after_receipt", "after_commit"]
Checkpoint = Callable[[Stage], None]
OPENING = 1_000


def noop(stage: Stage) -> None:
    pass


class InsufficientFunds(Exception):
    pass


class IdempotencyConflict(Exception):
    pass


@dataclass(frozen=True)
class Receipt:
    key: str
    cents: int
    remaining: int
