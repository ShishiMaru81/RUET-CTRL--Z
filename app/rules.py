"""Compile the bank's spoken rules and evaluate their typed conditions.

The deterministic English grammar uses phrase patterns and the published keyword
table. Unseen paraphrases can require another pattern. A parseable comparison with
an unresolved fact reads a missing value. Unsupported syntax raises CompilationError.
"""

from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
import operator
import unicodedata

from .compiler_syntax import CompilationError, parse_rule
from .features import DERIVED_FACT_NAMES, EVENT_FIELD_NAMES


PARSER_VERSION = 2
_KNOWN_FACTS = DERIVED_FACT_NAMES | EVENT_FIELD_NAMES


@dataclass(slots=True)
class RuleResult:
    decision: str
    reason_codes: list[str]
    matched_rules: list[str]
    freeze: bool


@lru_cache(maxsize=512)
def _compile_text(version: int, text: str) -> dict:
    return parse_rule(text)


def compile_ruleset(raw: dict) -> dict:
    """Return JSON-ready rules in their evaluation order."""
    rules = []
    for rule in sorted(raw["rules"], key=lambda item: (item["priority"], item["id"])):
        if not rule["enabled"]:
            continue
        try:
            parsed = deepcopy(_compile_text(PARSER_VERSION, rule["text"]))
        except CompilationError as exc:
            raise CompilationError(f"{rule['id']}: {exc}") from exc
        rules.append({"id": rule["id"], "priority": rule["priority"], "enabled": True, **parsed})
    return {"version": raw["version"], "default": dict(raw["default"]), "rules": rules}


def _condition_facts(condition):
    if "fact" in condition:
        yield condition["fact"]
    elif "not" in condition:
        yield from _condition_facts(condition["not"])
    else:
        for child in condition.get("all", condition.get("any", [])):
            yield from _condition_facts(child)


def referenced_facts(compiled: dict) -> tuple[str, ...]:
    """Return unique facts in first-reference order, also behind stop rules."""
    return tuple(
        dict.fromkeys(
            fact
            for rule in compiled["rules"]
            if rule.get("enabled", True)
            for fact in _condition_facts(rule["when"])
        )
    )


_NUMERIC_COMPARISONS = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le}


def _is_number(value):
    return type(value) in (int, float)


def _same_json_type(left, right):
    return type(left) is type(right) or (_is_number(left) and _is_number(right))


def _json_equal(left, right):
    if not _same_json_type(left, right):
        return False
    if type(left) is list:
        return len(left) == len(right) and all(_json_equal(x, y) for x, y in zip(left, right))
    if type(left) is dict:
        return left.keys() == right.keys() and all(_json_equal(left[key], right[key]) for key in left)
    return left == right


def _contains_any(actual, candidates):
    if type(actual) is not str or type(candidates) is not list:
        return False
    if any(type(candidate) is not str for candidate in candidates):
        return False
    text = unicodedata.normalize("NFC", actual).lower()
    return any(unicodedata.normalize("NFC", candidate).lower() in text for candidate in candidates)


def _matches(condition, facts):
    if "all" in condition:
        return all(_matches(child, facts) for child in condition["all"])
    if "any" in condition:
        return any(_matches(child, facts) for child in condition["any"])
    if "not" in condition:
        return not _matches(condition["not"], facts)

    fact = condition["fact"]
    actual = facts.get(fact) if fact in _KNOWN_FACTS else None
    op = condition["op"]
    if op == "is_missing":
        return actual is None
    if actual is None or type(actual) not in (str, int, float, bool, list, dict):
        return False
    expected = condition["value"]
    if op in ("eq", "neq"):
        if not _same_json_type(actual, expected):
            return False
        return _json_equal(actual, expected) == (op == "eq")
    if op in _NUMERIC_COMPARISONS:
        return _is_number(actual) and type(expected) is int and _NUMERIC_COMPARISONS[op](actual, expected)
    if op in ("in", "not_in"):
        if type(expected) is not list:
            return False
        return any(_json_equal(actual, candidate) for candidate in expected) == (op == "in")
    return op == "contains_any" and _contains_any(actual, expected)


def evaluate_rules(compiled: dict, facts: dict) -> RuleResult:
    """Evaluate enabled rules, using the first matching decision."""
    decision = None
    reasons = []
    matched = []
    freeze_decline = False
    for rule in compiled["rules"]:
        if not rule.get("enabled", True) or not _matches(rule["when"], facts):
            continue
        outcome = rule["then"]
        if decision is None:
            decision = outcome["decision"]
        reasons.append(outcome["reason"])
        matched.append(rule["id"])
        freeze_decline |= outcome["decision"] == "DECLINE" and outcome.get("freeze", False)
        if rule["stop"]:
            break
    if decision is None:
        default = compiled["default"]
        return RuleResult(default["decision"], [default["reason"]], [], False)
    return RuleResult(decision, reasons, matched, decision == "DECLINE" and freeze_decline)
