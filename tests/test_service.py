import asyncio
from contextlib import closing
import sqlite3

import httpx
import pytest

from .support import ACK, api, credit, event, person, ruleset, send, start, transfer

pytestmark = pytest.mark.anyio
HOLD = "If the amount is at least 1 Taka, hold it for the analysts as mule activity, and keep checking the rest."
FREEZE = "If the amount is exactly 5 Taka, decline it as an account takeover and freeze the account, and don’t check any further rules."


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_readiness_and_contract(tmp_path):
    async with api(tmp_path / "events.db") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert await send(client, transfer(2, 1), 400) == {"error": "UNKNOWN_SESSION"}
        assert await send(client, start()) == ACK
        assert await send(client, event(2, "SESSION_END")) == ACK
        assert await send(client, start()) == ACK
        assert await send(client, event(3, "SIM_SWAP", customer=person()), 409) == {"error": "STALE_SEQ"}


async def test_invalid_account_does_not_consume_sequence(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start())
        assert await send(client, transfer(2, 3, sender="A-unknown"), 400) == {"error": "UNKNOWN_ACCOUNT"}
        assert await send(client, transfer(2, 3, rail="INTERNAL", receiver="A-absent"), 400) == {
            "error": "UNKNOWN_ACCOUNT"
        }
        assert await send(client, transfer(2, 3, rail="INTERNAL", receiver="A-1"), 400) == {
            "error": "INVALID_FIELD"
        }
        assert await send(client, transfer(2, 3) | {"customer": person("C-2")}, 400) == {"error": "INVALID_FIELD"}
        assert (await send(client, transfer(2, 3)))["balance_after"] == 97


async def test_earlier_arrival_unlocks_pending_events_and_duplicate(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start())
        later = asyncio.create_task(send(client, transfer(4, 5)))
        copy = asyncio.create_task(send(client, transfer(4, 5) | {"unused_extension": 12}))
        await asyncio.sleep(0.025)
        assert not later.done()
        assert await send(client, event(2, "SIM_SWAP", customer=person())) == ACK
        assert (await send(client, transfer(3, 7)))["balance_after"] == 93
        actual, duplicate = await asyncio.gather(later, copy)
        assert actual == duplicate
        assert actual["balance_after"] == 88
        assert await send(client, transfer(4, 6), 409) == {"error": "PAYLOAD_MISMATCH"}


async def test_expired_gap_advances_to_lowest_waiter_and_marks_stale(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start())
        since = asyncio.get_running_loop().time()
        high = asyncio.create_task(send(client, transfer(6, 7)))
        await asyncio.sleep(0.025)
        low = asyncio.create_task(send(client, transfer(4, 11)))
        assert (await low)["balance_after"] == 89
        assert 1.45 <= asyncio.get_running_loop().time() - since < 5
        assert (await high)["balance_after"] == 82
        for skipped in (2, 3, 5):
            assert await send(client, transfer(skipped, 1), 409) == {"error": "STALE_SEQ"}
        with closing(sqlite3.connect(tmp_path / "events.db")) as db:
            rows = db.execute("SELECT first_seq, last_seq FROM skipped_ranges ORDER BY first_seq").fetchall()
            assert rows == [("2", "3"), ("5", "5")]


async def test_later_waiter_does_not_restart_an_open_gap(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start())
        began = asyncio.get_running_loop().time()
        high = asyncio.create_task(send(client, transfer(5, 7)))
        await asyncio.sleep(0.8)
        assert (await send(client, transfer(4, 11)))["balance_after"] == 89
        elapsed = asyncio.get_running_loop().time() - began
        assert 1.45 <= elapsed < 2.05
        assert (await high)["balance_after"] == 82


async def test_timestamp_invalidated_by_an_earlier_sequence_can_be_corrected(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start())
        waiter = asyncio.create_task(send(client, transfer(3, 5, second=15), 400))
        await asyncio.sleep(0.04)
        assert (await send(client, transfer(2, 3, second=20)))["balance_after"] == 97
        assert await waiter == {"error": "INVALID_FIELD"}
        assert (await send(client, transfer(3, 6, second=21)))["balance_after"] == 91


async def test_conflicting_inflight_duplicate_only_debits_first_valid_payload(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start())
        one = asyncio.create_task(send(client, transfer(3, 17)))
        await asyncio.sleep(0.03)
        conflict = asyncio.create_task(send(client, transfer(3, 23), 409))
        await asyncio.sleep(0.03)
        assert await send(client, event(2, "SIM_SWAP", customer=person())) == ACK
        assert (await one)["balance_after"] == 83
        assert await conflict == {"error": "PAYLOAD_MISMATCH"}


async def test_concurrent_burst_conserves_funds_and_isolates_nights(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start(opening=80))
        await send(client, start(session="other", opening=1000))
        events = [transfer(n, 9) for n in range(2, 32)]
        tasks = [send(client, payload) for payload in reversed(events)]
        other_task = asyncio.create_task(send(client, transfer(2, 99, session="other")))
        outputs = list(reversed(await asyncio.gather(*tasks)))
        assert [row["balance_after"] for row in outputs[:8]] == [71, 62, 53, 44, 35, 26, 17, 8]
        assert [row["decision"] for row in outputs[:8]] == ["APPROVE"] * 8
        assert [row["reason_codes"] for row in outputs[8:]] == [["INSUFFICIENT_FUNDS"]] * 22
        assert all(row["balance_after"] == 8 and "facts" not in row for row in outputs[8:])
        assert (await other_task)["balance_after"] == 901


async def test_money_event_types_update_the_same_account_with_integer_arithmetic(tmp_path):
    person_fields = {"customer": person(), "account_id": "A-1"}
    async with api(tmp_path / "events.db") as client:
        await send(client, start(opening=0))
        inputs = [
            (event(2, "REMITTANCE_IN", amount=65, source_country="MY", **person_fields), 65),
            (credit(3, 11), 76),
            (event(4, "BILL_PAY", amount=7, biller_category="ELECTRICITY", **person_fields), 69),
            (
                event(
                    5,
                    "CARD_TXN",
                    amount=64,
                    card_id="card",
                    entry_mode="POS",
                    merchant={"id": "shop", "country": "BD", "category": "GROCERY"},
                    **person_fields,
                ),
                5,
            ),
            (event(6, "MFS_CASHOUT", amount=5, agent_id="agent", geo="Dhaka", **person_fields), 0),
        ]
        for payload, expected in inputs:
            response = await send(client, payload)
            assert response["decision"] == "APPROVE" and response["explanation"]
            assert response["balance_after"] == expected
        decline = await send(client, transfer(7, 1))
        assert decline["reason_codes"] == ["INSUFFICIENT_FUNDS"] and decline["balance_after"] == 0


async def test_current_payment_inclusion_can_decline_the_first_transfer(tmp_path):
    text = (
        "If the sum of the amounts of transfers, MFS cash-outs, card payments or bill payments "
        "from the same account in the 30 minutes before this event (the current payment is included) "
        "is at least 20 Taka, decline it as mule activity, and keep checking the rest."
    )
    async with api(tmp_path / "events.db") as client:
        assert await send(client, start(rules=ruleset(text))) == ACK
        result = await send(client, transfer(2, 20))
        assert result["decision"] == "DECLINE"
        assert result["facts"] == {"f.out_sum_30m_inc": 20}
        assert result["balance_after"] == 100


async def test_large_integer_carry_survives_commit_and_duplicate(tmp_path):
    opening = 10**4300 - 1
    async with api(tmp_path / "events.db") as client:
        await send(client, start(opening=opening))
        incoming = credit(2, 1)
        response = await send(client, incoming)
        assert response["balance_after"] == 10**4300
        assert response == await send(client, incoming)
        assert (await send(client, transfer(3, 10**4299)))["balance_after"] == 9 * 10**4299


async def test_oversized_body_or_integer_leaves_sequence_available(tmp_path):
    from app.main import MAX_BODY_BYTES

    async with api(tmp_path / "events.db") as client:
        await send(client, start())
        oversized = transfer(2, 3) | {"extension": "x" * MAX_BODY_BYTES}
        assert await send(client, oversized, 400) == {"error": "INVALID_FIELD"}
        assert await send(client, transfer(2, 10**4300), 400) == {"error": "INVALID_FIELD"}
        assert (await send(client, transfer(2, 3)))["balance_after"] == 97


async def test_writer_wait_timeout_leaves_sequence_and_balance_untouched(tmp_path, monkeypatch):
    from app.main import create_app

    monkeypatch.setattr("app.service.PROCESSING_BUDGET_SECONDS", 0.15, raising=False)
    app = create_app(tmp_path / "deadline.db")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://nightwatch"
        ) as client:
            await send(client, start())
            async with app.state.decisions.database.lock:
                result = await asyncio.wait_for(client.post("/decide", json=transfer(2, 20)), 0.55)
                assert (result.status_code, result.json()) == (503, {"error": "TEMPORARY_UNAVAILABLE"})
            assert (await send(client, transfer(2, 5)))["balance_after"] == 95


async def test_transaction_exceeding_precommit_deadline_rolls_back(tmp_path):
    from app.database import Database

    path = tmp_path / "events.db"
    async with api(path) as client:
        await send(client, start())
    database = await Database.open(path)
    try:
        end = asyncio.get_running_loop().time() + 0.1
        with pytest.raises(TimeoutError, match="deadline before commit"):
            async with database.session("s", write=True, deadline=end) as store:
                await store.set_balance("A-1", 0)
                await asyncio.sleep(0.15)
    finally:
        await database.close()
    async with api(path) as client:
        assert (await send(client, transfer(2, 3)))["balance_after"] == 97


async def test_startup_does_not_reset_an_unreadable_database(tmp_path):
    from app.main import create_app

    path = tmp_path / "broken.db"
    original = b"not an initialized SQLite database" * 64
    path.write_bytes(original)
    app = create_app(path)
    with pytest.raises(sqlite3.DatabaseError):
        async with app.router.lifespan_context(app):
            pytest.fail("startup should fail before serving requests")
    assert path.read_bytes() == original


async def test_hourly_holds_capture_release_and_history(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start(rules=ruleset(HOLD), cap=1))
        first = await send(client, transfer(2, 30, receiver="A-2", rail="INTERNAL"))
        assert (first["decision"], first["balance_after"]) == ("HOLD", 70)
        assert (await send(client, credit(3, 1, account="A-2")))["balance_after"] == 8
        legit = event(4, "ANALYST_VERDICT", ref_seq=2, verdict="LEGIT")
        assert await send(client, legit) == ACK
        assert (await send(client, credit(5, 1, account="A-2")))["balance_after"] == 39
        second = await send(client, transfer(6, 10, receiver="A-2", rail="INTERNAL"))
        assert (second["decision"], second["balance_after"]) == ("APPROVE", 60)
        assert second["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
        assert second["matched_rules"] == ["rule-1"]
        next_hour = await send(client, transfer(7, 25, second=3600))
        assert (next_hour["decision"], next_hour["balance_after"]) == ("HOLD", 35)
        await send(client, event(8, "ANALYST_VERDICT", second=3601, ref_seq=7, verdict="FRAUD"))
        await send(client, event(9, "ANALYST_VERDICT", second=3602, ref_seq=7, verdict="FRAUD"))
        assert (await send(client, credit(10, 1, second=3603)))["balance_after"] == 61
        assert (await send(client, credit(11, 1, second=3604, account="A-2")))["balance_after"] == 50
        with closing(sqlite3.connect(tmp_path / "events.db")) as db:
            assert db.execute("SELECT SUM(used) FROM hold_usage").fetchone() == (2,)


async def test_freeze_priority_and_frozen_incoming_credit(tmp_path):
    async with api(tmp_path / "events.db") as client:
        await send(client, start(rules=ruleset(FREEZE)))
        decline = await send(client, transfer(2, 5))
        assert (decline["decision"], decline["balance_after"]) == ("DECLINE", 100)
        assert decline["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
        assert decline["explanation"]
        frozen = await send(client, transfer(3, 999))
        assert frozen["reason_codes"] == ["ACCOUNT_FROZEN"]
        assert frozen["matched_rules"] == [] and frozen["actions"] == [] and "facts" not in frozen
        assert (await send(client, credit(4, 50)))["balance_after"] == 150
        inward = await send(client, transfer(5, 6, sender="A-2", receiver="A-1", rail="INTERNAL"))
        assert inward["decision"] == "APPROVE"
        assert (await send(client, credit(6, 1)))["balance_after"] == 157


async def test_failed_start_leaves_accounts_and_caches_422(tmp_path):
    async with api(tmp_path / "events.db") as client:
        initial = start(rules=ruleset("This is not a complete rule.", default="DECLINE"))
        assert await send(client, initial, 422) == {"error": "COMPILATION_FAILED"}
        first = await send(client, transfer(2, 6))
        assert (first["decision"], first["balance_after"], first["facts"]) == ("DECLINE", 100, {})
        assert await send(client, initial, 422) == {"error": "COMPILATION_FAILED"}
        assert await send(client, start(), 409) == {"error": "PAYLOAD_MISMATCH"}


async def test_failed_update_preserves_active_rules_and_successful_update_sees_full_history(tmp_path):
    history_rule = (
        "If the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from the same account in the 10 minutes before this one is at least 2, "
        "hold it for the analysts as mule activity and keep checking the rest."
    )
    async with api(tmp_path / "events.db") as client:
        await send(client, start(rules=ruleset(default="DECLINE")))
        assert (await send(client, transfer(2, 5)))["decision"] == "DECLINE"
        invalid = event(3, "RULES_UPDATE", rules=ruleset("Incomplete update."))
        assert await send(client, invalid, 422) == {"error": "COMPILATION_FAILED"}
        assert (await send(client, transfer(4, 5)))["decision"] == "DECLINE"
        assert await send(client, event(5, "RULES_UPDATE", rules=ruleset(history_rule))) == ACK
        final = await send(client, transfer(6, 11))
        assert (final["decision"], final["facts"], final["balance_after"]) == ("HOLD", {"f.out_count_10m": 2}, 89)
        assert await send(client, invalid, 422) == {"error": "COMPILATION_FAILED"}


async def test_fraud_verdict_on_declined_transfer_marks_payee_for_another_customer(tmp_path):
    fraud_rule = (
        "When the payee has been confirmed as a fraudster by the analysts, decline it as mule activity "
        "and keep checking the rest."
    )
    async with api(tmp_path / "events.db") as client:
        await send(client, start(rules=ruleset(default="DECLINE")))
        await send(client, event(2, "ANALYST_VERDICT", ref_seq=3, verdict="FRAUD"))
        assert (await send(client, transfer(3, 2)))["decision"] == "DECLINE"
        await send(client, event(4, "ANALYST_VERDICT", ref_seq=3, verdict="FRAUD"))
        await send(client, event(5, "RULES_UPDATE", rules=ruleset(fraud_rule)))
        output = await send(client, transfer(6, 1, sender="A-2"))
        assert output["decision"] == "DECLINE" and output["facts"] == {"counterparty.confirmed_fraud": True}
        assert (await send(client, transfer(7, 1, receiver="X-2")))["decision"] == "APPROVE"


async def test_sqlite_failure_rolls_back_both_transfer_legs_and_sequence(tmp_path):
    path = tmp_path / "events.db"
    async with api(path, raise_app_exceptions=False) as client:
        await send(client, start())
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TRIGGER reject_receipt BEFORE INSERT ON events
                WHEN NEW.seq = '2' BEGIN SELECT RAISE(ABORT, 'test rollback'); END;
            """)
            payment = transfer(2, 30, receiver="A-2", rail="INTERNAL")
            response = await client.post("/decide", json=payment)
            assert response.status_code >= 500
            assert db.execute("SELECT balance FROM accounts ORDER BY account_id").fetchall() == [("100",), ("7",)]
            assert db.execute("SELECT last_seq FROM sessions").fetchone() == ("1",)
            assert db.execute("SELECT COUNT(*) FROM events").fetchone() == (1,)
            db.execute("DROP TRIGGER reject_receipt")
            assert (await send(client, payment))["balance_after"] == 70
            assert (await send(client, credit(3, 1, account="A-2")))["balance_after"] == 38
