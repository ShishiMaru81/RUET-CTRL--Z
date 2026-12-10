"""Event fields and derived facts from the Rule Language keyword table."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol

from .protocol import MONEY_OUT


Event = dict[str, Any]
Fact = str | int | bool | None

_MONEY_OUT_TYPES = tuple(sorted(MONEY_OUT))
_ACCOUNT = "account_id"
_CUSTOMER = "customer.id"
_CARD = "card_id"
_DEVICE = "device_id"
_PAYEE = "counterparty.account_id"
_BENEFICIARY = "beneficiary.account_id"

_TRANSFERS = ("TRANSFER",)
_CASHOUTS = ("MFS_CASHOUT",)
_CARDS = ("CARD_TXN",)
_LOGINS = ("LOGIN",)
_RESETS = ("PASSWORD_RESET",)
_DEVICE_CHANGES = ("DEVICE_CHANGE",)
_TRANSFERS_OR_CASHOUTS = ("TRANSFER", "MFS_CASHOUT")
_TRANSFERS_OR_LOGINS = ("TRANSFER", "LOGIN")

EVENT_FIELD_NAMES = frozenset(
    {
        "event.type",
        "event.amount",
        "event.account_id",
        "event.customer.id",
        "event.customer.segment",
        "event.customer.age_band",
        "event.customer.account_age_days",
        "event.customer.last_active_days",
        "event.customer.avg_monthly_out",
        "event.customer.home_geo",
        "event.geo",
        "event.device_id",
        "event.rail",
        "event.memo",
        "event.counterparty.account_id",
        "event.counterparty.bank",
        "event.counterparty.name",
        "event.counterparty.first_seen",
        "event.agent_id",
        "event.card_id",
        "event.merchant.id",
        "event.merchant.category",
        "event.merchant.country",
        "event.entry_mode",
        "event.biller_category",
        "event.source",
        "event.source_country",
        "event.success",
        "event.old_device_id",
        "event.new_device_id",
        "event.method",
        "event.beneficiary.account_id",
        "event.beneficiary.bank",
        "event.beneficiary.name",
        "event.ref_seq",
        "event.verdict",
    }
)
_MONEY_OUT_FACTS = frozenset({"account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg"})
_TRANSFER_FACTS = frozenset(
    {
        "counterparty.is_new",
        "counterparty.first_seen_days",
        "counterparty.confirmed_fraud",
        "counterparty.mins_since_beneficiary_add",
    }
)


class History(Protocol):
    """Previously processed events, scoped to one night and ordered by descending sequence."""

    async def prior(
        self,
        key: str,
        value: str,
        event_types: tuple[str, ...],
        start_ts: int | None = None,
        *,
        latest_only: bool = False,
    ) -> list[Event]: ...

    async def is_confirmed_fraud(self, payee: str) -> bool: ...


def _field(event: Event, path: str) -> Fact:
    value: Any = event
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _amounts(events: Iterable[Event]) -> Iterator[int]:
    for event in events:
        amount = event.get("amount")
        if type(amount) is int:
            yield amount


def _sum_amounts(events: list[Event]) -> int:
    return sum(_amounts(events))


def _max_amount(events: list[Event]) -> int | None:
    return max(_amounts(events), default=None)


def _count_distinct(path: str) -> Callable[[list[Event]], int]:
    def count(events: list[Event]) -> int:
        values = set()
        for event in events:
            value = _field(event, path)
            if value is not None:
                values.add((type(value), value))
        return len(values)

    return count


def _failed_login(event: Event) -> bool:
    return event.get("success") is False


def _successful_login(event: Event) -> bool:
    return event.get("success") is True


def _small_amount(event: Event) -> bool:
    amount = event.get("amount")
    return type(amount) is int and amount <= 100


def _big_amount(event: Event) -> bool:
    amount = event.get("amount")
    return type(amount) is int and amount >= 10_000


def _new_payee(event: Event) -> bool:
    return _field(event, "counterparty.first_seen") is None


@dataclass(frozen=True)
class _Window:
    key: str
    event_types: tuple[str, ...]
    minutes: int
    aggregate: Callable[[list[Event]], Fact] = len
    include_current: bool = False
    where: Callable[[Event], bool] | None = None


@dataclass(frozen=True)
class _Latest:
    key: str
    event_types: tuple[str, ...]
    field: str | None = None
    where: Callable[[Event], bool] | None = None


_COUNT_SENDERS = _count_distinct(_ACCOUNT)

_WINDOWS = {
    "f.agents_90m": _Window(_ACCOUNT, _CASHOUTS, 90, _count_distinct("agent_id"), include_current=True),
    "f.bills_20m": _Window(_ACCOUNT, ("BILL_PAY",), 20),
    "f.card_30m": _Window(_CARD, _CARDS, 30),
    "f.card_cnt_5m": _Window(_CARD, _CARDS, 5),
    "f.card_count_10m": _Window(_CARD, _CARDS, 10),
    "f.card_max_120m": _Window(_CARD, _CARDS, 120, _max_amount, include_current=True),
    "f.card_max_30m": _Window(_CARD, _CARDS, 30, _max_amount),
    "f.card_txn_15m": _Window(_CARD, _CARDS, 15),
    "f.cash_count_60m": _Window(_CUSTOMER, _CASHOUTS, 60),
    "f.cash_max_45m": _Window(_ACCOUNT, _CASHOUTS, 45, _max_amount),
    "f.cashouts_10m": _Window(_ACCOUNT, _CASHOUTS, 10),
    "f.cp_senders_30m": _Window(_PAYEE, _TRANSFERS, 30, _COUNT_SENDERS, include_current=True),
    "f.cust_amt_60m": _Window(_CUSTOMER, _TRANSFERS_OR_LOGINS, 60, _sum_amounts),
    "f.dev_big_60m": _Window(_DEVICE, _TRANSFERS_OR_CASHOUTS, 60, where=_big_amount),
    "f.dev_fail_30m": _Window(_DEVICE, _LOGINS, 30, where=_failed_login),
    "f.dev_people_60m": _Window(_DEVICE, _TRANSFERS_OR_LOGINS, 60, _count_distinct(_CUSTOMER)),
    "f.devices_60m": _Window(_CUSTOMER, _LOGINS, 60, _count_distinct(_DEVICE)),
    "f.failed_25m": _Window(_CUSTOMER, _LOGINS, 25, where=_failed_login),
    **{
        f"f.failed_logins_{minutes}m": _Window(_CUSTOMER, _LOGINS, minutes, where=_failed_login)
        for minutes in (20, 30, 45, 60)
    },
    "f.out_cnt_60m": _Window(_ACCOUNT, _MONEY_OUT_TYPES, 60),
    **{
        f"f.out_count_{minutes}m": _Window(_ACCOUNT, _MONEY_OUT_TYPES, minutes) for minutes in (10, 15, 20, 25, 30)
    },
    "f.out_new_sum_90m": _Window(_ACCOUNT, _TRANSFERS, 90, _sum_amounts, where=_new_payee),
    "f.out_sum_30m_inc": _Window(_ACCOUNT, _MONEY_OUT_TYPES, 30, _sum_amounts, include_current=True),
    **{
        f"f.out_sum_{minutes}m": _Window(_ACCOUNT, _MONEY_OUT_TYPES, minutes, _sum_amounts)
        for minutes in (15, 30, 60, 90)
    },
    "f.payers_60m": _Window(_PAYEE, _TRANSFERS, 60, _COUNT_SENDERS),
    "f.senders_15m": _Window(_PAYEE, _TRANSFERS, 15, _COUNT_SENDERS, include_current=True),
    "f.senders_to_cp_60m": _Window(_PAYEE, _TRANSFERS, 60, _COUNT_SENDERS, include_current=True),
    "f.small_card_10m": _Window(_CARD, _CARDS, 10, where=_small_amount),
    "f.tr_max_60m": _Window(_ACCOUNT, _TRANSFERS, 60, _max_amount),
}
_LATEST = {
    "f.last_memo": _Latest(_ACCOUNT, _TRANSFERS, "memo"),
    "f.last_out_memo": _Latest(_ACCOUNT, _TRANSFERS_OR_CASHOUTS, "memo"),
    "f.last_reset_method": _Latest(_CUSTOMER, _RESETS, "method"),
    "f.mins_since_device_change": _Latest(_CUSTOMER, _DEVICE_CHANGES),
    "f.mins_since_fail": _Latest(_CUSTOMER, _LOGINS, where=_failed_login),
    "f.mins_since_login": _Latest(_CUSTOMER, _LOGINS, where=_successful_login),
    "f.mins_since_out": _Latest(_ACCOUNT, _MONEY_OUT_TYPES),
    "f.mins_since_reset": _Latest(_CUSTOMER, _RESETS),
    "f.mins_since_sim_swap": _Latest(_CUSTOMER, ("SIM_SWAP",)),
    "f.new_device": _Latest(_CUSTOMER, _DEVICE_CHANGES, "new_device_id"),
}

DERIVED_FACT_NAMES = _MONEY_OUT_FACTS.union(_TRANSFER_FACTS, _WINDOWS, _LATEST)
_FACT_NAMES = EVENT_FIELD_NAMES | DERIVED_FACT_NAMES


class _FactReader:
    def __init__(self, event: Event, balance: int, history: History) -> None:
        self.event = event
        self.event_type = event["type"]
        self.local_time = datetime.fromisoformat(event["ts"])
        self.ts = int(self.local_time.timestamp())
        self.balance = balance
        self.history = history
        self._cache: dict[tuple[str, str, tuple[str, ...], int | None, bool], list[Event]] = {}

    async def read(self, name: str) -> Fact:
        if name in EVENT_FIELD_NAMES:
            return _field(self.event, name.removeprefix("event."))
        if name in _WINDOWS:
            return await self._window(_WINDOWS[name])
        if name in _LATEST:
            return await self._latest(_LATEST[name])
        if name in _MONEY_OUT_FACTS:
            return self._money_fact(name) if self.event_type in MONEY_OUT else None
        if self.event_type == "TRANSFER":
            return await self._transfer_fact(name)
        return None

    async def _prior(
        self,
        key: str,
        value: str,
        event_types: tuple[str, ...],
        start_ts: int | None = None,
        *,
        latest_only: bool = False,
    ) -> list[Event]:
        query = (key, value, event_types, start_ts, latest_only)
        if query not in self._cache:
            self._cache[query] = await self.history.prior(
                key, value, event_types, start_ts, latest_only=latest_only
            )
        return self._cache[query]

    async def _window(self, feature: _Window) -> Fact:
        value = _field(self.event, feature.key)
        if not isinstance(value, str):
            return None
        start_ts = self.ts - 60 * feature.minutes
        events = await self._prior(feature.key, value, feature.event_types, start_ts)
        if feature.include_current and self.event_type in feature.event_types:
            events = [*events, self.event]
        if feature.where is not None:
            events = [event for event in events if feature.where(event)]
        return feature.aggregate(events)

    async def _latest(self, feature: _Latest) -> Fact:
        value = _field(self.event, feature.key)
        if not isinstance(value, str):
            return None
        events = await self._prior(feature.key, value, feature.event_types, latest_only=feature.where is None)
        match = next(
            (event for event in events if feature.where is None or feature.where(event)),
            None,
        )
        if match is None:
            return None
        if feature.field is not None:
            return _field(match, feature.field)
        return self._elapsed_minutes(match)

    def _elapsed_minutes(self, earlier: Event) -> int:
        earlier_ts = int(datetime.fromisoformat(earlier["ts"]).timestamp())
        return (self.ts - earlier_ts) // 60

    def _money_fact(self, name: str) -> Fact:
        if name == "account.balance":
            return self.balance
        if name == "txn.hour":
            return self.local_time.hour
        if name == "txn.geo_is_home":
            geo = self.event.get("geo")
            return None if geo is None else geo == _field(self.event, "customer.home_geo")
        return self.event["amount"] * 100 // max(1, self.event["customer"]["avg_monthly_out"])

    async def _transfer_fact(self, name: str) -> Fact:
        if name == "counterparty.is_new":
            return _new_payee(self.event)
        if name == "counterparty.first_seen_days":
            first_seen = _field(self.event, "counterparty.first_seen")
            return (
                (self.local_time.date() - date.fromisoformat(first_seen)).days
                if isinstance(first_seen, str)
                else None
            )
        payee = _field(self.event, _PAYEE)
        if not isinstance(payee, str):
            return None
        if name == "counterparty.confirmed_fraud":
            return await self.history.is_confirmed_fraud(payee)

        customer = _field(self.event, _CUSTOMER)
        if not isinstance(customer, str):
            return None
        additions = await self._prior(_BENEFICIARY, payee, ("BENEFICIARY_ADD",))
        last_add = next((event for event in additions if _field(event, _CUSTOMER) == customer), None)
        return None if last_add is None else self._elapsed_minutes(last_add)


async def compute_facts(names: Iterable[str], event: Event, balance: int, history: History) -> dict[str, Fact]:
    """Read requested published facts for a normalized event, including None for missing values."""
    reader = _FactReader(event, balance, history)
    return {name: await reader.read(name) for name in dict.fromkeys(names) if name in _FACT_NAMES}
