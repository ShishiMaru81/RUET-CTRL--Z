from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import httpx


START = datetime.fromisoformat("2026-12-10T22:00:00+06:00")
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def person(customer_id: str = "C-1") -> dict:
    return {
        "id": customer_id,
        "segment": "GENERAL",
        "age_band": "26-35",
        "account_age_days": 120,
        "last_active_days": 3,
        "avg_monthly_out": 300,
        "home_geo": "Rajshahi",
    }


def ruleset(*rules: str, default: str = "APPROVE", version: str = "v1") -> dict:
    return {
        "version": version,
        "default": {"decision": default, "reason": "NONE"},
        "rules": [
            {"id": f"rule-{index}", "priority": index, "enabled": True, "text": text}
            for index, text in enumerate(rules, 1)
        ],
    }


def event(seq: int, kind: str, *, session: str = "s", second: int | None = None, **fields) -> dict:
    ts = (START + timedelta(seconds=seq if second is None else second)).isoformat()
    return {"session_id": session, "seq": seq, "type": kind, "ts": ts, "received_at": ts, **fields}


def start(*, session: str = "s", opening: int = 100, rules: dict | None = None, cap: int = 5) -> dict:
    return event(
        1,
        "SESSION_START",
        session=session,
        config={
            "night_start": START.isoformat(),
            "night_end": (START + timedelta(hours=6)).isoformat(),
            "hold_capacity_per_hour": cap,
            "gap_timeout_ms": 1500,
            "accounts": [
                {"account_id": "A-1", "customer_id": "C-1", "balance": opening},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 7},
            ],
            "rules": rules if rules is not None else ruleset(),
        },
    )


def transfer(
    seq: int,
    amount: int,
    *,
    session: str = "s",
    second: int | None = None,
    sender: str = "A-1",
    receiver: str = "X-1",
    rail: str = "NPSB",
) -> dict:
    return event(
        seq,
        "TRANSFER",
        session=session,
        second=second,
        amount=amount,
        account_id=sender,
        customer=person(sender.replace("A-", "C-")),
        rail=rail,
        device_id="D-1",
        geo="Rajshahi",
        counterparty={"account_id": receiver, "bank": "Example Bank", "name": "দোকান", "first_seen": None},
    )


def credit(seq: int, amount: int, *, account: str = "A-1", second: int | None = None) -> dict:
    return event(
        seq,
        "SALARY_CREDIT",
        second=second,
        account_id=account,
        customer=person(account.replace("A-", "C-")),
        amount=amount,
        source="employer",
    )


@asynccontextmanager
async def api(path: Path, *, raise_app_exceptions: bool = True):
    from app.main import create_app

    application = create_app(path)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application, raise_app_exceptions=raise_app_exceptions)
        async with httpx.AsyncClient(transport=transport, base_url="http://nightwatch") as client:
            yield client


async def send(client: httpx.AsyncClient, payload: dict, status: int = 200) -> dict:
    response = await client.post("/decide", json=payload)
    assert response.status_code == status, response.text
    return response.json()
