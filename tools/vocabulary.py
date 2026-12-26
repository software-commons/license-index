"""Checked interpretation policy for the exact License Index adapter edition.

This file authenticates no evidence. A different policy needs its own independent
review before it may affect recommendations on selected snapshots.
"""

from pathlib import Path

from commons_engine import digest, parse
from commons_engine.expressions import infer

from .records import require

PROFILE = "interpretation-v1.json"
PROFILE_SHA256 = "b531c9ff99d062c297a62afeb82e395141b28918824c94b4712f3151c401401c"


def load_policy(raw):
    require(digest(raw) == PROFILE_SHA256, "license interpretation policy differs from the pinned input")
    policy = parse(raw)
    require(policy["authority"] == "implementation-policy" and
            policy["schema"] == "software-commons/license-interpretation-1", "unsupported policy")
    for field, output, keys in (
            ("tier", "string", ("conflict", "substantive", "unknown", "mandatoryGap", "conditional", "supported")),
            ("recommend", "boolean", ("substantive", "uniqueLeader", "uncertain", "archive"))):
        require(infer(policy[field], {}, dict.fromkeys(keys, "boolean")) == output,
                f"unexpected decision type for {field}")
    require(all(type(value) is int and value >= 0 for value in policy["questionWeightsTenths"].values()),
            "invalid question weights")
    weights = policy["followupPercent"]
    require(policy["edition"] == "1.1.0" and set(weights) == {"unlock_weight", "proximity"}
            and all(type(value) is int and 0 < value <= 100 for value in weights.values()),
            "invalid follow-up policy")
    for item in policy["wordingSearch"].values():
        terms = item["phrases"]
        require(type(item["wholeWords"]) is bool and isinstance(terms, list) and terms
                and all(isinstance(term, str) and term.strip() == term and term
                        and term.casefold() == term for term in terms)
                and len(set(terms)) == len(terms), "invalid literal wording policy")
    for key in ("contradictions", "scopeReviews"):
        rules = policy[key]
        require(len({rule["id"] for rule in rules}) == len(rules), "duplicate rule identifier")
    for rule in policy["contradictions"]:
        terms = rule["terms"]
        require(len({t["attribute"] for t in terms}) == len(terms) >= 2
                and all(t["states"] for t in terms), "invalid contradiction")
    for rule in policy["scopeReviews"]:
        restrictions = rule["restrictions"]
        require(0 < rule["minimum"] <= len(set(restrictions)) == len(restrictions)
                and rule["target"] not in restrictions and rule["states"], "invalid scope review")
    for entries in policy["comparisonPrompts"].values():
        require(len({row["topic"] for row in entries}) == len(entries), "duplicate comparison topic")
    return policy


POLICY = load_policy(Path(__file__).with_name(PROFILE).read_bytes())
QUESTION_WEIGHTS = {key: value / 10 for key, value in POLICY["questionWeightsTenths"].items()}
FOLLOWUP_WEIGHTS = {key: value / 100 for key, value in POLICY["followupPercent"].items()}


def comparison_prompts(group):
    """Return a fresh ordered topic map, independent of the session and its display limits."""
    return {row["topic"]: row["text"] for row in POLICY["comparisonPrompts"][group]}


def related_contexts():
    """Identify related questions without assigning the answer to any of them."""
    return {row["topic"]: tuple(row["related"]) for row in POLICY["comparisonPrompts"]["related_context"]}
