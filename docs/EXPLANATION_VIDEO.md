# Night Watch explanation video

Use the terminal and API responses. The approximate recording length is 2 minutes. Capture the actual outputs from a fresh session.

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:15 | Health response and a valid money-event request | “Night Watch handles synthetic banking nights. One HTTP request returns one decision after the bank's state is safely recorded.” |
| 0:15–0:38 | The published English sentence and the compiled `all` group with a nested `any` | “The desk can rephrase a rule when it publishes a replacement. We translate the language to typed conditions. The compiler uses the keyword table and keeps quoted values intact. Each decision runs against the facts and the active rules.” |
| 0:38–0:55 | Night 0 replay with its out-of-order wave | “This fixture delivers sequence four before sequence three. The API waits, applies sequence three first, and returns the expected HOLD with the prior SIM swap and failed-login facts.” |
| 0:55–1:17 | Concurrent burst test and duplicate replay test | “Thirty withdrawals race the same balance. With 80 Taka and payments of 9, eight clear and the remaining twenty-two see insufficient funds. Retrying a delivery returns the stored receipt.” |
| 1:17–1:38 | The two process-kill tests | “The account changes, sequence and receipt are in the same SQLite transaction. Killing Uvicorn after the commit preserves both sides of the transfer and the cached response. Killing it before the commit rolls both sides back.” |
| 1:38–2:00 | Actual test totals and local latency report | “The results here come from the current build. The payment path is deterministic, so the same rules and ordered history produce the same decisions.” |

If the service is later deployed, use the verified HTTPS health and replay output in the last segment. Record the deployed commit and use the results from the actual machine. For the local delivery, use the verified loopback run.

```powershell
.\.venv\Scripts\python -m pytest tests/test_service.py -k 'concurrent_burst or conflicting_inflight' -q
.\.venv\Scripts\python -m pytest tests/test_recovery.py -q
.\.venv\Scripts\python -m scripts.benchmark
```
