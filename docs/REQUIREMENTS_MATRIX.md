# Requirements traceability

PS refers to the Night Watch Problem Statement, RL to the Night Watch Rule Language and RB to the Byte City Rulebook. Each row will link to executed evidence when the corresponding checks run.

| Requirement | Source | Implementation | Tests / evidence | Status | Scoring |
| --- | --- | --- | --- | --- | --- |
| Readiness and exact synchronous HTTP responses | PS §§5, 8, 12 | HTTP transport | HTTP integration and live smoke test | Planned | All |
| Schema, timestamp and error validation | PS §§7, 8.4 | Validation, ledger references | Contract cases | Planned | Validation 7 |
| Session start, end and isolation | PS §§6, 7.7 | Coordinator, storage | Integration and concurrency | Planned | Isolation 6 |
| Gap, stale sequence and out-of-order bursts | PS §§2, 6.2, 8.4 | Coordinator | Night 0 and concurrency | Planned | Out-of-order 12, Concurrency 12 |
| Duplicate response/status and mismatch | PS §§6, 8.4, RL §1.8 | Coordinator, event receipts | Retry, replay, recovery | Planned | Idempotency 9 |
| Rule publications and 422 semantics | PS §9, RL §§1.1, 1.8 | Compiler, ruleset storage | Compiler and integration | Planned | Rule engine 14 |
| English, groups, operators, strict types, priority, reasons and stop | RL §§1.2–1.7 | Compiler and evaluator | Compiler and operator cases | Planned | Rule engine 14 |
| Event fields and fact output projection | PS §8.2, RL §§1.5, 2 | Feature registry, ledger | Field applicability and response projection | Planned | Facts 18 |
| All eight built-ins and all historical features | RL §§1.5–1.6, 2 | Feature registry, history | Keyword checks and indexed integration | Planned | Facts 18 |
| Financial pipeline, HTTP explanations, balances and freeze | PS §§8, 10.1–10.2, 10.5 | Ledger | Banking and money property tests | Planned | Ledger 10, Consequences 12 |
| Holds, hourly capacity, verdicts, fraud confirmations | PS §§10.3–10.4 | Ledger, storage | Banking and recovery | Planned | Ledger 10, Consequences 12 |
| Single authoritative committed state under bursts and restart | PS §§2, 6, 12 and project directive | SQLite and coordinator | Burst, forced interruption and rollback | Planned | Concurrency 12, Idempotency 9 |
| Night 0 exact graded fields and wave order | PS §14, supplied fixture | Replay CLI | Night 0 discrepancy report | Planned | All |
| Deadline, public HTTPS, accessible original repository and video | PS §§4, 11.2, 12, 13, RB §§3.1, 4.1 | Docker, Fly, README, release artifacts | Deployment gates | Planned | Eligibility, tie-break |
