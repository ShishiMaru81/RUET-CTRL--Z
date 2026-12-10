# Requirements traceability

PS refers to the Night Watch Problem Statement, RL to the Night Watch Rule Language and RB to the Byte City Rulebook. See the [verification report](VERIFICATION.md) for executed evidence and the scope of each result.

| Requirement | Source | Implementation | Tests / evidence | Status | Scoring |
| --- | --- | --- | --- | --- | --- |
| Readiness and synchronous HTTP responses | PS §§5, 8, 12 | `app/main.py` | `test_readiness_and_contract`, local Uvicorn smoke | Implemented / local PASS | All |
| Shape, timestamp and named validation errors | PS §§7, 8.4 | `app/validation.py`, `app/database.py` | `tests/test_validation.py`, `test_invalid_account_does_not_consume_sequence`, `test_json_contract_errors_do_not_consume_sequence` | Implemented / local PASS | Validation 7 |
| Session start, end and isolation | PS §§6, 7.7 | `app/service.py`, `app/database.py` | `test_readiness_and_contract`, `test_concurrent_burst_conserves_funds_and_isolates_nights` | Implemented / local PASS | Isolation 6 |
| Gap, stale sequence and out-of-order bursts | PS §§2, 6.2, 8.4 | `app/service.py` | Night 0, `test_earlier_arrival_unlocks_pending_events_and_duplicate`, `test_expired_gap_advances_to_lowest_waiter_and_marks_stale`, `test_later_waiter_does_not_restart_an_open_gap` | Implemented / local PASS | Out-of-order 12, Concurrency 12 |
| Duplicate response/status and mismatch | PS §§6, 8.4, RL §1.8 | Coordinator and SQLite receipts | `test_conflicting_inflight_duplicate_only_debits_first_valid_payload`, `test_cancelled_waiter_can_commit_once_and_replay`, `test_committed_http_reply_survives_forced_process_kill` | Implemented / local PASS | Idempotency 9 |
| Rule publications and 422 semantics | PS §9, RL §§1.1, 1.8 | `app/rules.py`, `app/ledger.py` | `test_failed_start_leaves_accounts_and_caches_422`, `test_failed_update_preserves_active_rules_and_successful_update_sees_full_history` | Implemented / local PASS | Rule engine 14 |
| English predicates, grouping, all operators, type checks, priority, reasons and stop | RL §§1.2–1.7 | `app/compiler_*.py`, `app/rules.py` | `tests/test_rules.py`, `test_equivalent_spoken_boundaries` | Implemented / tested phrasing PASS | Rule engine 14 |
| Event fields and fact output projection | PS §8.2, RL §§1.5, 2 | `app/features.py`, `app/ledger.py` | `test_only_published_event_fields_are_read_from_the_current_payload`, Night 0 and bank pipeline tests | Implemented / local PASS | Facts 18 |
| Built-ins and historical feature coverage | RL §§1.5–1.6, 2 | `app/features.py`, `app/database.py` | Keyword matrix below and `tests/test_feature_integration.py` | Implemented / local PASS | Facts 18 |
| Financial pipeline, explanations, balances and freeze | PS §§8, 10.1–10.2, 10.5 | `app/ledger.py` | `test_money_event_types_update_the_same_account_with_integer_arithmetic`, `test_freeze_priority_and_frozen_incoming_credit`, transfer conservation property | Implemented / local PASS | Ledger 10, Consequences 12 |
| Holds, hourly capacity, verdicts and fraud confirmations | PS §§10.3–10.4 | Ledger and storage | `test_hourly_holds_capture_release_and_history`, `test_fraud_verdict_on_declined_transfer_marks_payee_for_another_customer`, verdict property | Implemented / local PASS | Ledger 10, Consequences 12 |
| Bounded wait, rollback and process restart | PS §§5, 6, 12 and project directive | `app/service.py`, `app/database.py` | Writer timeout, forced process kill before and after commit, induced receipt failure | Implemented / local PASS | Concurrency 12, Idempotency 9 |
| Night 0 exact fields and wave order | PS §14, supplied fixture | `scripts/replay_night_zero.py` | All seven deliveries over loopback, including strict explanations | Implemented / local PASS | All |
| Deadline, hosted HTTPS, accessible repository and video | PS §§4, 11.2, 12, 13, RB §§3.1, 4.1 | Docker, Fly, local Git, README and demo script | [Deployment gates](VERIFICATION.md) | Files prepared / hosted NOT VERIFIED | Eligibility, tie-break |

## Published keywords

The shared runtime registry matches all 93 keywords extracted independently from Rule Language §2, comprising 36 event fields, eight built-ins and 49 historical features. The implementation for all rows is `app/features.py`, backed by the indexed history queries in `app/database.py`. The compiler maps the corresponding English to these names. Cases below are from `tests/test_features.py` unless a different file is listed.

| Published keywords | Source | Checks |
| --- | --- | --- |
| `event.type`, `event.amount`, `event.account_id`, `event.customer.id`, `event.customer.segment`, `event.customer.age_band`, `event.customer.account_age_days`, `event.customer.last_active_days`, `event.customer.avg_monthly_out`, `event.customer.home_geo` | RL §2, p. 10 | Event selection and complete current customer projection |
| `event.geo`, `event.device_id`, `event.rail`, `event.memo`, `event.counterparty.account_id`, `event.counterparty.bank`, `event.counterparty.name`, `event.counterparty.first_seen` | RL §2, p. 10 | Event selection, absent/null memo and counterparty paths |
| `event.agent_id`, `event.card_id`, `event.merchant.id`, `event.merchant.category`, `event.merchant.country`, `event.entry_mode`, `event.biller_category`, `event.source`, `event.source_country` | RL §2, p. 10 | Card, cash-out, bill and both incoming event shapes |
| `event.success`, `event.old_device_id`, `event.new_device_id`, `event.method`, `event.beneficiary.account_id`, `event.beneficiary.bank`, `event.beneficiary.name`, `event.ref_seq`, `event.verdict` | RL §2, pp. 10–11 | Login, device change, password reset, beneficiary and verdict event fields |
| `account.balance`, `txn.hour`, `txn.geo_is_home`, `txn.amount_pct_of_monthly_avg` | RL §2, p. 11 | Available balance, Dhaka hour, exact geography and percentage rounding |
| `counterparty.is_new`, `counterparty.first_seen_days`, `counterparty.confirmed_fraud`, `counterparty.mins_since_beneficiary_add` | RL §2, p. 11 | Transfer applicability, Dhaka calendar, confirmation and latest matching addition |
| `f.agents_90m`, `f.bills_20m` | RL §2, p. 11 | Typed distinct agent IDs, cash-out inclusion and prior bill count |
| `f.card_30m`, `f.card_cnt_5m`, `f.card_count_10m`, `f.card_txn_15m`, `f.card_max_120m`, `f.card_max_30m`, `f.small_card_10m` | RL §2, pp. 11–12, 14 | Card key, inclusive windows, maxima, and the 100-Taka filter |
| `f.cash_count_60m`, `f.cash_max_45m`, `f.cashouts_10m`, `f.cust_amt_60m` | RL §2, p. 12 | Customer vs. account keys, earliest window edge, and missing amounts |
| `f.cp_senders_30m`, `f.payers_60m`, `f.senders_15m`, `f.senders_to_cp_60m` | RL §2, pp. 12, 14 | Distinct source accounts per payee, scope and current-event inclusion |
| `f.dev_big_60m`, `f.dev_fail_30m`, `f.dev_people_60m`, `f.devices_60m` | RL §2, pp. 12–13 | Cross-customer devices, failed login checks, distinct counts and 10,000-Taka filter |
| `f.failed_25m`, `f.failed_logins_20m`, `f.failed_logins_30m`, `f.failed_logins_45m`, `f.failed_logins_60m` | RL §2, p. 13 | Separate windows scoped to failed logins of the current customer |
| `f.last_memo`, `f.last_out_memo`, `f.last_reset_method`, `f.new_device` | RL §2, pp. 13–14 | Latest applicable row and explicit null memo behavior |
| `f.mins_since_device_change`, `f.mins_since_fail`, `f.mins_since_login`, `f.mins_since_out`, `f.mins_since_reset`, `f.mins_since_sim_swap` | RL §2, p. 13 | Latest event of the required type and complete-minute rounding |
| `f.out_cnt_60m`, `f.out_count_10m`, `f.out_count_15m`, `f.out_count_20m`, `f.out_count_25m`, `f.out_count_30m` | RL §2, p. 14 | The four outgoing types, account scope and inclusive boundaries |
| `f.out_new_sum_90m`, `f.out_sum_30m_inc`, `f.out_sum_15m`, `f.out_sum_30m`, `f.out_sum_60m`, `f.out_sum_90m`, `f.tr_max_60m` | RL §2, pp. 14–15 | Sum and max selection, new payee filtering and explicit current-event inclusion |
