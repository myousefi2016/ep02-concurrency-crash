"""File-backed, single-wallet checkout."""

import sqlite3
from contextlib import closing
from pathlib import Path

from contract import (
    OPENING,
    Checkpoint,
    IdempotencyConflict,
    InsufficientFunds,
    Receipt,
    noop,
)


def connect(path: Path, timeout: float = 5.0) -> sqlite3.Connection:
    return sqlite3.connect(path, timeout=timeout, autocommit=True)


def initialize(path: Path) -> None:
    """Create a new wallet once, before starting the workers."""
    with closing(connect(path)) as db:
        db.execute("BEGIN")
        db.execute("CREATE TABLE wallet (available INTEGER NOT NULL)")
        db.execute("INSERT INTO wallet VALUES (?)", (OPENING,))
        db.execute("""
            CREATE TABLE receipts (
                key TEXT NOT NULL UNIQUE,
                cents INTEGER NOT NULL,
                remaining INTEGER NOT NULL
            )
        """)
        db.execute("COMMIT")


def charge(
    path: Path,
    cents: int,
    key: str,
    *,
    checkpoint: Checkpoint = noop,
    timeout: float = 5.0,
) -> Receipt:
    if type(cents) is not int or cents <= 0 or type(key) is not str or not key:
        raise ValueError("expected positive integer cents and a nonempty string key")
    with closing(connect(path, timeout)) as db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(
            "SELECT cents, remaining FROM receipts WHERE key = ?", (key,)
        ).fetchone()
        if prior is not None:
            if prior[0] != cents:
                raise IdempotencyConflict(key)
            return Receipt(key, cents, prior[1])

        available = db.execute("SELECT available FROM wallet").fetchone()[0]
        if cents > available:
            raise InsufficientFunds(key)
        checkpoint("after_read")

        db.execute("UPDATE wallet SET available = available - ?", (cents,))
        checkpoint("after_debit")
        remaining = db.execute("SELECT available FROM wallet").fetchone()[0]
        db.execute("INSERT INTO receipts VALUES (?, ?, ?)", (key, cents, remaining))
        checkpoint("after_receipt")
        db.execute("COMMIT")
    checkpoint("after_commit")
    return Receipt(key, cents, remaining)
