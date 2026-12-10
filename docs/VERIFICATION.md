# Verification report

Verified December 10, 2026 in Bangladesh time. The local environment used Python 3.12.7, SQLite 3.45.3, Windows, one Uvicorn worker, and the pinned dependencies in the repository.

- The full suite passed **391 tests**, including **205 compiler tests**, with **96% application statement coverage**. Ruff lint and formatting passed.
- The complete Night 0 replay passed **7 of 7 deliveries** over loopback HTTP with strict explanation comparison. The slowest response in that replay was **81.2 ms**. The replay sent sequence 4 ahead of sequence 3 as specified.
- The 36 event fields, eight built-ins, and 49 historical features matched the published keyword table. The feature tests cover missing values, exact window endpoints, activity from earlier rulesets, cross-account history keys and session isolation.
- Forced process kills verified both commit boundaries. A committed internal transfer and its exact HTTP receipt survived a restart. Killing a process after it wrote both ledger legs and the receipt, but before commit, left the original balances and sequence intact.
- The deadline regressions confirm that a later request leaves the existing gap deadline in force, a delivery that times out waiting for the writer cannot debit later, and an expired precommit transaction rolls back. The numeric regression verifies a 4,300-digit balance carrying into a new digit.
- Five regressions check passive wording for including or excluding the current payment. The end-to-end case verifies that a first payment of 20 Taka meets an inclusive 30-minute spending threshold and is declined with the full balance intact.

## Loopback latency

Wall-clock client timings from `python -m scripts.benchmark`. The benchmark verified balances and rules while measuring replies. The three-night workload sent 30 requests total, 10 per night. The cold-publication workload generated fresh thresholds for each ruleset and all 12 publications were accepted. An intentional gap contains the approximately 1.5-second wait.

| Workload | Replies | p50 ms | p95 ms | p99 ms | Max ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sequential money event with rolling history | 120 | 5.46 | 8.31 | 12.77 | 24.65 |
| Reverse-order burst, 30 concurrent in one night | 90 | 198.73 | 260.94 | 270.82 | 270.82 |
| Reverse-order burst, 30 concurrent across three nights | 90 | 221.14 | 266.21 | 276.92 | 276.92 |
| Cold publication with eight English rules | 12 | 6.86 | 8.66 | 8.66 | 8.66 |
| Intentional missing sequence | 3 | 1,519.36 | 1,527.37 | 1,527.37 | 1,527.37 |

## Release gates

| Gate | Result | Evidence |
| --- | --- | --- |
| Official HTTP shapes and named errors | PASS | HTTPX contract and ledger tests, plus live local Uvicorn |
| Complete supplied Night 0 replay | PASS | Seven exact responses with `--strict-explanation` |
| Complete published keyword matrix | PASS | 93 independently checked names and feature tests |
| Independent compiler and evaluator | PASS | 205 focused cases plus a generated paraphrase equivalence property |
| Ledger and money invariants | PASS | Internal transfer conservation, large integers, holds, approvals, freezes, funds checks and repeated verdicts |
| Concurrency, out-of-order and timeout | PASS | 30-request load, staggered wave, stale gaps, writer deadline and correction tests |
| Idempotency and session isolation | PASS | Concurrent duplicates, mismatched payloads, isolated nights and exact restart replay |
| Rollback and restart recovery | PASS | Process kill before and after commit, induced receipt failure, unreadable startup and precommit deadline cases |
| Dependency setup and README commands | PASS | Fresh Python 3.12 environment from pinned requirements. Test, loopback replay, benchmark and lint commands executed. |
| Credentials and practice data in local Git | PASS | Tracked-file review and secret-pattern check. The local Night 0 copy is ignored. |
| Final local Git revision | PASS | Local Git commits created and the final revision supplied with delivery. |
| Explanation video script | PASS | [Walkthrough](EXPLANATION_VIDEO.md) based on executed tests |
| Docker runtime build | NOT VERIFIED | Dockerfile prepared and inspected locally. A Docker engine was unavailable. |
| Public HTTPS, deployed API tests and Fly Machine restart | NOT VERIFIED | Fly configuration prepared and checked locally. Delivery scope is deployment files. |
| Hosted GitHub repository and video | NOT VERIFIED | Delivery scope is a local Git repository and explanation video script. |
| Hidden grader compatibility and score | NOT VERIFIED | The hidden evaluation is controlled by the organizer. |

The compiler handles the tested forms and can fail or interpret an unfamiliar paraphrase differently. See [specification decisions](ASSUMPTIONS.md) for the behavior selected where the official documents leave choices open.
