"""Run only in a disposable child. Exit without unwinding Python frames."""

import os
import sys
from pathlib import Path

from contract import Stage
from subject import ledger

CRASH_EXIT = 73


def crash_at(stage: Stage) -> None:
    if stage == sys.argv[2]:
        print(stage, flush=True)
        os._exit(CRASH_EXIT)


if __name__ == "__main__":
    ledger.charge(Path(sys.argv[1]), 500, "cart", checkpoint=crash_at)
