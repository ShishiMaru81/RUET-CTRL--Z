import pytest


def compile_condition(phrase):
    from app.rules import compile_ruleset

    ruleset = compile_ruleset(
        {
            "version": "keyword-coverage",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "r",
                    "priority": 0,
                    "enabled": True,
                    "text": f"If {phrase}, approve it with no fraud reason, and keep checking the rest.",
                }
            ],
        }
    )
    return ruleset["rules"][0]["when"]


@pytest.mark.parametrize(
    ("fact", "phrase"),
    [
        (
            "f.agents_90m",
            "the number of distinct MFS agents behind this account's cash-outs in the preceding 90 minutes, counting this cash-out too if it qualifies",
        ),
        ("f.bills_20m", "the count of earlier bills paid by the same account in the last 20 minutes"),
        ("f.card_30m", "how many previous charges on this card occurred in the past 30 minutes"),
        (
            "f.card_cnt_5m",
            "the number of card purchases made with the same card in the 5 minutes before this transaction",
        ),
        ("f.card_count_10m", "the count of prior card transactions on this card in the preceding 10 minutes"),
        (
            "f.card_max_120m",
            "the largest payment with this card over the preceding 120 minutes, including this one if it qualifies",
        ),
        ("f.card_max_30m", "the highest amount among earlier card payments on this card in the past 30 minutes"),
        ("f.card_txn_15m", "how many times this card has already been charged in the previous 15 minutes"),
        (
            "f.cash_count_60m",
            "the number of earlier mobile financial services cash withdrawals by this customer in the last 60 minutes",
        ),
        ("f.cash_max_45m", "the biggest earlier MFS cash-out from the same account in the preceding 45 minutes"),
        (
            "f.cashouts_10m",
            "the count of MFS cash withdrawals already made from this account in the past 10 minutes",
        ),
        (
            "f.cp_senders_30m",
            "the number of distinct sending accounts transferring to this recipient account during the last 30 minutes, including this transfer",
        ),
        (
            "f.cust_amt_60m",
            "the combined amounts of this customer's earlier transfers or logins in the past 60 minutes",
        ),
        (
            "f.dev_big_60m",
            "the count of prior transfers or MFS cash-outs of at least 10000 Taka on this device in the past 60 minutes",
        ),
        ("f.dev_fail_30m", "the number of unsuccessful sign-ins from this device in the previous 30 minutes"),
        (
            "f.dev_people_60m",
            "the number of different customers who signed in or transferred using this device in the previous 60 minutes",
        ),
        ("f.devices_60m", "the number of unique devices this customer logged in from in the preceding 60 minutes"),
        ("f.failed_25m", "the count of failed login attempts by this customer in the previous 25 minutes"),
        *[
            (
                f"f.failed_logins_{window}m",
                f"the customer's unsuccessful sign-in count in the preceding {window} minutes",
            )
            for window in (20, 30, 45, 60)
        ],
        ("f.mins_since_device_change", "how many full minutes have passed since the customer switched devices"),
        ("f.mins_since_fail", "the time in whole minutes since this customer's latest failed login"),
        ("f.mins_since_login", "the minutes elapsed since the customer's last successful sign-in"),
        (
            "f.mins_since_out",
            "the minutes since this account last made a transfer, MFS cash-out, card payment, or bill payment",
        ),
        ("f.mins_since_reset", "how many minutes ago this customer last reset their password"),
        ("f.mins_since_sim_swap", "how many minutes passed since the customer's most recent SIM replacement"),
        (
            "f.out_cnt_60m",
            "the number of earlier transfers, MFS cash-outs, payments with a card and bill payments on this account in the last 60 minutes",
        ),
        *[
            (
                f"f.out_count_{window}m",
                f"the number of prior transfers, MFS cash-outs, card payments, or bill payments from this account in the previous {window} minutes",
            )
            for window in (10, 15, 20, 25, 30)
        ],
        (
            "f.out_new_sum_90m",
            "the total Taka already sent to recipients this account had never paid before in the preceding 90 minutes of transfers",
        ),
        (
            "f.out_sum_30m_inc",
            "the combined amount of transfers, MFS cash-outs, card payments, or bill payments from this account in the previous 30 minutes, including the present payment if it qualifies",
        ),
        *[
            (
                f"f.out_sum_{window}m",
                f"the aggregate Taka of earlier transfers, MFS cash-outs, card payments and bill payments charged to this account in the last {window} minutes",
            )
            for window in (15, 30, 60, 90)
        ],
        (
            "f.payers_60m",
            "the number of different sender accounts that previously transferred to the same payee account in the last 60 minutes, excluding this transfer",
        ),
        (
            "f.senders_15m",
            "the count of unique accounts sending transfers to this payee account in the prior 15 minutes, counting this transfer as well",
        ),
        (
            "f.senders_to_cp_60m",
            "the number of different sender accounts that transferred to the same payee account in the last 60 minutes, including this transfer",
        ),
        (
            "f.small_card_10m",
            "the count of earlier card purchases of 100 Taka or less on this same card in the preceding 10 minutes",
        ),
        ("f.tr_max_60m", "the largest amount of an earlier transfer from this account in the last 60 minutes"),
    ],
)
def test_keyword_table_quantitative_features(fact, phrase):
    assert compile_condition(f"{phrase} is at least 3") == {"fact": fact, "op": "gte", "value": 3}


@pytest.mark.parametrize(
    ("fact", "phrase"),
    [
        ("f.last_memo", "the note on this account's latest earlier transfer"),
        ("f.last_out_memo", "the memo on the most recent earlier transfer or MFS cash-out from the same account"),
        ("f.last_reset_method", "the method used for the customer's most recent password reset"),
        ("f.new_device", "the new device ID from the customer's latest device change"),
        ("event.account_id", "the ID of the customer's own account"),
        ("event.customer.id", "the identifier of the customer"),
        ("event.customer.home_geo", "the customer's usual city or district"),
        ("event.geo", "the location where this transaction occurred"),
        ("event.device_id", "the ID of the device used for this event"),
        ("event.memo", "the note the customer wrote on this transfer"),
        ("event.counterparty.account_id", "the recipient account ID"),
        ("event.counterparty.bank", "the bank of the payee"),
        ("event.counterparty.name", "the recipient's name"),
        ("event.counterparty.first_seen", "the calendar date on which the customer first paid the payee"),
        ("event.agent_id", "the agent who handed out the MFS cash"),
        ("event.card_id", "the identifier of the card used for the payment"),
        ("event.merchant.id", "the identity of the merchant"),
        ("event.merchant.category", "what the merchant sells"),
        ("event.merchant.country", "the country of the merchant"),
        ("event.biller_category", "the kind of bill being paid"),
        ("event.source", "who paid the salary"),
        ("event.source_country", "the country the remittance came from"),
        ("event.old_device_id", "the device this customer used before the current device change"),
        ("event.new_device_id", "the device ID after this device change"),
        ("event.method", "how the password was reset"),
        ("event.beneficiary.account_id", "the account just saved as a beneficiary"),
        ("event.beneficiary.bank", "the bank of the saved beneficiary"),
        ("event.beneficiary.name", "the saved payee's name"),
    ],
)
def test_keyword_table_string_features_and_fields(fact, phrase):
    assert compile_condition(f'{phrase} is equal to " রাখা  "') == {
        "fact": fact,
        "op": "eq",
        "value": " রাখা  ",
    }


@pytest.mark.parametrize(
    ("fact", "phrase", "operator", "value"),
    [
        ("event.type", "this is a mobile financial services cash-out", "eq", "MFS_CASHOUT"),
        ("event.type", "the event is a bill payment", "eq", "BILL_PAY"),
        ("event.type", "this is an incoming remittance", "eq", "REMITTANCE_IN"),
        ("event.type", "it's a payment with a card", "eq", "CARD_TXN"),
        (
            "event.type",
            "the event type is one of these: beneficiary add and password reset",
            "in",
            ["BENEFICIARY_ADD", "PASSWORD_RESET"],
        ),
        (
            "event.type",
            "the event is none of these: login, device change, SIM swap, salary credit, or analyst verdict",
            "not_in",
            ["LOGIN", "DEVICE_CHANGE", "SIM_SWAP", "SALARY_CREDIT", "ANALYST_VERDICT"],
        ),
        ("event.customer.segment", "the customer belongs to the expatriate family segment", "eq", "EXPAT_FAMILY"),
        (
            "event.customer.segment",
            "the customer is one of these: student, salaried, business, elderly, general",
            "in",
            ["STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "GENERAL"],
        ),
        ("event.customer.age_band", "the customer is aged 60 or more", "eq", "60+"),
        ("event.customer.age_band", "the customer's age band is 18 to 25", "eq", "18-25"),
        (
            "event.customer.age_band",
            "the customer's age band is none of these: 26 to 35, 36 to 45, or 46 to 59",
            "not_in",
            ["26-35", "36-45", "46-59"],
        ),
        ("event.customer.account_age_days", "the customer's account was opened 12 days ago or more", "gte", 12),
        (
            "event.customer.last_active_days",
            "it has been at least 50 days since this customer was last active",
            "gte",
            50,
        ),
        (
            "event.customer.avg_monthly_out",
            "the customer's typical monthly outgoing amount is no more than 3000",
            "lte",
            3000,
        ),
        ("event.rail", "this payment was sent by RTGS", "eq", "RTGS"),
        (
            "event.rail",
            "the transfer rail is one of these: BEFTN, NPSB, and an internal transfer",
            "in",
            ["BEFTN", "NPSB", "INTERNAL"],
        ),
        ("event.entry_mode", "the card was used at a point of sale", "eq", "POS"),
        ("event.entry_mode", "the card payment was made online", "eq", "ONLINE"),
        ("event.success", "whether the sign-in worked equals false", "eq", False),
        ("event.ref_seq", "the earlier sequence number named in the analyst verdict is greater than 9", "gt", 9),
        ("event.verdict", "the analyst's verdict is legitimate", "eq", "LEGIT"),
        ("event.verdict", "the analyst's verdict is not equal to fraud", "neq", "FRAUD"),
        ("account.balance", "what is still available for this customer to spend is less than 500 Taka", "lt", 500),
        ("txn.hour", "the Dhaka clock hour when this payment happened is at least 21", "gte", 21),
        ("txn.geo_is_home", "whether the event is in the customer's home city equals false", "eq", False),
        ("txn.geo_is_home", "the transfer is in the customer's home city", "eq", True),
        (
            "txn.amount_pct_of_monthly_avg",
            "the amount is at least 200 percent of what the customer spends in an average month",
            "gte",
            200,
        ),
        (
            "counterparty.is_new",
            "this is a transfer to a recipient this customer has never paid before",
            "eq",
            True,
        ),
        (
            "counterparty.first_seen_days",
            "this customer first paid this payee at least 30 calendar days ago",
            "gte",
            30,
        ),
        (
            "counterparty.confirmed_fraud",
            "the payee has been confirmed as a fraudster by the analysts",
            "eq",
            True,
        ),
        (
            "counterparty.mins_since_beneficiary_add",
            "the latest addition of this payee as a beneficiary was no more than 60 minutes ago",
            "lte",
            60,
        ),
    ],
)
def test_keyword_table_enum_booleans_and_builtins(fact, phrase, operator, value):
    assert compile_condition(phrase) == {"fact": fact, "op": operator, "value": value}


@pytest.mark.parametrize(
    "phrase",
    [
        "the failed login count from this customer over the previous 27 minutes is at least 2",
        "the earlier count of card purchases of 200 Taka or less on this card in the past 10 minutes is at least 2",
        "the total Taka of cash-outs and transfers from this account in the last 30 minutes is at least 9000",
        "the number of incoming remittances to this account in the last 25 minutes is at least 2",
        "the count of transfers and MFS cash-outs of at least 5000 Taka from this device in the last 60 minutes is at least 2",
        "the count of distinct sender accounts to this payee in the last 15 minutes without counting this transfer is at least 2",
        "the number of total sign-ins to this account in the last 30 minutes is at least 2",
    ],
)
def test_unpublished_windows_and_filters_are_missing_facts(phrase):
    from app.rules import evaluate_rules

    condition = compile_condition(phrase)
    result = evaluate_rules(
        {
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "unpublished",
                    "when": condition,
                    "stop": True,
                    "then": {"decision": "HOLD", "reason": "NONE", "freeze": False},
                }
            ],
        },
        {condition["fact"]: 100000},
    )
    assert result.matched_rules == []
