"""Replay a Night Watch fixture over HTTP and compare its expected responses."""

import argparse
import asyncio
import json
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from time import perf_counter
from typing import NoReturn

import httpx


_REQUIRED_FIELDS = ("decision", "reason_codes", "matched_rules", "actions")
_MONEY_TYPES = {
    "BILL_PAY",
    "CARD_TXN",
    "MFS_CASHOUT",
    "REMITTANCE_IN",
    "SALARY_CREDIT",
    "TRANSFER",
}
_MISSING = object()
_WAVE_SPAN_SECONDS = 0.05


def delivery_batches(fixture: dict) -> list[list[dict]]:
    """Place sequential deliveries and ordered concurrent blocks on one timeline."""
    deliveries = fixture["deliveries"]
    waves = fixture["waves"]
    if not deliveries:
        raise ValueError("Fixture has no deliveries")

    batches = []
    used_blocks = set()
    cursor = 0
    while cursor < len(deliveries):
        delivery = deliveries[cursor]
        kind = delivery["wave"]
        if kind == "seq":
            batches.append([delivery])
            cursor += 1
            continue

        block = delivery["block"]
        if type(block) is not int or not 0 <= block < len(waves) or block in used_blocks:
            raise ValueError(f"Invalid or repeated wave block {block!r}")
        wave = waves[block]
        order = wave["order"]
        members = deliveries[cursor : cursor + len(order)]
        if (
            wave["kind"] != kind
            or not order
            or any(row["wave"] != kind or row.get("block") != block for row in members)
            or Counter(row["event"]["seq"] for row in members) != Counter(order)
        ):
            raise ValueError(f"Wave block {block} does not match its delivery rows")

        by_seq = defaultdict(deque)
        for row in members:
            by_seq[row["event"]["seq"]].append(row)
        batches.append([by_seq[seq].popleft() for seq in order])
        used_blocks.add(block)
        cursor += len(order)
    if len(used_blocks) != len(waves):
        raise ValueError("Fixture declares a wave block with no deliveries")
    return batches


def _compare(differences: list[str], field: str, expected: object, actual: object) -> None:
    if actual is not _MISSING and json.dumps(expected, sort_keys=True) == json.dumps(actual, sort_keys=True):
        return
    observed = "<missing>" if actual is _MISSING else repr(actual)
    differences.append(f"{field} expected {expected!r}, got {observed}")


def _reject_constant(text: str) -> NoReturn:
    raise ValueError(f"Invalid JSON constant {text}")


def response_differences(
    delivery: dict,
    status: int,
    content: bytes,
    *,
    strict_explanation: bool = False,
) -> list[str]:
    differences = []
    expected_status = delivery["status"]
    expected = delivery["body"]
    _compare(differences, "status", expected_status, status)
    try:
        body = json.loads(content.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        differences.append(f"body is not valid JSON ({content[:150]!r})")
        return differences
    if not isinstance(body, dict):
        differences.append(f"body expected a JSON object, got {type(body).__name__}")
        return differences

    if expected_status != 200:
        _compare(differences, "error", expected["error"], body.get("error", _MISSING))
        return differences
    if status != 200:
        if "error" in body:
            differences.append(f"server error {body['error']!r}")
        return differences

    for field in _REQUIRED_FIELDS:
        _compare(differences, field, expected[field], body.get(field, _MISSING))
    _compare(
        differences,
        "balance_after",
        expected.get("balance_after"),
        body.get("balance_after"),
    )

    expected_facts = expected.get("facts", {})
    actual_facts = body.get("facts", {})
    if not isinstance(actual_facts, dict):
        differences.append(f"facts expected a JSON object, got {type(actual_facts).__name__}")
    else:
        for fact, value in expected_facts.items():
            _compare(differences, f"facts.{fact}", value, actual_facts.get(fact, _MISSING))
        for fact, value in actual_facts.items():
            if fact not in expected_facts and (value is not None or fact.startswith("event.")):
                differences.append(f"facts.{fact} was unexpected")

    if delivery["event"]["type"] in _MONEY_TYPES:
        explanation = body.get("explanation")
        if not isinstance(explanation, str) or not explanation.strip():
            differences.append("explanation must be a nonempty string")
        elif strict_explanation:
            _compare(differences, "explanation", expected["explanation"], explanation)
    return differences


async def _deliver(
    client: httpx.AsyncClient,
    delivery: dict,
    delay: float,
    session_id: str | None,
    strict_explanation: bool,
) -> tuple[float, list[str]]:
    if delay:
        await asyncio.sleep(delay)
    event = delivery["event"]
    if session_id is not None:
        event = event | {"session_id": session_id}
    started = perf_counter()
    try:
        async with asyncio.timeout(8):
            response = await client.post("/decide", json=event)
    except (httpx.RequestError, TimeoutError) as error:
        return perf_counter() - started, [f"{type(error).__name__} while sending the request {error}"]
    elapsed = perf_counter() - started
    return elapsed, response_differences(
        delivery,
        response.status_code,
        response.content,
        strict_explanation=strict_explanation,
    )


async def replay(fixture: dict, base_url: str, session_id: str | None, strict_explanation: bool) -> int:
    batches = delivery_batches(fixture)
    failed = 0
    slowest = 0.0
    async with httpx.AsyncClient(base_url=base_url, timeout=8.0) as client:
        async with asyncio.timeout(90):
            health = await client.get("/health", timeout=90)
        if health.status_code != 200 or health.json() != {"status": "ok"}:
            raise ValueError(f"GET /health returned HTTP {health.status_code} with {health.text[:150]!r}")

        for batch in batches:
            stagger = _WAVE_SPAN_SECONDS / max(1, len(batch) - 1)
            results = await asyncio.gather(
                *(
                    _deliver(
                        client,
                        delivery,
                        position * stagger,
                        session_id,
                        strict_explanation,
                    )
                    for position, delivery in enumerate(batch)
                )
            )
            for delivery, (elapsed, differences) in zip(batch, results, strict=True):
                slowest = max(slowest, elapsed)
                if differences:
                    failed += 1
                    event = delivery["event"]
                    print(f"Sequence {event['seq']} ({event['type']})", file=sys.stderr)
                    for difference in differences:
                        print(f"  {difference}", file=sys.stderr)

    total = len(fixture["deliveries"])
    print(f"{total - failed}/{total} deliveries matched. Slowest response {slowest * 1000:.1f} ms.")
    return int(failed != 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="Path to Night_Watch_Night_0.json")
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Base URL of the running service",
    )
    parser.add_argument(
        "--session-id",
        help="Fresh session ID for a repeated replay on an existing database",
    )
    parser.add_argument(
        "--strict-explanation",
        action="store_true",
        help="Compare explanation text exactly",
    )
    args = parser.parse_args()
    try:
        fixture = json.loads(args.fixture.read_text(encoding="utf-8-sig"))
        return asyncio.run(replay(fixture, args.base_url, args.session_id, args.strict_explanation))
    except (
        OSError,
        TimeoutError,
        httpx.HTTPError,
        httpx.InvalidURL,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        print(f"Replay could not run. {type(error).__name__} {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
