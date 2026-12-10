import pytest

from .support import api, ruleset, send, start
from .test_rules_keywords import compile_condition


@pytest.mark.parametrize(
    "phrase",
    [
        "the memo equals \ue000999\ue001",
        'the memo equals "\\ud800"',
        'the memo equals "\\udfff"',
        "the amount equals " + "9" * 4301,
        "the number of failed logins by this customer in the last " + "9" * 4301 + " minutes is at least 2",
        "it is not the case that " * 6 + "the amount is less than 5",
        "it is not the case that " * 650 + "the amount is less than 5",
        "the memo is one of these: " + '"value", ' * 650 + "unquoted invalid value",
        "all of these: " + "unparseable and " * 350 + "the amount is less than 5",
    ],
    ids=[
        "placeholder",
        "low-surrogate",
        "high-surrogate",
        "large-threshold",
        "large-window",
        "six-levels",
        "deep",
        "wide-list",
        "wide-group",
    ],
)
def test_invalid_spoken_operands_raise_compilation_error(phrase):
    from app.rules import CompilationError

    with pytest.raises(CompilationError):
        compile_condition(phrase)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_invalid_inner_unicode_in_ruleset_returns_422(tmp_path):
    text = 'If the memo is "\\ud800", hold it with no fraud reason and keep checking the rest.'
    async with api(tmp_path / "events.db") as client:
        response = await send(client, start(rules=ruleset(text)), status=422)
    assert response == {"error": "COMPILATION_FAILED"}


def test_quoted_private_use_characters_and_surrogate_pairs_remain_valid_values():
    leaf = compile_condition('the memo is one of these: "\ue000999\ue001", "\\ud83d\\udc4b"')
    assert leaf == {"fact": "event.memo", "op": "in", "value": ["\ue000999\ue001", "👋"]}


def test_five_condition_levels_compile():
    leaf = {"fact": "event.amount", "op": "lt", "value": 5}
    for _ in range(5):
        leaf = {"not": leaf}
    assert compile_condition("it is not the case that " * 5 + "the amount is less than 5") == leaf


def test_wide_list_of_valid_literals_preserves_every_value():
    values = [f"value {i}" for i in range(650)]
    compiled = compile_condition("the memo is one of these: " + ", ".join(f'"{value}"' for value in values))
    assert compiled == {"fact": "event.memo", "op": "in", "value": values}


def test_rule_threshold_at_the_input_integer_limit_compiles():
    numeric = "9" * 4300
    result = compile_condition(f"the amount is more than {numeric} Taka")
    assert (result["fact"], result["op"], result["value"]) == ("event.amount", "gt", int(numeric))
