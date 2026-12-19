"""Use shared database files, independent connections and actual process death."""

import random
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier, Event

import pytest

from contract import IdempotencyConflict, InsufficientFunds, Receipt, Stage
from crash_worker import CRASH_EXIT
from subject import ledger

type Order = tuple[int, str]
type Reply = Receipt | str
type State = tuple[int, tuple[Receipt, ...]]
type History = tuple[Reply, Reply, State]


def inspect(path: Path) -> State:
    """Read committed evidence after all writers have exited."""
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        [(balance,)] = db.execute("SELECT available FROM wallet").fetchall()
        rows = db.execute("SELECT key, cents, remaining FROM receipts ORDER BY rowid")
        return balance, tuple(Receipt(*r) for r in rows)


def interleave(path: Path, first: Order, second: Order) -> History:
    """Stop A after both reads. Give B one immediate opportunity to write."""
    ledger.initialize(path)
    ready, resume = Event(), Event()

    def pause(stage: Stage) -> None:
        if stage == "after_read":
            ready.set()
            assert resume.wait(10), "the controller did not release A"

    def run(order: Order, *, pause_a: bool = False) -> Reply:
        try:
            if pause_a:
                return ledger.charge(path, *order, checkpoint=pause)
            return ledger.charge(path, *order, timeout=0.0)
        except (IdempotencyConflict, InsufficientFunds) as error:
            return type(error).__name__

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(run, first, pause_a=True)
        b: Reply | None = None
        try:
            assert ready.wait(10), "A never reached the read checkpoint"
            try:
                b = run(second)
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
        finally:
            resume.set()
        a = pending.result(timeout=10)
        if b is None:
            b = run(second)  # Busy before a successful reply. Retry the same key.
    return a, b, inspect(path)


def simultaneous(pool: ThreadPoolExecutor, path: Path, a: Order, b: Order) -> History:
    """Start both calls together, with the unmodified production busy timeout."""
    ledger.initialize(path)
    gate = Barrier(2, timeout=10)

    def worker(order: Order) -> Reply:
        gate.wait()
        try:
            return ledger.charge(path, *order)
        except (IdempotencyConflict, InsufficientFunds) as error:
            return type(error).__name__

    left, right = pool.submit(worker, a), pool.submit(worker, b)
    return left.result(timeout=20), right.result(timeout=20), inspect(path)


def serial(a: Order, b: Order, *, reverse: bool = False) -> History:
    """Independent oracle. Compute spending from accepted receipts only."""
    receipts: dict[str, Receipt] = {}

    def apply(order: Order) -> Reply:
        cents, key = order
        if key in receipts:
            old = receipts[key]
            return old if old.cents == cents else "IdempotencyConflict"
        left = 1_000 - sum(row.cents for row in receipts.values())
        if cents > left:
            return "InsufficientFunds"
        receipts[key] = Receipt(key, cents, left - cents)
        return receipts[key]

    if reverse:
        second, first = apply(b), apply(a)
    else:
        first, second = apply(a), apply(b)
    total = sum(row.cents for row in receipts.values())
    return first, second, (1_000 - total, tuple(receipts.values()))


def test_two_buyers(tmp_path: Path) -> None:
    orders = (700, "a"), (700, "b")
    history = interleave(tmp_path / "shop.db", *orders)
    balance, rows = history[2]
    print(f"\nbuyers | balance={balance} receipts={len(rows)}")
    print(f"buyers | B={history[1]}")
    assert history == serial(*orders)


def test_parallel_retry(tmp_path: Path) -> None:
    orders = (500, "cart"), (500, "cart")
    history = interleave(tmp_path / "shop.db", *orders)
    a, b, (balance, rows) = history
    print(f"\nretry | balance={balance} receipts={len(rows)} equal={a == b}")
    assert history == serial(*orders)


def test_parallel_conflict(tmp_path: Path) -> None:
    orders = (500, "cart"), (501, "cart")
    history = interleave(tmp_path / "shop.db", *orders)
    print(f"\nchanged payload | B={history[1]}")
    assert history == serial(*orders)


def test_unique_key(tmp_path: Path) -> None:
    path = tmp_path / "shop.db"
    ledger.initialize(path)
    row = ledger.charge(path, 500, "cart")
    with closing(sqlite3.connect(path, autocommit=True)) as db:
        with pytest.raises(sqlite3.IntegrityError) as failure:
            db.execute("INSERT INTO receipts VALUES ('cart', 500, 500)")
        assert failure.value.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE
    assert inspect(path) == (500, (row,))
    print("\nSQLite rejected a duplicate key")


@pytest.mark.parametrize(
    "stage", ["after_read", "after_debit", "after_receipt", "after_commit"]
)
def test_crash(tmp_path: Path, stage: Stage) -> None:
    path = tmp_path / "shop.db"
    ledger.initialize(path)
    worker = Path(__file__).with_name("crash_worker.py")
    child = subprocess.run(
        [sys.executable, str(worker), str(path), stage],
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert child.returncode == CRASH_EXIT, child.stderr
    assert child.stdout.strip() == stage
    assert not child.stderr
    balance, rows = before = inspect(path)
    receipt = Receipt("cart", 500, 500)
    after = ledger.charge(path, 500, "cart")
    current = inspect(path)
    print(f"\n{stage} | balance={balance} receipts={len(rows)} retry={current[0]}")
    assert before == ((500, (receipt,)) if stage == "after_commit" else (1_000, ()))
    assert after == receipt
    assert current == (500, (receipt,))


def test_stress(tmp_path: Path) -> None:
    rng = random.Random(2026)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i in range(128):
            amount = rng.randint(1, 1_000)
            first = (amount, "a")
            second = (rng.randint(1, 1_000), "b")
            if i % 4 == 0:
                second = first
            elif i % 4 == 1:
                second = (amount + 1, "a")
            legal = (serial(first, second), serial(first, second, reverse=True))
            forced = interleave(tmp_path / f"pair{i}.db", first, second)
            assert forced in legal, (i, first, second, forced)
            raced = simultaneous(pool, tmp_path / f"race{i}.db", first, second)
            assert raced in legal, (i, first, second, raced)
    print("\n256 two-worker histories passed | seed=2026")
    print("128 forced interleavings | 128 simultaneous starts")
