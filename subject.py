"""Select the same implementation in pytest and the crash subprocess."""

import os
from pathlib import Path
from typing import Protocol

import ledger_fixed
import ledger_naive_ai
from contract import Checkpoint, Receipt


class Ledger(Protocol):
    def initialize(self, path: Path) -> None: ...

    def charge(
        self,
        path: Path,
        cents: int,
        key: str,
        *,
        checkpoint: Checkpoint = ...,
        timeout: float = ...,
    ) -> Receipt: ...


implementations: dict[str, Ledger] = {
    "ledger_naive_ai": ledger_naive_ai,
    "ledger_fixed": ledger_fixed,
}
ledger = implementations[os.environ.get("LEDGER_IMPL", "ledger_fixed")]
