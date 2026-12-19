"""Reject stale or hand-edited excerpts, including changed context lines."""

import difflib
import sqlite3
from pathlib import Path

old, new = Path("ledger_naive_ai.py"), Path("ledger_fixed.py")
expected = "".join(
    difflib.unified_diff(
        old.read_text().splitlines(True),
        new.read_text().splitlines(True),
        fromfile=old.name,
        tofile=new.name,
        n=3,
    )
)
if not expected or expected != Path("minimal.diff").read_text():
    raise SystemExit("minimal.diff does not match the two implementations")
print("minimal.diff matches both sources")
print(f"SQLite {sqlite3.sqlite_version}")
