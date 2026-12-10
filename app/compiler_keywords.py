"""Ground the desk's descriptions in the published rule-language keyword table."""

import re

_CARD_COUNTS = {5: "card_cnt_5m", 10: "card_count_10m", 15: "card_txn_15m", 30: "card_30m"}
_FAILED_COUNTS = {n: f"failed_logins_{n}m" for n in (20, 30, 45, 60)} | {25: "failed_25m"}
_OUT_COUNTS = {n: f"out_count_{n}m" for n in (10, 15, 20, 25, 30)} | {60: "out_cnt_60m"}
_OUT_SUMS = {n: f"out_sum_{n}m" for n in (15, 30, 60, 90)}
_SENDER_COUNTS = {
    (15, True): "senders_15m",
    (30, True): "cp_senders_30m",
    (60, False): "payers_60m",
    (60, True): "senders_to_cp_60m",
}
_ENUM_NAMES = {
    "event.type": {
        "LOGIN": r"log[ -]?in(?: attempt)?|sign[ -]?in(?: attempt)?",
        "DEVICE_CHANGE": r"(?:device (?:change|switch|replacement)|(?:change|switch) of device)",
        "SIM_SWAP": r"sim(?: card)? (?:swap|change|replacement)|(?:swap|replacement) of (?:the )?sim(?: card)?",
        "PASSWORD_RESET": r"password reset|reset of (?:the )?password",
        "BENEFICIARY_ADD": r"beneficiary add(?:ition)?|(?:adding|saving|addition of) (?:a |the )?(?:new )?(?:payee|beneficiary)",
        "TRANSFER": r"(?:(?:outgoing|bank|money|funds?) )?transfer|(?:sending|wiring) money(?: to (?:a |the )?payee)?",
        "MFS_CASHOUT": r"(?:(?:mfs|mobile (?:money|financial services)) )?cash[ -]?(?:out|withdrawal)|cash withdrawal (?:through|from|at) (?:an? )?mfs agent",
        "CARD_TXN": r"card (?:payment|purchase|charge|transaction)|(?:payment|purchase) (?:using|with|on) (?:a |the )?card",
        "BILL_PAY": r"bill (?:payment|pay)|payment of (?:a |the )?bill|paying (?:a |the )?bill",
        "SALARY_CREDIT": r"salary (?:credit|payment|deposit)|(?:credit|deposit) of (?:a |the )?salary|(?:an? )?incoming salary",
        "REMITTANCE_IN": r"incoming (?:foreign )?remittance|(?:foreign )?remittance(?: from abroad)?|money (?:coming in|sent from) abroad",
        "ANALYST_VERDICT": r"(?:analyst(?:s)?(?:'s)? )?verdict|verdict from (?:the )?analysts?",
    },
    "event.customer.segment": {
        "STUDENT": r"students?|studying",
        "SALARIED": r"salaried(?: employees?)?|salary (?:earners?|workers?)",
        "BUSINESS": r"business(?: owners?)?|businesspeople|businesspersons?",
        "ELDERLY": r"elderly|senior(?: citizens?)?|older adults?",
        "EXPAT_FAMILY": r"expat(?:riate)? (?:family|families)|(?:the )?famil(?:y|ies) of (?:expats?|expatriates?)",
        "GENERAL": r"general|regular|general population",
    },
    "event.customer.age_band": {
        "18-25": r"(?:from |between )?18\s*(?:-|to|through|and)\s*25(?: years? old)?",
        "26-35": r"(?:from |between )?26\s*(?:-|to|through|and)\s*35(?: years? old)?",
        "36-45": r"(?:from |between )?36\s*(?:-|to|through|and)\s*45(?: years? old)?",
        "46-59": r"(?:from |between )?46\s*(?:-|to|through|and)\s*59(?: years? old)?",
        "60+": r"60\s*\+|60(?: years?(?: of age| old)?)? or (?:more|older|above)|at least 60(?: years?(?: old)?)?",
    },
    "event.rail": {
        "NPSB": r"npsb|national payment switch bangladesh",
        "BEFTN": r"beftn|bangladesh electronic funds transfer network",
        "RTGS": r"rtgs|real[ -]time gross settlement",
        "INTERNAL": r"internal(?: transfer)?|within (?:the |this )?bank|same[ -]bank(?: transfer)?|(?:an? )?on[ -]us transfer|(?:to )?another account at (?:the |this )?bank",
    },
    "event.entry_mode": {
        "ONLINE": r"online|internet|web|e-commerce|on(?:line| the internet)",
        "POS": r"pos|point[ -]of[ -]sale(?: terminal)?|at (?:a |the )?point[ -]of[ -]sale|in[ -]store|in person",
    },
    "event.verdict": {
        "FRAUD": r"fraud|fraudulent|a fraud",
        "LEGIT": r"legit|legitimate|genuine|non[ -]?fraudulent",
    },
}


def enum_value(fact, phrase):
    phrase = re.sub(r"^(?:(?:the|an?|by|via|in|from|under) )+", "", phrase.strip())
    if fact == "event.customer.segment":
        phrase = re.sub(r"\s+(?:customers?|segment|category)$", "", phrase)
    elif fact == "event.customer.age_band":
        phrase = re.sub(r"^(?:aged |age |ages |the age band )", "", phrase)
        phrase = re.sub(r"\s+(?:age band|band)$", "", phrase)
    elif fact == "event.rail":
        phrase = re.sub(r"\s+(?:rail|network|channel)$", "", phrase)
    for value, pattern in _ENUM_NAMES.get(fact, {}).items():
        if re.fullmatch(pattern, phrase) or phrase == value.lower().replace("_", " "):
            return value
    return None


def _has(text, pattern):
    return re.search(pattern, text) is not None


_EVENT_MARKERS = {
    "transfer": r"\b(?:transfers?|transferred|transferring|wires?|wired|sent money|sending money)\b",
    "cash": r"\b(?:cash[ -]?outs?|cash withdrawals?|mfs(?: agents?)?|mobile (?:financial services|money) (?:cash|agents?))\b",
    "card": (
        r"\b(?:card (?:payments?|purchases?|charges?|transactions?)|"
        r"(?:payments?|purchases?|charges?|transactions?)\b.*?\b(?:on|with|using) "
        r"(?:(?:a|the|this|that|same|their|credit|debit|payment) )*card|"
        r"(?:this|that|the same|their) (?:credit |debit |payment )?card\b.*?\b(?:charged|used to (?:buy|pay))|"
        r"(?:buy|pay|paid)\b.*?\b(?:on|with|using) (?:(?:a|the|this|that|same|their|credit|debit|payment) )*card)\b"
    ),
    "bill": (
        r"\b(?:bill (?:payments?|pays?)|bills?\b(?: (?:was|were)| this account| by the (?:same )?account)? (?:paid|settled)|"
        r"payments? of (?:a |the )?bills?|pa(?:y|id|ying) (?:a |the )?bills?)\b"
    ),
    "login": r"\b(?:log[ -]?(?:ins?|ons?)|log(?:ged|ging)? (?:in|on)|sign[ -]?(?:ins?|ons?)|sign(?:ed|ing)? (?:in|on)|authenticat(?:ion attempts?|ed|ing))\b",
    "swap": r"\b(?:sim(?: card)?\b.*\b(?:swap(?:s|ped|ping)?|replace(?:s|d|ment|ments)?|chang(?:e|es|ed|ing))|(?:swap(?:s|ped|ping)?|replac(?:e|es|ed|ing|ement)|chang(?:e|es|ed|ing))\b.*\bsim(?: card)?)\b",
    "reset": r"\b(?:password(?:s)?\b.*\breset(?:s|ting)?|reset(?:s|ting)?\b.*\bpasswords?)\b",
    "device_change": r"\b(?:device (?:chang(?:e|es|ed|ing)|switch(?:es|ed|ing)?|replacement)|(?:chang(?:e|es|ed|ing)|switch(?:es|ed|ing)?|moved|replac(?:ed|ing)) (?:to |the |their |his |her |a |new |old )*devices?)\b",
    "other": r"\b(?:salary (?:credit|payment|deposit)|(?:incoming )?remittances?|beneficiary add(?:ition)?|analyst verdict)\b",
}

_OUTGOING = {"transfer", "cash", "card", "bill"}
_PAYEE = r"\b(?:payee|recipient|beneficiary|destination|receiv(?:er|ing account))s?\b"
_ACCOUNT = r"\baccounts?\b"
_CUSTOMER = r"\b(?:customers?|account holders?|clients?|people|persons?|users?)\b"
_DEVICE = r"\b(?:devices?|handsets?|phones?)\b"
_MEMO = r"\b(?:memos?|notes?|remarks?|free text|payment descriptions?)\b"
_LATEST = r"\b(?:last|latest|most recent|previous|preceding)\b"
_EARLIER = r"\b(?:prior|earlier|previous|preceding|already|historic(?:al)?|last|latest|most recent|past)\b"
_FAILED = r"\b(?:fail(?:ed|ures?|s)?|unsuccessful|without (?:any )?success|did(?:n't| not) (?:work|succeed)|success (?:is |was |being |being equal to |equals? )?false)\b"
_SUCCESS = r"\b(?:successful(?:ly)?|succeeded|worked|success (?:is |was |being |being equal to |equals? )?true)\b"
_RECIPIENT_NEW = r"\b(?:new|first[ -]time|never (?:been )?paid|never (?:been )?sent|previously unpaid|not paid before|first (?:payment|transfer)|had not (?:yet )?paid)\b"
_UNIT_MINUTES = r"\b(\d+)\s*[- ]\s*(?:whole |full )?minutes?\b"
_AMOUNT_FILTER = (
    r"\b(?:at least|at most|no more than|more than|less than|greater than|under|over)\s+(?:the number )?\d+\b"
    r"|\b\d+\s*(?:taka\s*)?or (?:more|less)\b"
)


def _event_markers(phrase):
    events = {name for name, pattern in _EVENT_MARKERS.items() if _has(phrase, pattern)}
    # Compound descriptions of money-out always enumerate all four event types.
    if _has(phrase, r"\b(?:payments?|charges?) (?:on|with|using) (?:a |the )?card\b"):
        events.add("card")
    return events


def _current_event(phrase):
    current = r"(?:this|current|present|the current|the present) (?:one|event|transfer|withdrawal|cash[ -]?out|transaction|payment|charge|attempt|card payment)"
    if _has(
        phrase,
        rf"\b(?:exclud(?:e|es|ed|ing)|without (?:counting|including)|not (?:counting|including)|except|leaving out)\s+{current}\b"
        rf"|\b{current} (?:does not|doesn't|is not|isn't) (?:count(?:ed)?|included)\b"
        rf"|\b{current} (?:is )?(?:also )?excluded\b"
        r"|\b(?:only (?:earlier|previous)|(?:earlier|previous) (?:events|payments|transfers) only)\b",
    ):
        return False
    if _has(
        phrase,
        rf"\b(?:includ(?:e|es|ed|ing)|count(?:s|ed|ing)?|with|plus)\s+{current}\b"
        rf"|\b{current} (?:also |too )?counts?\b"
        rf"|\b{current} (?:is )?(?:also )?(?:counted|included)\b",
    ):
        return True
    return None


def _quantity(phrase):
    if _has(
        phrase,
        r"\b(?:different|distinct|unique|separate)\b|\b(?:how many|number of|count of) (?:sender |originating |sending )?(?:agents|accounts|customers|account holders|clients|persons|people|users|devices|handsets|phones)\b",
    ):
        return "distinct"
    if _has(phrase, r"\b(?:biggest|largest|maximum|max|highest|greatest|most expensive|peak)\b"):
        return "max"
    if _has(
        phrase,
        r"\b(?:sum|combined|aggregate|total (?:amount|taka|value|spent|sent|money|paid)|adds? up|how much (?:taka|money|was (?:sent|spent|paid)))\b",
    ):
        return "sum"
    return "count"


def _known_filter(phrase, direction, value):
    if direction == "at_least":
        return _has(phrase, rf"\b(?:at least {value}\b|{value}\s*(?:taka\s*)?or more\b)")
    return _has(phrase, rf"\b(?:(?:at most|no more than) {value}\b|{value}\s*(?:taka\s*)?or less\b)")


def _window_feature(phrase, window, events):
    current = _current_event(phrase)
    quantity = _quantity(phrase)
    customer = _has(phrase, _CUSTOMER)
    device = _has(phrase, _DEVICE)
    account = _has(phrase, _ACCOUNT)
    payee = _has(phrase, _PAYEE)
    filtered = _has(phrase, _AMOUNT_FILTER)

    if quantity == "distinct":
        if (
            payee
            and account
            and events <= {"transfer"}
            and _has(phrase, r"\b(?:senders?|sending|sent|payers?|transferr?(?:ed|ing)|transfers?|paid)\b")
        ):
            if current is None:
                current = window in (15, 30)
            return _SENDER_COUNTS.get((window, current))
        if window == 90 and events == {"cash"} and _has(phrase, r"\bagents?\b") and current is not False:
            return "agents_90m"
        if window == 60 and device and customer and current is not True:
            distinct = r"(?:different|distinct|unique|separate|how many|number of|count of)"
            if events == {"login", "transfer"} and _has(
                phrase, rf"\b{distinct} (?:customer|account holder|client|person|people|user)"
            ):
                return "dev_people_60m"
            if events == {"login"} and _has(phrase, rf"\b{distinct} (?:device|handset|phone)"):
                return "devices_60m"
        return None

    if events == _OUTGOING and not filtered:
        if quantity == "count" and current is not True:
            return _OUT_COUNTS.get(window)
        if quantity == "sum":
            if current is True:
                return "out_sum_30m_inc" if window == 30 else None
            return _OUT_SUMS.get(window)

    if events == {"card"}:
        if quantity == "max" and not filtered:
            if window == 30 and current is not True:
                return "card_max_30m"
            if window == 120 and current is not False:
                return "card_max_120m"
        if quantity == "count" and current is not True:
            if filtered:
                return "small_card_10m" if window == 10 and _known_filter(phrase, "at_most", 100) else None
            return _CARD_COUNTS.get(window)

    if current is True:
        return None
    if events == {"bill"} and quantity == "count" and window == 20 and not filtered:
        return "bills_20m"
    if events == {"cash"} and not filtered:
        if quantity == "max" and window == 45 and (account or not customer):
            return "cash_max_45m"
        if quantity == "count" and window == 10 and (account or not customer):
            return "cashouts_10m"
        if quantity == "count" and window == 60 and (customer or not account):
            return "cash_count_60m"
    if events == {"login"} and quantity == "count" and _has(phrase, _FAILED) and not filtered:
        if device and not customer:
            return "dev_fail_30m" if window == 30 else None
        if device and _has(
            phrase, r"\b(?:from|on|using|by) (?:this|the same|same|the current) (?:device|handset|phone)\b"
        ):
            return "dev_fail_30m" if window == 30 else None
        return _FAILED_COUNTS.get(window)
    if events == {"login", "transfer"} and quantity == "sum" and window == 60 and not filtered:
        return "cust_amt_60m"
    if (
        events == {"cash", "transfer"}
        and quantity == "count"
        and window == 60
        and device
        and _known_filter(phrase, "at_least", 10000)
    ):
        return "dev_big_60m"
    if events == {"transfer"} and not filtered:
        if quantity == "max" and window == 60 and not payee:
            return "tr_max_60m"
        if quantity == "sum" and window == 90 and payee and _has(phrase, _RECIPIENT_NEW + r"|\bmissing or null\b"):
            return "out_new_sum_90m"
    return None


def _historical_fact(phrase, unit):
    """Return the historical feature, or distinguish unpublished history from a current field."""
    events = _event_markers(phrase)
    windows = re.findall(_UNIT_MINUTES, phrase)
    if windows:
        feature = _window_feature(phrase, int(windows[0]), events) if len(windows) == 1 else None
        return True, f"f.{feature}" if feature else None
    if _has(phrase, _LATEST) and _has(phrase, _MEMO):
        return True, {
            frozenset({"transfer"}): "f.last_memo",
            frozenset({"transfer", "cash"}): "f.last_out_memo",
        }.get(frozenset(events))
    if (
        _has(phrase, _LATEST)
        and "reset" in events
        and _has(phrase, r"\b(?:method|channel|means|how(?! (?:many|long)))\b")
    ):
        return True, "f.last_reset_method"
    if _has(phrase, _LATEST) and "device_change" in events and _has(phrase, r"\b(?:new|after|switched to)\b"):
        return True, "f.new_device"
    time_description = _has(
        phrase,
        r"\b(?:minutes?|time)\b.*\b(?:since|ago|elapsed|passed)\b|\b(?:since|ago|elapsed|passed)\b.*\bminutes?\b",
    )
    timed_comparison = "minute" in unit and (_has(phrase, _EARLIER + r"|\b(?:ago|since)\b") or "ago" in unit)
    if time_description or timed_comparison:
        if "swap" in events:
            return True, "f.mins_since_sim_swap"
        if "reset" in events:
            return True, "f.mins_since_reset"
        if "device_change" in events:
            return True, "f.mins_since_device_change"
        if events == _OUTGOING:
            return True, "f.mins_since_out"
        if events == {"login"}:
            if _has(phrase, _FAILED):
                return True, "f.mins_since_fail"
            if _has(phrase, _SUCCESS + r"|\b(?:logged (?:in|on)|signed (?:in|on)|authenticated)\b"):
                return True, "f.mins_since_login"
        return True, None
    if (
        _has(phrase, _EARLIER)
        and _has(phrase, r"\b(?:seconds?|hours?|days?|windows?|amounts?|counts?|number of)\b")
        and events
    ):
        return True, None
    return False, None


def _builtin(phrase, unit):
    payee = _has(phrase, _PAYEE)
    if (
        payee
        and _has(phrase, r"\b(?:add(?:ed|ing|ition)?|sav(?:e|ed|ing)|register(?:ed|ing|ation)?)\b")
        and _has(phrase + " " + unit, r"\bminutes?\b")
    ):
        return "counterparty.mins_since_beneficiary_add"
    if (
        payee
        and _has(phrase, r"\bfirst (?:paid|sent|payment|transfer|visited)\b")
        and _has(phrase + " " + unit, r"\bdays?\b")
    ):
        return "counterparty.first_seen_days"
    if payee and _has(
        phrase,
        r"\b(?:confirmed|known|identified|marked|classified|determined|concluded)\b.*\b(?:fraud|fraudster|fraudulent)\b|\bfraudster\b.*\b(?:confirmed|known|identified|marked|classified)\b",
    ):
        return "counterparty.confirmed_fraud"
    if payee and not _has(
        phrase,
        r"\b(?:date|day|bank|name|number of|count|sum|combined|amounts?|largest|agents?|accounts? that|minutes?)\b",
    ):
        if _has(phrase, _RECIPIENT_NEW + r"|\b(?:previously paid|already paid|paid before|returning)\b"):
            return "counterparty.is_new"
    if _has(
        phrase,
        r"\b(?:available|spendable|remaining|current|account) (?:account )?balance\b|\b(?:funds|money|taka) (?:available|remaining|left)(?: to spend)?\b|\b(?:still available|left|remaining|could still|can still)\b.*\b(?:spend|withdraw)\b|^balance(?: before (?:this|the) (?:event|payment|transaction))?$",
    ):
        return "account.balance"
    if _has(phrase, r"\bhour\b") and _has(
        phrase, r"\b(?:dhaka|bangladesh|local hour|clock hour|hour of (?:the )?day)\b"
    ):
        return "txn.hour"
    if (
        _has(phrase, r"\b(?:percentage?|percent|per cent)\b|%")
        and _has(phrase, r"\bmonth(?:ly)?\b")
        and _has(phrase, r"\b(?:averag\w*|typical|usual)\b")
    ):
        return "txn.amount_pct_of_monthly_avg"
    if (
        "percent" in unit
        and _has(phrase, r"\bmonth(?:ly)?\b")
        and _has(phrase, r"\b(?:averag\w*|typical|usual)\b")
    ):
        return "txn.amount_pct_of_monthly_avg"
    if _has(phrase, r"\b(?:home|usual) (?:location|city|district|place|area)\b|\bat home\b") and _has(
        phrase,
        r"\b(?:whether|matches?|same|different|differs?|made in|happened in|event (?:in|is in)|transaction (?:in|is in)|payment (?:in|is in)|transfer (?:in|is in)|at home)\b",
    ):
        return "txn.geo_is_home"
    return None


def _event_field(phrase, unit):
    payee = _has(phrase, _PAYEE)
    beneficiary = _has(
        phrase,
        r"\bbeneficiar(?:y|ies)\b|\b(?:saved|added|registered) (?:as a )?(?:new )?payee\b|\b(?:account|payee) (?:just |newly )?(?:saved|added|registered)\b",
    )
    if _has(phrase, r"\b(?:sequence(?: number)?|seq|reference(?: number)?)\b") and _has(
        phrase, r"\b(?:verdict|analysts?|referenced|earlier)\b"
    ):
        return "event.ref_seq"
    if _has(phrase, r"\b(?:verdict|analyst(?:s)?(?:'s)? (?:finding|assessment|decision|classification))\b"):
        return "event.verdict"
    if _has(phrase, r"\b(?:age[ -]?(?:band|group|bracket|range)|aged)\b"):
        return "event.customer.age_band"
    if _has(
        phrase,
        r"\b(?:days since|account age|how old the account)\b|\baccount\b.*\b(?:opened|created|opening|established)\b",
    ) and ("day" in unit or _has(phrase, r"\b(?:days|account age)\b")):
        return "event.customer.account_age_days"
    if _has(
        phrase,
        r"\b(?:last (?:activity|active)|inactivity|inactive|was active|since the customer (?:used|accessed))\b",
    ):
        return "event.customer.last_active_days"
    if _has(phrase, r"\b(?:average|typical|usual|mean)\b") and _has(phrase, r"\bmonth(?:ly)?\b"):
        return "event.customer.avg_monthly_out"
    if _has(
        phrase,
        r"\b(?:home|usual) (?:city|district|geo(?:graphy)?|place|location|area)\b|\bwhere (?:their|the|this) customer (?:lives|is based)\b",
    ):
        return "event.customer.home_geo"
    if _has(phrase, r"\b(?:login|log in|sign[ -]?in|signed in)\b") and _has(
        phrase, _SUCCESS + r"|" + _FAILED + r"|\bsuccess\b"
    ):
        return "event.success"
    if _has(
        phrase,
        r"\b(?:device\b.*?\bused before|previous device|old device|device (?:before|prior to) (?:the|this) (?:device )?change)\b",
    ):
        return "event.old_device_id"
    if _has(
        phrase,
        r"\b(?:new device|device (?:id )?(?:after|following) (?:the|this) (?:device )?change|device (?:switched|moved) to)\b",
    ):
        return "event.new_device_id"
    if _has(phrase, r"\b(?:password|reset)\b") and _has(phrase, r"\b(?:method|channel|means|how)\b"):
        return "event.method"
    if _has(phrase, r"\b(?:merchant|seller|vendor|retailer)\b"):
        if _has(phrase, r"\b(?:country|nation)\b"):
            return "event.merchant.country"
        if _has(phrase, r"\b(?:category|kind|type of (?:goods|items|business)|sells|line of business)\b"):
            return "event.merchant.category"
        if _has(phrase, r"\b(?:id|identif(?:ier|ication|ies)|identity|which|who)\b") or re.fullmatch(
            r"(?:the |this )?merchant", phrase
        ):
            return "event.merchant.id"
    if _has(phrase, r"\b(?:biller|bills?)\b") and _has(phrase, r"\b(?:what|kind|type|category)\b"):
        return "event.biller_category"
    if _has(phrase, r"\bremittance\b") and _has(phrase, r"\b(?:country|originated|where|origin)\b"):
        return "event.source_country"
    if _has(phrase, r"\bsalary\b") and _has(phrase, r"\b(?:payer|source|employer|who paid|who sent|paid by)\b"):
        return "event.source"
    if payee or beneficiary:
        if _has(phrase, r"\b(?:first paid|first payment|first transferred)\b") and _has(
            phrase, r"\b(?:date|calendar date|on which|day)\b"
        ):
            return "event.counterparty.first_seen"
        block = "beneficiary" if beneficiary else "counterparty"
        if _has(phrase, r"\bbank\b"):
            return f"event.{block}.bank"
        if _has(phrase, r"\bname\b|\bwhat (?:they|the .+) (?:are|is) called\b"):
            return f"event.{block}.name"
        if _has(phrase, _ACCOUNT):
            return f"event.{block}.account_id"
    if _has(phrase, r"\b(?:agent|cashier)\b") and not _has(phrase, r"\b(?:risk|score|count|different)\b"):
        return "event.agent_id"
    if _has(
        phrase,
        r"\b(?:entry mode|card usage|card use mode|how (?:the |this )?card was used|how (?:the |this )?card payment was made|card payment mode)\b",
    ):
        return "event.entry_mode"
    if _has(phrase, r"\bcard\b") and _has(phrase, r"\b(?:id|identifier|identity|which|card used|used for)\b"):
        return "event.card_id"
    if _has(phrase, r"\b(?:rail|payment network|transfer channel|payment channel|how the transfer was sent)\b"):
        return "event.rail"
    if _has(phrase, _MEMO):
        return "event.memo"
    if _has(phrase, r"\b(?:segment|customer category|customer class|customer group)\b"):
        return "event.customer.segment"
    if _has(
        phrase,
        r"\b(?:event|transaction|payment|operation) (?:type|kind)\b|\b(?:kind|type) of (?:this |the )?(?:payment|event|transaction|operation)\b",
    ):
        return "event.type"
    if _has(
        phrase,
        r"\b(?:location|city|district|place)\b.*\b(?:event|transaction|payment|transfer|cash|made|occurred|took place|happened|login|logged in)\b|\b(?:where|location of)\b.*\b(?:event|transaction|transfer|payment|cash|made|occurred|took place|happened|login|logged in)\b",
    ):
        return "event.geo"
    if _has(phrase, _ACCOUNT) and _has(
        phrase, r"\b(?:id|identifier|identity|own|which|originating|source account|sending account|comes from)\b"
    ):
        return "event.account_id"
    if _has(phrase, _DEVICE) and _has(phrase, r"\b(?:id|identifier|identity|which|used)\b"):
        return "event.device_id"
    if _has(phrase, _CUSTOMER) and _has(phrase, r"\b(?:id|identifier|identity|which|who)\b"):
        return "event.customer.id"
    if _has(
        phrase,
        r"\b(?:amount|number of taka|payment size|payment value|transaction size|transaction value|being sent|being paid|being transferred|being withdrawn|how much (?:was sent|is sent))\b",
    ) and not _has(phrase, r"\b(?:risk|score|percentage|average|limit|maximum|balance|sum|combined)\b"):
        return "event.amount"
    return None


def resolve_fact(phrase, unit=""):
    # Recognize the event or feature from the complete subject phrase. A window or
    # elapsed time may refer to something outside the table, which stays missing.
    builtin = _builtin(phrase, unit)
    if builtin:
        return builtin
    is_history, historical = _historical_fact(phrase, unit)
    if is_history:
        return historical
    return _event_field(phrase, unit)


def implied_comparison(phrase):
    """Read the value from spoken boolean predicates and plain enum descriptions."""
    fact = _builtin(phrase, "")
    if fact == "counterparty.is_new":
        return fact, _has(phrase, _RECIPIENT_NEW)
    if fact == "counterparty.confirmed_fraud":
        return fact, not _has(phrase, r"\b(?:not|never|hasn't)\b")
    if fact == "txn.geo_is_home":
        return fact, not _has(phrase, r"\b(?:different|differs?|outside|not|away)\b")

    for possible_fact, pattern in (
        (
            "event.rail",
            r"^.*?\b(?:sent|routed|transferred|went|made|paid|is|was) (?:by|via|through|using|on) (.+)$|^.*?\b(?:uses?|takes?) (.+)$",
        ),
        (
            "event.entry_mode",
            r"^.*?\b(?:card|payment|purchase|charge)\b.*?\b(?:(?:(?:is|was) )?(?:made|paid|used|done|took place)|is|was) (.+)$",
        ),
        (
            "event.customer.age_band",
            r"^.*?\b(?:aged|ages|age(?= (?:\d|at least))) (.+)$|^.*?\b(?:customer|account holder|client)\b.*?\b(?:is|was|falls) (.+? (?:age band|band))$",
        ),
        ("event.customer.segment", r"^.*?\b(?:customer|account holder|client)\b.*?\b(?:is|was|belongs? to) (.+)$"),
        (
            "event.type",
            r"^(?:(?:it's|it is|this is|this event is|this transaction is|the event is|the transaction is|the payment is|it was|this was) )?(.+)$",
        ),
    ):
        match = re.fullmatch(pattern, phrase)
        if (
            match
            and (value := enum_value(possible_fact, next(group for group in match.groups() if group))) is not None
        ):
            return possible_fact, value
    for possible_fact in ("event.customer.segment", "event.customer.age_band"):
        if (value := enum_value(possible_fact, phrase)) is not None:
            return possible_fact, value
    if _has(phrase, r"\b(?:login|log in|sign[ -]?in|signed in)\b") and not _has(phrase, _EARLIER):
        if _has(phrase, _FAILED):
            return "event.success", False
        if _has(phrase, _SUCCESS):
            return "event.success", True
    return None
