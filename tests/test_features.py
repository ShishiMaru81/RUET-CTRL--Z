import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.features import compute_facts


NOW = datetime.fromisoformat("2026-12-11T00:00:51+06:00")
LARGE_AMOUNT = 9_007_199_254_740_995
CUSTOMER = {
    "id": "C-1",
    "segment": "GENERAL",
    "age_band": "26-35",
    "account_age_days": 180,
    "last_active_days": 90,
    "avg_monthly_out": 3,
    "home_geo": "Dhaka",
}
PAYEE = {"account_id": "X-1", "bank": "Bank", "name": "Payee", "first_seen": None}
DEFAULT_FIELDS = {
    "ANALYST_VERDICT": {"ref_seq": 8, "verdict": "FRAUD"},
    "BENEFICIARY_ADD": {"beneficiary": {"account_id": "X-1", "bank": "Bank", "name": "Payee"}},
    "BILL_PAY": {"account_id": "A-1", "amount": 20, "biller_category": "ELECTRICITY"},
    "CARD_TXN": {
        "account_id": "A-1",
        "amount": 20,
        "card_id": "CARD-1",
        "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"},
        "entry_mode": "ONLINE",
    },
    "DEVICE_CHANGE": {"old_device_id": "D-0", "new_device_id": "D-1"},
    "LOGIN": {"device_id": "D-1", "geo": "Dhaka", "success": True},
    "MFS_CASHOUT": {
        "account_id": "A-1",
        "agent_id": "AG-1",
        "amount": 20,
        "geo": "Dhaka",
    },
    "PASSWORD_RESET": {"device_id": "D-1", "method": "SMS_OTP"},
    "REMITTANCE_IN": {"account_id": "A-1", "amount": 20, "source_country": "DE"},
    "SALARY_CREDIT": {"account_id": "A-1", "amount": 20, "source": "Employer"},
    "SIM_SWAP": {},
    "TRANSFER": {
        "account_id": "A-1",
        "amount": 20,
        "counterparty": PAYEE,
        "device_id": "D-1",
        "geo": "Dhaka",
        "rail": "NPSB",
    },
}


def event(kind, *, seconds_ago=0, **fields):
    happened_at = NOW - timedelta(seconds=seconds_ago)
    payload = {
        "session_id": "test-night",
        "seq": 20_000 - seconds_ago,
        "type": kind,
        "ts": happened_at.isoformat(),
        "received_at": NOW.isoformat(),
        **DEFAULT_FIELDS[kind],
    }
    if kind != "ANALYST_VERDICT":
        payload["customer"] = CUSTOMER
    return {**payload, **fields}


class History:
    def __init__(self, earlier=(), confirmed=()):
        self.earlier = sorted(earlier, key=lambda row: row["seq"], reverse=True)
        self.confirmed = set(confirmed)

    async def prior(self, key, value, event_types, start_ts=None, *, latest_only=False):
        start = datetime.fromtimestamp(start_ts, timezone.utc) if start_ts is not None else None
        result = []
        for row in self.earlier:
            field = row
            for part in key.split("."):
                field = field.get(part) if isinstance(field, dict) else None
            if row["type"] not in event_types or field != value:
                continue
            if start is None or datetime.fromisoformat(row["ts"]) >= start:
                result.append(row)
                if latest_only:
                    break
        return result

    async def is_confirmed_fraud(self, payee):
        return payee in self.confirmed


def read(names, current, earlier=(), *, confirmed=(), balance=123):
    return asyncio.run(compute_facts(names, current, balance, History(earlier, confirmed)))


def test_transfer_builtins_use_dhaka_date_exact_percentage_and_latest_matching_beneficiary():
    expected = {
        "account.balance": 100_000_000_000_000_000_000,
        "txn.hour": 0,
        "txn.geo_is_home": True,
        "txn.amount_pct_of_monthly_avg": 300_239_975_158_033_166,
        "counterparty.is_new": False,
        "counterparty.first_seen_days": 1,
        "counterparty.confirmed_fraud": True,
        "counterparty.mins_since_beneficiary_add": 2,
    }
    current = event(
        "TRANSFER",
        amount=LARGE_AMOUNT,
        counterparty={**PAYEE, "first_seen": "2026-12-10"},
    )
    earlier = [
        event("BENEFICIARY_ADD", seconds_ago=561),
        event("BENEFICIARY_ADD", seconds_ago=179),
        event("BENEFICIARY_ADD", seconds_ago=91, beneficiary={"account_id": "X-2"}),
        event("BENEFICIARY_ADD", seconds_ago=31, customer={**CUSTOMER, "id": "C-2"}),
    ]
    facts = read(
        expected,
        current,
        earlier,
        confirmed=["X-1"],
        balance=expected["account.balance"],
    )
    assert facts == expected
    assert facts["txn.geo_is_home"] is True
    assert facts["counterparty.is_new"] is False
    assert facts["counterparty.confirmed_fraud"] is True


def test_transfer_builtins_preserve_new_payee_and_exact_geo_comparison():
    expected = {
        "txn.geo_is_home": False,
        "txn.amount_pct_of_monthly_avg": 700,
        "counterparty.is_new": True,
        "counterparty.first_seen_days": None,
        "counterparty.confirmed_fraud": False,
        "counterparty.mins_since_beneficiary_add": None,
    }
    current = event("TRANSFER", amount=7, geo="dhaka", customer={**CUSTOMER, "avg_monthly_out": 0})
    facts = read(expected, current, confirmed=["X-2"])
    assert facts == expected
    assert facts["txn.geo_is_home"] is False
    assert facts["counterparty.is_new"] is True
    assert facts["counterparty.confirmed_fraud"] is False


BUILTIN_NAMES = (
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
)


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("MFS_CASHOUT", (123, 23, True, 666)),
        ("CARD_TXN", (123, 23, None, 666)),
        ("BILL_PAY", (123, 23, None, 666)),
        ("SALARY_CREDIT", (None, None, None, None)),
        ("REMITTANCE_IN", (None, None, None, None)),
        ("LOGIN", (None, None, None, None)),
        ("DEVICE_CHANGE", (None, None, None, None)),
        ("PASSWORD_RESET", (None, None, None, None)),
        ("BENEFICIARY_ADD", (None, None, None, None)),
        ("SIM_SWAP", (None, None, None, None)),
        ("ANALYST_VERDICT", (None, None, None, None)),
    ],
)
def test_builtins_apply_only_to_their_documented_event_types(kind, expected):
    facts = read(BUILTIN_NAMES, event(kind, seconds_ago=52))
    assert facts == dict(zip(BUILTIN_NAMES, (*expected, None, None, None, None), strict=True))


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (
            "TRANSFER",
            {
                "event.amount": 20,
                "event.account_id": "A-1",
                "event.customer.id": "C-1",
                "event.customer.segment": "GENERAL",
                "event.customer.age_band": "26-35",
                "event.customer.account_age_days": 180,
                "event.customer.last_active_days": 90,
                "event.customer.avg_monthly_out": 3,
                "event.customer.home_geo": "Dhaka",
                "event.geo": "Dhaka",
                "event.device_id": "D-1",
                "event.rail": "NPSB",
                "event.counterparty.account_id": "X-1",
                "event.counterparty.bank": "Bank",
                "event.counterparty.name": "Payee",
                "event.counterparty.first_seen": None,
                "event.memo": "",
                "event.merchant.category": None,
            },
        ),
        (
            "CARD_TXN",
            {
                "event.card_id": "CARD-1",
                "event.merchant.id": "M-1",
                "event.merchant.category": "GROCERY",
                "event.merchant.country": "BD",
                "event.entry_mode": "ONLINE",
                "event.device_id": None,
                "event.counterparty.name": None,
                "event.memo": None,
            },
        ),
        ("MFS_CASHOUT", {"event.agent_id": "AG-1", "event.memo": None}),
        ("BILL_PAY", {"event.biller_category": "ELECTRICITY"}),
        ("SALARY_CREDIT", {"event.source": "Employer"}),
        ("REMITTANCE_IN", {"event.source_country": "DE"}),
        ("LOGIN", {"event.success": False, "event.amount": None}),
        ("DEVICE_CHANGE", {"event.old_device_id": "D-0", "event.new_device_id": "D-1"}),
        ("PASSWORD_RESET", {"event.method": "SMS_OTP"}),
        (
            "BENEFICIARY_ADD",
            {
                "event.beneficiary.account_id": "X-1",
                "event.beneficiary.bank": "Bank",
                "event.beneficiary.name": "Payee",
                "event.counterparty.account_id": None,
            },
        ),
        (
            "ANALYST_VERDICT",
            {"event.ref_seq": 8, "event.verdict": "FRAUD", "event.customer.id": None},
        ),
    ],
)
def test_only_published_event_fields_are_read_from_the_current_payload(kind, expected):
    expected = {"event.type": kind, **expected}
    fields = {"memo": ""} if kind == "TRANSFER" else {}
    if kind == "LOGIN":
        fields = {"success": False}
    current = event(kind, **fields, extension="ignore")
    names = [
        *expected,
        "event.seq",
        "event.customer",
        "event.extension",
        "event.customer[0]",
    ]
    facts = read(names, current)
    assert facts == expected


def test_unpublished_window_sizes_and_unknown_builtins_remain_missing():
    names = [
        "f.out_count_45m",
        "f.out_sum_25m",
        "f.failed_logins_25m",
        "txn.risk_score",
    ]
    assert read(names, event("TRANSFER")) == {}


@pytest.mark.parametrize(
    ("name", "minutes", "expected", "empty"),
    [
        ("f.card_30m", 30, 2, 0),
        ("f.card_cnt_5m", 5, 2, 0),
        ("f.card_count_10m", 10, 2, 0),
        ("f.card_max_120m", 120, 1_000, 1_000),
        ("f.card_max_30m", 30, 101, None),
        ("f.card_txn_15m", 15, 2, 0),
        ("f.small_card_10m", 10, 1, 0),
    ],
)
def test_card_windows_use_the_same_card_and_only_the_documented_current_event(name, minutes, expected, empty):
    current = event("CARD_TXN", amount=1_000)
    earlier = [
        event("CARD_TXN", seconds_ago=minutes * 60, amount=100),
        event("CARD_TXN", seconds_ago=minutes * 60 + 1, amount=9_000),
        event("CARD_TXN", seconds_ago=10, amount=101),
        event("CARD_TXN", seconds_ago=3, card_id="CARD-2", amount=9_000),
    ]
    assert read([name], current, earlier) == {name: expected}
    assert read([name], current) == {name: empty}
    assert read([name], event("TRANSFER"), earlier) == {name: None}


@pytest.mark.parametrize(("name", "minutes"), [("f.card_max_30m", 30), ("f.card_max_120m", 120)])
def test_card_max_can_come_from_the_inclusive_start(name, minutes):
    current = event("CARD_TXN", amount=10)
    earlier = [
        event("CARD_TXN", seconds_ago=minutes * 60, amount=100),
        event("CARD_TXN", seconds_ago=minutes * 60 + 1, amount=1_000),
    ]
    assert read([name], current, earlier) == {name: 100}


@pytest.mark.parametrize(
    ("name", "minutes", "kind", "expected", "empty"),
    [
        ("f.bills_20m", 20, "BILL_PAY", 1, 0),
        ("f.cashouts_10m", 10, "MFS_CASHOUT", 1, 0),
        ("f.cash_max_45m", 45, "MFS_CASHOUT", 40, None),
        ("f.tr_max_60m", 60, "TRANSFER", 40, None),
    ],
)
def test_account_features_filter_type_and_apply_with_any_current_money_out_type(
    name, minutes, kind, expected, empty
):
    other_kind = "CARD_TXN"
    earlier = [
        event(kind, seconds_ago=minutes * 60, amount=40),
        event(kind, seconds_ago=minutes * 60 + 1, amount=9_000),
        event(
            kind,
            seconds_ago=3,
            amount=9_000,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event(other_kind, seconds_ago=1, amount=9_000),
    ]
    assert read([name], event(kind, amount=1_000), earlier) == {name: expected}
    assert read([name], event(other_kind), earlier) == {name: expected}
    assert read([name], event(kind)) == {name: empty}
    assert read([name], event("LOGIN"), earlier) == {name: None}


@pytest.mark.parametrize(
    ("name", "minutes", "expected"),
    [
        ("f.out_cnt_60m", 60, 4),
        ("f.out_count_10m", 10, 4),
        ("f.out_count_15m", 15, 4),
        ("f.out_count_20m", 20, 4),
        ("f.out_count_25m", 25, 4),
        ("f.out_count_30m", 30, 4),
        ("f.out_sum_15m", 15, 9_007_199_254_741_004),
        ("f.out_sum_30m", 30, 9_007_199_254_741_004),
        ("f.out_sum_60m", 60, 9_007_199_254_741_004),
        ("f.out_sum_90m", 90, 9_007_199_254_741_004),
        ("f.out_sum_30m_inc", 30, 9_007_199_254_741_015),
    ],
)
def test_outgoing_windows_count_only_the_four_payment_types_on_the_same_account(name, minutes, expected):
    current = event("TRANSFER", amount=11)
    earlier = [
        event(
            "TRANSFER",
            seconds_ago=minutes * 60,
            amount=LARGE_AMOUNT,
            decision="DECLINE",
        ),
        event("TRANSFER", seconds_ago=minutes * 60 + 1, amount=900),
        event("MFS_CASHOUT", seconds_ago=3, amount=2),
        event("CARD_TXN", seconds_ago=2, amount=3),
        event("BILL_PAY", seconds_ago=1, amount=4),
        event(
            "TRANSFER",
            seconds_ago=5,
            amount=500,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event("REMITTANCE_IN", seconds_ago=6, amount=700),
        event("SALARY_CREDIT", seconds_ago=7, amount=800),
    ]
    assert read([name], current, earlier) == {name: expected}
    assert read([name], current) == {name: 11 if name == "f.out_sum_30m_inc" else 0}
    assert read([name], event("LOGIN"), earlier) == {name: None}


def test_inclusive_outgoing_sum_does_not_add_the_current_credit():
    name = "f.out_sum_30m_inc"
    assert read([name], event("SALARY_CREDIT"), [event("BILL_PAY", seconds_ago=1)]) == {name: 20}


def test_sums_skip_an_earlier_event_without_an_amount():
    earlier = [
        event("TRANSFER", seconds_ago=1, amount=5),
        event("TRANSFER", seconds_ago=2),
    ]
    del earlier[1]["amount"]
    expected = {"f.out_sum_15m": 5, "f.cust_amt_60m": 5, "f.out_new_sum_90m": 5}
    assert read(expected, event("TRANSFER"), earlier) == expected


def test_new_payee_outgoing_sum_uses_missing_and_null_first_seen_from_earlier_transfers():
    name = "f.out_new_sum_90m"
    earlier = [
        event("TRANSFER", seconds_ago=5_400, amount=6),
        event("TRANSFER", seconds_ago=5_401, amount=900),
        event("TRANSFER", seconds_ago=20, amount=8, counterparty={"account_id": "X-2"}),
        event(
            "TRANSFER",
            seconds_ago=10,
            amount=900,
            counterparty={**PAYEE, "first_seen": "2026-12-01"},
        ),
        event(
            "TRANSFER",
            seconds_ago=5,
            amount=900,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event("MFS_CASHOUT", seconds_ago=1, amount=900),
    ]
    assert read([name], event("TRANSFER"), earlier) == {name: 14}
    assert read([name], event("TRANSFER")) == {name: 0}
    assert read([name], event("LOGIN"), earlier) == {name: None}


def test_agents_count_distinct_typed_values_and_current_cashout_only():
    name = "f.agents_90m"
    earlier = [
        event("MFS_CASHOUT", seconds_ago=5_400, agent_id=1),
        event("MFS_CASHOUT", seconds_ago=5_401, agent_id="TOO-OLD"),
        event("MFS_CASHOUT", seconds_ago=19, agent_id=True),
        event("MFS_CASHOUT", seconds_ago=10, agent_id=1),
        event(
            "MFS_CASHOUT",
            seconds_ago=1,
            agent_id="OTHER",
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
    ]
    current = event("MFS_CASHOUT", agent_id="1")
    assert read([name], current, earlier) == {name: 3}
    assert read([name], event("BILL_PAY"), earlier) == {name: 2}
    assert read([name], current) == {name: 1}
    assert read([name], event("BILL_PAY")) == {name: 0}
    assert read([name], event("LOGIN"), earlier) == {name: None}


@pytest.mark.parametrize(
    ("name", "minutes", "including_current"),
    [
        ("f.cp_senders_30m", 30, True),
        ("f.payers_60m", 60, False),
        ("f.senders_15m", 15, True),
        ("f.senders_to_cp_60m", 60, True),
    ],
)
def test_payer_windows_use_payee_key_and_distinct_sender_accounts(name, minutes, including_current):
    earlier = [
        event(
            "TRANSFER",
            seconds_ago=minutes * 60,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event(
            "TRANSFER",
            seconds_ago=3,
            account_id="A-3",
            customer={**CUSTOMER, "id": "C-3"},
        ),
        event(
            "TRANSFER",
            seconds_ago=2,
            account_id="A-3",
            customer={**CUSTOMER, "id": "C-3"},
        ),
        event(
            "TRANSFER",
            seconds_ago=minutes * 60 + 1,
            account_id="A-4",
            customer={**CUSTOMER, "id": "C-4"},
        ),
        event(
            "TRANSFER",
            seconds_ago=1,
            account_id="A-5",
            customer={**CUSTOMER, "id": "C-5"},
            counterparty={**PAYEE, "account_id": "X-2"},
        ),
    ]
    current = event("TRANSFER")
    assert read([name], current, earlier) == {name: 3 if including_current else 2}
    assert read([name], current, [*earlier, event("TRANSFER", seconds_ago=8)]) == {name: 3}
    assert read([name], current) == {name: 1 if including_current else 0}
    assert read([name], event("BENEFICIARY_ADD"), earlier) == {name: None}


@pytest.mark.parametrize(
    ("name", "minutes"),
    [
        ("f.failed_25m", 25),
        ("f.failed_logins_20m", 20),
        ("f.failed_logins_30m", 30),
        ("f.failed_logins_45m", 45),
        ("f.failed_logins_60m", 60),
    ],
)
def test_failed_login_windows_are_by_customer_and_skip_successes(name, minutes):
    earlier = [
        event("LOGIN", seconds_ago=minutes * 60, device_id="OTHER-DEVICE", success=False),
        event("LOGIN", seconds_ago=minutes * 60 + 1, success=False),
        event("LOGIN", seconds_ago=2, success=True),
        event("LOGIN", seconds_ago=1, success=False, customer={**CUSTOMER, "id": "C-2"}),
    ]
    assert read([name], event("TRANSFER"), earlier) == {name: 1}
    assert read([name], event("LOGIN", success=False), earlier) == {name: 1}
    assert read([name], event("TRANSFER")) == {name: 0}
    assert read([name], event("ANALYST_VERDICT"), earlier) == {name: None}


def test_failed_login_by_device_spans_customers_and_has_its_own_window():
    name = "f.dev_fail_30m"
    earlier = [
        event(
            "LOGIN",
            seconds_ago=1_800,
            success=False,
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event("LOGIN", seconds_ago=1_801, success=False),
        event("LOGIN", seconds_ago=2, success=True),
        event("LOGIN", seconds_ago=1, device_id="OTHER-DEVICE", success=False),
    ]
    assert read([name], event("LOGIN", success=False), earlier) == {name: 1}
    assert read([name], event("TRANSFER")) == {name: 0}
    assert read([name], event("CARD_TXN"), earlier) == {name: None}


def test_big_device_transfers_filter_by_amount_device_and_time():
    name = "f.dev_big_60m"
    earlier = [
        event("TRANSFER", seconds_ago=3_600, amount=10_000),
        event("TRANSFER", seconds_ago=3_601, amount=90_000),
        event("TRANSFER", seconds_ago=4, amount=9_999),
        event("TRANSFER", seconds_ago=3, amount=90_000, device_id="OTHER-DEVICE"),
        event("MFS_CASHOUT", seconds_ago=2, amount=90_000),
        event("CARD_TXN", seconds_ago=1, amount=90_000),
    ]
    assert read([name], event("TRANSFER", amount=90_000), earlier) == {name: 1}
    assert read([name], event("TRANSFER")) == {name: 0}
    assert read([name], event("MFS_CASHOUT"), earlier) == {name: None}


def test_distinct_people_by_device_include_earlier_logins_and_transfers():
    name = "f.dev_people_60m"
    earlier = [
        event("LOGIN", seconds_ago=3_600, customer={**CUSTOMER, "id": "C-2"}),
        event(
            "TRANSFER",
            seconds_ago=2,
            account_id="A-3",
            customer={**CUSTOMER, "id": "C-3"},
        ),
        event(
            "TRANSFER",
            seconds_ago=1,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event("LOGIN", seconds_ago=3_601, customer={**CUSTOMER, "id": "C-4"}),
        event(
            "LOGIN",
            seconds_ago=3,
            customer={**CUSTOMER, "id": "C-5"},
            device_id="OTHER-DEVICE",
        ),
        event("PASSWORD_RESET", seconds_ago=4, customer={**CUSTOMER, "id": "C-6"}),
    ]
    assert read([name], event("TRANSFER"), earlier) == {name: 2}
    assert read([name], event("TRANSFER")) == {name: 0}
    assert read([name], event("CARD_TXN"), earlier) == {name: None}


def test_distinct_devices_by_customer_include_successful_and_failed_logins():
    name = "f.devices_60m"
    earlier = [
        event("LOGIN", seconds_ago=3_600, device_id="D-2", success=False),
        event("LOGIN", seconds_ago=2, device_id="D-3", success=True),
        event("LOGIN", seconds_ago=1, device_id="D-2", success=True),
        event("LOGIN", seconds_ago=3_601, device_id="D-4"),
        event("LOGIN", seconds_ago=3, device_id="D-5", customer={**CUSTOMER, "id": "C-2"}),
        event("TRANSFER", seconds_ago=4, device_id="D-6"),
    ]
    assert read([name], event("LOGIN"), earlier) == {name: 2}
    assert read([name], event("TRANSFER")) == {name: 0}
    assert read([name], event("ANALYST_VERDICT"), earlier) == {name: None}


def test_customer_cashouts_and_transfer_sums_have_distinct_event_filters():
    earlier = [
        event("TRANSFER", seconds_ago=3_600, amount=LARGE_AMOUNT),
        event("TRANSFER", seconds_ago=3_601, amount=900),
        event("TRANSFER", seconds_ago=20, amount=9),
        event(
            "TRANSFER",
            seconds_ago=1,
            amount=900,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event("LOGIN", seconds_ago=21),
        event("MFS_CASHOUT", seconds_ago=3_600, amount=900),
        event("MFS_CASHOUT", seconds_ago=3_601, amount=900),
        event(
            "MFS_CASHOUT",
            seconds_ago=2,
            amount=900,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event("CARD_TXN", seconds_ago=3, amount=900),
    ]
    expected = {"f.cash_count_60m": 1, "f.cust_amt_60m": 9_007_199_254_741_004}
    assert read(expected, event("MFS_CASHOUT"), earlier) == expected
    assert read(expected, event("TRANSFER"), earlier) == expected
    assert read(expected, event("MFS_CASHOUT")) == {
        "f.cash_count_60m": 0,
        "f.cust_amt_60m": 0,
    }
    assert read(expected, event("ANALYST_VERDICT"), earlier) == {
        "f.cash_count_60m": None,
        "f.cust_amt_60m": None,
    }


def test_latest_features_read_the_appropriate_earlier_row_and_floor_elapsed_minutes():
    earlier = [
        event("TRANSFER", seconds_ago=751, memo="older"),
        event("TRANSFER", seconds_ago=700, memo=""),
        event("MFS_CASHOUT", seconds_ago=430),
        event("CARD_TXN", seconds_ago=193),
        event("BILL_PAY", seconds_ago=61),
        event("SALARY_CREDIT", seconds_ago=30),
        event(
            "TRANSFER",
            seconds_ago=16,
            account_id="A-2",
            customer={**CUSTOMER, "id": "C-2"},
            memo="other",
        ),
        event("DEVICE_CHANGE", seconds_ago=580, new_device_id="D-2"),
        event("DEVICE_CHANGE", seconds_ago=490, new_device_id="D-3"),
        event(
            "DEVICE_CHANGE",
            seconds_ago=4,
            new_device_id="D-4",
            customer={**CUSTOMER, "id": "C-2"},
        ),
        event("LOGIN", seconds_ago=3_839, success=False),
        event("LOGIN", seconds_ago=3_719, success=True),
        event("LOGIN", seconds_ago=1, success=False, customer={**CUSTOMER, "id": "C-2"}),
        event("LOGIN", seconds_ago=2, success=True, customer={**CUSTOMER, "id": "C-2"}),
        event("PASSWORD_RESET", seconds_ago=729, method="SMS_OTP"),
        event("PASSWORD_RESET", seconds_ago=179, method="CALL_CENTER"),
        event("SIM_SWAP", seconds_ago=11_999),
    ]
    expected = {
        "f.last_memo": "",
        "f.last_out_memo": None,
        "f.last_reset_method": "CALL_CENTER",
        "f.mins_since_device_change": 8,
        "f.mins_since_fail": 63,
        "f.mins_since_login": 61,
        "f.mins_since_out": 1,
        "f.mins_since_reset": 2,
        "f.mins_since_sim_swap": 199,
        "f.new_device": "D-3",
    }
    assert read(expected, event("TRANSFER"), earlier) == expected
    assert read(expected, event("TRANSFER")) == {name: None for name in expected}
    assert read(expected, event("ANALYST_VERDICT"), earlier) == {name: None for name in expected}


def test_latest_memo_never_falls_back_from_a_null_value():
    earlier = [
        event("TRANSFER", seconds_ago=90, memo="older"),
        event("TRANSFER", seconds_ago=1, memo=None),
    ]
    expected = {"f.last_memo": None, "f.last_out_memo": None}
    assert read(expected, event("TRANSFER", memo="current"), earlier) == expected
