# Night Watch implementation plan

**Goal** — Deliver an HTTP service that replays independent simulated banking nights and returns the grader's synchronous decisions.

**Architecture** — A single FastAPI worker coordinates one ordered stream per session. SQLite is the source of truth for decisions, balances, event history, ruleset versions and recovery. The compiler and the feature registry can be built and tested independently of the HTTP transport.

**Stack** — Python 3.12, FastAPI, Uvicorn, asyncio, aiosqlite, SQLite, pytest, HTTPX, Hypothesis, Docker and Fly.io.

**Specification** — Night Watch Problem Statement §§4–14, Night Watch Rule Language §§1–2, the Night 0 fixture, and Byte City Rulebook §§3.1 and 4.1. See [assumptions](ASSUMPTIONS.md) for gaps and the [matrix](REQUIREMENTS_MATRIX.md) for ownership.

Source review began at about 7:17 p.m. Dhaka time on December 10, 2026, with roughly 2 hours 43 minutes left in the build window. The release cutoff is 10:00 p.m. Build, local replay and deployment verification have priority over additional compiler integrations.

## Work sequence

1. [x] Add HTTP contract tests and event validation. Keep validation and JSON parsing separate from event handling.
2. [x] Implement and test the typed compiler and evaluator, including both official phrasings and novel paraphrases.
3. [x] Implement and test the feature registry against an independent history oracle. Use indexed SQLite access in the service.
4. [x] Implement the transactional ledger, sequencing, response replay and health readiness. Integrate and replay Night 0 in delivery waves.
5. [x] Run independent ledger, error, restart, boundary, burst, and property tests. Record actual timings, discrepancy counts, and limitations.
6. [x] Prepare the Docker image definition, single-volume Fly configuration, release instructions, local commits, and demonstration script.

The delivery scope is local Git and Fly deployment files. See the [verification report](VERIFICATION.md) for the public deployment gates.

## Shared interfaces

| Component | Interface |
| --- | --- |
| Validation | `app.validation.parse_event(body: bytes) -> dict`. Returns known fields with their original JSON types. Raises `RequestError` with a `.code` for HTTP 400. |
| Compiler | `app.rules.compile_ruleset(raw: dict) -> dict`. Raises `CompilationError` on unsupported English. Result is JSON-serializable, with `version`, `default`, and compiled `rules`. |
| Evaluator | `app.rules.referenced_facts(ruleset) -> tuple[str, ...]`; `evaluate_rules(ruleset, facts) -> RuleResult` with `decision`, `reason_codes`, `matched_rules` and `freeze`. |
| Features | `await app.features.compute_facts(names, event, balance, history) -> dict`. Returns referenced official event fields and built-ins/features, with `None` for missing values. The HTTP projection omits `event.*` fields. |
| History | `await history.prior(key, value, event_types, start_ts=None, *, latest_only=False)` returns original validated event dictionaries, latest first. `start_ts` is inclusive UTC epoch seconds. `await history.is_confirmed_fraud(payee)` returns a boolean. |
| Transport | `app.main.create_app(db_path)` for tests, `app.main:app` for Uvicorn. The FastAPI lifespan owns database initialization and shutdown. |

## Review focus

- An invalid event must leave the sequence available for a correction. A failed rules compilation consumes its sequence and is replayable.
- Two concurrent withdrawals cannot both spend the same balance. An INTERNAL payment credits the receiver within the sender's transaction.
- A publication can introduce a historical fact after the relevant events happened. A valid decline is still in history.
- The rule evaluator distinguishes missing and null from false, empty strings, empty arrays and numeric zero. Facts include all references from enabled rules even when a stop rule matches.
- A terminated writer can leave either the old state or the new state. A successful reply can always be replayed from committed storage after restart.
