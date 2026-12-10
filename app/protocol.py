from dataclasses import dataclass
import json
import sys
from typing import Any


MONEY_IN = frozenset(("SALARY_CREDIT", "REMITTANCE_IN"))
MONEY_OUT = frozenset(("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"))
MONEY_EVENTS = MONEY_IN | MONEY_OUT
MAX_INPUT_INTEGER_DIGITS = sys.int_info.default_max_str_digits


def allow_ledger_integer_growth() -> None:
    # Input integers keep their original digit limit. Ledger totals and rolling sums can
    # grow by up to the number of digits in the sequence limit, plus percentage scaling.
    working_limit = 2 * MAX_INPUT_INTEGER_DIGITS + 16
    if 0 < sys.get_int_max_str_digits() < working_limit:
        sys.set_int_max_str_digits(working_limit)


def json_text(value: Any, *, canonical: bool = False) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=canonical)


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    body: str

    @classmethod
    def json(cls, status: int, body: dict) -> "Reply":
        return cls(status, json_text(body))

    @classmethod
    def error(cls, status: int, code: str) -> "Reply":
        return cls.json(status, {"error": code})


ACK = Reply.json(200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []})
