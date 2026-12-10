import pytest

from app.database import Database, Progress
from app.features import compute_facts
from app.protocol import ACK, MONEY_EVENTS, Reply, json_text
from app.validation import parse_event

from .support import event, person, start, transfer


pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def database(anyio_backend):
    db = await Database.open(":memory:")
    try:
        yield db
    finally:
        await db.close()


def normalized(payload):
    parsed = parse_event(json_text(payload).encode("utf-8"))
    return parsed, json_text(parsed, canonical=True)


async def seed(db, session, *earlier, declines=()):
    first = start(session=session, opening=100_000)
    first["config"]["accounts"].extend(
        [
            {"account_id": "A-3", "customer_id": "C-3", "balance": 100_000},
            {"account_id": "A-4", "customer_id": "C-4", "balance": 100_000},
        ]
    )
    async with db.session(session, write=True) as store:
        for raw in (first, *earlier):
            payload, canonical = normalized(raw)
            progress = await store.inspect(payload, canonical)
            assert isinstance(progress, Progress)
            if payload["type"] == "SESSION_START":
                await store.start(payload["config"])
            reply = ACK
            if payload["type"] in MONEY_EVENTS:
                decision = "DECLINE" if payload["seq"] in declines else "APPROVE"
                reply = Reply.json(200, {"decision": decision})
            await store.record(payload, canonical, reply, progress.last_seq)


async def read(db, current, expected):
    payload, canonical = normalized(current)
    async with db.session(payload["session_id"]) as store:
        progress = await store.inspect(payload, canonical)
        assert isinstance(progress, Progress)
        actual = await compute_facts(expected, payload, 100_000, store)
    assert actual == expected


def card(seq, second, card_id, *, account="A-1", session="primary"):
    return event(
        seq,
        "CARD_TXN",
        second=second,
        session=session,
        account_id=account,
        customer=person(account.replace("A-", "C-")),
        card_id=card_id,
        amount=1,
        merchant={"id": "M-1", "country": "BD", "category": "GROCERY"},
        entry_mode="ONLINE",
    )


def beneficiary_add(seq, second, customer_id, payee_id, *, session="primary"):
    return event(
        seq,
        "BENEFICIARY_ADD",
        second=second,
        session=session,
        customer=person(customer_id),
        beneficiary={"account_id": payee_id, "bank": "Example Bank", "name": "Saved payee"},
    )


async def test_sqlite_card_history_shares_the_card_across_accounts_inside_the_night(database):
    await seed(
        database,
        "primary",
        card(2, 299, "CARD-1"),
        card(3, 300, "CARD-1", account="A-2"),
        card(4, 899, "CARD-2"),
    )
    await seed(database, "other", card(2, 898, "CARD-1", session="other"))

    current = card(5, 900, "CARD-1") | {"device_id": "D-1"}
    await read(
        database,
        current,
        {
            "f.card_count_10m": 1,
            "f.out_count_10m": 1,
            "f.dev_big_60m": None,
            "event.device_id": None,
        },
    )


async def test_sqlite_device_and_payee_history_include_a_decline_from_another_account(database):
    await seed(
        database,
        "primary",
        transfer(2, 50_000, second=399, sender="A-3", session="primary"),
        transfer(3, 10_000, second=400, sender="A-2", session="primary"),
        transfer(4, 9_999, second=3_450, receiver="X-2", session="primary"),
        transfer(5, 10_001, second=3_451, sender="A-4", session="primary") | {"device_id": "D-2"},
        declines=(3,),
    )
    await seed(
        database,
        "other",
        transfer(2, 10_001, second=3_452, sender="A-3", session="other"),
    )
    await read(
        database,
        transfer(6, 20_000, second=4_000, session="primary"),
        {
            "f.dev_big_60m": 1,
            "f.dev_people_60m": 2,
            "f.payers_60m": 2,
            "f.senders_to_cp_60m": 3,
            "f.card_count_10m": None,
        },
    )


async def test_sqlite_beneficiary_history_uses_the_latest_match_for_customer_and_payee(database):
    await seed(
        database,
        "primary",
        beneficiary_add(2, 319, "C-1", "X-1"),
        beneficiary_add(3, 500, "C-1", "X-1"),
        beneficiary_add(4, 664, "C-1", "X-2"),
        beneficiary_add(5, 690, "C-2", "X-1"),
    )
    await seed(
        database,
        "other",
        beneficiary_add(2, 680, "C-1", "X-1", session="other"),
    )
    await read(
        database,
        transfer(6, 10, second=700, session="primary"),
        {"counterparty.mins_since_beneficiary_add": 3},
    )
    await read(
        database,
        transfer(6, 10, second=700, sender="A-2", receiver="X-2", session="primary"),
        {"counterparty.mins_since_beneficiary_add": None},
    )
