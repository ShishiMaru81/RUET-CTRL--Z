import json

import pytest

from scripts.replay_night_zero import delivery_batches, response_differences as compare_response

from .support import ACK, api, send, start, transfer


def response_differences(delivery, status, body, **options):
    content = json.dumps(body).encode("utf-8")
    return compare_response(delivery, status, content, **options)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_json_contract_errors_do_not_consume_sequence(tmp_path):
    async with api(tmp_path / "contract.db") as client:
        await send(client, start())

        response = await client.post("/decide", content=b'[{"seq": 2}]')
        assert response.status_code == 400
        assert response.json() == {"error": "MALFORMED_JSON"}

        payment = transfer(2, 20)
        assert await send(client, payment | {"type": "PAYMENT"}, 400) == {"error": "UNKNOWN_TYPE"}
        assert await send(client, payment | {"amount": None}, 400) == {"error": "MISSING_FIELD"}
        assert await send(client, payment | {"amount": True}, 400) == {"error": "INVALID_FIELD"}

        result = await send(client, payment)
        assert result["decision"] == "APPROVE"
        assert result["balance_after"] == 80
        assert result["explanation"].strip()
        assert await send(client, payment | {"memo": None, "extra": "ignored"}) == result


def test_fixture_batches_deliveries_in_declared_wave_order():
    fixture = {
        "waves": [{"kind": "ooo", "order": [4, 2, 3]}],
        "deliveries": [
            {"event": {"seq": 1}, "wave": "seq"},
            {"event": {"seq": 2}, "wave": "ooo", "block": 0},
            {"event": {"seq": 3}, "wave": "ooo", "block": 0},
            {"event": {"seq": 4}, "wave": "ooo", "block": 0},
            {"event": {"seq": 5}, "wave": "seq"},
        ],
    }
    assert [[row["event"]["seq"] for row in batch] for batch in delivery_batches(fixture)] == [
        [1],
        [4, 2, 3],
        [5],
    ]


def test_fixture_fails_when_wave_references_an_unscheduled_sequence():
    fixture = {
        "waves": [{"kind": "ooo", "order": [4, 2]}],
        "deliveries": [
            {"event": {"seq": 2}, "wave": "ooo", "block": 0},
            {"event": {"seq": 3}, "wave": "ooo", "block": 0},
        ],
    }
    with pytest.raises(ValueError, match="block 0"):
        delivery_batches(fixture)


def test_response_comparison_checks_status_and_error_code():
    delivery = {
        "event": {"type": "TRANSFER"},
        "status": 400,
        "body": {"error": "INVALID_FIELD"},
    }
    differences = response_differences(delivery, 409, {"error": "STALE_SEQ"})
    assert len(differences) == 2
    assert differences[0].startswith("status expected 400")
    assert differences[1].startswith("error expected 'INVALID_FIELD'")


def test_response_comparison_shows_server_error_for_a_delivery_expected_to_succeed():
    delivery = {"event": {"type": "SESSION_END"}, "status": 200, "body": ACK}
    differences = response_differences(delivery, 400, {"error": "UNKNOWN_SESSION"})
    assert differences == ["status expected 200, got 400", "server error 'UNKNOWN_SESSION'"]


def test_response_comparison_accepts_allowed_omissions_and_extensions():
    delivery = {"event": {"type": "SESSION_END"}, "status": 200, "body": ACK}
    assert response_differences(delivery, 200, ACK | {"balance_after": None, "facts": {}, "extra": "ok"}) == []


def test_response_comparison_rejects_non_json_constants_in_extensions():
    delivery = {"event": {"type": "SESSION_END"}, "status": 200, "body": ACK}
    differences = response_differences(delivery, 200, ACK | {"extra": float("nan")})
    assert len(differences) == 1 and differences[0].startswith("body is not valid JSON")


def test_response_comparison_checks_each_missing_or_incorrect_fact():
    body = {
        "decision": "HOLD",
        "reason_codes": ["MULE_ACTIVITY"],
        "matched_rules": ["low"],
        "actions": [],
        "balance_after": 69,
        "explanation": "Held for review.",
        "facts": {"counterparty.is_new": True, "f.failed_logins_45m": None},
    }
    delivery = {"event": {"type": "TRANSFER"}, "status": 200, "body": body}
    wrong = body | {"facts": {"counterparty.is_new": 1, "unused fact": None}}
    differences = response_differences(delivery, 200, wrong)
    assert len(differences) == 2
    assert differences[0].startswith("facts.counterparty.is_new expected True, got 1")
    assert differences[1].startswith("facts.f.failed_logins_45m expected None, got <missing>")


def test_response_comparison_requires_money_explanation_and_can_check_its_text():
    body = {
        "decision": "APPROVE",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
        "balance_after": 90,
        "explanation": "Approved by default.",
    }
    delivery = {"event": {"type": "BILL_PAY"}, "status": 200, "body": body}
    assert response_differences(delivery, 200, body | {"explanation": " "}) == [
        "explanation must be a nonempty string",
    ]
    alternative = body | {"explanation": "Approved using the default decision."}
    assert response_differences(delivery, 200, alternative) == []
    differences = response_differences(delivery, 200, alternative, strict_explanation=True)
    assert len(differences) == 1 and differences[0].startswith("explanation expected 'Approved by default.'")
