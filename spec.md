# Contract for a prepaid SQLite wallet

One database file holds one wallet. The initial balance is 1,000 cents. Use a fresh local file and call `initialize(path)` once before serving requests. Every worker opens its own connection.

## Operation

`charge(path, cents, key)` returns an immutable `Receipt(key, cents, remaining)`. The last field records the available balance at the moment of that purchase. Apply these rules in order.

1. Require a positive Python `int` amount and a nonempty Python `str` key. Reject booleans, floats and subclasses with `ValueError`. Keys are case-sensitive.
2. On a successful key, return the original receipt for the same amount, even if later charges changed the balance. A different valid amount raises `IdempotencyConflict`.
3. If the amount exceeds the balance, raise `InsufficientFunds`. A rejected request never consumes a key.
4. Otherwise debit once and record the receipt together. Return only after the operation commits.

## Observable invariants

For every committed snapshot in receipt insertion order, start at `remaining = 1000`. Visit each receipt once. Each key must be new, its amount strictly positive, and its recorded remainder equal to the previous remainder minus the amount. The result must equal the persisted balance and stay nonnegative at every step.

Concurrent calls must produce replies and a snapshot consistent with a serial order respecting completed calls. Two identical calls can both succeed but produce only one row. A retry after a transient database lock uses the same key and payload. Database errors propagate to the caller.

## Failure boundaries

A fresh connection after process death must see the original state before commit or the complete new state after commit. A retry must converge on a single charge in either case. In the harness the first three checkpoints (`after_read`, `after_debit`, `after_receipt`) precede the intended commit boundary. `after_commit` follows commit and precedes the response. An interrupted operation that has committed must be replayable.

The test-only `checkpoint` callback pauses or terminates a worker. `timeout` controls SQLite lock waiting in seconds. The model excludes cross-database transactions, external payment processors, concurrent schema changes, power loss and corrupt storage.
