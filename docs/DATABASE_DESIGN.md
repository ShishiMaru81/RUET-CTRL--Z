# Database design

| Table | Durable data |
| --- | --- |
| `sessions` | Configuration, highest processed sequence and event time, current ruleset pointer, and termination flag |
| `accounts` | Account owner, available Taka, and permanent freeze flag per session |
| `rulesets` | Installed compiled publications keyed by the event that installed them |
| `events` | Canonical payload, event selectors, and committed HTTP status/body keyed by session and sequence |
| `skipped_ranges` | Contiguous sequence ranges given up by an expired gap |
| `holds` | Sender, optional internal receiver, reserved amount, and resolution |
| `hold_usage` | Dhaka date/hour capacity usage for each session |
| `confirmed_fraud` | Confirmed payee identifiers for each session |

One aiosqlite connection uses a background SQLite thread, WAL journaling, FULL synchronous durability, foreign keys, and a bounded busy timeout. A short in-process lock serializes database access and protects transactions from interleaved reads on that connection.

Taka and sequence numbers are Python integers and are stored as decimal text when SQLite's signed 64-bit range could truncate them. Calendar and time-window queries use indexed integer UTC seconds; session timestamps have a fixed Dhaka offset at the HTTP boundary. Per-session indices cover history lookup by account, customer, card, device and payee.

The pending delivery queue and gap deadlines stay in memory. The event log and high-water mark are the source of truth for restart. A successful HTTP response is sent after the write commit. Readiness depends on successful startup and opening the existing database.
