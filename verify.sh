#!/usr/bin/env bash
# Capture real output. Accept only the seven documented negative-control failures.
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export NO_COLOR=1
unset PYTEST_ADDOPTS PYTHONOPTIMIZE
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

run() {
    printf '%s\n' "$*"
    "$@"
}

require_line() {
    grep -Fxq -- "$2" "$1" || {
        printf 'Missing evidence: %s\n' "$2" >&2
        exit 1
    }
}

verify() {
    run python --version
    run pytest --version
    run ruff --version
    run mypy --version
    run python check_diff.py

    run export LEDGER_IMPL=ledger_naive_ai
    run pytest test_ai_unit.py | tee "$tmp/unit"
    grep -Eq '^12 passed in ' "$tmp/unit"
    status=0
    run pytest test_harness.py | tee "$tmp/negative" || status=$?
    [[ "$status" == 1 ]] || { echo "Expected test failures (exit 1), got $status"; exit 1; }
    grep -Eq '^7 failed, 2 passed in ' "$tmp/negative"
    for case_id in test_two_buyers test_parallel_retry test_parallel_conflict \
        test_unique_key 'test_crash[after_debit]' 'test_crash[after_receipt]' test_stress; do
        grep -Fq -- "FAILED test_harness.py::$case_id " "$tmp/negative"
    done
    require_line "$tmp/negative" "buyers | balance=-400 receipts=2"
    require_line "$tmp/negative" "retry | balance=0 receipts=2 equal=False"
    require_line "$tmp/negative" "after_debit | balance=500 receipts=0 retry=0"
    require_line "$tmp/negative" "after_receipt | balance=500 receipts=1 retry=500"
    echo "Negative control confirmed"

    run export LEDGER_IMPL=ledger_fixed
    run ruff check .
    run mypy --strict .
    run pytest test_ai_unit.py | tee "$tmp/fixed"
    grep -Eq '^12 passed in ' "$tmp/fixed"
    run pytest test_harness.py | tee "$tmp/positive"
    grep -Eq '^9 passed in ' "$tmp/positive"
    require_line "$tmp/positive" "buyers | balance=300 receipts=1"
    require_line "$tmp/positive" "buyers | B=InsufficientFunds"
    require_line "$tmp/positive" "retry | balance=500 receipts=1 equal=True"
    require_line "$tmp/positive" "changed payload | B=IdempotencyConflict"
    require_line "$tmp/positive" "SQLite rejected a duplicate key"
    require_line "$tmp/positive" "after_debit | balance=1000 receipts=0 retry=500"
    require_line "$tmp/positive" "after_receipt | balance=1000 receipts=0 retry=500"
    require_line "$tmp/positive" "after_commit | balance=500 receipts=1 retry=500"
    require_line "$tmp/positive" "256 two-worker histories passed | seed=2026"
    echo "Verification complete"
}

verify 2>&1 | tee verification.log
