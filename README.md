# Two workers, one wallet

**AI Software Engineering · Episode 2 · The Fast Path**

Two customers try to spend $7 each from a $10 wallet. The sequential tests all pass. Pause one customer between the balance check and debit, then let the other buy. The baseline ends at **−$4** with two receipts.

This Python 3.12+ lab reproduces the race, a duplicate retry and an interrupted commit in local SQLite files. No cloud account, API key or database server required.

[Series playlist](https://www.youtube.com/playlist?list=PLK3B3c28NnnY) · [Episode 1 ledger](https://github.com/myousefi2016/ep01-verification-harness) · [Wallet contract](spec.md)

## Run the complete experiment

From the repository root, use Bash and Python 3.12 or newer with the standard `sqlite3` module. Substitute your Python executable on the first line if needed.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
chmod +x verify.sh
./verify.sh
```

**The first seven failures are expected.** They are overlapping witnesses of three defects. The script requires those exact failing tests and the expected money movements, then runs static checks and both suites against the repair. A successful run exits with code 0 and ends with `Verification complete`. It overwrites [verification.log](verification.log) with your local output. Timings vary.

| Check | Baseline | Fixed |
| --- | --- | --- |
| Sequential unit tests | 12 passed | 12 passed |
| Independent harness | 7 failed, 2 passed | 9 passed |
| Two $7 purchases | −400¢, 2 receipts | 300¢, 1 receipt |
| Two identical $5 requests | 0¢, 2 receipts | 500¢, 1 receipt |
| Death after $5 debit, before recording receipt | 500¢, 0 receipts | 1,000¢, 0 receipts |
| Same $5 request after that restart | 0¢ | 500¢ |
| Death after commit, before reply | 500¢, 1 receipt | 500¢, 1 receipt |

Each demonstration starts with a fresh 1,000¢ wallet. The restart row continues the interrupted debit immediately above it.

## Reproduce each side separately

The second pytest invocation here should exit with code 1.

```bash
export LEDGER_IMPL=ledger_naive_ai
pytest test_ai_unit.py
pytest test_harness.py
```

Use the same environment for the repair. An unset `LEDGER_IMPL` also selects the fix.

```bash
export LEDGER_IMPL=ledger_fixed
ruff check .
mypy --strict .
pytest test_ai_unit.py
pytest test_harness.py
```

## How the harness controls the race

1. Worker A runs in a thread. It checks the receipt and funds, signals an event, then waits.
2. Worker B runs on the controller thread with its own connection and zero lock wait. In the baseline B can commit while A still holds its earlier decision. A resumes and debits the wallet again.
3. In the repair A already owns the SQLite write transaction. B gets `SQLITE_BUSY`. The harness lets A finish, then retries B once with the same key. A timer only bounds a stuck test. No sleep determines the order.
4. The oracle in [test_harness.py](test_harness.py) derives spending from accepted receipts in a dictionary. It compares replies, every persisted receipt and the reopened balance. Seed 2026 supplies 128 pairs of orders. The harness runs each pair once with forced overlap and once with a simultaneous start using the normal lock timeout. Either serial order is legal for the stress test.

A separate test attempts a duplicate insert directly through SQL. This would catch a missing uniqueness constraint even if application-level serialization hid the omission.

## How the crash test works

[crash_worker.py](crash_worker.py) calls `os._exit(73)` in a disposable child process. The parent confirms the requested checkpoint and exit code, reopens the database, checks SQLite integrity, reads both tables and retries the same key. Try just this test with `pytest test_harness.py -k crash`.

An intact SQLite file can still contain a missing receipt. The baseline commits the debit independently. The repair places both writes inside one transaction. The test simulates abrupt process death. A storage controller losing power requires a different experiment.

## Review the patch

Compare [ledger_naive_ai.py](ledger_naive_ai.py) and [ledger_fixed.py](ledger_fixed.py) in [minimal.diff](minimal.diff). Python opens the connections with `autocommit=True`. Explicit SQL controls the transaction boundary.

- `BEGIN IMMEDIATE` acquires the writer slot before either lookup.
- `UNIQUE` makes a duplicate receipt key a database error.
- `COMMIT` publishes the debit and receipt together. Closing a connection with an unfinished transaction discards that transaction, including on the read-only replay path.

The patch creates a new schema. An existing store would first need an audited migration that reconciles balances and duplicate records. This lab does not implement one.

For a coding-agent exercise, start a clean session with the contract and one failing trace. Ask for a minimal patch to a working copy of the baseline. Keep the oracle and tests read-only. Run the suites against that copy, then compare the result with the reference patch. The complete verification script intentionally requires the original broken baseline.
