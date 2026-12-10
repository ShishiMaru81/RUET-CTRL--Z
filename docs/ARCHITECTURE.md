# Architecture

**HTTP request → strict validation → per-session coordinator → SQLite transaction → committed response**

1. The API accepts one event, extracts the documented schema and uses the specified error envelope. It returns readiness after SQLite opens and recovers.
2. The coordinator compares the event to the persisted watermark and its stored delivery record. Requests for higher sequences wait on an asynchronous condition. A gap expiry allows progress from the lowest pending sequence.
3. Ruleset-bearing events are translated on their turn outside the database write transaction. A bounded in-process compilation cache keys English to compiled rule content. Rule IDs and priority always come from the active publication.
4. The write transaction reads the available balance, ruleset and indexed earlier history. The feature registry computes facts for enabled rules. The evaluator returns an ordered match trace. The ledger applies the pipeline and updates funds, holds, freezes, and analyst knowledge.
5. The transaction commits the event, response, state changes, and sequence progress together. A duplicate reads the stored status and body. Reopening the database recovers committed state through SQLite's WAL.

The process coordination objects hold only outstanding requests. Compiled publications and response receipts are stored on disk. A restart can discard uncommitted requests; a retry can then deliver them. Session boundaries key every financial query.

The deterministic compiler keeps English parsing separate from the typed comparisons. All rule execution comes from the supported language. The documented English patterns are finite, while wording can vary; the tests measure supported forms and unknown-fact behavior.
