import pytest

from .test_rules_keywords import compile_condition


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        (
            "this account has already made exactly 3 outgoing payments (transfers, MFS cash-outs, card purchases or bill payments) in the last 20 minutes",
            {"fact": "f.out_count_20m", "op": "eq", "value": 3},
        ),
        (
            "the customer has tried to log on without success at least 3 times in the preceding 25 minutes",
            {"fact": "f.failed_25m", "op": "gte", "value": 3},
        ),
        (
            "at least 20 minutes have elapsed since the customer last logged in successfully",
            {"fact": "f.mins_since_login", "op": "gte", "value": 20},
        ),
        (
            "the number of bills this account paid in the previous 20-minute window is at least 3",
            {"fact": "f.bills_20m", "op": "gte", "value": 3},
        ),
        (
            "how many purchases the customer made with this same card in the previous 10 minutes is at least 3",
            {"fact": "f.card_count_10m", "op": "gte", "value": 3},
        ),
        (
            "how many devices the same customer signed in from during the preceding 60 minutes is at least 3",
            {"fact": "f.devices_60m", "op": "gte", "value": 3},
        ),
        (
            "how many people have logged in or transferred using this device in the past 60 minutes is at least 3",
            {"fact": "f.dev_people_60m", "op": "gte", "value": 3},
        ),
        (
            "how many accounts previously sent a transfer to this same recipient account in the last 60 minutes is at least 3",
            {"fact": "f.payers_60m", "op": "gte", "value": 3},
        ),
        (
            "how much Taka this account already paid by transfer, MFS cash-out, card payment or bill payment during the past 15 minutes is at least 3",
            {"fact": "f.out_sum_15m", "op": "gte", "value": 3},
        ),
        (
            "how much money these previous card payments, MFS cash-outs, bill payments and transfers cost this account in the previous 30 minutes, with the present event counted as well, is at least 3",
            {"fact": "f.out_sum_30m_inc", "op": "gte", "value": 3},
        ),
        (
            "the customer is in the business segment",
            {"fact": "event.customer.segment", "op": "eq", "value": "BUSINESS"},
        ),
        (
            "the customer is in the 46 to 59 age band",
            {"fact": "event.customer.age_band", "op": "eq", "value": "46-59"},
        ),
        ("this payment is via BEFTN", {"fact": "event.rail", "op": "eq", "value": "BEFTN"}),
        ("the amount paid to the merchant is 5 Taka or more", {"fact": "event.amount", "op": "gte", "value": 5}),
        (
            "the number of Taka being transferred is 500 or less",
            {"fact": "event.amount", "op": "lte", "value": 500},
        ),
        ('the originating account is equal to "A-17"', {"fact": "event.account_id", "op": "eq", "value": "A-17"}),
        (
            'the country where the incoming remittance originated is equal to "AE"',
            {"fact": "event.source_country", "op": "eq", "value": "AE"},
        ),
        (
            "the analysts have determined this recipient to be a fraudster",
            {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True},
        ),
        (
            "the payment location differs from the customer's usual district",
            {"fact": "txn.geo_is_home", "op": "eq", "value": False},
        ),
    ],
)
def test_paraphrases_preserve_the_named_value(phrase, expected):
    assert compile_condition(phrase) == expected


@pytest.mark.parametrize("qualifier", ["this payment is included", "the current payment is also counted"])
def test_passive_inclusion_uses_the_inclusive_window(qualifier):
    condition = compile_condition(
        "the sum of transfers, MFS cash-outs, card payments or bill payments from the same account "
        f"in the 30 minutes before this event ({qualifier}) is at least 20 Taka"
    )
    assert condition == {"fact": "f.out_sum_30m_inc", "op": "gte", "value": 20}


@pytest.mark.parametrize("qualifier", ["this payment is excluded", "the current payment is not counted"])
def test_passive_exclusion_leaves_an_unpublished_window_missing(qualifier):
    condition = compile_condition(
        "the largest amount of earlier card payments on this card in the 120 minutes before this event "
        f"({qualifier}) is at least 20 Taka"
    )
    assert condition["fact"].startswith("unknown.")


def test_explicit_either_group_ends_before_outside_conjunction():
    assert compile_condition(
        'either the merchant sells "GROCERY" or the amount is at least 100, and the memo is missing or null',
    ) == {
        "all": [
            {
                "any": [
                    {"fact": "event.merchant.category", "op": "eq", "value": "GROCERY"},
                    {"fact": "event.amount", "op": "gte", "value": 100},
                ]
            },
            {"fact": "event.memo", "op": "is_missing", "value": None},
        ]
    }


def test_both_of_these_intro_and_spoken_ordinal_children():
    assert compile_condition(
        "both of these conditions are met: first the payment is online; second the payment amount is less than 120",
    ) == {
        "all": [
            {"fact": "event.entry_mode", "op": "eq", "value": "ONLINE"},
            {"fact": "event.amount", "op": "lt", "value": 120},
        ]
    }


def test_a_list_does_not_prune_a_preceding_unpublished_condition():
    parsed = compile_condition(
        "the risk score is at least 50 and the transfer rail is one of these: NPSB and RTGS"
    )
    assert set(parsed) == {"all"}
    assert parsed["all"][0]["fact"].startswith("unknown.")
    assert parsed["all"][1] == {"fact": "event.rail", "op": "in", "value": ["NPSB", "RTGS"]}
