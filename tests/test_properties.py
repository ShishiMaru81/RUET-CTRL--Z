import asyncio

from hypothesis import given, settings, strategies as st

from .support import api, credit, event, ruleset, send, start, transfer


@given(opening=st.integers(0, 10**26), amount=st.integers(1, 10**26))
@settings(max_examples=35, deadline=None)
def test_transfer_conservation_with_duplicate_and_isolation(tmp_path_factory, opening, amount):
    db_path = tmp_path_factory.mktemp("property") / "events.db"

    async def scenario():
        async with api(db_path) as client:
            await send(client, start(opening=opening))
            await send(client, start(session="other", opening=opening))
            payment = transfer(2, amount, receiver="A-2", rail="INTERNAL")
            receipts = await asyncio.gather(*(send(client, payment) for _ in range(3)))
            assert receipts[0] == receipts[1] == receipts[2]
            charged = amount if opening >= amount else 0
            assert receipts[0]["balance_after"] == opening - charged
            assert receipts[0]["decision"] == ("APPROVE" if charged else "DECLINE")
            receiver_balance = (await send(client, credit(3, 1, account="A-2")))["balance_after"]
            assert receiver_balance == 8 + charged
            assert receiver_balance + receipts[0]["balance_after"] == opening + 8
            assert (await send(client, transfer(2, opening + 1, session="other")))["balance_after"] == opening

    asyncio.run(scenario())


@st.composite
def fundable_hold(draw):
    opening = draw(st.integers(1, 10**20))
    return opening, draw(st.integers(1, opening))


@given(payment=fundable_hold(), verdict=st.sampled_from(("FRAUD", "LEGIT")))
@settings(max_examples=30, deadline=None)
def test_verdict_applies_only_one_monetary_resolution(tmp_path_factory, payment, verdict):
    opening, amount = payment
    db_path = tmp_path_factory.mktemp("hold") / "events.db"

    async def scenario():
        async with api(db_path) as client:
            await send(client, start(opening=opening, rules=ruleset(default="HOLD"), cap=1))
            hold = await send(client, transfer(2, amount, receiver="A-2", rail="INTERNAL"))
            assert (hold["decision"], hold["balance_after"]) == ("HOLD", opening - amount)
            await send(client, event(3, "ANALYST_VERDICT", ref_seq=2, verdict=verdict))
            await send(client, event(4, "ANALYST_VERDICT", ref_seq=2, verdict=verdict))
            sent = amount if verdict == "LEGIT" else 0
            assert (await send(client, credit(5, 1)))["balance_after"] == opening + 1 - sent
            assert (await send(client, credit(6, 1, account="A-2")))["balance_after"] == 8 + sent
            capacity = await send(client, transfer(7, 1))
            assert (capacity["decision"], capacity["reason_codes"]) == ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"])

    asyncio.run(scenario())


@given(threshold=st.integers(-(10**18), 10**18), amount=st.integers(1, 10**18))
@settings(max_examples=50, deadline=None)
def test_equivalent_spoken_boundaries(threshold, amount):
    from app.rules import compile_ruleset, evaluate_rules

    phrasings = (
        f"If the amount is at least {threshold} Taka, decline it with no fraud reason and keep checking the rest.",
        f"Decline it with no fraud reason when the amount is {threshold} Taka or more. Keep checking the rest.",
    )
    for text in phrasings:
        rules = compile_ruleset(ruleset(text))
        actual = evaluate_rules(rules, {"event.amount": amount})
        assert actual.decision == ("DECLINE" if amount >= threshold else "APPROVE")
