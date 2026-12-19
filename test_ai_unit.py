"""Ordinary checkout tests. Each test starts from the same funded wallet."""

from pathlib import Path

import pytest

from contract import IdempotencyConflict, InsufficientFunds, Receipt
from subject import ledger


@pytest.fixture
def wallet(tmp_path: Path) -> Path:
    path = tmp_path / "shop.db"
    ledger.initialize(path)
    return path


def test_purchase(wallet: Path) -> None:
    assert ledger.charge(wallet, 700, "order") == Receipt("order", 700, 300)


def test_two_purchases(wallet: Path) -> None:
    ledger.charge(wallet, 125, "a")
    assert ledger.charge(wallet, 225, "b").remaining == 650


def test_last_cent(wallet: Path) -> None:
    ledger.charge(wallet, 999, "a")
    assert ledger.charge(wallet, 1, "b").remaining == 0


def test_decline(wallet: Path) -> None:
    ledger.charge(wallet, 700, "a")
    with pytest.raises(InsufficientFunds):
        ledger.charge(wallet, 700, "b")
    assert ledger.charge(wallet, 300, "b").remaining == 0


def test_retry(wallet: Path) -> None:
    first = ledger.charge(wallet, 500, "r")
    assert ledger.charge(wallet, 500, "r") == first
    assert ledger.charge(wallet, 500, "other").remaining == 0


def test_original_receipt(wallet: Path) -> None:
    first = ledger.charge(wallet, 100, "r")
    ledger.charge(wallet, 200, "other")
    assert ledger.charge(wallet, 100, "r") == first
    assert first.remaining == 900


def test_changed_amount(wallet: Path) -> None:
    ledger.charge(wallet, 500, "r")
    with pytest.raises(IdempotencyConflict):
        ledger.charge(wallet, 501, "r")
    assert ledger.charge(wallet, 500, "other").remaining == 0


@pytest.mark.parametrize("cents", [0, -1, True])
def test_invalid_amount(wallet: Path, cents: int) -> None:
    with pytest.raises(ValueError):
        ledger.charge(wallet, cents, "r")


def test_empty_key(wallet: Path) -> None:
    with pytest.raises(ValueError):
        ledger.charge(wallet, 10, "")


def test_separate_stores(wallet: Path, tmp_path: Path) -> None:
    other = tmp_path / "other.db"
    ledger.initialize(other)
    assert ledger.charge(wallet, 10, "x").remaining == 990
    assert ledger.charge(other, 500, "x").remaining == 500
