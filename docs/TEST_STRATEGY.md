# Test strategy

| Layer | Cases |
| --- | --- |
| Contract | Both endpoints, all event schemas, malformed JSON, null and missing fields, strict types, invalid enum values, exact error codes |
| Compiler | Official examples, altered thresholds and ordering, quote preservation, explicitly typed values, every operator, nested conditions, empty groups and lists, absent facts, disabled rules, ties, stops and freezes |
| Features | Every published keyword, event applicability, inclusive windows, rounding, Dhaka calendar, empty aggregates, latest event, current-event participation, decision-independent history, rule updates |
| Ledger | Incoming credits, outgoing decisions, insufficient funds, freezes, hourly holds, verdicts, internal transfers, large balances and exact arithmetic |
| Delivery | Duplicates, payload mismatches, concurrent bursts, independent sessions, missing sequences, late arrivals, shutdown, lost replies and rollback |
| Release | Fresh Python 3.12 installation, live local HTTP, performance, Docker configuration and public Fly persistence when available |

Night 0 is replayed in the fixture's waves and compares status and each graded field. The fixture's explanation is representative, so the runner checks that every money response has a nonempty explanation. It can optionally compare explanation text exactly.

Independent tests compare ledger outcomes to expected amounts and feature values to hand-computed histories. Hypothesis samples balances and transfer amounts. Real process tests stop Uvicorn and reopen the same SQLite file. Report the run totals and timing percentiles with the environment and workload. Hidden grader results require the official grader.
