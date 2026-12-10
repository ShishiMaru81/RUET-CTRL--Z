"""Measure end-to-end Night Watch latency against a running service."""

import argparse
import asyncio
import json
from math import ceil
from time import perf_counter
from uuid import uuid4

import httpx

from tests.support import ACK, ruleset, send, start, transfer


async def timed(client: httpx.AsyncClient, payload: dict) -> tuple[float, dict]:
    began = perf_counter()
    result = await send(client, payload)
    return (perf_counter() - began) * 1000, result


def summary(samples: list[float]) -> dict:
    ordered = sorted(samples)
    result = {f"p{q}_ms": round(ordered[ceil(q * len(ordered) / 100) - 1], 2) for q in (50, 95, 99)}
    return {"samples": len(ordered), **result, "max_ms": round(ordered[-1], 2)}


async def run(base_url: str, ordinary_count: int, repetitions: int) -> dict:
    prefix = f"benchmark-{uuid4().hex}"
    limits = httpx.Limits(max_connections=40, max_keepalive_connections=40)
    async with httpx.AsyncClient(base_url=base_url, trust_env=False, limits=limits, timeout=8.0) as client:
        ready = await client.get("/health")
        assert ready.status_code == 200 and ready.json() == {"status": "ok"}
        history_rule = (
            "If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
            "from this account in the 10 minutes before this one is at least 10000, "
            "hold it as mule activity and keep checking the rest."
        )
        ordinary = f"{prefix}-ordinary"
        assert await send(client, start(session=ordinary, opening=100000, rules=ruleset(history_rule))) == ACK
        sequential_times = []
        for seq in range(2, ordinary_count + 2):
            elapsed, result = await timed(client, transfer(seq, 3, session=ordinary))
            assert result["decision"] == "APPROVE" and result["balance_after"] == 100000 - (seq - 1) * 3
            assert result["facts"] == {"f.out_count_10m": min(seq - 2, 600)}
            sequential_times.append(elapsed)

        async def burst(nights: int, count: int) -> list[float]:
            sessions = [f"{prefix}-burst-{nights}-{index}-{uuid4().hex[:8]}" for index in range(nights)]
            await asyncio.gather(*(send(client, start(session=name, opening=1000)) for name in sessions))
            deliveries = [transfer(seq, 3, session=name) for seq in range(count + 1, 1, -1) for name in sessions]
            replies = await asyncio.gather(*(timed(client, item) for item in deliveries))
            for item, (_, reply) in zip(deliveries, replies, strict=True):
                assert reply["balance_after"] == 1000 - (item["seq"] - 1) * 3
            return [elapsed for elapsed, _ in replies]

        single_times = []
        multi_times = []
        for _ in range(repetitions):
            single_times.extend(await burst(nights=1, count=30))
            multi_times.extend(await burst(nights=3, count=10))

        cold_compilation_times = []
        threshold_base = int(uuid4().hex[:10], 16) * 1000
        for index in range(12):
            thresholds = range(threshold_base + 8 * index, threshold_base + 8 * (index + 1))
            spoken = [
                f"If the amount is at least {limit} Taka, decline it with no fraud reason and keep checking the rest."
                for limit in thresholds
            ]
            elapsed, result = await timed(
                client, start(session=f"{prefix}-compile-{index}", rules=ruleset(*spoken))
            )
            assert result == ACK
            cold_compilation_times.append(elapsed)

        gap_times = []
        for index in range(3):
            name = f"{prefix}-gap-{index}"
            await send(client, start(session=name))
            elapsed, result = await timed(client, transfer(3, 1, session=name))
            assert result["balance_after"] == 99 and elapsed >= 1400
            gap_times.append(elapsed)

    return {
        "sequential_money_with_history": summary(sequential_times),
        "burst_30_one_night": summary(single_times),
        "burst_30_three_nights": summary(multi_times),
        "cold_publication_8_rules": summary(cold_compilation_times),
        "intentional_sequence_gap": summary(gap_times),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--ordinary", type=int, default=120)
    parser.add_argument("--repetitions", type=int, default=3)
    args = parser.parse_args()
    if args.ordinary < 1 or args.repetitions < 1:
        parser.error("sample counts must be positive")
    print(json.dumps(asyncio.run(run(args.base_url, args.ordinary, args.repetitions)), indent=2))


if __name__ == "__main__":
    main()
