"""Parse spoken outcomes, groups and operands while preserving literal text."""

from dataclasses import dataclass
from functools import lru_cache
import json
import re

from .compiler_keywords import enum_value, implied_comparison, resolve_fact
from .protocol import MAX_INPUT_INTEGER_DIGITS


class CompilationError(ValueError):
    """The English of an enabled rule could not be compiled."""


_QUOTE = re.compile(r'"(?:\\.|[^"\\])*"|“[^”]*”', re.DOTALL)
_QUOTE_TOKEN = re.compile(r"\ue000(\d+)\ue001")
_UNPAIRED_SURROGATE = re.compile(r"[\ud800-\udfff]")
_DIGITS = re.compile(r"\d+")
_NORMALIZE = str.maketrans({"’": "'", "‘": "'", "–": "-", "—": "-", "−": "-", "‑": "-"})
_OUTCOME = re.compile(r"\b(approve|hold|decline)\s+(?:it|(?:this|the) (?:payment|transaction|event|transfer))\b")
_BARE_OUTCOME = re.compile(r"\b(approve|hold|decline)\b(?=\s*,?\s*(?:for the analysts|as\b|with no fraud reason))")
_REASON = re.compile(
    r"\b(?:as\s+(?:an?\s+)?(account takeover|mule activity|social engineering scam|card testing|dormant reactivation)|with\s+(no fraud reason))\b"
)
_STOP = re.compile(r"\b(?:(don't|do not) check any further rules|keep checking the rest)\b")
_FREEZE = re.compile(r"\bfreeze the account\b")
_CONDITIONAL = re.compile(r"\b(?:if|whenever|when|provided that|in the event that|on condition that)\b")
_TRAILING_OUTCOME_LINK = re.compile(
    r"[\s.,;:-]+(?:and|then|please|once (?:that|it) matches|if (?:that|it) matches|"
    r"when (?:that|it) matches|if (?:those|these) conditions are met|on a match)$"
)
_LEADING_CONTEXT = re.compile(
    r"^(?:the following (?:conditions?|things?) (?:hold|are true)(?:\s*[:,])|(?:provided|assuming) that)\s*"
)
_MAX_NESTING = 5
_MAX_SEARCH_WORK = 500_000


def _normalize(text):
    literals = []
    pieces = []
    cursor = 0

    def add_plain_text(segment):
        if any(char in segment for char in ("\ue000", "\ue001", '"', "“", "”")):
            raise CompilationError("invalid unquoted text or unclosed quoted literal")
        if _UNPAIRED_SURROGATE.search(segment):
            raise CompilationError("invalid Unicode in rule text")
        if any(len(run[0]) > MAX_INPUT_INTEGER_DIGITS for run in _DIGITS.finditer(segment)):
            raise CompilationError("numeric operand exceeds the input integer limit")
        pieces.append(segment)

    for match in _QUOTE.finditer(text):
        add_plain_text(text[cursor : match.start()])
        spelling = match[0]
        try:
            literal = json.loads(spelling) if spelling.startswith('"') else spelling[1:-1]
        except json.JSONDecodeError:
            literal = spelling[1:-1]
        if _UNPAIRED_SURROGATE.search(literal):
            raise CompilationError("invalid Unicode in quoted literal")
        pieces.append(f"\ue000{len(literals)}\ue001")
        literals.append(literal)
        cursor = match.end()
    add_plain_text(text[cursor:])

    normalized = "".join(pieces)
    normalized = re.sub(r"\s+", " ", normalized.translate(_NORMALIZE).lower()).strip()
    normalized = re.sub(
        r"\b(?:on top of|in addition to|along with) (?:(?:both|all) of )?(?:those|these|the above)\b\s*",
        "",
        normalized,
    )
    normalized = re.sub(r",?\s+which (?:is|are) (?:always|never) (?:true|false)\b", "", normalized)
    return normalized, literals


def _remove_outcome_links(text):
    text = text.rstrip(" .,!;:")
    while match := _TRAILING_OUTCOME_LINK.search(text):
        text = text[: match.start()].rstrip(" .,!;:")
    return text


def _condition_text(text, decision, outcomes):
    prefix = text[: decision.start()]
    prior = _CONDITIONAL.search(prefix)
    if prior:
        return _clean(_remove_outcome_links(prefix[prior.end() :]))

    later = _CONDITIONAL.search(text, decision.end())
    if later:
        end = min((match.start() for match in outcomes if match.start() > later.end()), default=len(text))
        return _clean(_remove_outcome_links(text[later.end() : end]))
    return _clean(_remove_outcome_links(prefix))


def _check_depth(condition):
    pending = [(condition, 0)]
    while pending:
        node, depth = pending.pop()
        if "fact" in node:
            continue
        if depth >= _MAX_NESTING:
            raise CompilationError("condition exceeds five levels of nesting")
        children = [node["not"]] if "not" in node else node.get("all", node.get("any", []))
        pending.extend((child, depth + 1) for child in children)


def parse_rule(text):
    normalized, literals = _normalize(text)
    decisions = [*_OUTCOME.finditer(normalized), *_BARE_OUTCOME.finditer(normalized)]
    reasons = list(_REASON.finditer(normalized))
    stops = list(_STOP.finditer(normalized))
    freezes = list(_FREEZE.finditer(normalized))
    if len(decisions) != 1 or len(reasons) != 1 or len(stops) != 1 or len(freezes) > 1:
        raise CompilationError("expected one decision, reason, and instruction about continuing")
    decision = decisions[0][1].upper()
    if freezes and decision != "DECLINE":
        raise CompilationError("only a decline may freeze the account")
    reason = reasons[0][1] or reasons[0][2]
    condition_text = _condition_text(normalized, decisions[0], reasons + freezes + stops)
    try:
        condition = _ConditionParser(literals).parse(condition_text)
    except RecursionError:
        raise CompilationError("condition exceeds parser nesting capacity") from None
    if condition is None:
        raise CompilationError("unrecognized condition")
    _check_depth(condition)
    return {
        "when": condition,
        "then": {
            "decision": decision,
            "reason": "NONE" if reason == "no fraud reason" else reason.upper().replace(" ", "_"),
            "freeze": bool(freezes),
        },
        "stop": stops[0][1] is not None,
    }


_JOIN = re.compile(r"[()\[\]]|[;,](?:\s*\b(?:and|or)\b)?|\b(?:and|or)\b")
_NOT = re.compile(r"^(?:it is not the case that|it's not the case that|it isn't the case that)\b\s*")
_GROUP = re.compile(
    r"^(?P<keyword>both|either|all of (?:these|the following|those)|any(?: one)? of (?:these|the following|those)|"
    r"at least one of (?:these|the following|those))\b(?: of (?:these|the following|those))?"
    r"(?:\s+(?:conditions?|things?|statements?|facts?)\s*"
    r"(?:(?:are|is|must be) (?:true|met|satisfied)|hold|must hold)?(?=\s*[:,]))?\s*[:,]?\s*"
)
_EMPTY_GROUP = re.compile(
    r"^(all|any(?: one)?|at least one|none) of (?:an? )?empty (?:list|group|set) of conditions(?: (?:are|is) (?:met|true|satisfied))?$"
)
_SPOKEN_GROUP = re.compile(
    r"^(?:(?P<which>all|any(?: one)?|at least one) of )?(?:the following )?(?P<count>one|two|three|four|five|six|seven|eight|nine|ten|\d+) "
    r"(?:things?|conditions?|facts?|statements?)(?: (?:come together|must (?:be (?:true|met|satisfied)|hold)|(?:are|is) (?:true|met|satisfied)|hold|apply|match))?\s*:\s*"
)
_GROUP_SIZES = {
    word: number for number, word in enumerate("one two three four five six seven eight nine ten".split(), 1)
}
_LIST_ORDINAL = r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|finally|lastly)"
_LIST_ITEM = re.compile(rf"^(?:{_LIST_ORDINAL}\s*[:,]\s*|(?:and|or)\s+(?={_LIST_ORDINAL}\b))")
_LIST_ITEM_IN_GROUP = re.compile(rf"^{_LIST_ORDINAL}\b\s*[:,]?\s*")


def _clean(text):
    text = text.strip(" \t\r\n,.;:!?")
    text = _LEADING_CONTEXT.sub("", text)
    while match := _LIST_ITEM.match(text):
        text = text[match.end() :].lstrip()
    return text


def _wrapped(text):
    if not text.startswith("(") or not text.endswith(")"):
        return False
    depth = 0
    for i, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return i == len(text) - 1
    return False


@dataclass(frozen=True, slots=True)
class _Join:
    start: int
    end: int
    kind: str


def _joins(text):
    depth = 0
    for match in _JOIN.finditer(text):
        token = match[0]
        first = token[0]
        if first in "([":
            depth += 1
            continue
        if first in ")]":
            depth -= 1
            continue
        if depth:
            continue
        conjunction = token.strip(",; ")
        if conjunction == "or":
            if re.match(r"\s+(?:more|less|older)\b", text[match.end() :]):
                continue
            if re.match(r"\s+null\b", text[match.end() :]) and re.search(r"\bmissing\s*$", text[: match.start()]):
                continue
        kind = {"and": "all", "or": "any", "": "punctuation"}[conjunction]
        yield _Join(match.start(), match.end(), kind)


_BINARY = re.compile(
    r"\b(?:(?P<neq>(?:(?:is|are|was|were) )?(?:not equal to|something other than)|does(?:n't| not) equal)|"
    r"(?P<not_in>(?:(?:is|are|was|were) )?none of)|"
    r"(?P<in>(?:(?:is|are|was|were) )?one of)|"
    r"(?P<contains_any>(?:contains?|includes?) any(?: one)? of(?: these| the following)?(?:\s*,?\s*ignoring case)?)|"
    r"(?P<eq>is equal to|are equal to|was equal to|were equal to|equals?|is exactly|are exactly|was exactly|were exactly|sells|is|are|was|were))\b"
)
_MISSING = re.compile(r"\b(?:(?:is|are|was|were) )?missing or null$")
_NUMBER = r"(?P<value>[+-]?\d+)(?![\w+-])"
_UNIT = r"(?P<unit>\s+(?:(?:whole|full|calendar)\s+)?(?:taka|minutes?|seconds?|hours?|days?|times?|percent|per cent)(?:\s+ago)?\b|\s*%)?"
_NUMBER_BEFORE = re.compile(
    rf"\b(?P<bound>no more than|at most|less than|no less than|at least|greater than|more than|exactly|equals?|equal to)\s+(?:the number )?{_NUMBER}{_UNIT}"
)
_NUMBER_AFTER = re.compile(rf"(?<![\w+-]){_NUMBER}{_UNIT}\s+or\s+(?P<bound>more|less)\b")
_NUMBER_OPS = {
    "no more than": "lte",
    "at most": "lte",
    "less than": "lt",
    "at least": "gte",
    "no less than": "gte",
    "greater than": "gt",
    "more than": "gt",
    "more": "gte",
    "less": "lte",
    "exactly": "eq",
    "equal": "eq",
    "equals": "eq",
    "equal to": "eq",
}
_COPULA = re.compile(
    r"\s+(?:(?:is|was|are|were) (?:exactly|equal to)|is|was|are|were|equal to|equals|amounts? to|counts? as|stands? at)$"
)
_UNIT_VALUE = re.compile(
    r"([+-]?\d+)(?:\s+(?:(?:whole|full|calendar) )?(?:taka|minutes?|seconds?|hours?|days?|times?|percent|per cent)(?: ago)?|\s*%)?$"
)
_TYPED = re.compile(r"^(?:the |an? )?(?:number|integer|boolean|string|text)(?: value)?\s+")
_LIST_INTRO = re.compile(
    r"^(?:(?:these|the following)(?: (?:values|options|entries|strings|elements))?\s*[:,]?\s*)+"
)
_EMPTY_LIST = re.compile(
    r"^(?:an? )?empty (?:list|set|array)(?: of (?:values|options|strings|elements|numbers))?$"
)
_LIST_SEPARATOR = re.compile(r"[,;]\s*(?:\b(?:and|or)\b\s*)?|\s+(?:and|or)\s+")
_PREDICATE_TAIL = re.compile(
    r"^(?:and|or|then)\b|\b(?:is|was|are|were)\s+(?:at least|no more than|more than|less than|equal to|not equal to)\b"
)
_NO_VALUE = object()


def _leaf(fact, op, value):
    return {"fact": fact, "op": op, "value": value}


def _possible_subject(subject):
    if not re.search(r"[a-z\u0080-\uffef]", subject) or _QUOTE_TOKEN.search(subject):
        return False
    if re.match(
        r"^(?:and|or|both|either|all of|any of|if|when|it is not the case that|it's not the case that)\b", subject
    ):
        return False
    return not re.search(r"\b(?:is|are|was|were)\s*$", subject)


def _unknown_fact(subject):
    return "unknown." + re.sub(r"[^\w]+", "_", subject).strip("_")


def _enum_subject(subject):
    if re.fullmatch(
        r"(?:(?:the|this|current) )+(?:event|transaction|payment|operation)|event|transaction|payment", subject
    ):
        return "event.type"
    if re.fullmatch(
        r"(?:(?:the|this|current) )+(?:customer|account holder|client)|customer|account holder|client", subject
    ):
        return "event.customer.segment"
    return None


def _is_explicit_group(text):
    return bool(_GROUP.match(text) or _SPOKEN_GROUP.match(text) or _NOT.match(text) or _wrapped(text))


class _ConditionParser:
    def __init__(self, literals):
        self.literals = literals
        self.remaining_work = _MAX_SEARCH_WORK
        self._parse = lru_cache(maxsize=2048)(self._parse)
        self._children = lru_cache(maxsize=2048)(self._children)

    def _spend(self, text):
        # Ambiguous wording can make each connector a candidate split. Count
        # text visited during both successful and failed parsing attempts.
        self.remaining_work -= len(text) + 1
        if self.remaining_work < 0:
            raise CompilationError("condition exceeded parser search capacity")

    def parse(self, text):
        return self._parse(_clean(text))

    def _parse(self, text):
        self._spend(text)
        if not text:
            return None
        if _wrapped(text):
            return self.parse(text[1:-1])
        if match := _NOT.match(text):
            if child := self.parse(text[match.end() :]):
                return {"not": child}
            return None
        if match := _EMPTY_GROUP.fullmatch(text):
            if match[1] == "none":
                return {"not": {"any": []}}
            return {"all" if match[1] == "all" else "any": []}

        if match := _GROUP.match(text):
            keyword = match["keyword"]
            kind = "all" if keyword.startswith(("both", "all")) else "any"
            count = 2 if keyword in ("both", "either") else None
            children = self._children(_clean(text[match.end() :]), kind, count)
            if children is not None:
                return {kind: children}
        if match := _SPOKEN_GROUP.match(text):
            kind = "any" if match["which"] in ("any", "any one", "at least one") else "all"
            count = _GROUP_SIZES.get(match["count"]) or int(match["count"])
            children = self._children(_clean(text[match.end() :]), kind, count)
            if children is not None:
                return {kind: children}

        known = self._leaf(text, known_only=True)
        if known is not None and known["op"] in ("in", "not_in", "contains_any"):
            return known
        joins = tuple(_joins(text))
        for join in joins:
            if join.kind == "punctuation":
                continue
            if (prefix := _clean(text[: join.start])) and (left := self._left_children(prefix, join.kind)):
                suffix = _clean(text[join.end :])
                if (right := self._children(suffix, join.kind, None)) is not None:
                    return {join.kind: left + right}
        if known is not None:
            return known
        for join in joins:
            if join.kind == "punctuation" and (left := self.parse(text[: join.start])):
                if (right := self._children(_clean(text[join.end :]), "all", None)) is not None:
                    return {"all": [left, *right]}
        return self._leaf(text, known_only=False)

    def _left_children(self, prefix, kind):
        if _is_explicit_group(prefix):
            return [child] if (child := self.parse(prefix)) else None
        return self._children(prefix, kind, None)

    def _children(self, text, kind, count):
        self._spend(text)
        if not text or (count is not None and count < 1):
            return None
        explicit = _is_explicit_group(text)
        if count == 1 or explicit:
            member = _LIST_ITEM_IN_GROUP.sub("", text) if count == 1 else text
            if child := self.parse(member):
                if count in (1, None) and (
                    explicit or _is_explicit_group(member) or not child.keys() & {"all", "any"}
                ):
                    return [child]
            if count == 1:
                return None
        for join in _joins(text):
            if join.kind not in (kind, "punctuation"):
                continue
            member = _clean(text[: join.start])
            if count is not None:
                member = _LIST_ITEM_IN_GROUP.sub("", member)
            left = self.parse(member)
            if left is None or (
                count is not None and left.keys() & {"all", "any"} and not _is_explicit_group(member)
            ):
                continue
            next_count = count - 1 if count is not None else None
            tail = self._children(_clean(text[join.end :]), kind, next_count)
            if tail is not None:
                return [left, *tail]
        if count is None and (child := self.parse(text)):
            return [child]
        return None

    def _scalar(self, text, fact):
        text = _TYPED.sub("", _clean(text))
        if match := _QUOTE_TOKEN.fullmatch(text):
            return self.literals[int(match[1])]
        if text in ("true", "false", "null"):
            return {"true": True, "false": False, "null": None}[text]
        if fact and (enum := enum_value(fact, text)) is not None:
            return enum
        if match := _UNIT_VALUE.fullmatch(text):
            return int(match[1])
        return _NO_VALUE

    def _list(self, text, fact):
        text = _LIST_INTRO.sub("", _clean(text))
        if _EMPTY_LIST.fullmatch(text) or text == "[]":
            return []
        if text.startswith("[") and text.endswith("]"):
            text = text[1:-1].strip()

        separators = list(_LIST_SEPARATOR.finditer(text))
        starts = [0, *(join.end() for join in separators)]
        ends = [*(join.start() for join in separators), len(text)]
        values = []
        index = 0
        while index < len(starts):
            # A spoken age-band value may itself contain “and” or “or”.
            if fact == "event.customer.age_band" and index + 1 < len(starts):
                band = enum_value(fact, text[starts[index] : ends[index + 1]])
                if band is not None:
                    values.append(band)
                    index += 2
                    continue
            value = self._scalar(text[starts[index] : ends[index]], fact)
            if value is _NO_VALUE:
                return None
            values.append(value)
            index += 1
        return values

    def _leaf(self, text, known_only):
        self._spend(text)
        if match := _MISSING.search(text):
            subject = _clean(text[: match.start()])
            if _possible_subject(subject):
                fact = resolve_fact(subject) or _enum_subject(subject)
                if fact or not known_only:
                    return _leaf(fact or _unknown_fact(subject), "is_missing", None)

        for match in _BINARY.finditer(text):
            subject = _clean(text[: match.start()])
            if not _possible_subject(subject):
                continue
            value_text = _clean(text[match.end() :])
            unit = _UNIT_VALUE.fullmatch(value_text)
            unit = value_text[unit.end(1) :].strip() if unit else ""
            if match[0] == "sells" and re.search(r"\b(?:merchant|seller|vendor|retailer)\b", subject):
                fact = "event.merchant.category"
            else:
                fact = resolve_fact(subject, unit) or _enum_subject(subject)
            if not fact and known_only:
                continue
            op = match.lastgroup
            if op in ("in", "not_in", "contains_any"):
                if any(self._leaf(_clean(subject[: join.start]), known_only=False) for join in _joins(subject)):
                    continue
                value = self._list(value_text, fact)
                if value is None or (op == "contains_any" and any(not isinstance(item, str) for item in value)):
                    continue
            elif (value := self._scalar(value_text, fact)) is _NO_VALUE:
                continue
            return _leaf(fact or _unknown_fact(subject), op, value)

        # An age band such as “aged 60 or more” has a published string value.
        # Other implied predicates cannot consume a numeric comparison or list.
        implied = implied_comparison(text) if _possible_subject(text) else None
        if implied and implied[0] == "event.customer.age_band":
            return _leaf(implied[0], "eq", implied[1])
        boundary_matches = sorted(
            [*_NUMBER_BEFORE.finditer(text), *_NUMBER_AFTER.finditer(text)],
            key=lambda match: match.start(),
        )
        for match in boundary_matches:
            before = _COPULA.sub("", _clean(text[: match.start()]))
            after = _clean(text[match.end() :])
            if after and _PREDICATE_TAIL.search(after):
                continue
            subject = _clean(f"{before} {after}")
            if not _possible_subject(subject):
                continue
            unit = (match["unit"] or "").strip()
            fact = resolve_fact(subject, unit)
            if fact or not known_only:
                return _leaf(fact or _unknown_fact(subject), _NUMBER_OPS[match["bound"]], int(match["value"]))
        if implied and not boundary_matches and not tuple(_joins(text)):
            return _leaf(implied[0], "eq", implied[1])
        return None
