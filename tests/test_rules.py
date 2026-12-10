import json

import pytest


def rule(rule_id, text, *, priority=0, enabled=True):
    return {"id": rule_id, "priority": priority, "enabled": enabled, "text": text}


def ruleset(*rules):
    return {
        "version": "example",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": list(rules),
    }


def leaf(fact, op, value=None):
    return {"fact": fact, "op": op, "value": value}


NIGHT_0_BEFORE = (
    "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have "
    "never paid before, and on top of both of those either the amount is 50000 Taka or more or the account "
    "has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
    "in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and "
    "don't check any further rules."
)

NIGHT_0_AFTER = (
    "Decline it as an account takeover and freeze the account when three things come together: the "
    "customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has "
    "never paid before, and either the amount is at least 50000 Taka or this account already made at least "
    "1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before "
    "this one. Once that matches, don't check any further rules."
)

NIGHT_0_FAILED_LOGINS = (
    "If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their "
    "SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep "
    "checking the rest."
)


@pytest.mark.parametrize("published_text", [NIGHT_0_BEFORE, NIGHT_0_AFTER])
def test_published_account_takeover_phrasings_compile_to_same_tree(published_text):
    from app.rules import compile_ruleset

    compiled = compile_ruleset(ruleset(rule("R-ATO-02", published_text, priority=10)))
    assert json.loads(json.dumps(compiled)) == compiled
    assert compiled["rules"][0] == {
        "id": "R-ATO-02",
        "priority": 10,
        "enabled": True,
        "when": {
            "all": [
                leaf("f.mins_since_sim_swap", "lte", 60),
                leaf("counterparty.is_new", "eq", True),
                {"any": [leaf("event.amount", "gte", 50000), leaf("f.out_count_10m", "gte", 1)]},
            ]
        },
        "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True},
        "stop": True,
    }


def test_night_0_failed_logins_rule_keeps_checking():
    from app.rules import compile_ruleset, evaluate_rules, referenced_facts

    compiled = compile_ruleset(
        ruleset(
            rule("R-ATO-03", NIGHT_0_FAILED_LOGINS, priority=20),
            rule("R-ATO-02", NIGHT_0_AFTER, priority=10),
        )
    )
    assert compiled["rules"][1]["when"] == {
        "all": [
            leaf("f.failed_logins_45m", "gte", 2),
            leaf("f.mins_since_sim_swap", "lte", 60),
        ]
    }
    assert not compiled["rules"][1]["stop"]
    assert referenced_facts(compiled) == (
        "f.mins_since_sim_swap",
        "counterparty.is_new",
        "event.amount",
        "f.out_count_10m",
        "f.failed_logins_45m",
    )
    result = evaluate_rules(
        compiled,
        {
            "f.mins_since_sim_swap": 15,
            "counterparty.is_new": True,
            "event.amount": 15000,
            "f.out_count_10m": 0,
            "f.failed_logins_45m": 2,
        },
    )
    assert (result.decision, result.matched_rules, result.freeze) == ("HOLD", ["R-ATO-03"], False)


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("the amount is equal to the number 7000000000", leaf("event.amount", "eq", 7000000000)),
        ("whether the payee is new equals the number 1", leaf("counterparty.is_new", "eq", 1)),
        ('the amount is something other than the string "7000"', leaf("event.amount", "neq", "7000")),
        ("the event amount is more than -5 Taka", leaf("event.amount", "gt", -5)),
        ("the transaction amount is 900 Taka or more", leaf("event.amount", "gte", 900)),
        ("less than 5 Taka is being sent", leaf("event.amount", "lt", 5)),
        ("the amount is no more than 900", leaf("event.amount", "lte", 900)),
        ("the amount is 900 or less", leaf("event.amount", "lte", 900)),
        ('the merchant’s country is none of these: "BD"', leaf("event.merchant.country", "not_in", ["BD"])),
        (
            'the payment amount is one of these: the number -5, the string "7000", and true',
            leaf("event.amount", "in", [-5, "7000", True]),
        ),
        (
            'the memo contains any of these, ignoring case: "Cash", "টাকা", "  X or Y  "',
            leaf("event.memo", "contains_any", ["Cash", "টাকা", "  X or Y  "]),
        ),
        (
            'the memo is equal to "a; if he said \\"YES\\" then go"',
            leaf("event.memo", "eq", 'a; if he said "YES" then go'),
        ),
        ("the memo is missing or null", leaf("event.memo", "is_missing")),
        ("the memo equals null", leaf("event.memo", "eq", None)),
        (
            "the merchant country is one of an empty list of values, which is never true",
            leaf("event.merchant.country", "in", []),
        ),
        (
            "the amount is none of an empty list of values, which is always true",
            leaf("event.amount", "not_in", []),
        ),
        (
            "the memo contains any of these, ignoring case: an empty list of strings, which is never true",
            leaf("event.memo", "contains_any", []),
        ),
        ("all of an empty list of conditions are met, which is always true", {"all": []}),
        ("any of an empty list of conditions are met, which is never true", {"any": []}),
    ],
)
def test_spoken_operators(phrase, expected):
    from app.rules import compile_ruleset

    compiled = compile_ruleset(
        ruleset(rule("spoken", f"If {phrase}, hold it with no fraud reason and keep checking the rest."))
    )
    assert compiled["rules"][0]["when"] == expected


def test_nested_alternatives_and_negation_are_scoped():
    from app.rules import compile_ruleset

    compiled = compile_ruleset(
        ruleset(
            rule(
                "grouped",
                "Approve it with no fraud reason and don’t check any further rules when either both the current "
                'amount is at least 400 and the memo is one of these: "paid and sent" or "Paid", or it is not the '
                'case that both the merchant’s country is one of "BD" and the transfer uses the RTGS rail.',
            )
        )
    )
    assert compiled["rules"][0]["when"] == {
        "any": [
            {"all": [leaf("event.amount", "gte", 400), leaf("event.memo", "in", ["paid and sent", "Paid"])]},
            {"not": {"all": [leaf("event.merchant.country", "in", ["BD"]), leaf("event.rail", "eq", "RTGS")]}},
        ]
    }


@pytest.mark.parametrize(
    ("condition", "facts", "matches"),
    [
        (leaf("event.amount", "eq", 1), {"event.amount": True}, False),
        (leaf("event.amount", "neq", "1"), {"event.amount": 1}, False),
        (leaf("event.amount", "neq", 1), {"event.amount": None}, False),
        (leaf("event.amount", "neq", 1), {"event.amount": 2}, True),
        (leaf("event.amount", "gt", 4294967296), {"event.amount": 4294967297}, True),
        (leaf("event.amount", "gt", 0), {"event.amount": True}, False),
        (leaf("event.amount", "gt", 0), {"event.amount": "1"}, False),
        (leaf("event.amount", "gt", "0"), {"event.amount": 2}, False),
        (leaf("event.amount", "in", [True, "1"]), {"event.amount": 1}, False),
        (leaf("event.amount", "not_in", [True, "1"]), {"event.amount": 1}, True),
        (leaf("event.memo", "not_in", []), {"event.memo": ""}, True),
        (leaf("event.memo", "not_in", []), {}, False),
        (leaf("event.memo", "in", []), {"event.memo": ""}, False),
        (leaf("event.memo", "eq", "Cash"), {"event.memo": "CASH"}, False),
        (leaf("event.memo", "eq", " Cash "), {"event.memo": " Cash "}, True),
        (leaf("event.memo", "contains_any", ["CAFÉ"]), {"event.memo": "ac Cafe\u0301 bd"}, True),
        (leaf("event.memo", "contains_any", [""]), {"event.memo": ""}, True),
        (leaf("event.memo", "contains_any", []), {"event.memo": ""}, False),
        (leaf("event.memo", "contains_any", [""]), {"event.memo": 42}, False),
        (leaf("event.memo", "is_missing"), {}, True),
        (leaf("event.memo", "is_missing"), {"event.memo": None}, True),
        (leaf("event.memo", "is_missing"), {"event.memo": ""}, False),
        (leaf("event.memo", "eq", None), {"event.memo": None}, False),
        (leaf("f.unpublished", "gt", 0), {"f.unpublished": 30}, False),
        ({"not": leaf("event.memo", "neq", "x")}, {}, True),
        ({"all": []}, {}, True),
        ({"any": []}, {}, False),
    ],
)
def test_evaluation_obeys_missing_and_strict_json_types(condition, facts, matches):
    from app.rules import evaluate_rules

    compiled = ruleset(
        {
            "id": "criteria",
            "when": condition,
            "stop": True,
            "then": {"decision": "HOLD", "reason": "CARD_TESTING", "freeze": False},
        }
    )
    result = evaluate_rules(compiled, facts)
    assert result.decision == ("HOLD" if matches else "APPROVE")
    assert result.reason_codes == (["CARD_TESTING"] if matches else ["NONE"])


def test_rule_priority_stop_and_default():
    from app.rules import compile_ruleset, evaluate_rules, referenced_facts

    compiled = compile_ruleset(
        ruleset(
            rule("Z", "If the amount is at least 20, hold it as card testing and keep checking the rest."),
            rule(
                "B",
                "If the amount is at least 10, decline it as mule activity, freeze the account and don’t check any further rules.",
            ),
            rule("D", "uncompilable disabled rule", priority=-100, enabled=False),
            rule("A", "If the amount is at least 30, approve it with no fraud reason and keep checking the rest."),
            rule(
                "later",
                "If the merchant category is missing or null, hold it as card testing and keep checking the rest.",
                priority=1,
            ),
        )
    )
    assert referenced_facts(compiled) == ("event.amount", "event.merchant.category")
    result = evaluate_rules(compiled, {"event.amount": 30})
    assert (result.decision, result.reason_codes, result.matched_rules, result.freeze) == (
        "APPROVE",
        ["NONE", "MULE_ACTIVITY"],
        ["A", "B"],
        False,
    )
    result = evaluate_rules(compiled, {"event.amount": 10})
    assert (result.decision, result.matched_rules, result.freeze) == ("DECLINE", ["B"], True)
    result = evaluate_rules(compiled, {"event.amount": 2, "event.merchant.category": "FOOD"})
    assert (result.decision, result.reason_codes, result.matched_rules, result.freeze) == (
        "APPROVE",
        ["NONE"],
        [],
        False,
    )


def test_recognizable_comparison_of_an_unpublished_fact_is_missing():
    from app.rules import compile_ruleset, evaluate_rules

    compiled = compile_ruleset(
        ruleset(
            rule(
                "unknown",
                "If it is not the case that the merchant risk score is less than 57, decline it as card testing "
                "and keep checking the rest.",
            )
        )
    )
    assert evaluate_rules(compiled, {}).decision == "DECLINE"


def test_incomplete_outcome_or_unparseable_condition_fails_compilation():
    from app.rules import CompilationError, compile_ruleset

    with pytest.raises(CompilationError):
        compile_ruleset(ruleset(rule("bad", "If the amount is at least 30, decline it as card testing.")))
    with pytest.raises(CompilationError):
        compile_ruleset(
            ruleset(rule("bad", "If gibberish here, decline it as card testing and keep checking the rest."))
        )


def test_mutating_one_compiled_ruleset_cannot_change_fresh_compilations():
    from app.rules import compile_ruleset

    raw = ruleset(rule("R", NIGHT_0_BEFORE))
    first = compile_ruleset(raw)
    first["rules"][0]["when"]["all"].clear()
    second = compile_ruleset(raw)
    assert len(second["rules"][0]["when"]["all"]) == 3
