import logging

from .database import Progress, SessionStore
from .features import DERIVED_FACT_NAMES, compute_facts
from .protocol import ACK, MONEY_EVENTS, MONEY_IN, Reply, json_text
from .rules import evaluate_rules, referenced_facts


logger = logging.getLogger(__name__)


async def apply_event(store: SessionStore, event: dict, progress: Progress, publication: dict | None) -> Reply:
    kind = event["type"]
    if kind == "SESSION_START":
        config = event["config"]
        await store.start(config)
        if publication is None:
            failed = config["rules"]
            default_only = {"version": failed["version"], "default": failed["default"], "rules": []}
            await store.install_rules(event["seq"], default_only)
            return Reply.error(422, "COMPILATION_FAILED")
        await store.install_rules(event["seq"], publication)
    elif kind == "RULES_UPDATE":
        if publication is None:
            return Reply.error(422, "COMPILATION_FAILED")
        await store.install_rules(event["seq"], publication)
    elif kind == "ANALYST_VERDICT":
        await _apply_verdict(store, event)
    elif kind in MONEY_EVENTS:
        return await _apply_money(store, event, progress.hold_limit)
    return ACK


async def _apply_verdict(store: SessionStore, event: dict) -> None:
    ref = event["ref_seq"]
    if ref >= event["seq"]:
        return
    verdict = event["verdict"]
    hold = await store.hold(ref)
    if hold is not None:
        if verdict == "FRAUD":
            await store.credit(hold["sender"], int(hold["amount"]))
        elif hold["receiver"] is not None:
            await store.credit(hold["receiver"], int(hold["amount"]))
        await store.resolve_hold(ref, verdict)
    if verdict == "FRAUD":
        payee = await store.transfer_payee(ref)
        if payee is not None:
            await store.confirm_fraud(payee)


async def _apply_money(store: SessionStore, event: dict, hold_limit: int) -> Reply:
    account_id, amount = event["account_id"], event["amount"]
    account = await store.account(account_id)
    if account is None:
        raise RuntimeError("A valid money event references a missing account")
    opening = int(account["balance"])

    if event["type"] in MONEY_IN:
        closing = opening + amount
        await store.set_balance(account_id, closing)
        return _money_reply("APPROVE", ["NONE"], [], [], closing, f"APPROVE incoming credit of {amount} Taka.")
    if account["frozen"]:
        return _money_reply(
            "DECLINE", ["ACCOUNT_FROZEN"], [], [], opening, "DECLINE because the source account is frozen."
        )
    if opening < amount:
        return _money_reply(
            "DECLINE",
            ["INSUFFICIENT_FUNDS"],
            [],
            [],
            opening,
            f"DECLINE because {opening} Taka available is lower than the requested {amount} Taka.",
        )

    publication = await store.live_rules()
    names = referenced_facts(publication)
    values = await compute_facts(names, event, opening, store)
    result = evaluate_rules(publication, values)
    decision, reasons = result.decision, result.reason_codes
    facts = {name: value for name, value in values.items() if name in DERIVED_FACT_NAMES}
    receiver = event["counterparty"]["account_id"] if event.get("rail") == "INTERNAL" else None
    local_hour = event["ts"][:13]
    capacity_exceeded = decision == "HOLD" and await store.used_capacity(local_hour) >= hold_limit
    if capacity_exceeded:
        decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]

    actions = []
    if decision == "DECLINE" and result.freeze:
        await store.freeze(account_id)
        actions.append({"type": "FREEZE", "account_id": account_id})

    closing = opening
    if decision in ("APPROVE", "HOLD"):
        closing -= amount
        await store.set_balance(account_id, closing)
        if decision == "HOLD":
            await store.open_hold(event["seq"], account_id, receiver, amount, local_hour)
        elif receiver is not None:
            await store.credit(receiver, amount)

    if capacity_exceeded:
        explanation = "APPROVE because the analyst capacity for this hour was exhausted after a HOLD decision"
    elif result.matched_rules:
        explanation = f"{decision} by {', '.join(result.matched_rules)} ({', '.join(reasons)})"
    else:
        explanation = f"{decision} by the live ruleset default ({', '.join(reasons)})"
    if actions:
        explanation += "; source account frozen"
    if facts:
        details = ", ".join(f"{name}={json_text(value)}" for name, value in facts.items())
        explanation += f"; facts: {details}"
    logger.debug(
        "rule decision=%s matches=%d freeze=%s fact_count=%d capacity_exceeded=%s",
        decision,
        len(result.matched_rules),
        bool(actions),
        len(facts),
        capacity_exceeded,
    )
    return _money_reply(decision, reasons, result.matched_rules, actions, closing, explanation + ".", facts)


def _money_reply(
    decision: str,
    reasons: list[str],
    matches: list[str],
    actions: list[dict],
    balance: int,
    explanation: str,
    facts: dict | None = None,
) -> Reply:
    body = {
        "decision": decision,
        "reason_codes": reasons,
        "matched_rules": matches,
        "actions": actions,
        "balance_after": balance,
        "explanation": explanation,
    }
    if facts is not None:
        body["facts"] = facts
    return Reply.json(200, body)
