import copy
import json

import pytest

from app.validation import RequestError, parse_event


TIME = "2026-12-10T22:00:00+06:00"
CUSTOMER = {
    "id": "customer 17",
    "segment": "GENERAL",
    "age_band": "18-25",
    "account_age_days": 0,
    "last_active_days": 0,
    "avg_monthly_out": 0,
    "home_geo": "Khulna",
}
PARTY = {"account_id": "counterparty", "bank": "A bank", "name": "Payee"}
MONEY = {"customer": CUSTOMER, "account_id": "account 17", "amount": 7}
RULES = {
    "version": "test version",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [{"id": "rule 1", "priority": -2, "enabled": False, "text": " "}],
}
CONFIG = {
    "night_start": TIME,
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 0,
    "gap_timeout_ms": 1500,
    "accounts": [{"account_id": "account 17", "customer_id": "customer 17", "balance": 0}],
    "rules": RULES,
}


def event(kind, **fields):
    return {
        "type": kind,
        "session_id": "test session",
        "seq": 1 if kind == "SESSION_START" else 2,
        "ts": TIME,
        "received_at": TIME,
        **fields,
    }


def transfer():
    return event(
        "TRANSFER",
        **MONEY,
        rail="NPSB",
        device_id="phone",
        geo="Dhaka",
        counterparty={**PARTY, "first_seen": None},
        memo=None,
    )


def parse(payload):
    return parse_event(json.dumps(payload).encode("utf-8"))


@pytest.mark.parametrize(
    "payload",
    [
        event("ANALYST_VERDICT", ref_seq=14, verdict="FRAUD"),
        event("BENEFICIARY_ADD", customer=CUSTOMER, beneficiary=PARTY),
        event("BILL_PAY", **MONEY, biller_category="WATER"),
        event(
            "CARD_TXN",
            **MONEY,
            card_id="card",
            entry_mode="ONLINE",
            merchant={"id": "merchant", "category": "FUEL", "country": "BD"},
        ),
        event("DEVICE_CHANGE", customer=CUSTOMER, old_device_id="old", new_device_id="new"),
        event("LOGIN", customer=CUSTOMER, device_id="phone", geo="Dhaka", success=False),
        event("MFS_CASHOUT", **MONEY, agent_id="agent", geo="Dhaka", memo="ঋণ"),
        event("PASSWORD_RESET", customer=CUSTOMER, device_id="phone", method="BY_MAIL"),
        event("REMITTANCE_IN", **MONEY, source_country="Japan"),
        event("RULES_UPDATE", rules=RULES),
        event("SALARY_CREDIT", **MONEY, source="Employer"),
        event("SESSION_END"),
        event("SESSION_START", config=CONFIG),
        event("SIM_SWAP", customer=CUSTOMER),
        transfer(),
    ],
    ids=lambda payload: payload["type"],
)
def test_accepts_each_event_shape_with_original_types(payload):
    assert parse(payload) == payload


def test_strips_extensions_and_normalizes_only_absent_memo():
    payload = copy.deepcopy(transfer())
    payload.pop("memo")
    payload["extra"] = {"do not read": [1, 2, 3]}
    payload["customer"]["extra"] = True
    payload["counterparty"]["extra"] = "unchanged"
    assert parse(payload) == transfer()
    payload["memo"] = "   "
    assert parse(payload)["memo"] == "   "


def test_strips_extensions_from_rules_and_configuration():
    config = copy.deepcopy(CONFIG)
    config["extra"] = None
    config["accounts"][0]["extra"] = "branch"
    config["rules"]["extra"] = []
    config["rules"]["default"]["extra"] = False
    config["rules"]["rules"][0]["extra"] = 42
    assert parse(event("SESSION_START", config=config))["config"] == CONFIG


@pytest.mark.parametrize(
    "body",
    [
        b"{",
        b"[]",
        b"null",
        b'"object"',
        b"\xff",
        b'{"extra":NaN}',
        b'{"extra":Infinity}',
        b"[" * 2000 + b"]" * 2000,
    ],
)
def test_malformed_json_does_not_leak_json_decoder_errors(body):
    with pytest.raises(RequestError) as error:
        parse_event(body)
    assert error.value.code == "MALFORMED_JSON"


@pytest.mark.parametrize(
    "path",
    [
        ("type",),
        ("session_id",),
        ("seq",),
        ("ts",),
        ("received_at",),
        ("customer",),
        ("customer", "id"),
        ("customer", "account_age_days"),
        ("account_id",),
        ("amount",),
        ("geo",),
        ("rail",),
        ("counterparty",),
        ("counterparty", "first_seen"),
    ],
)
def test_absent_required_field_is_missing_even_when_it_allows_null(path):
    payload = copy.deepcopy(transfer())
    parent = payload if len(path) == 1 else payload[path[0]]
    del parent[path[-1]]
    with pytest.raises(RequestError) as error:
        parse(payload)
    assert error.value.code == "MISSING_FIELD"


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("type", None, "MISSING_FIELD"),
        ("type", 2, "INVALID_FIELD"),
        ("type", "FUTURE_EVENT", "UNKNOWN_TYPE"),
        ("seq", 0, "INVALID_FIELD"),
        ("seq", 1, "INVALID_FIELD"),
        ("seq", 2.0, "INVALID_FIELD"),
        ("seq", True, "INVALID_FIELD"),
        ("session_id", "\ud800", "INVALID_FIELD"),
        ("ts", "2026-12-10T22:00:00Z", "INVALID_FIELD"),
        ("ts", "2026-12-10T22:00:00.0+06:00", "INVALID_FIELD"),
        ("ts", "2026-02-30T22:00:00+06:00", "INVALID_FIELD"),
        ("received_at", "2026-12-10T21:59:59+06:00", "INVALID_FIELD"),
        ("amount", None, "MISSING_FIELD"),
        ("amount", 0, "INVALID_FIELD"),
        ("amount", True, "INVALID_FIELD"),
        ("amount", 7.0, "INVALID_FIELD"),
        ("amount", "7", "INVALID_FIELD"),
        ("rail", "npsb", "INVALID_FIELD"),
        ("memo", {}, "INVALID_FIELD"),
        ("customer", [], "INVALID_FIELD"),
        ("customer", {**CUSTOMER, "segment": "UNKNOWN"}, "INVALID_FIELD"),
        ("customer", {**CUSTOMER, "age_band": "17-21"}, "INVALID_FIELD"),
        ("customer", {**CUSTOMER, "avg_monthly_out": -1}, "INVALID_FIELD"),
        ("customer", {**CUSTOMER, "last_active_days": None}, "MISSING_FIELD"),
    ],
)
def test_field_error_codes(field, value, code):
    payload = transfer()
    payload[field] = value
    with pytest.raises(RequestError) as error:
        parse(payload)
    assert error.value.code == code


@pytest.mark.parametrize("bad_date", [False, "2026-2-05", "2026-02-29", "2026-02-05T00:00:00"])
def test_first_seen_requires_a_calendar_date_or_null(bad_date):
    payload = transfer()
    payload["counterparty"]["first_seen"] = bad_date
    with pytest.raises(RequestError) as error:
        parse(payload)
    assert error.value.code == "INVALID_FIELD"


def test_calendar_date_is_preserved():
    payload = transfer()
    payload["counterparty"]["first_seen"] = "2024-02-29"
    assert parse(payload)["counterparty"]["first_seen"] == "2024-02-29"


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (event("SESSION_START", seq=2, config=CONFIG), "INVALID_FIELD"),
        (
            event("SESSION_START", config={**CONFIG, "gap_timeout_ms": 0}),
            "INVALID_FIELD",
        ),
        (
            event("SESSION_START", config={**CONFIG, "hold_capacity_per_hour": -1}),
            "INVALID_FIELD",
        ),
        (
            event(
                "SESSION_START",
                config={**CONFIG, "accounts": [CONFIG["accounts"][0]] * 2},
            ),
            "INVALID_FIELD",
        ),
        (event("RULES_UPDATE", rules={**RULES, "rules": [None]}), "INVALID_FIELD"),
        (
            event("RULES_UPDATE", rules={**RULES, "rules": [RULES["rules"][0]] * 2}),
            "INVALID_FIELD",
        ),
        (
            event("RULES_UPDATE", rules={**RULES, "default": {"decision": "APPROVE"}}),
            "MISSING_FIELD",
        ),
        (
            event(
                "RULES_UPDATE",
                rules={**RULES, "default": {"decision": "ACK", "reason": "NONE"}},
            ),
            "INVALID_FIELD",
        ),
        (
            event("LOGIN", customer=CUSTOMER, device_id="phone", geo="Dhaka", success=0),
            "INVALID_FIELD",
        ),
        (event("ANALYST_VERDICT", ref_seq=0, verdict="LEGIT"), "INVALID_FIELD"),
    ],
)
def test_configuration_rules_and_other_event_specific_constraints(payload, code):
    with pytest.raises(RequestError) as error:
        parse(payload)
    assert error.value.code == code
