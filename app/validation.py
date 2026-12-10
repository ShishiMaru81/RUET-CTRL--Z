"""Validate an event's JSON shape before it enters session processing."""

import json
import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any, NoReturn

from .protocol import MAX_INPUT_INTEGER_DIGITS


class RequestError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


Validator = Callable[[Any], Any]
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TIMESTAMP = re.compile(rf"{_DATE.pattern}T[0-9]{{2}}:[0-9]{{2}}:[0-9]{{2}}\+06:00")


def _expect_type(value: Any, expected: type) -> Any:
    if type(value) is not expected:
        raise RequestError("INVALID_FIELD")
    return value


def _text(value: Any) -> str:
    _expect_type(value, str)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise RequestError("INVALID_FIELD") from None
    return value


def _integer(value: Any) -> int:
    return _expect_type(value, int)


def _boolean(value: Any) -> bool:
    return _expect_type(value, bool)


def _nonnegative(value: Any) -> int:
    number = _integer(value)
    if number < 0:
        raise RequestError("INVALID_FIELD")
    return number


def _positive(value: Any) -> int:
    number = _integer(value)
    if number <= 0:
        raise RequestError("INVALID_FIELD")
    return number


def _one_of(*options: str) -> Validator:
    choices = frozenset(options)

    def read(value: Any) -> str:
        text = _text(value)
        if text not in choices:
            raise RequestError("INVALID_FIELD")
        return text

    return read


def _date(value: Any) -> str:
    text = _text(value)
    if not _DATE.fullmatch(text):
        raise RequestError("INVALID_FIELD")
    try:
        date.fromisoformat(text)
    except ValueError:
        raise RequestError("INVALID_FIELD") from None
    return text


def _timestamp(value: Any) -> str:
    text = _text(value)
    if not _TIMESTAMP.fullmatch(text):
        raise RequestError("INVALID_FIELD")
    try:
        datetime.fromisoformat(text)
    except ValueError:
        raise RequestError("INVALID_FIELD") from None
    return text


def _record(
    value: Any,
    fields: dict[str, Validator],
    nullable: tuple[str, ...] = (),
) -> dict[str, Any]:
    _expect_type(value, dict)
    result = {}
    for name, validate in fields.items():
        if name not in value or (value[name] is None and name not in nullable):
            raise RequestError("MISSING_FIELD")
        field = value[name]
        result[name] = None if field is None else validate(field)
    return result


def _object(*, nullable: tuple[str, ...] = (), **fields: Validator) -> Validator:
    def read(value: Any) -> dict[str, Any]:
        return _record(value, fields, nullable)

    return read


def _array_of(validate: Validator, *, unique_by: tuple[str, ...]) -> Validator:
    def read(value: Any) -> list:
        _expect_type(value, list)
        items = [validate(item) for item in value]
        for name in unique_by:
            if len({item[name] for item in items}) != len(items):
                raise RequestError("INVALID_FIELD")
        return items

    return read


_CUSTOMER = _object(
    id=_text,
    segment=_one_of("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
    age_band=_one_of("18-25", "26-35", "36-45", "46-59", "60+"),
    account_age_days=_nonnegative,
    last_active_days=_nonnegative,
    avg_monthly_out=_nonnegative,
    home_geo=_text,
)
_PARTY_FIELDS = {"account_id": _text, "bank": _text, "name": _text}
_MONEY_FIELDS = {"customer": _CUSTOMER, "account_id": _text, "amount": _positive}
_RULE = _object(id=_text, priority=_integer, enabled=_boolean, text=_text)
_RULESET = _object(
    version=_text,
    default=_object(
        decision=_one_of("APPROVE", "HOLD", "DECLINE"),
        reason=_one_of(
            "ACCOUNT_TAKEOVER",
            "MULE_ACTIVITY",
            "SOCIAL_ENGINEERING_SCAM",
            "CARD_TESTING",
            "DORMANT_REACTIVATION",
            "NONE",
        ),
    ),
    rules=_array_of(_RULE, unique_by=("id",)),
)
_CONFIG = _object(
    night_start=_timestamp,
    night_end=_timestamp,
    hold_capacity_per_hour=_nonnegative,
    gap_timeout_ms=_positive,
    accounts=_array_of(
        _object(account_id=_text, customer_id=_text, balance=_nonnegative),
        unique_by=("account_id", "customer_id"),
    ),
    rules=_RULESET,
)
_ENVELOPE = {
    "session_id": _text,
    "seq": _positive,
    "type": _text,
    "ts": _timestamp,
    "received_at": _timestamp,
}
_MEMO_TYPES = {"TRANSFER", "MFS_CASHOUT"}
_EVENT_FIELDS = {
    "ANALYST_VERDICT": {"ref_seq": _positive, "verdict": _one_of("FRAUD", "LEGIT")},
    "BENEFICIARY_ADD": {"customer": _CUSTOMER, "beneficiary": _object(**_PARTY_FIELDS)},
    "BILL_PAY": {**_MONEY_FIELDS, "biller_category": _text},
    "CARD_TXN": {
        **_MONEY_FIELDS,
        "card_id": _text,
        "merchant": _object(id=_text, category=_text, country=_text),
        "entry_mode": _one_of("ONLINE", "POS"),
    },
    "DEVICE_CHANGE": {
        "customer": _CUSTOMER,
        "old_device_id": _text,
        "new_device_id": _text,
    },
    "LOGIN": {
        "customer": _CUSTOMER,
        "device_id": _text,
        "geo": _text,
        "success": _boolean,
    },
    "MFS_CASHOUT": {**_MONEY_FIELDS, "agent_id": _text, "geo": _text},
    "PASSWORD_RESET": {"customer": _CUSTOMER, "device_id": _text, "method": _text},
    "REMITTANCE_IN": {**_MONEY_FIELDS, "source_country": _text},
    "RULES_UPDATE": {"rules": _RULESET},
    "SALARY_CREDIT": {**_MONEY_FIELDS, "source": _text},
    "SESSION_END": {},
    "SESSION_START": {"config": _CONFIG},
    "SIM_SWAP": {"customer": _CUSTOMER},
    "TRANSFER": {
        **_MONEY_FIELDS,
        "rail": _one_of("NPSB", "BEFTN", "RTGS", "INTERNAL"),
        "device_id": _text,
        "geo": _text,
        "counterparty": _object(**_PARTY_FIELDS, first_seen=_date, nullable=("first_seen",)),
    },
}


def _reject_constant(text: str) -> NoReturn:
    raise ValueError(f"Invalid JSON constant: {text}")


def _parse_integer(text: str) -> int:
    if len(text.removeprefix("-")) > MAX_INPUT_INTEGER_DIGITS:
        raise RequestError("INVALID_FIELD")
    return int(text)


def parse_event(body: bytes) -> dict[str, Any]:
    """Return the recognized payload with exact types and normalized optional memo."""
    try:
        raw = json.loads(body.decode("utf-8"), parse_constant=_reject_constant, parse_int=_parse_integer)
    except RequestError:
        raise
    except (ValueError, RecursionError):
        raise RequestError("MALFORMED_JSON") from None
    if not isinstance(raw, dict):
        raise RequestError("MALFORMED_JSON")

    event = _record(raw, _ENVELOPE)
    kind = event["type"]
    if kind not in _EVENT_FIELDS:
        raise RequestError("UNKNOWN_TYPE")
    if (event["seq"] == 1) != (kind == "SESSION_START") or event["received_at"] < event["ts"]:
        raise RequestError("INVALID_FIELD")
    event.update(_record(raw, _EVENT_FIELDS[kind]))
    if kind in _MEMO_TYPES:
        memo = raw.get("memo")
        event["memo"] = None if memo is None else _text(memo)
    return event
