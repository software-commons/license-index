"""Adaptive, reproducible selection over qualified License Index attributes.

The engine operates on a KnowledgeSnapshot and has no license-specific branches.
Unknown evidence is retained as uncertainty, never treated as a contrary fact.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field, replace as dataclass_replace
from collections import Counter
from functools import lru_cache
import re
from typing import Mapping

from .licensing_framework import (
    AttributeDefinition, AttributeFact, KnowledgeSnapshot, LicenseCandidate,
    DEFAULT_DECISION_LABELS, SUBSTANTIVE_STATES,
)
from .records import require


STRENGTHS = frozenset({"mandatory", "preference"})
# Only these reviewed source-term revisions explicitly refer to the other
# instrument. An unresolved network answer alone is not a cross-reference.
_NETWORK_REFERENCES = {
    "gnu-gpl-3.0": "gnu-gpl3-complete-20261216-network-source-offer-source-term",
    "gnu-lgpl-3.0": "prj-src-lgpl-3-0-complete-20261217-network-source-offer-source-term",
}
_NUMBERED_PERIOD = re.compile(
    r"\b[0-9]+(?:[ -]+(?:consecutive|calendar|business|working)){0,2}[ -]+"
    r"(?:hours?|days?|weeks?|months?|years?)\b", re.IGNORECASE)
_OUTCOMES = frozenset({"supported", "conflict", "conditional", "unknown", "inapplicable"})
_CONDITIONAL_SUPPORT_PREDICATES = {
    "grant": frozenset({"permission", "patent-grant"}),
    "duty": frozenset({"notice-obligation", "source-disclosure",
                       "reciprocity", "attribution"}),
}


_SCOPE_METADATA_FIELDS = frozenset({
    "authority", "edition", "revision", "provenance",
    "source-revision", "source-commit", "source-artifact", "wiki-revision",
    "licensing-attribute",
})


def _documentary_representation(fact: AttributeFact) -> bool:
    scope = fact.scope
    if ("representation" not in scope or "representation" in fact.applicability
            or "provenance" not in scope):
        return False
    if "source-revision" in scope:
        return True
    # The snapshot loader binds a publisher revision token to its canonical
    # entity and separately checks content digests. Never equate two digests
    # that disagree, or drop unknown representation types.
    digest = scope["provenance"]
    revision = scope.get("revision", "")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        return False
    if revision != digest:
        if (not all(isinstance(scope.get(k), str) and scope[k].strip()
                    for k in ("revision", "edition", "authority"))
                or not re.fullmatch(r"[a-zA-Z0-9._+-]+(?::[0-9]{2}:[0-9]{2}Z?)?", revision)
                or re.fullmatch(r"[0-9a-fA-F]{64}", revision)):
            return False
    label = scope["representation"]
    if not isinstance(label, str):
        return False
    if label in {"exact-project-file", "publisher-legal-code-html", "publisher-source-text",
                 "publisher-source-markdown", "publisher-bilingual-html", "publisher-wordpress-json",
                 "publisher-plain-text", "publisher-english-plaintext", "osi-cms-content-rendered",
                 "publisher-api-content-rendered"}:
        return True
    bounds = re.fullmatch(r"bounded-notice-([0-9]{1,18})-([0-9]{1,18})", label)
    return bool(bounds and int(bounds[1]) < int(bounds[2]))


def _identity_lifecycle(fact):
    # The pinned export checks this decision against the canonical entity.
    # Keep explicit application constraints and unbound observations visible.
    return (fact.qualification == "selected-sces"
            and "index-lifecycle-decision" not in fact.applicability
            and bool(fact.scope.get("index-lifecycle-decision")))


def _scope_fields(fact: AttributeFact):
    # Unknown future scope dimensions remain decision-relevant until an exact
    # reviewed applicability translation says otherwise.
    fields = fact.scope.keys() - _SCOPE_METADATA_FIELDS
    if _identity_lifecycle(fact):
        fields = fields - {"index-lifecycle-decision"}
    # Source-record representation identifies the inspected document, not
    # whether the user's software is distributed as source or binary. A
    # representation named in applicability remains decision-relevant.
    if _documentary_representation(fact):
        fields = fields - {"representation"}
    return fields


def _required_context(fact: AttributeFact, supplied=()) -> dict[str, str]:
    """Return the qualified applicability dimensions a user must answer."""
    # Edition is already bound to the exact canonical candidate. Asking a
    # chooser to name it before discovery cannot add decision information.
    # An explicitly supplied edition still receives exact-match validation.
    required = {key: value for key, value in fact.applicability.items()
                if key != "edition"}
    for key in _scope_fields(fact) - fact.applicability.keys():
        required[key] = fact.scope[key]
    # Preserve exact constraints and confirmations from earlier interviews.
    if "index-lifecycle-decision" in supplied and _identity_lifecycle(fact):
        required["index-lifecycle-decision"] = fact.scope["index-lifecycle-decision"]
    if ("representation" in supplied and "source-revision" not in fact.scope
            and _documentary_representation(fact)):
        required["representation"] = fact.scope["representation"]
    return required


@dataclass(frozen=True)
class SelectionAnswer:
    attribute_id: str
    state: str
    strength: str = "preference"
    conditions: tuple[str, ...] = ()
    context: Mapping[str, str] = field(default_factory=dict)
    context_actions: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    direction: str | None = None
    applicability_confirmation: Mapping[str, object] | list[dict] | None = None

    def to_dict(self):
        return {
            "attribute_id": self.attribute_id, "state": self.state,
            "strength": self.strength, "conditions": list(self.conditions),
            "context": dict(self.context),
            "context_actions": {key: list(values)
                                for key, values in self.context_actions.items()},
            "applicability_confirmation": deepcopy(self.applicability_confirmation),
        }


def _question_direction(definition: AttributeDefinition) -> str | None:
    if definition.direction is not None:
        return definition.direction
    grant = "permit" in definition.options
    duty = "require" in definition.options
    return "grant" if grant and not duty else "duty" if duty and not grant else None


def _conditional_supports(fact: AttributeFact, answer: SelectionAnswer) -> bool:
    predicate = fact.projection.get("source_predicate")
    if fact.qualification == "synthetic" and predicate is None:
        return True
    # These questions ask for an express provision. Match the specific
    # required text category only, never its effectiveness in a dispute.
    if predicate in {"warranty-disclaimer", "liability-limitation"}:
        return (fact.state == "require" and answer.direction == "duty"
                and fact.qualification in {"selected-sces", "synthetic"}
                and (answer.attribute_id, predicate) in {
                    ("warranty_disclaimer", "warranty-disclaimer"),
                    ("liability_limit", "liability-limitation")})
    return predicate in _CONDITIONAL_SUPPORT_PREDICATES.get(answer.direction, ())


_NEGATIVE_PREDICATES = {"prohibit": "restriction", "explicit_absence": "explicit-absence"}


def _exact_negative_term(fact, state, conditions):
    return (state in _NEGATIVE_PREDICATES and fact.state == state
            and fact.qualification in {"selected-sces", "synthetic"}
            and fact.projection.get("source_predicate") == _NEGATIVE_PREDICATES[state]
            and frozenset(fact.conditions) == frozenset(conditions))


def _requested_term(state, direction):
    """A conditional answer alone does not tell us whether it asks for a grant or duty."""
    return {"grant": "permit", "duty": "require"}.get(direction) if state == "conditional" else state


def _express_grant(attribute_id, state):
    # These v1 questions ask for express wording, not permission under applicable law.
    return state == "permit" and attribute_id in {"patent_grant", "trademark_use"}


def _confirmable_conflict(fact, state, *, express=False):
    """An omission can oppose a requirement for specific text only."""
    if not fact.conditions or fact.claim is None:
        return False
    if state == "explicit_absence":
        # The user wants no such provision. Any express term in the
        # applicable scope opposes that choice, regardless of direction.
        return (fact.qualification in {"synthetic", "selected-sces"}
                and fact.state in {"permit", "require", "prohibit", "conditional"})
    if state == "permit":
        return fact.state == "prohibit" or (express and _confirmable_conflict(fact, "require"))
    if state == "prohibit":
        return (fact.state in {"permit", "conditional"}
                and fact.qualification in {"synthetic", "selected-sces"}
                and fact.projection.get("source_predicate") == "permission")
    return (state == "require" and fact.state == "explicit_absence"
            and fact.qualification in {"synthetic", "selected-sces"}
            and fact.projection.get("source_predicate") == "explicit-absence")


def _opposing_terms(candidates, attribute_id, state, context, previous=(), *, conditional=False):
    """List exact terms for review without asserting any user confirmation."""
    prior_context = context or {}
    express = not conditional and _express_grant(attribute_id, state)
    packages = []
    seen = {(row["claim"]["id"], row["claim"]["revision"]) for row in previous}
    for candidate in candidates:
        if candidate.kind != "license" or candidate.state != "active":
            continue
        for fact in candidate.facts.get(attribute_id, ()):
            if (fact.qualification not in {"selected-sces", "synthetic"}
                    or not _confirmable_conflict(fact, state, express=express)):
                continue
            context = _required_context(fact, prior_context)
            # A revision retains scope. Offer only confirmations that can
            # satisfy the engine's existing context without overriding it.
            if any(context.get(k) != v for k, v in prior_context.items()):
                continue
            key = (fact.claim["id"], fact.claim["revision"])
            if key in seen:
                continue
            seen.add(key)
            packages.append({**({"missing_express_grant": True}
                                if express and fact.state == "explicit_absence" else {}),
                             "claim": dict(fact.claim), "conditions": list(fact.conditions),
                             "context": context, "example": candidate.name, "candidate_id": candidate.id,
                             "edition": candidate.edition, "identifiers": list(candidate.identifiers),
                             "statement": fact.statement, "limitations": list(fact.limitations),
                             "provenance": fact.scope.get("provenance")})
    return packages


def _term_decision(fact, answer):
    confirmation = answer.applicability_confirmation
    if isinstance(confirmation, list):
        confirmation = next((row for row in confirmation if row["claim"] == fact.claim), None)
    return confirmation if confirmation and confirmation["claim"] == fact.claim else None


def _rejected_grant(fact, answer):
    """Reject the recorded term itself, without assuming any actual use."""
    if (answer.strength != "mandatory" or answer.context_actions
            or not _confirmable_conflict(fact, "prohibit")):
        return False
    decision = _term_decision(fact, answer)
    if answer.state in {"permit", "conditional"}:
        if (answer.direction != "grant" or (answer.state == "conditional" and not answer.conditions)
                or not decision
                or decision.get("requested_conditions") != list(answer.conditions)):
            return False
    elif answer.state != "prohibit" or answer.conditions:
        return False
    return (decision is not None and decision.get("reject_grant") is True
            and decision["conditions"] == list(fact.conditions)
            and decision["context"] == _required_context(fact, decision["context"])
            and all(decision["context"].get(k) == v for k, v in answer.context.items()))


def _confirmed_scope(fact: AttributeFact, answer: SelectionAnswer):
    confirmation = _term_decision(fact, answer)
    if not confirmation or confirmation.get("confirmed") is not True:
        return None
    requested = _requested_term(answer.state, answer.direction)
    express = _express_grant(answer.attribute_id, answer.state)
    confirmed = (_confirmable_conflict(fact, requested, express=express)
                 and answer.strength == "mandatory"
                 and (not answer.conditions or (
                     bool(answer.conditions) and confirmation.get("overlap") == {
                         "state": requested, "conditions": list(answer.conditions)}))
                 and set(confirmation["conditions"]) == set(fact.conditions))
    if confirmed:
        # A claim-specific confirmation may fill gaps but cannot supersede
        # a contrary edition, material or activity in the user's answer.
        confirmed = (not answer.context_actions
                     and all(confirmation["context"].get(k) == v for k, v in answer.context.items())
                     and (answer.state == "permit"
                          or dict(confirmation["context"]) == _required_context(fact, confirmation["context"])))
    return confirmation["context"] if confirmed else None


def _confirmed_terms(candidate, answer):
    """Keep user judgments separate from the edition's own findings."""
    for fact in candidate.facts.get(answer.attribute_id, ()):
        decision = _term_decision(fact, answer)
        if decision and decision.get("confirmed"):
            yield fact, {**deepcopy(decision), "evaluation_outcome": _fact_outcome(fact, answer),
                         "matches_confirmation": _confirmed_scope(fact, answer) is not None}


def _fact_outcome(fact: AttributeFact, answer: SelectionAnswer) -> str:
    if answer.applicability_confirmation and _rejected_grant(fact, answer):
        return "conflict"
    scope = _confirmed_scope(fact, answer)
    confirmed = scope is not None
    comparison_context = scope if confirmed else answer.context
    # Documentary metadata alone is not required for a generic answer. When
    # supplied, it must match the selected scope or explicit applicability.
    unknown_metadata = False
    metadata_fields = (_SCOPE_METADATA_FIELDS | {"representation"}
                       if _documentary_representation(fact)
                       else _SCOPE_METADATA_FIELDS)
    if _identity_lifecycle(fact):
        metadata_fields = metadata_fields | {"index-lifecycle-decision"}
    for key in metadata_fields & comparison_context.keys():
        expected = fact.scope.get(key, fact.applicability.get(key))
        if expected is None:
            unknown_metadata = True
        elif comparison_context[key] != expected:
            return "inapplicable"
    # The selected claim binds edition metadata to the candidate. An exact
    # activity or material in SCES scope still requires the user's context.
    required = _required_context(fact, answer.context_actions)
    # A different situation rejects only the exact values offered at the
    # time. Newly eligible values remain unresolved after another answer changes.
    for key, rejected in answer.context_actions.items():
        if key in required and required[key] in rejected:
            return "inapplicable"
    missing = False
    for key, expected in required.items():
        actual = comparison_context.get(key)
        if actual is None:
            missing = True
        elif actual != expected:
            return "inapplicable"
    # Definitive context mismatches above take precedence over unresolved
    # evidence. A term about a different activity cannot obscure an exact one.
    if fact.state == "unresolved":
        return "unknown"
    if fact.state == "not_addressed":
        # A bounded search of the exact text is evidence about its wording.
        # It cannot decide whether the activity is otherwise permitted.
        return "unknown"
    # An additional requested dimension cannot be inferred from silence in
    # the selected claim, even if every known dimension matches exactly.
    unknown_context = ((comparison_context.keys() | answer.context.keys()
                        | answer.context_actions.keys())
                       - fact.scope.keys() - fact.applicability.keys())
    if unknown_metadata or unknown_context or required.keys() & answer.context_actions.keys():
        return "unknown"
    if missing:
        return "unknown" if fact.state == "inapplicable" else "conditional"
    if fact.state == "inapplicable":
        # A scoped absence can itself depend on a prerequisite. Scope alone
        # cannot establish the prerequisite or remove a competing finding.
        if fact.conditions:
            return ("opposing_inapplicable" if answer.state == "conditional"
                    and frozenset(answer.conditions) == frozenset(fact.conditions)
                    else "conditional")
        return "opposing_inapplicable"
    if answer.state in _NEGATIVE_PREDICATES and answer.conditions:
        # A scoped ban and a request for absent wording are different decisions.
        # Neither can be inferred from silence or a differently scoped term.
        if confirmed:
            return "conflict"
        if _exact_negative_term(fact, answer.state, answer.conditions):
            return "supported"
        return "conditional" if fact.conditions else "unknown"
    if answer.state == "explicit_absence" and fact.state in {
            "permit", "prohibit", "require", "conditional"}:
        # A scoped affirmative term is present in the instrument even when
        # exercising a grant or performing a duty depends on conditions.
        return "conflict"
    if fact.state == "conditional":
        if confirmed:
            return "conflict"
        # An explicitly requested condition is only a demonstrated match when
        # it is the exact condition assessed by the selected claim.
        if answer.state == "conditional" and frozenset(answer.conditions) == frozenset(fact.conditions):
            # Matching conditions establish support only when the
            # selected predicate has the question's grant or duty direction.
            return "supported" if _conditional_supports(fact, answer) else "conditional"
        return "conditional"
    if fact.conditions:
        if confirmed:
            return "conflict"
        if (answer.state == "conditional"
                and frozenset(answer.conditions) == frozenset(fact.conditions)
                and fact.state in {"permit", "require"}
                and fact.state == _requested_term("conditional", answer.direction)
                and (_conditional_supports(fact, answer)
                     or (fact.state == "require" and answer.direction == "duty"
                         and fact.projection.get("source_predicate") == "condition"))):
            return "supported"
        return "conditional"
    if fact.state == "explicit_absence":
        # Absence can contradict a demand for express wording. It cannot
        # decide whether a practical use is permitted, even conditionally.
        if (answer.state == "prohibit"
                or (_requested_term(answer.state, answer.direction) == "permit"
                    and not _express_grant(answer.attribute_id, answer.state))):
            return "unknown"
    if fact.state == answer.state:
        return "supported"
    return "conflict"


def _evaluate_one(candidate: LicenseCandidate, answer: SelectionAnswer, *, include_evidence=True):
    if answer.state == "no_preference":
        return {"outcome": "skipped", "evidence": [], "reason": "No preference does not filter licenses."}
    facts = candidate.facts.get(answer.attribute_id, ())
    if not facts:
        return {"outcome": "unknown", "evidence": [], "reason": "No evidence for this attribute."}
    evidence_label = ("archived observation" if any(
        fact.qualification == "archive-observation" for fact in facts)
        else "synthetic fixture" if any(fact.qualification == "synthetic" for fact in facts)
        else "selected claim")
    evidence_article = "An" if evidence_label.startswith("archived") else "A"
    outcomes = [_fact_outcome(fact, answer) for fact in facts]
    # Divergent qualified facts may have different scopes. Without a checked
    # scope implication rule the result cannot be collapsed to one legal fact.
    material = {outcome for outcome in outcomes if outcome not in {"inapplicable", "unknown"}}
    if len(material) > 1:
        outcome = "unknown"
        reason = f"The {evidence_label} facts disagree or differ in applicability."
    elif "unknown" in outcomes and material:
        # Another potentially applicable selected fact may change the answer.
        # Only an inapplicable fact can safely be ignored in the aggregate.
        outcome = "unknown"
        reason = f"The {evidence_label} includes an unresolved potentially applicable term."
    elif "supported" in outcomes:
        conditional_match = any(result == "supported" and
                                (fact.state == "conditional" or fact.conditions)
                                for fact, result in zip(facts, outcomes))
        reason = (f"The requested condition matches a conditional term in the {evidence_label}; "
                  "this does not verify a particular work meets it."
                  if conditional_match else f"{evidence_article} {evidence_label} supports this choice.")
        outcome = "supported"
    elif "conditional" in outcomes:
        outcome, reason = "conditional", "Satisfaction depends on the stated conditions or scope."
    elif "conflict" in outcomes:
        outcome = "conflict"
        reason = ("You judged the recorded offer insufficient for your required permission. "
                  "This does not establish a prohibition."
                  if answer.state == "permit" and any(_rejected_grant(fact, answer) for fact in facts) else
                  "You rejected the recorded grant itself. Whether its conditions apply remains open."
                  if any(_rejected_grant(fact, answer) for fact in facts) else
                  "The confirmed scope lacks the express grant you requested. Legal permission remains open."
                  if _express_grant(answer.attribute_id, answer.state) and any(
                      f.state == "explicit_absence" and result == "conflict"
                      for f, result in zip(facts, outcomes)) else
                  "Under your confirmed applicability and conditions, a selected term conflicts with this choice."
                  if any(_confirmed_scope(fact, answer) is not None
                         for fact, result in zip(facts, outcomes) if result == "conflict")
                  else f"{evidence_article} {evidence_label} conflicts with this choice.")
    elif "opposing_inapplicable" in outcomes:
        outcome, reason = "inapplicable", (
            f"The {evidence_label} affirmatively marks this attribute inapplicable in this context.")
    elif "inapplicable" in outcomes and "unknown" not in outcomes:
        outcome, reason = "inapplicable", f"The {evidence_label} does not apply in this context."
    elif all(fact.state == "explicit_absence" for fact in facts) and (
            answer.state == "prohibit" or _requested_term(answer.state, answer.direction) == "permit"):
        outcome, reason = "unknown", (
            f"The {evidence_label} concerns the absence of an express provision; "
            "practical permission or prohibition remains unresolved.")
    elif all(fact.state == "not_addressed" for fact in facts):
        outcome, reason = "unknown", (
            f"The {evidence_label} establishes a bounded omission in the exact text; "
            "practical permission or prohibition remains unresolved.")
    else:
        outcome, reason = "unknown", f"The {evidence_label} does not resolve this choice."
    rejected = outcome == "unknown" and "conflict" in outcomes and any(
        _rejected_grant(fact, answer) for fact in facts)
    if rejected:
        reason += (" You rejected a specific grant. Another finding may apply, so this answer "
                   "has not excluded the license. Check the activity and material for each finding.")
    # The question's direction can identify an opposing term for review.
    # It cannot establish that the user's requested conditions are met.
    requested = _requested_term(answer.state, answer.direction)
    # The applicability of an omission may still need confirmation. That
    # cannot supply positive evidence of the duty the user wants included.
    absence_only = (
        outcome == "conditional" and requested == "require"
        and all(fact.qualification in {"selected-sces", "synthetic"}
                and fact.state == "explicit_absence"
                and fact.projection.get("source_predicate") == "explicit-absence"
                for fact, result in zip(facts, outcomes) if result != "inapplicable"))
    if absence_only:
        reason = "Only a scoped absence is recorded. No applicable finding establishes the requested duty."
    # An applicable restriction can describe a limited grant or an exclusion.
    # Matching the scope alone cannot turn that predicate into permission.
    restriction_only = (
        outcome == "conditional" and requested == "permit"
        and all(_grant_or_restriction(fact) == "restriction"
                for fact, result in zip(facts, outcomes) if result != "inapplicable"))
    permission_only = (
        outcome == "conditional" and requested == "prohibit"
        and all(fact.qualification in {"selected-sces", "synthetic"}
                and fact.state in {"permit", "conditional"}
                and fact.projection.get("source_predicate") == "permission"
                for fact, result in zip(facts, outcomes) if result != "inapplicable"))
    if permission_only:
        reason = ("Only permissions are recorded for this request. Check whether they apply "
                  "and whether a restriction covers the activity you want prohibited.")
    if restriction_only:
        reason = ("Only conditional restrictions are recorded for this request. "
                  "They establish neither the requested permission nor a blanket prohibition. "
                  "Check for a grant covering your activity and material.")
    express = _express_grant(answer.attribute_id, answer.state)
    possible_conflict = (
        outcome in {"conditional", "unknown"} and answer.strength == "mandatory"
        and any(result == "conditional" and fact.qualification in {"selected-sces", "synthetic"}
                and _confirmable_conflict(fact, requested, express=express)
                for fact, result in zip(facts, outcomes)))
    # A second finding may prevent exclusion without removing the
    # opposition already established for an individual term.
    if (outcome == "unknown" and answer.strength == "mandatory"
            and any(result == "conflict" and fact.qualification in {"selected-sces", "synthetic"}
                    for fact, result in zip(facts, outcomes))):
        possible_conflict = True
        if not rejected:
            reason += (" One finding opposes this requirement. Review the scope of each finding. "
                       "The combined evidence is unresolved, so this answer has not excluded the license.")
    elif possible_conflict:
        term = {"permit": "a prohibition", "prohibit": "a permission",
                "explicit_absence": "a provision you want omitted",
                "require": "an explicit absence of the required provision"}[requested]
        if express and any(f.state == "explicit_absence" and result == "conditional"
                           for f, result in zip(facts, outcomes)):
            term = "a missing express grant"
        reason += (f" Check whether {term} applies to your situation. "
                   "It could conflict with your requirement. This answer has not excluded the license.")
    assert outcome in _OUTCOMES
    evidence = ([{**fact.to_dict(), "evaluation_outcome": (
        "inapplicable" if fact_outcome == "opposing_inapplicable" else fact_outcome)}
                 for fact, fact_outcome in zip(facts, outcomes)] if include_evidence else [])
    return {"outcome": outcome, "evidence": evidence, "reason": reason,
            **({"grant_evidence_gap": "restriction_only"} if restriction_only else {}),
            **({"restriction_evidence_gap": "permission_only"} if permission_only else {}),
            **({"duty_evidence_gap": "absence_only"} if absence_only else {}),
            **({"possible_conflict": True} if possible_conflict else {})}


@lru_cache(maxsize=1024)
def _identifier_token(label):
    # A period can end a sentence or continue a version such as 2.0.
    return re.compile(r"(?<![\w.+-])" + re.escape(label) + r"(?![\w+-]|\.\w)")


def _edition_words(labels, value):
    """Compare exact standalone identifier positions without rewriting evidence."""
    if len(labels) != 1 or not labels[0] or labels[0] not in value:
        return (value,)
    return tuple(_identifier_token(labels[0]).split(value))


def _condition_signature(candidate, fact):
    """Compare condition wording without mistaking an edition label for a new duty."""
    edition = fact.scope.get("edition")
    labels = (edition,) if edition and edition == fact.applicability.get("edition") else ()

    def wording(text):
        return tuple(tuple(_edition_words(labels, fragment)
                           for fragment in _edition_words(candidate.identifiers, part))
                     for part in _edition_words((candidate.name,), text))

    return tuple(sorted(map(wording, fact.conditions)))


def _grant_or_restriction(fact):
    """Distinguish source subjects without resolving a scoped permission."""
    if fact.state == "conditional" and fact.qualification in {"selected-sces", "synthetic"}:
        predicate = fact.projection.get("source_predicate")
        if predicate in {"permission", "restriction"}:
            return predicate
    return None


def _focus_context(left, right, topic):
    """Filter activity evidence without changing either profile or any score."""
    fields = ("version_elections", "context_terms")
    field = next((key for key in fields if any(term["topic"] == topic
                  for profile in (left, right) for term in profile.get(key, ()))), None)
    require(field is not None, "unknown comparison attribute")

    def project(profile):
        result = {k: v for k, v in profile.items() if k not in fields}
        result[field] = [term for term in profile.get(field, ()) if term["topic"] == topic]
        # Absence of a special linking route does not describe the ordinary
        # conveyance terms. Keep those separate and tied to the same source.
        if topic == "combined-work-terms" and field == "context_terms" and len(result[field]) == 1:
            finding = result[field][0]
            scope = finding.get("scope", {})
            if (finding.get("predicate") == "explicit-absence" and scope.get("activity") == topic
                    and all(scope.get(k) for k in ("edition", "revision", "authority", "material",
                                                   "provenance", "representation"))):
                related = [t for t in profile[field] if t["topic"] == "whole-work-and-aggregation"
                           and t.get("predicate") == "condition"
                           and t.get("scope") == dict(scope, activity=t["topic"])]
                if len(related) == 1:
                    result["related_context_terms"] = related
        return result

    return project(left), project(right), field


def _matching_descriptions(pair, topic, *, field="context_terms"):
    # Compare descriptions only. Never equate legal effects across edition scopes.
    descriptions = []
    for side in ("left", "right"):
        terms = [t for t in pair[side].get(field, ()) if t["topic"] == topic]
        if len(terms) != 1 or terms[0]["predicate"] == "explicit-absence":
            return False
        term = terms[0]
        descriptions.append(([term[k] for k in ("statement", "conditions", "limitations",
                                                "predicate", "modality")],
                             {k: v for k, v in term["scope"].items()
                              if k not in {"edition", "revision", "provenance", "source-revision"}}))
    return descriptions[0] == descriptions[1]


def _context_comparisons(left, right, *, field="context_terms"):
    """Compare contextual evidence separately from scored catalog attributes."""
    sides = [profile.get(field, ()) for profile in (left, right)]
    results = []
    for topic in sorted({term["topic"] for side in sides for term in side}):
        a, b = ([t for t in side if t["topic"] == topic] for side in sides)
        if not a or not b:
            kind = "insufficient_evidence"
        elif len(a) != 1 or len(b) != 1 or all(
                terms[0]["predicate"] == "explicit-absence" for terms in (a, b)):
            kind = "unresolved"
        elif all(a[0][key] == b[0][key] for key in
                 ("statement", "predicate", "modality", "conditions", "limitations", "scope")):
            kind = ("equivalent_findings" if all(profile.get("knowledge_qualification") == "selected-sces"
                                                 for profile in (left, right))
                    else "unresolved")
        else:
            kind = "textual_treatment"
        results.append({"topic": topic, "classification": kind,
                        "left": [t["claim"] for t in a], "right": [t["claim"] for t in b]})
    return results


def comparison_class(key, left, right, pattern, *, verified):
    """Classify findings, never the legal equivalence of whole instruments."""
    if not left or not right:
        return "insufficient_evidence"
    states = {fact.state for fact in (*left, *right)}
    if states & {"unresolved", "inapplicable"}:
        return "unresolved"
    if "not_addressed" in states:
        # The same scoped grant and omission can occur on both sides.
        # Matching omissions neither differ in wording nor resolve the gap.
        if pattern == "same_recorded_pattern" or states <= {"not_addressed", "explicit_absence"}:
            return "unresolved"
        return "textual_treatment"
    if pattern == "candidate_name_only_in_wording":
        return "edition_label_only"
    if states == {"explicit_absence"} and pattern == "different_statements_or_limits":
        return "unresolved"
    if not verified:
        return "unresolved" if pattern == "same_recorded_pattern" else "textual_treatment"
    if pattern == "same_recorded_pattern":
        def predicates(facts):
            return Counter((f.state, tuple(sorted(_required_context(f).items())), tuple(f.conditions),
                            f.statement, tuple(f.limitations), f.projection.get("source_predicate"))
                           for f in facts)
        return "equivalent_findings" if predicates(left) == predicates(right) else "unresolved"
    if pattern == "different_statements_or_limits":
        return "textual_treatment"
    if len(left) != 1 or len(right) != 1 or _required_context(left[0]) != _required_context(right[0]):
        return "scope_difference"
    if "conditional" in states or left[0].conditions or right[0].conditions:
        return "conditional_difference"
    if key in {"warranty_disclaimer", "liability_limit", "patent_grant", "termination_for_breach",
               "reinstatement_after_cure"}:
        return "protection_difference"
    if "prohibit" in states:
        return "restriction_difference"
    if "require" in states:
        return "obligation_difference"
    return "permission_difference"


_MATCH_FIELDS = ("mandatory_matches", "preference_matches", "preference_conflicts",
                 "unknown_count", "possible_conflicts")


def _mandatory_gap(evaluation):
    return (evaluation["outcome"] in {"unknown", "inapplicable"}
            or bool(evaluation.get("grant_evidence_gap") or evaluation.get("restriction_evidence_gap")
                    or evaluation.get("duty_evidence_gap")))


def _match_score(item):
    # Compare warnings only when every substantive choice has applicable
    # or conditional evidence. A missing finding cannot earn an advantage.
    return (-item["mandatory_matches"], -item["preference_matches"],
            item["preference_conflicts"], item["unknown_count"],
            len(item["possible_conflicts"]) if item["tier"] == "conditional" else 0)


def _rank_key(item):
    """Use identity only to make display order stable within a tie."""
    return (*_match_score(item), item["name"].casefold(), item["edition"], item["id"])


_TIER_ORDER = {"demonstrated": 0, "conditional": 1, "unresolved": 2,
               "preference_conflict": 3, "unassessed": 4, "excluded": 5}

_CONTEXT_QUESTIONS = {
    "activity": "Which activity does your requirement concern?",
    "material": "Which material does your requirement concern?",
    "expression": "Which exact license edition concerns your requirement?",
}
_CONTEXT_LABELS = {
    "use-contributor-version": "Using a version containing a contributor's changes",
    "contributor-version": "A version containing a contributor's changes",
    "redistribute-source": "Sharing source code",
    "covered-source": "Source code covered by this license",
}
_CONTEXT_ORDER = {"activity": 0, "material": 1}


def _applicability_actions(values):
    """Allocate action tokens outside the finite set of evidence values."""
    occupied = set(values)
    actions = {}
    for name in ("other", "unsure"):
        token = f":{name}"
        suffix = 2
        while token in occupied:
            token = f":{name}:{suffix}"
            suffix += 1
        occupied.add(token)
        actions[name] = token
    return actions


def _plain_context(value: str) -> str:
    return _CONTEXT_LABELS.get(value, value.replace("-", " ").replace("_", " "))


_EVIDENCE_FIELDS = ("tier", "mandatory_evidence_gap", "mandatory_matches",
                    "mandatory_gap_count", "tier", *_MATCH_FIELDS[1:])


def _evidence_score(item):
    # A gap on an optional preference can make the overall tier unresolved.
    # Within the provisional pool, prioritize coverage of mandatory answers
    # before comparing the overall tier. Never promote missing permission evidence.
    tier = _TIER_ORDER[item["tier"]]
    pool = _TIER_ORDER["conditional"] if item["tier"] == "unresolved" else tier
    mandatory, *preferences = _match_score(item)
    return (pool, item["mandatory_evidence_gap"], mandatory, item["mandatory_gap_count"], tier, *preferences)


def _evidence_rank_key(item):
    return (*_evidence_score(item), item["name"].casefold(), item["edition"], item["id"])


def _isolated_findings(facts):
    """Yield one substantive term per scope that excludes every sibling."""
    if len(facts) == 1:
        fact = facts[0]
        if fact.state not in {"unresolved", "not_addressed", "inapplicable"}:
            yield tuple(sorted(_required_context(fact).items())), fact
        return
    contexts = [_required_context(fact) for fact in facts]
    for index, (fact, context) in enumerate(zip(facts, contexts)):
        if fact.state in {"unresolved", "not_addressed", "inapplicable"}:
            continue
        if all(any(key in other and other[key] != value for key, value in context.items())
               for j, other in enumerate(contexts) if j != index):
            yield tuple(sorted(context.items())), fact


def _usable_for_default_question(fact: AttributeFact) -> bool:
    # The CLI's generic question supplies no applicability context. A narrow
    # finding can count only after the user states its material and activity.
    default_context = {}
    return all(default_context.get(key) == value
               for key, value in _required_context(fact).items())


class SelectionSession:
    """Mutable answers over an immutable, pinned knowledge snapshot."""

    def __init__(self, snapshot: KnowledgeSnapshot):
        require(isinstance(snapshot, KnowledgeSnapshot)
                and (snapshot.qualification != "selected-sces" or snapshot._validated_export)
                and (snapshot.question_vocabulary_qualification != "selected-sces"
                     or (snapshot.qualification == "selected-sces"
                         and snapshot._validated_export)),
                "selected recommendations or question wording require a validated qualified export snapshot")
        snapshot.require_current_selection()
        self.snapshot = snapshot
        # Prompt order is local to the interview, never a saved scope decision.
        self.topics_first = False
        self.definitions = {item.id: item for item in snapshot.definitions}
        self.answers: dict[str, SelectionAnswer] = {}
        self.context_skips: set[tuple[str, str]] = set()
        self.history: list[dict] = []
        self._score_snapshot = snapshot
        self._score_population = ()
        self._direct_scores = {}
        self._leader_answers = {}
        self._leader_ids = set()
        self._leader_scores = {}
        self._progress_snapshot = snapshot
        self._answer_outcomes = {}
        self._scope_menus = {}
        self._comparison_observations = {}

    def _check_progress_snapshot(self):
        if self._progress_snapshot is not self.snapshot:
            self._progress_snapshot = self.snapshot
            self._answer_outcomes.clear()
            self._scope_menus.clear()
            self._comparison_observations.clear()

    def _progress_outcomes(self, active, population):
        """One column per current decision. Evidence is always evaluated afresh."""
        self._check_progress_snapshot()
        columns = {}
        for key, answer in active.items():
            cached = self._answer_outcomes.get(key)
            if cached is None or cached[0] != answer:
                # A frozen SelectionAnswer can hold caller-owned nested mappings.
                column = {item.id: _evaluate_one(item, answer, include_evidence=False)
                          for item in population if item.facts}
                cached = deepcopy(answer), column
                self._answer_outcomes[key] = cached
            columns[key] = cached[1]
        return columns

    def checkpoint(self):
        """Save only user inputs, including suspended choices and scope skips."""
        return {"selection_session": "1.0.0",
                "knowledge_revision": self.snapshot.revision,
                "source_commit": self.snapshot.source_commit,
                **self._saved_inputs()}

    def _saved_inputs(self):
        active = self._active_answers()
        return {"answers": [answer.to_dict() for answer in active.values()],
                "inactive_answers": [answer.to_dict() for key, answer in self.answers.items()
                                     if key not in active],
                "applicability_skips": [
                    {"attribute_id": attribute, "dimension": dimension}
                    for attribute, dimension in sorted(self.context_skips)]}

    @classmethod
    def from_checkpoint(cls, snapshot, saved):
        require(isinstance(saved, dict) and saved.get("selection_session") == "1.0.0",
                "expected a Choose session saved with --save-session")
        return cls.from_saved(snapshot, saved)

    @classmethod
    def from_saved(cls, snapshot: KnowledgeSnapshot, saved: Mapping):
        """Restore active and inactive decisions from a validated saved result."""
        require(isinstance(saved, dict) and saved.get("knowledge_revision") == snapshot.revision,
                "saved selection knowledge revision differs from the current snapshot")
        if "selection_session" in saved:
            require(saved["selection_session"] == "1.0.0"
                    and saved.keys() == {"selection_session", "knowledge_revision", "source_commit",
                                         "answers", "inactive_answers", "applicability_skips"}
                    and saved["source_commit"] == snapshot.source_commit,
                    "invalid Choose session or mismatched source commit")
        active = saved.get("answers")
        inactive = saved.get("inactive_answers", [])
        skips = saved.get("applicability_skips", [])
        require(isinstance(active, list) and isinstance(inactive, list)
                and isinstance(skips, list), "invalid saved selection state")
        session = cls(snapshot)
        saved_fields = {"attribute_id", "state", "strength", "conditions",
                        "context", "context_actions"}
        for row in (*active, *inactive):
            require(isinstance(row, dict)
                    and set(row) in (saved_fields,
                                     saved_fields | {"applicability_confirmation"}),
                    "invalid saved selection answer")
            identifier = row["attribute_id"]
            require(isinstance(identifier, str) and identifier in session.definitions
                    and identifier not in session.answers,
                    "duplicate or unknown saved selection answer")
            # Existing answers are revocable even while their prerequisite is
            # inactive. The placeholder permits the ordinary answer validator
            # to check every saved field without inventing a temporary choice.
            session.answers[identifier] = SelectionAnswer(identifier, "no_preference")
            session.answer(identifier, row["state"], strength=row["strength"],
                           conditions=row["conditions"], context=row["context"],
                           context_actions=row["context_actions"],
                           applicability_confirmation=row.get("applicability_confirmation"))
        for item in skips:
            require(isinstance(item, dict)
                    and set(item) == {"attribute_id", "dimension"},
                    "invalid saved applicability skip")
            identifier, dimension = item["attribute_id"], item["dimension"]
            require(isinstance(identifier, str) and identifier in session.answers
                    and session.answers[identifier].state != "no_preference"
                    and isinstance(dimension, str) and dimension
                    and dimension not in session.answers[identifier].context
                    and dimension not in session.answers[identifier].context_actions
                    and any(dimension in _required_context(fact, (dimension,))
                            for candidate in snapshot.candidates
                            for fact in candidate.facts.get(identifier, ())),
                    "saved applicability skip does not match an answered scope")
            session.context_skips.add((identifier, dimension))
        current = session.progress()
        normalized_active = [{**row, "applicability_confirmation":
                              row.get("applicability_confirmation")} for row in active]
        normalized_inactive = [{**row, "applicability_confirmation":
                                row.get("applicability_confirmation")} for row in inactive]
        require(current["answers"] == normalized_active
                and current["inactive_answers"] == normalized_inactive
                and current["applicability_skips"] == skips,
                "saved selection activation or applicability differs from current knowledge")
        session.history.clear()
        return session

    def _active_answers(self, answers=None) -> dict[str, SelectionAnswer]:
        self.snapshot.require_current_selection()
        active: dict[str, SelectionAnswer] = {}
        pending = dict(self.answers if answers is None else answers)
        while pending:
            states = {key: answer.state for key, answer in active.items()}
            ready = [key for key in pending if self.definitions[key].applies(states, self.definitions)]
            if not ready:
                break
            for key in ready:
                active[key] = pending.pop(key)
        return active

    def answer(self, attribute_id: str, state: str, *, strength: str = "preference",
               conditions=(), context=None, context_actions=None,
               applicability_confirmation=None):
        require(attribute_id in self.definitions, f"unknown attribute: {attribute_id}")
        definition = self.definitions[attribute_id]
        require(state in definition.options, f"invalid answer for {attribute_id}: {state}")
        require(strength in STRENGTHS, f"invalid requirement strength: {strength}")
        require(attribute_id in self.answers
                or definition.applies({key: answer.state for key, answer in self._active_answers().items()},
                                      self.definitions),
                f"question is not active: {attribute_id}")
        require(isinstance(conditions, (list, tuple))
                and all(isinstance(item, str) and item.strip() for item in conditions),
                "answer conditions must be nonempty strings")
        if conditions and state in _NEGATIVE_PREDICATES:
            require(any(_exact_negative_term(fact, state, conditions)
                        for candidate in self.snapshot.candidates
                        if candidate.kind == "license" and candidate.state == "active"
                        for fact in candidate.facts.get(attribute_id, ())),
                    "choose the exact recorded conditions for this prohibition or absence")
        else:
            require(state == "conditional" or not conditions,
                    "answer conditions require a conditional decision")
        context = {} if context is None else context
        require(isinstance(context, dict) and all(isinstance(key, str) and isinstance(value, str)
                                                  for key, value in context.items()),
                "invalid answer context")
        context_actions = {} if context_actions is None else context_actions
        require(isinstance(context_actions, dict), "invalid applicability actions")
        normalized_actions = {}
        for key, value in context_actions.items():
            require(isinstance(key, str) and key and key not in context,
                    "invalid applicability actions")
            # Legacy saved `other` lacks the choices shown to the user. It is
            # retained as uncertainty, never proof of inapplicability.
            rejected = () if value == "other" else value
            require(isinstance(rejected, (list, tuple))
                    and all(isinstance(item, str) and item for item in rejected),
                    "invalid applicability actions")
            normalized_actions[key] = tuple(sorted(set(rejected)))
        multiple = isinstance(applicability_confirmation, list)
        confirmations = (applicability_confirmation if multiple else
                         [] if applicability_confirmation is None else [applicability_confirmation])
        require(not multiple or bool(confirmations), "empty applicability confirmation list")
        checked = []
        seen_claims = set()
        if confirmations:
            require(self.snapshot.qualification != "archive-observation",
                    f"Cannot replay the confirmation for {attribute_id} from unverified archive observations. "
                    "Use the matching qualified checkout with --policy to replay the original answers, "
                    "or start a separate interview without confirmations.")
            requested = _requested_term(state, _question_direction(definition))
            fields = {"claim", "conditions", "context", "confirmed"}
            if state == "conditional" or conditions:
                require(requested is not None and conditions,
                        "conditional confirmation needs a directed question and explicit conditions")
                fields.add("overlap")
            express = _express_grant(attribute_id, state)
            eligible_facts = [
                fact
                for candidate in self.snapshot.candidates
                if candidate.kind == "license" and candidate.state == "active"
                for fact in candidate.facts.get(attribute_id, ())
                if fact.qualification in {"selected-sces", "synthetic"}
                and (_confirmable_conflict(fact, requested, express=express)
                     or (requested == "permit" and _question_direction(definition) == "grant"
                         and _confirmable_conflict(fact, "prohibit")))]
            eligible_claims = {(fact.claim["id"], fact.claim["revision"]) for fact in eligible_facts
                               if _confirmable_conflict(fact, requested, express=express)}
        for confirmation in confirmations:
            limited_grant = requested == "permit" and _question_direction(definition) == "grant"
            reject = (((state == "prohibit" and not conditions) or limited_grant) and isinstance(confirmation, dict)
                      and confirmation.get("reject_grant") is True)
            rejected_fields = (fields - {"confirmed", "overlap"}) | {"reject_grant"}
            if limited_grant:
                rejected_fields.add("requested_conditions")
            require(requested in {"permit", "require", "prohibit", "explicit_absence"} and strength == "mandatory"
                    and isinstance(confirmation, dict)
                    and ((reject and confirmation.keys() == rejected_fields)
                         or (confirmation.keys() == fields and confirmation["confirmed"] is True)),
                    "applicability confirmation requires a mandatory permission, duty, prohibition or omission")
            if reject and limited_grant:
                require(confirmation["requested_conditions"] == list(conditions),
                        "grant rejection does not match the requested conditions")
            elif conditions:
                require(confirmation["overlap"] == {"state": requested, "conditions": list(conditions)},
                        "confirmation does not cover the requested conditions")
            claim = confirmation["claim"]
            checked_conditions = confirmation["conditions"]
            checked_context = confirmation["context"]
            require(isinstance(claim, dict) and claim.keys() == {"kind", "id", "revision"}
                    and claim["kind"] == "claim" and isinstance(claim["id"], str)
                    and type(claim["revision"]) is int and claim["revision"] > 0
                    and isinstance(checked_conditions, list) and checked_conditions
                    and all(isinstance(item, str) and item.strip() for item in checked_conditions)
                    and len(set(checked_conditions)) == len(checked_conditions)
                    and isinstance(checked_context, dict)
                    and all(isinstance(key, str) and key and isinstance(value, str) and value
                            for key, value in checked_context.items()),
                    "invalid applicability confirmation")
            identity = (claim["id"], claim["revision"])
            require(identity in eligible_claims or (reject and limited_grant),
                    "applicability confirmation does not identify a confirmable conflict")
            if reject:
                trial = SelectionAnswer(attribute_id, state, strength, conditions=tuple(conditions),
                                        direction=_question_direction(definition), context=context,
                                        context_actions=normalized_actions,
                                        applicability_confirmation=confirmation)
                require(any(_rejected_grant(fact, trial) for fact in eligible_facts),
                        "rejected grant must match the recorded scope, conditions and answer context")
            require(identity not in seen_claims, "duplicate applicability confirmation")
            seen_claims.add(identity)
            checked.append({"claim": dict(claim), "conditions": list(checked_conditions),
                            "context": dict(checked_context), ("reject_grant" if reject else "confirmed"): True})
            if reject and limited_grant:
                checked[-1]["requested_conditions"] = list(conditions)
            elif conditions:
                checked[-1]["overlap"] = deepcopy(confirmation["overlap"])
        applicability_confirmation = checked if multiple else (checked[0] if checked else None)
        previous = self.answers.get(attribute_id)
        self.answers[attribute_id] = SelectionAnswer(
            attribute_id, state, strength, tuple(conditions), dict(context),
            normalized_actions, _question_direction(definition), applicability_confirmation
        )
        active_ids = set(self._active_answers())
        for key, prior in tuple(self.answers.items()):
            if key not in active_ids and prior.applicability_confirmation is not None:
                self.answers[key] = dataclass_replace(prior, applicability_confirmation=None)
        if state == "no_preference":
            self.context_skips = {item for item in self.context_skips if item[0] != attribute_id}
        else:
            self.context_skips = {item for item in self.context_skips
                                  if item[0] != attribute_id
                                  or item[1] not in context and item[1] not in context_actions}
        progress = self.progress()
        self.history.append({
            "action": "revise" if previous else "answer", "attribute_id": attribute_id,
            "candidate_count": progress["candidate_count"],
        })
        return progress

    def revise(self, attribute_id: str, state: str, **kwargs):
        require(attribute_id in self.answers, f"no earlier answer for {attribute_id}")
        previous = self.answers[attribute_id]
        kwargs.setdefault("strength", previous.strength)
        kwargs.setdefault("conditions", previous.conditions if state == previous.state else ())
        kwargs.setdefault("context", dict(previous.context))
        kwargs.setdefault("context_actions", {
            key: value for key, value in previous.context_actions.items()
            if key not in kwargs["context"]})
        kwargs.setdefault("applicability_confirmation", None)
        return self.answer(attribute_id, state, **kwargs)

    def remove(self, attribute_id: str):
        require(attribute_id in self.answers, f"no earlier answer for {attribute_id}")
        del self.answers[attribute_id]
        self.context_skips = {item for item in self.context_skips if item[0] != attribute_id}
        progress = self.progress()
        self.history.append({"action": "remove", "attribute_id": attribute_id,
                             "candidate_count": progress["candidate_count"]})
        return progress

    def _context_values(self, attribute_id: str, *, ignore_context=False,
                        revising_dimension=None, excluded_ids=None, collect_sources=None,
                        collect_scopes=None) -> dict[str, set[str]]:
        """Qualified scope values in candidates not excluded by other answers."""
        active = self._active_answers()
        require(not (ignore_context and revising_dimension is not None),
                "invalid applicability revision probe")
        if excluded_ids is not None:
            # Only current answers have scored tiers. Revision menus withdraw
            # an answer and must recompute eligibility with that change.
            require(not ignore_context and revising_dimension is None,
                    "revision requires a fresh eligibility check")
        if excluded_ids is None:
            # Withdraw only this question for revision. Other mandatory
            # outcomes are already keyed by the exact answer and snapshot.
            revising = ignore_context or revising_dimension is not None
            mandatory = {key: answer for key, answer in active.items()
                         if not (revising and key == attribute_id)
                         and answer.strength == "mandatory" and answer.state != "no_preference"}
            population = (c for c in self.snapshot.candidates
                          if c.kind == "license" and c.state == "active")
            columns = self._progress_outcomes(mandatory, tuple(population)) if mandatory else {}
            excluded_ids = {identifier for column in columns.values()
                            for identifier, result in column.items() if result["outcome"] == "conflict"}
        answer = active[attribute_id]
        legacy_dimensions = tuple(
            key for key in ("representation", "index-lifecycle-decision")
            if (ignore_context or revising_dimension == key)
            and (key in answer.context or key in answer.context_actions
                 or (attribute_id, key) in self.context_skips))
        if revising_dimension is not None:
            # Withdraw only this dimension for the revision probe. Other
            # selected material/activity scopes continue to bound the menu.
            answer = SelectionAnswer(
                answer.attribute_id, answer.state, answer.strength,
                answer.conditions,
                {key: value for key, value in answer.context.items()
                 if key != revising_dimension},
                {key: value for key, value in answer.context_actions.items()
                 if key != revising_dimension}, answer.direction)
        current = answer.context
        values: dict[str, set[str]] = {}
        for candidate in self.snapshot.candidates:
            facts = candidate.facts.get(attribute_id)
            if not facts or candidate.kind != "license" or candidate.state != "active":
                continue
            if candidate.id in excluded_ids:
                continue
            for fact in facts:
                if fact.state in {"unresolved", "not_addressed"}:
                    continue
                # Scoped absence can be the only finding that names a
                # dimension needed to resolve a competing grant.
                if not ignore_context and _fact_outcome(fact, answer) == "inapplicable":
                    continue
                required = _required_context(fact, legacy_dimensions)
                if not ignore_context and any(
                        key in current and current[key] != value
                        for key, value in required.items()):
                    continue
                if not ignore_context and any(
                        key in answer.context_actions and value in answer.context_actions[key]
                        for key, value in required.items()):
                    continue
                if collect_scopes is not None and required:
                    collect_scopes.add(tuple(sorted(required.items())))
                for dimension, value in required.items():
                    if (not ignore_context and dimension != revising_dimension
                            and (attribute_id, dimension) in self.context_skips):
                        continue
                    values.setdefault(dimension, set()).add(value)
                    if collect_sources is not None:
                        collect_sources.setdefault((dimension, value), {})[candidate.id] = candidate
        return values

    def scope_sources(self, attribute_id, dimension):
        """Identify editions behind current applicability options without changing intent."""
        active = self._active_answers()
        require(attribute_id in active and active[attribute_id].state != "no_preference",
                "scope lookup requires an active substantive answer")
        sources = {}
        self._context_values(attribute_id, collect_sources=sources)
        return {value: [{"id": row.id, "name": row.name, "edition": row.edition,
                         "identifiers": list(row.identifiers)}
                        for row in sorted(rows.values(), key=lambda row: (row.name, row.id))]
                for (key, value), rows in sorted(sources.items()) if key == dimension}

    def _condition_trial(self, attribute_id, conditions, scope):
        prior = self.answers.get(attribute_id)
        return SelectionAnswer(attribute_id, "conditional", conditions=tuple(conditions),
                               direction=_question_direction(self.definitions[attribute_id]),
                               context={**dict(scope), **(prior.context if prior else {})},
                               context_actions=prior.context_actions if prior else {})

    def inspect_condition(self, candidate_id, attribute_id, conditions, scope):
        """Explain one hypothetical menu choice without recording an answer."""
        self.snapshot.require_current_selection()
        candidate = next((c for c in self.snapshot.candidates if c.id == candidate_id
                          and c.kind == "license" and c.state == "active"), None)
        require(candidate and attribute_id in self.definitions and conditions and any(
            tuple(conditions) == fact.conditions and scope == _required_context(fact)
            and fact.state not in {"not_addressed", "unresolved"}
            for fact in candidate.facts.get(attribute_id, ())), "unknown condition or scope")
        trial = self._condition_trial(attribute_id, conditions, scope)
        require(not (scope.keys() & trial.context_actions.keys()) and all(
            trial.context[k] == v for k, v in scope.items()), "scope differs from the earlier answer")
        return _evaluate_one(candidate, trial)

    def condition_set_details(self, attribute_id: str):
        """Return documented conditions and their exact still-applicable scopes."""
        require(attribute_id in self.definitions, f"unknown attribute: {attribute_id}")
        active = self._active_answers()
        other_mandatory = [answer for key, answer in active.items()
                           if key != attribute_id and answer.strength == "mandatory"
                           and answer.state != "no_preference"]
        prior = active.get(attribute_id)
        context_probe = (SelectionAnswer(
            attribute_id, "conditional", context=prior.context,
            context_actions=prior.context_actions,
            direction=_question_direction(self.definitions[attribute_id]))
            if prior is not None and prior.state != "no_preference" else None)
        options = {}
        for candidate in self.snapshot.candidates:
            if candidate.kind != "license" or candidate.state != "active":
                continue
            if any(_evaluate_one(candidate, answer, include_evidence=False)["outcome"] == "conflict"
                   for answer in other_mandatory):
                continue
            for fact in candidate.facts.get(attribute_id, ()):
                if not fact.conditions or fact.state in {"not_addressed", "unresolved"}:
                    continue
                if context_probe is not None and _fact_outcome(fact, context_probe) == "inapplicable":
                    continue
                conditions = tuple(fact.conditions)
                scope = tuple(sorted(_required_context(fact).items()))
                # The menu may contain restrictions and competing findings.
                # Test the exact displayed choice, including all sibling facts.
                trial = self._condition_trial(attribute_id, conditions, scope)
                supported = (fact.qualification in {"selected-sces", "synthetic"}
                             and trial.direction is not None
                             and not (dict(scope).keys() & trial.context_actions.keys())
                             and _fact_outcome(fact, trial) == "supported"
                             and _evaluate_one(candidate, trial, include_evidence=False)["outcome"] == "supported")
                sources = options.setdefault(conditions, {}).setdefault(scope, [])
                sources.append({"id": candidate.id, "name": candidate.name,
                                "edition": candidate.edition, "identifiers": list(candidate.identifiers),
                                "state": fact.state, "predicate": fact.projection.get("source_predicate"),
                                "supports_scoped_choice": supported, "statement": fact.statement})
        result = []
        for conditions, origins in sorted(options.items()):
            scopes = sorted(origins)
            result.append({"conditions": conditions, "scopes": [dict(scope) for scope in scopes],
                           "sources_by_scope": [sorted(origins[scope], key=lambda row: row["id"])
                                                for scope in scopes]})
        return tuple(result)

    def condition_sets(self, attribute_id: str):
        """Return complete evidence condition tuples still relevant to this answer."""
        return tuple(item["conditions"] for item in self.condition_set_details(attribute_id))

    def condition_texts(self):
        """Only explicit conditions on active answers can be reused as text."""
        return {key: answer.conditions for key, answer in self._active_answers().items()
                if answer.state == "conditional" and answer.conditions}

    def open_topics(self):
        """Unanswered questions that currently accept an explicit no preference."""
        states = {k: v.state for k, v in self._active_answers().items()}
        return [{"id": d.id, "question": d.question} for d in self.snapshot.definitions
                if d.id not in self.answers and "no_preference" in d.options
                and d.applies(states, self.definitions)]

    def skip_topics(self, attributes):
        """Record only the selected no-preference answers, with one rescore."""
        require(isinstance(attributes, list) and attributes
                and all(isinstance(key, str) for key in attributes)
                and len(set(attributes)) == len(attributes),
                "select distinct unanswered topics")
        available = {item["id"] for item in self.open_topics()}
        require(set(attributes) <= available, "select only currently available unanswered topics")
        additions = {key: SelectionAnswer(key, "no_preference",
                                          direction=_question_direction(self.definitions[key]))
                     for key in attributes}
        # Never silently restore a suspended mandatory answer.
        proposed = {**self.answers, **additions}
        require(self._active_answers(proposed).keys() == self._active_answers().keys() | additions.keys(),
                "topic selection changes an existing answer's activation, answer individually")
        self.answers.update(additions)
        progress = self.progress()
        self.history.extend({"action": "answer", "attribute_id": key,
                             "candidate_count": progress["candidate_count"]} for key in attributes)
        return progress

    def skip_scope(self, attribute_id, dimensions):
        """Leave the displayed open dimensions of one requirement uncertain."""
        current = self._next_applicability_question()
        require(current is not None and current["attribute_id"] == attribute_id
                and bool(current.get("skippable_dimensions"))
                and current["skippable_dimensions"] == dimensions,
                "skip scope requires the current list of open dimensions")
        self.context_skips.update((attribute_id, key) for key in dimensions)
        progress = self.progress()
        self.history.append({"action": "skip_scope", "attribute_id": attribute_id,
                             "dimensions": list(dimensions), "candidate_count": progress["candidate_count"]})
        return progress

    def answer_applicability(self, attribute_id: str, dimension: str, value: str):
        """Answer or revise a scope followup without asserting an unknown fact."""
        active = self._active_answers()
        require(attribute_id in active and active[attribute_id].state != "no_preference",
                f"no active substantive answer for {attribute_id}")
        values = self._context_values(attribute_id, ignore_context=True).get(dimension, set())
        require(values, "unknown applicability dimension")
        offered = self._context_values(attribute_id).get(dimension, set())
        # A direct revision has no current prompt. Withdraw this dimension
        # while retaining every other selected scope, then record only the
        # values that would actually be offered in that situation.
        if dimension in active[attribute_id].context or not offered:
            offered = self._context_values(
                attribute_id, revising_dimension=dimension).get(dimension, set())
        actions = _applicability_actions(values)
        # Saved result replay uses null as an explicit skip. Allocate the
        # live token here so even a source value named ':unsure' is safe.
        if value is None:
            value = actions["unsure"]
        legacy_other = value == "other" and value not in values
        if value == "unsure" and value not in values:
            # Preserve the old skip action; an exact 'unsure' fact remains selectable.
            value = actions["unsure"]
        require(legacy_other or value in values or value in actions.values(),
                f"invalid applicability choice for {dimension}: {value}")
        prior = active[attribute_id]
        context = dict(prior.context)
        context_actions = dict(prior.context_actions)
        if value == actions["unsure"]:
            context.pop(dimension, None)
            context_actions.pop(dimension, None)
            self.context_skips.add((attribute_id, dimension))
        elif legacy_other or value == actions["other"]:
            context.pop(dimension, None)
            # Reject only the exact options displayed in this question.
            # Other source scopes may become relevant after an earlier revision.
            context_actions[dimension] = tuple(sorted(
                set(context_actions.get(dimension, ())) | set(offered)))
            self.context_skips.discard((attribute_id, dimension))
        else:
            context[dimension] = value
            context_actions.pop(dimension, None)
            self.context_skips.discard((attribute_id, dimension))
        # Skipping a previously unanswered dimension changes only the menu.
        # A revision of the actual scope still requires fresh confirmation.
        unchanged_skip = (value == actions["unsure"] and context == prior.context
                          and context_actions == prior.context_actions)
        self.answers[attribute_id] = SelectionAnswer(
            attribute_id, prior.state, prior.strength, prior.conditions, context,
            context_actions, prior.direction, prior.applicability_confirmation if unchanged_skip else None)
        progress = self.progress()
        self.history.append({
            "action": "answer_applicability", "attribute_id": attribute_id,
            "dimension": dimension, "value": value,
            "candidate_count": progress["candidate_count"],
        })
        return progress

    def _scope_choices(self, answer, dimension, options, pending, excluded):
        """Group exact findings by option without taking a product of their dimensions."""
        if (len(pending) < 2 or answer.context or answer.context_actions
                or answer.applicability_confirmation or any(
                    key == answer.attribute_id for key, _ in self.context_skips)):
            return {}, {}
        expansions = {}
        for candidate in self.snapshot.candidates:
            if candidate.kind != "license" or candidate.state != "active" or candidate.id in excluded:
                continue
            for fact in candidate.facts.get(answer.attribute_id, ()):
                if fact.state in {"unresolved", "not_addressed"}:
                    continue
                context = _required_context(fact)
                value = context.get(dimension)
                if value not in options or _fact_outcome(fact, answer) == "inapplicable":
                    continue
                expansions.setdefault(value, set()).add(tuple(sorted(context.items())))
        single, alternatives = {}, {}
        for value, contexts in sorted(expansions.items()):
            complete = [dict(items) for items in sorted(contexts) if len(items) > 1]
            if not complete:
                continue
            # Even a narrower scope makes the unsuffixed shortcut ambiguous.
            if len(contexts) == 1:
                single[value] = complete[0]
            else:
                alternatives[value] = complete
        return single, alternatives

    def _pending_scopes(self, records=None):
        self._check_progress_snapshot()
        active = self._active_answers()
        if records is None and any(a.strength == "mandatory" and a.state != "no_preference"
                                   for a in active.values()):
            records = self._candidate_records(include_evidence=False)
        excluded = frozenset(row["id"] for row in records or () if row["tier"] == "excluded")
        for attribute_id, answer in active.items():
            if answer.state == "no_preference":
                continue
            # A skipped dimension is omitted from the menu even if the
            # substantive answer stays unchanged. Revisions compute fresh menus.
            skipped = frozenset(dim for key, dim in self.context_skips if key == attribute_id)
            entry = self._scope_menus.get(attribute_id)
            if entry is None or entry[:3] != (answer, excluded, skipped):
                values = self._context_values(attribute_id, excluded_ids=excluded)
                entry = deepcopy(answer), excluded, skipped, values, None
                self._scope_menus[attribute_id] = entry
            values = entry[3]
            pending = [(dimension, options) for dimension, options in values.items()
                       if dimension not in answer.context
                       and (attribute_id, dimension) not in self.context_skips]
            if not pending:
                continue
            yield attribute_id, answer, pending, excluded

    def scope_checklist(self):
        """List unanswered details without withdrawing any prior rejection."""
        groups = []
        for key, answer, pending, _ in self._pending_scopes():
            dimensions = sorted(dim for dim, _ in pending if dim not in answer.context_actions)
            if dimensions:
                groups.append({"attribute_id": key, "state": answer.state, "strength": answer.strength,
                               "dimensions": dimensions})
        return groups

    def shared_scopes(self):
        """Offer whole recorded contexts for explicit reuse across untouched answers."""
        groups = {}
        for key, answer, _, excluded in self._pending_scopes():
            if (answer.context or answer.context_actions or answer.applicability_confirmation
                    or any(attr == key for attr, _ in self.context_skips)):
                continue
            scopes = set()
            self._context_values(key, excluded_ids=excluded, collect_scopes=scopes)
            for scope in scopes:
                groups.setdefault(scope, []).append(answer)
        return [{"context": dict(scope), "answers": [a.to_dict() for a in answers]}
                for scope, answers in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))
                if len(answers) > 1]

    def apply_shared_scope(self, group):
        """Require an exact current offer before applying the user's joint choice."""
        require(group in self.shared_scopes(), "choose a current shared scope and its exact answers")
        # Scope does not change activation. No skips, rejections or confirmations
        # exist on these answers. Re-evaluate the entire population once.
        for item in group["answers"]:
            key = item["attribute_id"]
            self.answers[key] = dataclass_replace(self.answers[key], context=dict(group["context"]))
        progress = self.progress()
        self.history.append({"action": "apply_shared_scope", "group": deepcopy(group),
                             "candidate_count": progress["candidate_count"]})
        return progress

    def leave_scope_uncertain(self, groups):
        current = self.scope_checklist()
        require(current and current == groups, "confirm the current scope checklist")
        for group in current:
            self.context_skips.update((group["attribute_id"], dim) for dim in group["dimensions"])
        progress = self.progress()
        self.history.append({"action": "leave_scope_uncertain", "groups": current,
                             "candidate_count": progress["candidate_count"]})
        return progress

    def _scope_priority(self, item):
        """Estimate a split for this answer without choosing a situation for the user."""
        key, answer, pending, excluded = item
        entry = self._scope_menus[key]
        if entry[4] is not None:
            return entry[4]
        counts = {}
        dimensions = {name for name, _ in pending}
        # A new scope would withdraw an existing confirmation or rejection.
        # Do not use such a revision as a predicted answer.
        if not answer.context_actions and not answer.applicability_confirmation:
            for candidate in self.snapshot.candidates:
                if candidate.kind != "license" or candidate.state != "active" or candidate.id in excluded:
                    continue
                for scope, fact in _isolated_findings(candidate.facts.get(key, ())):
                    context = dict(scope)
                    if (not answer.context.items() <= context.items()
                            or not (context.keys() - answer.context.keys()) <= dimensions
                            or context == answer.context):
                        continue
                    outcome = _fact_outcome(fact, dataclass_replace(answer, context=context))
                    counts.setdefault(scope, Counter())[outcome] += 1
        # Only one whole scope can apply. Preserve answer order on equal scores.
        separation = max((row["conflict"] * (2 * row["supported"] + row["conditional"])
                          / (len(scope) - len(answer.context)) for scope, row in counts.items()), default=0)
        priority = (not bool(answer.applicability_confirmation), bool(separation),
                    answer.strength == "mandatory", separation)
        self._scope_menus[key] = (*entry[:4], priority)
        return priority

    def _next_applicability_question(self, records=None):
        questions = list(self._pending_scopes(records))
        if not questions:
            return None
        attribute_id, answer, pending, excluded = (
            questions[0] if len(questions) == 1 else max(questions, key=self._scope_priority))
        dimension, options = min(
            pending, key=lambda item: (_CONTEXT_ORDER.get(item[0], 2),
                                       len(item[1]), item[0]))
        choices = sorted(options)
        scopes, alternatives = self._scope_choices(answer, dimension, options, pending, excluded)
        actions = _applicability_actions(
            self._context_values(attribute_id, ignore_context=True).get(dimension, options))
        labels = {value: _plain_context(value) for value in choices}
        labels.update({actions["other"]: "A different situation",
                       actions["unsure"]: "I'm not sure"})
        label_counts = Counter(labels.values())
        labels = {value: (f"{label} [exact: {value}]"
                          if label_counts[label] > 1 else label)
                  for value, label in labels.items()}
        # Do not withdraw an earlier rejection of particular values.
        batch = sorted(key for key, _ in pending if key not in answer.context_actions)
        prior = answer.applicability_confirmation
        warning = {}
        if prior:
            warning = {"clears_confirmations": [dict(item["claim"])
                                               for item in (prior if isinstance(prior, list) else [prior])],
                       "preserve_confirmations_option": actions["unsure"]}
        return {
            **warning,
            "id": f"{attribute_id}.context.{dimension}",
            **({"skippable_dimensions": batch} if dimension in batch and len(batch) > 1 else {}),
            "kind": "applicability", "attribute_id": attribute_id,
            "dimension": dimension,
            "question": _CONTEXT_QUESTIONS.get(
                dimension,
                f"Which {_plain_context(dimension)} does your requirement concern?"),
            "options": choices + [actions["other"], actions["unsure"]],
            "option_labels": labels,
            "consequences": {
                actions["other"]: "The listed scoped findings may not apply to your situation.",
                actions["unsure"]: "These findings remain uncertain for your situation.",
            },
            "context_for": self.definitions[attribute_id].question,
            **({"scope_choices": scopes} if scopes else {}),
            **({"scope_alternatives": alternatives} if alternatives else {}),
        }

    def rejected_grant_evidence(self, attribute_id):
        """Resolve rejected offers on the active answer against this exact inventory."""
        return self._decision_evidence(attribute_id, rejected=True)

    def opposing_term_evidence(self, attribute_id):
        """Resolve recorded applicability choices without assuming they excluded an edition."""
        return self._decision_evidence(attribute_id, rejected=False)

    def _decision_evidence(self, attribute_id, *, rejected):
        answer = self._active_answers().get(attribute_id)
        if not answer or not answer.applicability_confirmation:
            return []
        offers = []
        for candidate in self.snapshot.candidates:
            if candidate.kind != "license" or candidate.state != "active":
                continue
            if rejected:
                facts = [fact.to_dict() for fact in candidate.facts.get(attribute_id, ())
                         if _rejected_grant(fact, answer)]
            else:
                facts = [{**fact.to_dict(), "evaluation_outcome": detail["evaluation_outcome"],
                          "matches_confirmation": detail["matches_confirmation"]}
                         for fact, detail in _confirmed_terms(candidate, answer)]
            if facts:
                evaluation = _evaluate_one(candidate, answer, include_evidence=False)
                offers.append({"candidate_id": candidate.id, "name": candidate.name,
                               "edition": candidate.edition, "facts": facts,
                               "outcome": evaluation["outcome"], "reason": evaluation["reason"]})
        return offers

    def inspect_profile(self, candidate_id: str):
        """Expose every vocabulary cell for one exact canonical candidate.

        This is an evidence inventory, not an answer to a user's licensing
        question. In particular, a scoped or missing fact is not a general
        permission, prohibition, or work-adoption finding.
        """
        self.snapshot.require_current_selection()
        candidate = next((item for item in self.snapshot.candidates
                          if item.id == candidate_id and item.kind == "license"
                          and item.state == "active"), None)
        require(candidate is not None, f"unknown active license candidate: {candidate_id}")
        cells = []
        for definition in self.snapshot.definitions:
            facts = candidate.facts.get(definition.id, ())
            contexts = sorted({key for fact in facts for key in _required_context(fact)})
            cells.append({
                "attribute_id": definition.id,
                "question": definition.question,
                "fact_status": ("no_fact" if not facts else
                                "scoped_fact" if contexts else "unscoped_fact"),
                "required_context_dimensions": contexts,
                "facts": [fact.to_dict() for fact in facts],
            })
        substantive_count = sum(
            any(fact["state"] in SUBSTANTIVE_STATES for fact in cell["facts"])
            for cell in cells)
        return {
            "candidate_id": candidate.id,
            **candidate.documentary_fields(),
            **candidate.inspection_fields(),
            "name": candidate.name,
            "edition": candidate.edition,
            "identifiers": list(candidate.identifiers),
            "knowledge_revision": self.snapshot.revision,
            "knowledge_qualification": self.snapshot.qualification,
            "question_vocabulary_qualification": self.snapshot.question_vocabulary_qualification,
            "attribute_count": len(cells),
            "fact_bearing_attribute_count": sum(cell["fact_status"] != "no_fact"
                                                for cell in cells),
            "substantive_fact_attribute_count": substantive_count,
            "no_substantive_fact_attribute_count": len(cells) - substantive_count,
            "textual_omission_attribute_count": sum(
                any(fact["state"] == "not_addressed" for fact in cell["facts"])
                for cell in cells),
            "scoped_fact_count": sum(cell["fact_status"] == "scoped_fact" for cell in cells),
            "missing_fact_count": sum(cell["fact_status"] == "no_fact" for cell in cells),
            "cells": cells,
            "coverage_note": "Fact presence does not establish a general right, actual work adoption, or a complete decision-grade profile.",
        }

    def _observations(self, candidate, key, split=None):
        """Reuse immutable edition data only. Never cache a pair or user evaluation."""
        cache_key = (candidate.id, key, split)
        cached = self._comparison_observations.get(cache_key)
        if cached is not None:
            return cached

        if split == "conditions":
            observations = tuple((fact.state, tuple(sorted(_required_context(fact).items())),
                                  _condition_signature(candidate, fact))
                                 for fact in candidate.facts.get(key, ()))
            self._comparison_observations[cache_key] = observations
            return observations

        def wording(value):
            if split is None:
                return value
            # Splitting preserves the number and position of every label.
            labels = candidate.identifiers if split == "identifier" else (candidate.name,)
            return _edition_words(labels, value)

        observations = tuple(
            (fact.state, tuple(sorted(_required_context(fact).items())),
             tuple(map(wording, fact.conditions)), wording(fact.statement),
             tuple(map(wording, fact.limitations)),
             fact.projection.get("source_predicate") if split else None)
            for fact in candidate.facts.get(key, ()))
        self._comparison_observations[cache_key] = observations
        return observations

    def _related_network_offer(self, left, right=None, *, attribute_id=None):
        """Keep the referenced edition's own evidence outside the pair and its scores."""
        if self.snapshot.qualification != "selected-sces" or (
                right is not None and left["candidate_id"] == right["candidate_id"]):
            return {}
        profiles = (left,) if right is None else (left, right)
        links = []
        for profile in profiles:
            if attribute_id in (None, "supplementary-terms"):
                links.extend(term["claim"] for term in profile.get("context_terms", ())
                             if term["topic"] == "supplementary-terms"
                             and term["scope"]["edition"] == "gnu-gpl-3.0"
                             and term["claim"]["id"] in {"gnu-gpl3-context-supplementary-terms",
                                                         "gnu-gpl3-context-supplementary-terms-permissions"}
                             and term["claim"]["revision"] == 1)
            if attribute_id in (None, "network_source_offer") and profile.get("edition") in _NETWORK_REFERENCES:
                for cell in profile["cells"]:
                    if cell["attribute_id"] != "network_source_offer":
                        continue
                    for fact in cell["facts"]:
                        claim = fact.get("claim") or {}
                        if (fact.get("scope", {}).get("edition") == profile["edition"]
                                and claim.get("id") == _NETWORK_REFERENCES[profile["edition"]]
                                and claim.get("revision") == 1):
                            links.append(claim)
        if not links:
            return {}
        identifier = "AGPL-3.0-only"
        matches = [c for c in self.snapshot.candidates if c.kind == "license" and c.state == "active"
                   and identifier in c.identifiers]
        if len(matches) != 1:
            return {}
        candidate, = matches
        facts = [fact.to_dict() for fact in candidate.facts.get("network_source_offer", ())]
        if not facts:
            return {}
        premises = [edge["basis"] for fact in facts for edge in fact.get("sources", ())
                    if edge.get("basis", {}).get("kind") == "claim"]
        offers = [t for t in candidate.inspection_fields().get("context_terms", ())
                  if t["claim"] in premises]
        return {"related_evidence": [{"candidate_id": candidate.id, "name": candidate.name,
                                      "source_identifier": identifier,
                                      "attribute_id": "network_source_offer", "facts": facts,
                                      "context_terms": offers, "referenced_by": links}]}

    def compare_profiles(self, left_id: str, right_id: str, *, attribute_id=None):
        """Compare recorded observations without inferring equivalence or compatibility."""
        self._check_progress_snapshot()
        left, right = self.inspect_profile(left_id), self.inspect_profile(right_id)
        context_only = attribute_id is not None and attribute_id not in self.definitions
        field = "context_terms"
        if context_only:
            left, right, field = _focus_context(left, right, attribute_id)
        candidates = {item.id: item for item in self.snapshot.candidates}
        active = self._active_answers()
        rows = []
        for a, b in zip(left["cells"], right["cells"], strict=True):
            key = a["attribute_id"]
            if attribute_id is not None and key != attribute_id:
                continue
            # Keep each finding paired with its own conditions and scope. Two
            # editions can swap source and binary duties with identical state sets.
            x = self._observations(candidates[left_id], key)
            y = self._observations(candidates[right_id], key)
            if not x or not y:
                status = "both_missing" if not x and not y else "evidence_gap"
            elif {v[0] for v in x} != {v[0] for v in y}:
                status = "different_states"
            elif Counter(v[:2] for v in x) != Counter(v[:2] for v in y):
                status = "different_scopes"
            elif Counter(x) == Counter(y):
                status = "same_recorded_pattern"
            elif Counter(self._observations(candidates[left_id], key, "name")) == Counter(
                    self._observations(candidates[right_id], key, "name")):
                status = "candidate_name_only_in_wording"
            else:
                xid = self._observations(candidates[left_id], key, "identifier")
                yid = self._observations(candidates[right_id], key, "identifier")
                if Counter(xid) == Counter(yid):
                    status = "candidate_name_only_in_wording"
                elif Counter(v[:3] for v in x) == Counter(v[:3] for v in y):
                    status = "different_statements_or_limits"
                elif Counter(self._observations(candidates[left_id], key, "conditions")) == Counter(
                        self._observations(candidates[right_id], key, "conditions")):
                    status = "different_statements_or_limits"
                else:
                    status = "different_conditions"
            classification = comparison_class(
                key, candidates[left_id].facts.get(key, ()), candidates[right_id].facts.get(key, ()),
                status, verified=self.snapshot.qualification in {"synthetic", "selected-sces"})
            answer = active.get(key)
            assessment = {}
            if answer and answer.state != "no_preference":
                assessment["requirement"] = answer.to_dict()
                for side, candidate_id in (("left", left_id), ("right", right_id)):
                    candidate = candidates[candidate_id]
                    evaluation = _evaluate_one(candidate, answer, include_evidence=False)
                    # A second potentially applicable finding can leave the result
                    # open. Keep the actual decision tied to this side and scope.
                    if answer.applicability_confirmation:
                        rejected = [deepcopy(_term_decision(fact, answer))
                                    for fact in candidate.facts.get(key, ()) if _rejected_grant(fact, answer)]
                        if rejected:
                            evaluation["rejected_grants"] = rejected
                        confirmations = [detail for _, detail in _confirmed_terms(candidate, answer)]
                        if confirmations:
                            evaluation["applicability_confirmations"] = confirmations
                    assessment[side + "_evaluation"] = {
                        k: v for k, v in evaluation.items() if k != "evidence"}
            rows.append({"attribute_id": key, "question": a["question"], "comparison": status,
                         "classification": classification,
                         "relevance": answer.strength if answer and answer.state != "no_preference" else "other",
                         "left": a, "right": b, **assessment})
        identity = ("candidate_id", "name", "edition", "identifiers", "version_elections", "context_terms",
                    "related_context_terms")
        contexts = _context_comparisons(left, right, field=field) if attribute_id is None or context_only else []
        elections = (_context_comparisons(left, right, field="version_elections")
                     if attribute_id is None and (left.get("version_elections") or right.get("version_elections"))
                     else [])
        return {
            **({"version_comparisons": elections} if elections else {}),
            **({"focused_context": attribute_id} if context_only else {}),
            **(self._related_network_offer(left, right, attribute_id=attribute_id)
               if attribute_id in (None, "supplementary-terms", "network_source_offer") else {}),
            **({"context_comparisons": contexts} if contexts else {}),
            "knowledge_revision": left["knowledge_revision"],
            "knowledge_qualification": left["knowledge_qualification"],
            "question_vocabulary_qualification": left["question_vocabulary_qualification"],
            "left": {k: left[k] for k in (*identity, "choice_notice") if k in left},
            "right": {k: right[k] for k in (*identity, "choice_notice") if k in right},
            "counts": dict(Counter(row["comparison"] for row in rows)),
            "same_edition": left_id == right_id,
            "classifications": dict(sorted(Counter(row["classification"] for row in rows).items())),
            "rows": rows,
            "coverage_note": (
                "Comparison uses recorded states, required contexts, conditions, statements and limits. "
                "Read the statements and limits before applying them. Differences can reflect "
                "wording or scope. Matching patterns do not establish legal equivalence or "
                "compatibility. Missing or unresolved evidence leaves the answer open."),
        }

    def inspect_candidates(self):
        return self._candidate_records(include_evidence=True)

    def remaining_ids(self):
        """Check eligibility without constructing every edition's evidence."""
        return {row["id"] for row in self._candidate_records(include_evidence=False)
                if row["tier"] != "excluded"}

    def browse_candidates(self, query="", *, evidence=None, attribute=None):
        """Search the remaining population without narrowing the session or reranking ties."""
        require(isinstance(query, str), "candidate search needs text")
        require(attribute is None or evidence is not None and attribute in self.definitions,
                "choose a known attribute for evidence search")
        if evidence is not None:
            require(isinstance(evidence, str) and evidence.strip(), "enter wording to find in the evidence")
            phrase = " ".join(evidence.split()).casefold()
            candidates = {candidate.id: candidate for candidate in self.snapshot.candidates}
        text = query.strip().casefold()
        records = self._candidate_records(include_evidence=False, summary=True)
        mandatory = {k for k, a in self._active_answers().items()
                     if a.strength == "mandatory" and a.state != "no_preference"}
        progress = self._progress(records)
        ranked = any(progress["tiers"][tier] for tier in ("demonstrated", "conditional", "unresolved"))
        previous = rank = None
        matches = []
        for index, row in enumerate(records, 1):
            if row["tier"] == "excluded":
                continue
            score = _evidence_score(row)
            if ranked and score != previous:
                rank, previous = index, score
            if text and not any(text in field.casefold() for field in
                                (row["name"], row["edition"] or "", row["id"], *row["identifiers"])):
                continue
            evaluations = row.pop("evaluations")
            # Preserve the reason for an evidence gap even when the raw
            # outcome is conditional on a term in the opposite direction.
            if row["mandatory_gap_count"]:
                row["mandatory_gaps"] = {
                    key: (value.get("grant_evidence_gap") or value.get("restriction_evidence_gap")
                          or value.get("duty_evidence_gap") or value["outcome"])
                    for key, value in evaluations.items() if key in mandatory and _mandatory_gap(value)}
            if evidence is not None:
                hits = []
                for key, facts in sorted(candidates[row["id"]].facts.items()):
                    if attribute is not None and key != attribute:
                        continue
                    for fact in facts:
                        fields = {"statement": (fact.statement,), "conditions": fact.conditions,
                                  "limitations": fact.limitations}
                        found = {field: [i for i, value in enumerate(values)
                                         if phrase in " ".join(value.split()).casefold()]
                                 for field, values in fields.items()}
                        if any(found.values()):
                            hits.append({"attribute_id": key, "fact": fact.to_dict(),
                                         "matched_fields": {k: v for k, v in found.items() if v}})
                if not hits:
                    continue
                row["evidence_matches"] = hits
            matches.append({**row, "rank": rank, "outcomes": {
                key: value["outcome"] for key, value in evaluations.items()
                if value["outcome"] != "skipped"}})
        return {**progress, "query": query, "match_count": len(matches), "candidates": matches,
                **({"evidence_query": evidence, "attribute_id": attribute} if evidence is not None else {}),
                "note": "Ranks compare the available evidence across all remaining editions. "
                        "Ties share a rank. A search changes only the display. "
                        "A high rank alone does not establish suitability."}

    @staticmethod
    def _scope_previews(candidate, answer):
        """Try each compatible finding's missing details against the entire edition."""
        if answer.context_actions:
            return []
        resets = bool(answer.applicability_confirmation)
        if resets:
            if not any(_rejected_grant(f, answer) for f in candidate.facts.get(answer.attribute_id, ())):
                return []
            # A real scope edit invalidates every prior decision on this answer.
            answer = dataclass_replace(answer, applicability_confirmation=None)
        previews = []
        seen = set()
        for fact in candidate.facts.get(answer.attribute_id, ()):
            if (fact.qualification not in {"synthetic", "selected-sces"}
                    or fact.state in {"unresolved", "not_addressed"}
                    or _fact_outcome(fact, answer) == "inapplicable"):
                continue
            required = _required_context(fact)
            missing = tuple(sorted((k, v) for k, v in required.items() if k not in answer.context))
            if not missing or missing in seen:
                continue
            seen.add(missing)
            trial = dataclass_replace(answer, context={**answer.context, **dict(missing)})
            evaluation = _evaluate_one(candidate, trial, include_evidence=False)
            remaining = []
            if evaluation["outcome"] in {"conditional", "unknown"}:
                for finding in candidate.facts[answer.attribute_id]:
                    if (finding.conditions and _required_context(finding).keys() <= trial.context.keys()
                            and _fact_outcome(finding, trial) == "conditional"):
                        remaining.append({"claim": dict(finding.claim) if finding.claim else None,
                                          "conditions": list(finding.conditions)})
            previews.append({"details": dict(missing), "outcome": evaluation["outcome"],
                             **({"clears_term_decisions": True} if resets else {}),
                             "reason": evaluation["reason"], "remaining_terms": remaining})
        return previews

    def _conditional_revisions(self, candidate, answer, active, *, answers=None):
        """Offer only same-direction choices supported by this edition as a whole."""
        answers = self.answers if answers is None else answers
        key = answer.attribute_id
        negative = answer.state in _NEGATIVE_PREDICATES
        target = answer.state if negative else "conditional"
        if target not in self.definitions[key].options or answer.context_actions:
            return []
        if not negative and (
                answer.direction not in {"grant", "duty"}
                or answer.state not in {"conditional", _requested_term("conditional", answer.direction)}):
            return []
        revisions = []
        for fact in candidate.facts.get(key, ()):
            if (fact.qualification not in {"synthetic", "selected-sces"} or not fact.conditions
                    or (fact.state != target if negative else fact.state not in {"conditional", "permit", "require"})
                    or (fact.state == "permit" and answer.direction != "grant")
                    or (fact.state == "require" and answer.direction != "duty")):
                continue
            context = {**_required_context(fact), **answer.context}
            # A different requirement needs fresh claim-specific review. Never
            # reuse confirmations or offer clearing them as the only change.
            trial = dataclass_replace(answer, state=target, conditions=tuple(fact.conditions),
                                      context=context, applicability_confirmation=None)
            if (answer.state == trial.state and answer.context == context
                    and set(answer.conditions) == set(trial.conditions)):
                continue
            if (_fact_outcome(fact, trial) != "supported"
                    or _evaluate_one(candidate, trial, include_evidence=False)["outcome"] != "supported"
                    or self._active_answers({**answers, key: trial}).keys() != active.keys()):
                continue
            action = {"action": "revise", "attribute_id": key, "state": target,
                      "strength": answer.strength, "conditions": list(trial.conditions), "context": context}
            option = {"claim": dict(fact.claim) if fact.claim else None, "action": action}
            prior = answer.applicability_confirmation
            if prior:
                option["clears_confirmations"] = [dict(item["claim"])
                                                  for item in (prior if isinstance(prior, list) else [prior])]
            revisions.append(option)
        return revisions

    @staticmethod
    def _projected_gaps(branch, candidate_id, outcomes):
        """Expand evidence only for unresolved or conflicting answers in the requested edition."""
        gaps = {}
        candidate = next(c for c in branch.snapshot.candidates if c.id == candidate_id)
        for key, outcome in outcomes.items():
            if outcome in {"supported", "skipped"}:
                continue
            answer = branch.answers[key]
            evaluation = _evaluate_one(candidate, answer)
            require(evaluation["outcome"] == outcome, "projected finding differs from ranking")
            gaps[key] = {"requested": answer.state, "strength": answer.strength,
                         "direction": answer.direction, **evaluation}
        return gaps

    def preview_conditional_action(self, action, *, candidate_id=None):
        """Evaluate the proposal for current survivors and rerank the full inventory in isolation."""
        key = action["attribute_id"]
        require(key in self.definitions and (action["state"] == "conditional"
                or (action["state"] in _NEGATIVE_PREDICATES and key in self.answers
                    and self.answers[key].state == action["state"]))
                and action["state"] in self.definitions[key].options and action["conditions"],
                "expected a conditional proposal with exact terms")
        branch = SelectionSession(self.snapshot)
        branch.answers = deepcopy(self.answers)
        branch.context_skips = self.context_skips.copy()
        apply = branch.revise if key in branch.answers else branch.answer
        apply(key, action["state"], strength=action["strength"],
              conditions=action["conditions"], context=action["context"])
        remaining = self.remaining_ids()
        records = branch._candidate_records(include_evidence=False, summary=True)
        outcomes = Counter(item["evaluations"][key]["outcome"] for item in records if item["id"] in remaining)
        detail = {}
        if candidate_id is not None:
            item = next((row for row in records if row["id"] == candidate_id), None)
            require(item is not None, "unknown candidate for conditional preview")
            states = {k: v["outcome"] for k, v in item["evaluations"].items()}
            detail["projected_gaps"] = self._projected_gaps(branch, candidate_id, states)
        return {"attribute_id": key, "remaining": len(remaining), **detail,
                "projected_result": self._projected_ranking(branch, records, remaining),
                "outcomes": {kind: outcomes[kind] for kind in sorted(_OUTCOMES)}}

    def _projected_ranking(self, branch, records, remaining):
        active = branch._active_answers()
        eligible, uncertain, leaders, recommended, top_count, status = branch._ranking(records, active)
        after = {item["id"] for item in eligible}
        changes = []
        if after != remaining:
            # Re-evaluate only editions crossing the mandatory exclusion boundary.
            # Other changes to rank or uncertainty are not exclusions.
            previous = self._active_answers()
            candidates = {c.id: c for c in self.snapshot.candidates}
            changed = after ^ remaining
            for record in records:
                identifier = record["id"]
                if identifier not in changed:
                    continue
                restored = identifier in after
                conflicts = []
                for key in sorted(previous.keys() | active.keys()):
                    old = previous.get(key)
                    new = active.get(key)
                    decisive = old if restored else new
                    if decisive is None or decisive.strength != "mandatory":
                        continue
                    before = (_evaluate_one(candidates[identifier], old, include_evidence=False)["outcome"]
                              if old else "inactive")
                    projected = record["evaluations"][key]["outcome"] if new else "inactive"
                    if (before if restored else projected) == "conflict":
                        conflicts.append({"attribute_id": key, "before": before, "after": projected})
                changes.append({"candidate_id": identifier, "name": record["name"],
                                "change": "restored" if restored else "newly_excluded",
                                "projected_tier": record["tier"], "mandatory_conflicts": conflicts})
        return {"status": status, "candidate_count": len(after),
                "restored": len(after - remaining), "newly_excluded": len(remaining - after),
                "eligibility_changes": changes,
                "demonstrated_leaders": [{"candidate_id": r["id"], "name": r["name"]} for r in leaders],
                "top_evidence_tie_count": top_count, "uncertain_alternatives_count": len(uncertain),
                "recommended_id": recommended["id"] if recommended else None}

    def preview_conditional_revisions(self, candidate_id, numbers):
        """Preview an explicit set of displayed alternatives. Never accept them as a group."""
        view = self.assess_candidate(candidate_id)
        menu = view["conditional_revisions"]
        require(isinstance(numbers, (list, tuple)) and len(numbers) >= 2
                and all(type(n) is int and 1 <= n <= len(menu) for n in numbers),
                "choose two or more displayed revision numbers")
        proposals = [{"number": n, **menu[n - 1]} for n in sorted(numbers)]
        keys = {p["action"]["attribute_id"] for p in proposals}
        require(len(keys) == len(proposals), "choose only one alternative per answer")
        branch = SelectionSession(self.snapshot)
        branch.answers = deepcopy(self.answers)
        branch.context_skips = self.context_skips.copy()
        active = self._active_answers()
        for proposal in proposals:
            action = proposal["action"]
            key = action["attribute_id"]
            branch.revise(key, action["state"], strength=action["strength"],
                          conditions=action["conditions"], context=action["context"])
            require(branch._active_answers().keys() == active.keys(),
                    "these revisions change the active questions; inspect them separately")
        records = branch._candidate_records(include_evidence=False, summary=True)
        projected = next(item for item in records if item["id"] == candidate_id)
        outcomes = {k: v["outcome"] for k, v in projected["evaluations"].items()}
        require(all(outcomes[k] == "supported" for k in keys), "combined terms no longer match this edition")
        remaining = self.remaining_ids()
        joint = Counter()
        for item in records:
            if item["id"] in remaining:
                states = {item["evaluations"][k]["outcome"] for k in keys}
                joint["conflict" if "conflict" in states else
                      "supported" if states == {"supported"} else "open"] += 1
        gaps = self._projected_gaps(branch, candidate_id, outcomes)
        return {"candidate_id": candidate_id, "proposals": proposals,
                "projected_gaps": gaps,
                "joint_outcomes": {k: joint[k] for k in ("supported", "conflict", "open")},
                "knowledge_revision": self.snapshot.revision, "knowledge_qualification": self.snapshot.qualification,
                "assumes_no_further_confirmations": True, "prior_tier": view["candidate"]["tier"],
                "projected_tier": projected["tier"], "projected_outcomes": outcomes,
                "projected_result": self._projected_ranking(branch, records, remaining)}

    def _revision_menu(self, candidate, active, evaluations):
        """Keep the proposal numbers in tie previews and 'consider' identical."""
        menu = [option for key, answer in active.items()
                if answer.state != "no_preference" and evaluations[key]["outcome"] in {"conditional", "unknown"}
                for option in self._conditional_revisions(candidate, answer, active)]
        # Extend the menu without renumbering existing proposals.
        return sorted(menu, key=lambda option: (option["action"]["state"] in _NEGATIVE_PREDICATES,
                                                "clears_confirmations" in option))

    def _review_options(self, record, active, candidate):
        reviews, grant_reviews = [], []
        if record["tier"] != "excluded":
            for key, answer in active.items():
                if answer.context_actions or (answer.state == "conditional" and not answer.conditions):
                    continue
                requested = _requested_term(answer.state, answer.direction)
                prior = answer.applicability_confirmation
                previous = prior if isinstance(prior, list) else [prior] if prior else []
                if requested == "permit" and answer.direction == "grant" and answer.strength == "mandatory":
                    grants = _opposing_terms((candidate,), key, "prohibit", answer.context, previous)
                    if grants:
                        grant_reviews.append({"attribute_id": key, "terms": grants,
                                              "requested_conditions": list(answer.conditions)})
                if not record["evaluations"][key].get("possible_conflict"):
                    continue
                terms = _opposing_terms((candidate,), key, requested, answer.context, previous,
                                        conditional=bool(answer.conditions))
                if terms:
                    reviews.append({"attribute_id": key, "requested": requested, "terms": terms,
                                    "overlap": ({"state": requested, "conditions": list(answer.conditions)}
                                                if answer.conditions else None)})
        return reviews, grant_reviews

    def leading_check_records(self):
        """Restrict optional term review to the current best evidence score."""
        records = self._candidate_records(include_evidence=False, summary=True)
        eligible, _, _, _, count, _ = self._ranking(records, self._active_answers())
        return eligible[:count]

    def leading_term_options(self):
        """Find independent alternatives for every open answer, without changing the interview."""
        active = self._active_answers()
        return self._term_options(self.leading_check_records(), active, remaining=False)

    def remaining_term_options(self):
        """Find previews across surviving editions without dropping stated conditions."""
        records = self._candidate_records(include_evidence=False, summary=True)
        return self._term_options([r for r in records if r["tier"] != "excluded"],
                                  self._active_answers(), remaining=True)

    def _term_options(self, records, active, *, remaining):
        candidates = {c.id: c for c in self.snapshot.candidates}
        options = []
        for record in records:
            evaluations = record["evaluations"]
            pending = [k for k, a in active.items() if a.state != "no_preference"
                       and evaluations[k]["outcome"] != "supported"]
            if not pending or any(evaluations[k]["outcome"] not in {"conditional", "unknown"}
                                  or (not remaining and active[k].applicability_confirmation) for k in pending):
                continue
            menu = self._revision_menu(candidates[record["id"]], active, evaluations)
            keys = [p["action"]["attribute_id"] for p in menu]
            if len(keys) != len(pending) or set(keys) != set(pending):
                continue
            # Each option is supported separately. Only the existing preview
            # checks their combined activation and effect on other editions.
            item = {"candidate_id": record["id"], "name": record["name"],
                    "attributes": keys, "numbers": list(range(1, len(keys) + 1))}
            if remaining:
                if any(not set(active[k].conditions).issubset(p["action"]["conditions"])
                       for k, p in zip(keys, menu, strict=True)):
                    continue
                item["would_clear"] = {k: p["clears_confirmations"]
                                       for k, p in zip(keys, menu, strict=True) if p.get("clears_confirmations")}
            options.append(item)
        return {"knowledge_revision": self.snapshot.revision,
                "knowledge_qualification": self.snapshot.qualification,
                ("remaining_count" if remaining else "leader_count"): len(records),
                "individual_options": options, "combined_effect_checked": False}

    def conflict_checks(self, records=None, *, candidate_id=None, attribute=None):
        """Yield exact terms whose confirmation alone would exclude this edition."""
        yield from self._single_term_checks(records, candidate_id, attribute, grants=False)

    def grant_checks(self, records=None, *, candidate_id=None, attribute=None):
        """Yield offers whose explicit rejection alone would exclude this edition."""
        yield from self._single_term_checks(records, candidate_id, attribute, grants=True)

    def unresolved_grant_pair(self, leaders):
        """Start with a simple shared check, independent of interview order."""
        if len(leaders) != 2 or any(row["tier"] != "unresolved" for row in leaders):
            return None
        ids = [row["id"] for row in leaders]
        pairs = self.paired_grant_options(*ids)
        if not pairs:
            return None
        # Both grants are individually actionable on every returned topic.
        # Break equal complexity ties by catalog order, never by edition.
        keys = [key for key in self.definitions if key in pairs]
        keys.sort(key=lambda key: self.definitions[key].complexity)
        return {"candidate_ids": ids, "attribute_ids": keys}

    def paired_grant_checks(self, left, right, attribute):
        """Offer two individually actionable grants for one required permission."""
        if attribute not in self.definitions:
            return []
        return self.paired_grant_options(left, right, attribute).get(attribute, [])

    def paired_grant_options(self, left, right, attribute=None):
        return self.shortlist_grant_options((left, right), attribute)

    def shortlist_grant_options(self, identifiers, attribute=None):
        """Group decisive checks in one pass per edition, preserving answer order."""
        if len(identifiers) < 2 or len(set(identifiers)) != len(identifiers):
            return {}
        sides = []
        for identifier in identifiers:
            choices = {}
            for option in self.grant_checks(candidate_id=identifier, attribute=attribute):
                choices.setdefault(option["attribute_id"], []).append(option)
            sides.append(choices)
        result = {}
        for key in sides[0]:
            if not all(len(side.get(key, ())) == 1 for side in sides):
                continue
            checks = [side[key][0] for side in sides]
            claims = [check["terms"][0]["claim"] for check in checks]
            if len({(c["id"], c["revision"]) for c in claims}) == len(checks):
                result[key] = checks
        return result

    def grant_period_examples(self, leaders=None):
        """Locate time wording for inspection. A duration can govern an unrelated duty."""
        if leaders is None:
            leaders = self.leading_check_records()
        return self.period_examples_from_checks(self.grant_checks(leaders))

    @staticmethod
    def period_examples_from_checks(checks):
        examples = []
        seen = set()
        for number, check in enumerate(checks, 1):
            term, = check["terms"]
            if term["candidate_id"] in seen:
                continue
            for field, texts in (("statement", [term["statement"]]), ("conditions", term["conditions"])):
                for text in texts:
                    match = _NUMBERED_PERIOD.search(" ".join((text or "").split()))
                    if match:
                        examples.append({"leader_check": number, "attribute_id": check["attribute_id"], "field": field,
                                         "wording": match.group(), "term": term})
                        seen.add(term["candidate_id"])
                        break
                if term["candidate_id"] in seen:
                    break
            if len(examples) == 3:
                break
        return examples

    def _single_term_checks(self, records, candidate_id, attribute, *, grants):
        active = {k: a for k, a in self._active_answers().items()
                  if (attribute is None or k == attribute)
                  and a.strength == "mandatory" and a.state != "no_preference"
                  and (not grants or (a.direction == "grant" and _requested_term(a.state, a.direction) == "permit"))}
        if not active:
            return
        if candidate_id is not None:
            records = self._candidate_records(include_evidence=True, candidate_id=candidate_id)
        elif records is None:
            records = self._candidate_records(include_evidence=False, summary=True)
        candidates = {c.id: c for c in self.snapshot.candidates}
        for record in records:
            if record["tier"] == "excluded" or (not grants and not record["possible_conflicts"]):
                continue
            candidate = candidates[record["id"]]
            keys = active if grants else {k: active[k] for k in record["possible_conflicts"] if k in active}
            conflicts, offers = self._review_options(record, keys, candidate)
            for review in (offers if grants else conflicts):
                key = review["attribute_id"]
                answer = active[key]
                prior = answer.applicability_confirmation
                previous = prior if isinstance(prior, list) else [prior] if prior else []
                for term in review["terms"]:
                    decision = {k: term[k] for k in ("claim", "conditions", "context")}
                    if grants:
                        decision.update(reject_grant=True, requested_conditions=review["requested_conditions"])
                    else:
                        decision["confirmed"] = True
                        if review["overlap"]:
                            decision["overlap"] = review["overlap"]
                    trial = dataclass_replace(answer, applicability_confirmation=[*previous, decision])
                    # Evaluate all sibling findings. An opposing term can
                    # still leave the cell unresolved after confirmation.
                    if _evaluate_one(candidate, trial, include_evidence=False)["outcome"] == "conflict":
                        yield {**review, "terms": [term]}

    def comparison_reviews(self, candidate_id, attribute=None):
        """Offer the same decisions as assess without computing unrelated previews."""
        active = self._active_answers()
        if not any(answer.strength == "mandatory" and answer.state != "no_preference"
                   for answer in active.values()):
            return []
        record, = self._candidate_records(include_evidence=True, candidate_id=candidate_id)
        candidate = next(item for item in self.snapshot.candidates if item.id == candidate_id)
        terms, grants = self._review_options(record, active, candidate)
        return [{"candidate_id": candidate_id, "attribute_id": row["attribute_id"], "kind": kind,
                 "claims": [term["claim"] for term in row["terms"]]}
                for kind, group in (("opposing_term", terms), ("grant", grants))
                for row in group if attribute is None or row["attribute_id"] == attribute]

    def assess_candidate(self, candidate_id: str):
        """Inspect one edition without changing the population or inferring missing answers."""
        detail = self._assessment_detail(candidate_id)
        return {**self.progress(), **detail}

    def assess_candidates(self, identifiers):
        """Evaluate a shortlist with one shared interview and one progress calculation."""
        require(isinstance(identifiers, (list, tuple)) and len(identifiers) >= 2
                and all(isinstance(i, str) for i in identifiers)
                and len(set(identifiers)) == len(identifiers), "choose distinct editions to assess")
        details = [self._assessment_detail(i) for i in identifiers]
        rows = []
        for key, answer in self._active_answers().items():
            if answer.state == "no_preference":
                continue
            cells = []
            for detail in details:
                candidate = detail["candidate"]
                evaluation = candidate["evaluations"][key]
                partial = self._partial_answer(evaluation)
                cells.append({"candidate_id": candidate["id"],
                              "outcome": evaluation["outcome"],
                              **{flag: evaluation[flag] for flag in ("possible_conflict", "grant_evidence_gap",
                                                                     "restriction_evidence_gap", "duty_evidence_gap")
                                 if flag in evaluation},
                              **({"partial_coverage": True} if partial else {}),
                              "grant_review": any(g["attribute_id"] == key
                                                  for g in detail.get("grant_reviews", ()))})
            rows.append({"attribute_id": key, "strength": answer.strength,
                         "requested": answer.state, "cells": cells})
        return {**self.progress(), "assessment_rows": rows, "assessments": details}

    @staticmethod
    def _related_questions(profile, evaluations):
        """Navigate to other findings without applying them to the open question."""
        related = {
            "use_software": ("patent_grant",),
            "commercial_use": ("commercial_redistribution", "redistribute_binary"),
            "share_modifications": ("modify_software", "redistribute_source", "redistribute_binary"),
        }

        def origin(fact):
            scope = fact.get("scope", {})
            return scope.get("edition"), scope.get("provenance")

        cells = {cell["attribute_id"]: cell for cell in profile["cells"]}
        links = {}
        for key, targets in related.items():
            if evaluations.get(key, {}).get("outcome") != "unknown":
                continue
            origins = {origin(fact) for fact in cells[key]["facts"]
                       if fact["state"] == "unresolved" and all(origin(fact))
                       and fact.get("projection", {}).get("source_predicate") == "partial-coverage"}
            for target in targets:
                if target not in cells:
                    continue
                claims = [fact["claim"] for fact in cells[target]["facts"]
                          if fact["state"] in SUBSTANTIVE_STATES and fact.get("claim") and origin(fact) in origins]
                if claims:
                    links.setdefault(key, []).append({"attribute_id": target, "question": cells[target]["question"],
                                                      "claims": claims})
        return links

    def _assessment_detail(self, candidate_id):
        profile = self.inspect_profile(candidate_id)
        record, = self._candidate_records(include_evidence=True, candidate_id=candidate_id)
        active = self._active_answers()
        states = {key: answer.state for key, answer in active.items()}
        followups = []
        for cell in profile["cells"]:
            key = cell["attribute_id"]
            definition = self.definitions[key]
            if key in self.answers or not definition.applies(states, self.definitions):
                continue
            parents = {parent for group in (definition.activate_when, definition.activate_any)
                       for parent, options in group.items() if parent in states and
                       definition.prerequisite_matches(parent, states[parent], self.definitions, states=options)}
            if parents:
                followups.append({**cell, "related_answers": sorted(parents)})
        reviews = []
        grant_reviews = []
        scope_previews = []
        revisions = []
        if record["tier"] != "excluded":
            candidate = next(item for item in self.snapshot.candidates if item.id == candidate_id)
            revisions = self._revision_menu(candidate, active, record["evaluations"])
            for key, answer in active.items():
                if record["evaluations"][key]["outcome"] in {"conditional", "unknown"}:
                    options = self._scope_previews(candidate, answer)
                    if options:
                        scope_previews.append({"attribute_id": key, "options": options})
            reviews, grant_reviews = self._review_options(record, active, candidate)
        links = self._related_questions(profile, record["evaluations"])
        return {
            "candidate": record, "pending_term_reviews": reviews,
            **({"related_questions": links} if links else {}),
            **({"grant_reviews": grant_reviews} if grant_reviews else {}),
            "scope_previews": scope_previews,
            "conditional_revisions": revisions,
            "unanswered_followups": followups,
            "note": "This assessment covers your active answers only. Related questions are "
                    "unanswered and do not affect the result. Check each finding's scope and conditions.",
        }

    def _candidate_records(self, *, include_evidence, candidate_id=None, summary=False):
        active = self._active_answers()
        population = [item for item in self.snapshot.candidates
                      if item.kind == "license" and item.state == "active"
                      and (candidate_id is None or item.id == candidate_id)]
        records = []
        columns = None if include_evidence else self._progress_outcomes(active, population)
        substantive = {key: answer for key, answer in active.items()
                       if answer.state != "no_preference"}
        for candidate in population:
            # Progress needs only IDs and tiers. Absence of all facts can
            # never eliminate a candidate, even for mandatory answers.
            if not include_evidence and not summary and not candidate.facts:
                records.append({"id": candidate.id,
                                "tier": "unresolved" if substantive else "unassessed"})
                continue
            evaluations = ({key: _evaluate_one(candidate, answer, include_evidence=include_evidence)
                            for key, answer in active.items()} if include_evidence or not candidate.facts else
                           {key: column[candidate.id] for key, column in columns.items()})
            mandatory = [(active[key], evaluation) for key, evaluation in evaluations.items()
                         if active[key].strength == "mandatory" and active[key].state != "no_preference"]
            preferences = [(active[key], evaluation) for key, evaluation in evaluations.items()
                           if active[key].strength == "preference" and active[key].state != "no_preference"]
            has_conflict = any(item["outcome"] == "conflict" for _, item in mandatory)
            has_unknown = any(evaluations[key]["outcome"] in {"unknown", "inapplicable"}
                              for key in substantive)
            has_conditional = any(evaluations[key]["outcome"] == "conditional"
                                  for key in substantive)
            has_supported = any(evaluations[key]["outcome"] == "supported"
                                for key in substantive)
            gap_count = sum(_mandatory_gap(item) for _, item in mandatory)
            if has_conflict:
                tier = "excluded"
            elif not substantive:
                tier = "unassessed"
            elif has_unknown or gap_count:
                # Opposite-direction evidence alone cannot establish the
                # requested grant or prohibition, even provisionally.
                tier = "unresolved"
            elif has_conditional:
                tier = "conditional"
            elif not has_supported:
                tier = "preference_conflict"
            else:
                tier = "demonstrated"
            if not include_evidence and not summary:
                records.append({"id": candidate.id, "tier": tier})
                continue
            record = {
                "id": candidate.id, "name": candidate.name, "edition": candidate.edition,
                "identifiers": list(candidate.identifiers), "tier": tier,
                **candidate.documentary_fields(),
                "mandatory_evidence_gap": bool(gap_count),
                "mandatory_gap_count": gap_count,
                "mandatory_matches": sum(item["outcome"] == "supported" for _, item in mandatory),
                "preference_matches": sum(item["outcome"] == "supported" for _, item in preferences),
                "preference_conflicts": sum(item["outcome"] == "conflict" for _, item in preferences),
                "possible_conflicts": sorted(key for key, value in evaluations.items()
                                             if value.get("possible_conflict")),
                "unknown_count": sum(item["outcome"] in {"unknown", "inapplicable"}
                                     for item in evaluations.values()),
                "evaluations": evaluations,
            }
            records.append(record)
        return sorted(records, key=_evidence_rank_key) if include_evidence or summary else records

    @staticmethod
    def _scoped_split(groups, probes):
        """Estimate separation after a follow-up, without adopting any context."""
        best = 0
        for scope, facts in groups.items():
            if len(facts) < 2:
                continue
            # One answer can select only one scope. Count each pair at most
            # once, and discount the extra decisions needed to specify it.
            plain = [fact for fact in facts if not fact.conditions]
            for probe in probes:
                if probe.state == "conditional":
                    # Exact terms can separate a supported answer from one
                    # still subject to conditions. Never score that as a
                    # conflict. Each fact needs only its own exact probe.
                    matched = Counter()
                    for fact in facts:
                        if not fact.conditions:
                            continue
                        answer = dataclass_replace(probe, context=dict(scope),
                                                   conditions=tuple(fact.conditions))
                        if _fact_outcome(fact, answer) == "supported":
                            matched[frozenset(fact.conditions)] += 1
                    total = sum(matched.values())
                    for count in matched.values():
                        best = max(best, count * (total - count) / (2 + len(scope)))
                    continue
                # A request for no express term can conflict with the
                # existence of a conditional provision. Exercise the same
                # evaluator as a real answer, including those provisions.
                relevant = facts if probe.state == "explicit_absence" else plain
                if len(relevant) < 2:
                    continue
                scoped = dataclass_replace(probe, context=dict(scope))
                counts = Counter(_fact_outcome(fact, scoped) for fact in relevant)
                pairs = counts["supported"] * counts["conflict"]
                # A still-conditional candidate survives the filter, but
                # contributes less signal than a supported match.
                pairs += 0.5 * counts["conditional"] * counts["conflict"]
                best = max(best, pairs / (1 + len(scope)))
        return best

    def _score_question(self, definition: AttributeDefinition, candidates: list[dict]):
        if not candidates:
            return None
        states = []
        scoped_candidates = 0
        scopes = {}
        by_id = {item.id: item for item in self.snapshot.candidates}
        direction = _question_direction(definition)
        simple_probes = tuple(SelectionAnswer(definition.id, option, direction=direction)
                              for option in definition.options if option != "no_preference")
        conditional = next((p for p in simple_probes if p.state == "conditional"), None)
        condition_keys = None
        for record in candidates:
            candidate = by_id[record["id"]]
            facts = candidate.facts.get(definition.id, ())
            qualified = [fact for fact in facts
                         if fact.state not in {"unresolved", "not_addressed", "inapplicable"}]
            single_scope = (_required_context(facts[0]) if qualified and len(facts) == 1 else None)
            if single_scope:
                # A lone finding is already isolated. Keep the computed
                # scope instead of decoding its documentary metadata twice.
                scopes.setdefault(tuple(sorted(single_scope.items())), []).append(facts[0])
                scoped_candidates += 1
                states.append(None)
                continue
            if single_scope is None and not any(_usable_for_default_question(fact) for fact in qualified):
                # Retain the full population in the denominator. Only a
                # scoped finding contributes signal here, never a known vote.
                scoped_candidates += bool(qualified)
                if qualified:
                    for scope, fact in _isolated_findings(facts):
                        if scope:
                            scopes.setdefault(scope, []).append(fact)
                states.append(None)
                continue
            outcomes = [_evaluate_one(candidate, answer, include_evidence=False)["outcome"]
                        for answer in simple_probes]
            if conditional is not None:
                # With no confirmations or scope, a conditional probe can
                # differ from the generic answer only on an exact condition
                # set in this candidate. Evaluate those sets against *all*
                # sibling findings, including scoped and inapplicable ones.
                if condition_keys is None:
                    condition_keys = dict.fromkeys(
                        frozenset(fact.conditions) for item in candidates
                        for fact in by_id[item["id"]].facts.get(definition.id, ()) if fact.conditions)
                default = outcomes[simple_probes.index(conditional)]
                overrides = {}
                for fact in facts:
                    if fact.conditions:
                        key = frozenset(fact.conditions)
                        if key not in overrides:
                            probe = dataclass_replace(conditional, conditions=tuple(fact.conditions))
                            overrides[key] = _evaluate_one(candidate, probe, include_evidence=False)["outcome"]
                outcomes.extend(overrides.get(key, default) for key in condition_keys)
            outcomes = tuple(outcomes)
            state = outcomes if any(
                outcome not in {"unknown", "inapplicable"} for outcome in outcomes) else None
            if state is None and any(not _usable_for_default_question(fact) for fact in qualified):
                scoped_candidates += 1
            states.append(state)
        total_pairs = max(1, len(states) * (len(states) - 1) / 2)
        counts = Counter(state for state in states if state is not None)
        known = sum(counts.values())
        unknown = len(states) - known - scoped_candidates
        # An unknown option is never evidence of a different legal answer.
        # Compare only options resolved on both sides; documented outcomes
        # versus wholly unknown candidates contribute the smaller signal below.
        unresolved = {"unknown", "inapplicable"}
        # Distinct groups with no missing answers always differ on at
        # least one resolved option. Avoid rescanning their full vectors.
        groups = [(state, count, unresolved.isdisjoint(state)) for state, count in counts.items()]
        distinct = sum(left_count * right_count
                       for i, (left, left_count, left_complete) in enumerate(groups)
                       for right, right_count, right_complete in groups[i + 1:]
                       if (left_complete and right_complete)
                       or any(a != b and a not in unresolved and b not in unresolved
                              for a, b in zip(left, right)))
        known_unknown = known * unknown
        # Scoped findings are question signal, not generic proof. They justify
        # asking the attribute and then a precise applicability followup, but
        # never count as a known yes/no for candidate elimination.
        # Give each scoped candidate half a pair per peer, independent of
        # whether the peer also has scope. Counting only mixed pairs makes
        # filling a gap *lower* the score once half the inventory is covered.
        # Keep a small signal for a single remaining candidate.
        scoped_signal = scoped_candidates * (len(states) - 1) / 2 + 0.1 * scoped_candidates
        separation = self._scoped_split(scopes, simple_probes)
        information = (distinct + separation + 0.2 * known_unknown + 0.1 * scoped_signal) / total_pairs
        if information <= 0:
            return None
        score = information / (1 + 0.3 * (definition.complexity - 1))
        return {
            "attribute_id": definition.id, "score": score,
            "information": information, "known_candidates": sum(value is not None for value in states),
            "unknown_candidates": unknown,
            "distinct_known_states": len({value for value in states if value is not None}),
            "complexity": definition.complexity,
            "scoped_candidates": scoped_candidates,
        }

    def _unlock_signal(self, attribute_id, score_for, memo, seen=frozenset(), possible=None):
        """Best information reachable under every prerequisite on a question path."""
        if attribute_id in seen:
            return None
        if possible is None:
            possible = {key: (frozenset((self.answers[key].state,))
                              if key in self.answers else frozenset(definition.options))
                        for key, definition in self.definitions.items()}
        memo_key = (attribute_id, tuple(sorted(
            (key, tuple(sorted(states))) for key, states in possible.items())))
        if memo_key in memo:
            return memo[memo_key]
        seen = seen | {attribute_id}
        best = None

        def constrain_ancestors(identifier, choices, via):
            # A child can require every activate_when parent and one
            # activate_any parent. Explore feasible OR paths while intersecting
            # shared ancestor choices, so an impossible path earns no score.
            budget = [256]

            def search(pending, choices, visited):
                budget[0] -= 1
                if budget[0] < 0:
                    return []
                if not pending:
                    return [choices]
                current, forced = pending[-1]
                pending = pending[:-1]
                if current in visited:
                    return search(pending, choices, visited)
                visited = visited | {current}
                definition = self.definitions[current]
                narrowed = dict(choices)
                for parent, states in definition.activate_when.items():
                    eligible = frozenset(
                        state for state in narrowed[parent]
                        if definition.prerequisite_matches(
                            parent, state, self.definitions, states=states))
                    if not eligible:
                        return []
                    narrowed[parent] = eligible
                    pending = pending + [(parent, None)]
                alternatives = (definition.activate_any.items()
                                if forced is None else ((forced, definition.activate_any[forced]),))
                if not definition.activate_any:
                    return search(pending, narrowed, visited)
                paths = []
                for parent, states in alternatives:
                    eligible = frozenset(
                        state for state in narrowed[parent]
                        if definition.prerequisite_matches(
                            parent, state, self.definitions, states=states))
                    if not eligible:
                        continue
                    branch = dict(narrowed)
                    branch[parent] = eligible
                    paths.extend(search(pending + [(parent, None)], branch, visited))
                    if len(paths) >= 32:
                        break
                return paths[:32]

            return search([(identifier, via)], dict(choices), frozenset())

        for child in self.snapshot.definitions:
            if attribute_id not in child.activate_when and attribute_id not in child.activate_any:
                continue
            via = attribute_id if attribute_id in child.activate_any else None
            for narrowed in constrain_ancestors(child.id, possible, via):
                direct = None if child.id in self.answers else score_for(child.id)
                nested = self._unlock_signal(child.id, score_for, memo, seen, narrowed)
                for item in (direct, nested):
                    if item is not None and (best is None or item["score"] > best["score"]):
                        best = item
        memo[memo_key] = best
        return best

    def next_question(self):
        return self._next_question(None)

    def _leader_splits(self, choices, active, population_size):
        """Break close question scores with evidence from a strict subset of tied leaders."""
        if len(choices) < 2 or population_size < 3:
            return {}
        substantive = {key: a for key, a in active.items() if a.state != "no_preference"}
        if not substantive:
            return {}
        # Skipping unrelated topics cannot rerank the same population.
        if self._leader_answers != substantive:
            _, leaders = self.comparison_candidates()
            ids = {row["id"] for row in leaders}
            if ids != self._leader_ids:
                self._leader_scores.clear()
                self._leader_ids = ids
            self._leader_answers = deepcopy(substantive)
        if not self._leader_ids or len(self._leader_ids) == population_size:
            return {}
        candidates = [c for c in self.snapshot.candidates if c.id in self._leader_ids]
        splits = {}
        for item in choices:
            key = item["attribute_id"]
            definition = self.definitions[key]
            cached = self._leader_scores.get(key)
            if cached and cached[0] is definition:
                splits[key] = cached[1]
                continue
            groups = {}
            for candidate in candidates:
                for scope, fact in _isolated_findings(candidate.facts.get(key, ())):
                    groups.setdefault(scope, []).append(fact)
            probes = [SelectionAnswer(key, state, direction=_question_direction(definition))
                      for state in definition.options if state != "no_preference"]
            splits[key] = self._scoped_split(groups, probes)
            self._leader_scores[key] = definition, splits[key]
        return splits

    def _next_question(self, records):
        if not self.topics_first:
            applicability = self._next_applicability_question(records)
            if applicability is not None:
                return applicability
        active = self._active_answers()
        states = {key: answer.state for key, answer in active.items()}
        if records is None:
            records = self._candidate_records(include_evidence=False)
        candidates = [item for item in records if item["tier"] != "excluded"]
        # Direct discrimination uses only the frozen facts, definition and
        # eligible IDs. Recompute applicability and prerequisite paths for
        # every answer, even when the same licenses remain in contention.
        population = tuple(sorted(item["id"] for item in candidates))
        if self._score_snapshot is not self.snapshot or population != self._score_population:
            self._score_snapshot = self.snapshot
            self._score_population = population
            self._direct_scores.clear()
            self._leader_answers.clear()
            self._leader_ids.clear()
            self._leader_scores.clear()
        unlock_scores = {}

        def score_for(identifier):
            definition = self.definitions[identifier]
            entry = self._direct_scores.get(identifier)
            if entry is None or entry[0] is not definition:
                entry = definition, self._score_question(definition, candidates)
                self._direct_scores[identifier] = entry
            return entry[1]

        scores = []
        for definition in self.snapshot.definitions:
            if definition.id in self.answers or not definition.applies(states, self.definitions):
                continue
            item = score_for(definition.id)
            unlock = self._unlock_signal(definition.id, score_for, unlock_scores)
            if unlock is not None:
                unlock_score = 0.5 * unlock["score"] / (
                    1 + 0.3 * (definition.complexity - 1))
                if item is None:
                    item = {"attribute_id": definition.id, "score": unlock_score,
                            "information": 0, "known_candidates": 0,
                            "unknown_candidates": len(candidates),
                            "distinct_known_states": 0,
                            "complexity": definition.complexity,
                            "scoped_candidates": 0}
                else:
                    item = {**item, "score": max(item["score"], unlock_score)}
            if item is not None:
                scores.append(item)
        if not scores:
            return self._next_applicability_question(records) if self.topics_first else None
        best = max(item["score"] for item in scores)
        # Comparable information values favor shorter, simpler questions.
        near = [item for item in scores if item["score"] >= 0.95 * best]
        simplest = min(item["complexity"] for item in near)
        choices = [item for item in near if item["complexity"] == simplest]
        splits = self._leader_splits(choices, active, len(candidates))
        chosen = min(choices, key=lambda item: (-splits.get(item["attribute_id"], 0),
                                                -item["score"], item["attribute_id"]))
        return {**self._question_content(self.definitions[chosen["attribute_id"]]),
                "selection_score": round(chosen["score"], 8),
                "known_candidates": chosen["known_candidates"],
                "unknown_candidates": chosen["unknown_candidates"],
                "distinct_known_states": chosen["distinct_known_states"],
                "scoped_candidates": chosen["scoped_candidates"]}

    def question_for(self, attribute_id):
        """Open an applicable unanswered question without overriding activation rules."""
        require(attribute_id in self.definitions, f"unknown attribute: {attribute_id}")
        require(attribute_id not in self.answers, f"use revise for an existing answer: {attribute_id}")
        definition = self.definitions[attribute_id]
        states = {key: answer.state for key, answer in self._active_answers().items()}
        require(definition.applies(states, self.definitions), f"question is not active: {attribute_id}")
        return self._question_content(definition)

    def _question_content(self, definition):
        question = definition.to_dict()
        # Selected term claims do not qualify arbitrary catalog consequences.
        if self.snapshot.question_vocabulary_qualification not in {"selected-sces", "synthetic"}:
            question["consequences"] = {}
            question["option_labels"] = {
                option: DEFAULT_DECISION_LABELS.get(option, option.replace("_", " "))
                for option in definition.options}
        return question

    def progress(self):
        return self._progress(self._candidate_records(include_evidence=False))

    def _progress(self, records):
        eligible = [item for item in records if item["tier"] != "excluded"]
        gaps = [
            {"id": candidate.id, "name": candidate.name, **candidate.documentary_fields()}
            for candidate in self.snapshot.candidates
            if candidate.kind == "license" and candidate.state == "active"
            and not any(fact.state not in {"not_addressed", "unresolved", "inapplicable"}
                        for facts in candidate.facts.values() for fact in facts)]
        gaps.sort(key=lambda item: item["id"])
        next_question = self._next_question(records)
        optional = []
        if next_question is None and eligible:
            # Identical facts cannot separate editions, but a mandatory
            # requirement may still conflict with every remaining edition.
            ids = {item["id"] for item in eligible}
            supported = {key for candidate in self.snapshot.candidates if candidate.id in ids
                         for key, facts in candidate.facts.items()
                         if any(f.state not in {"not_addressed", "unresolved", "inapplicable"} for f in facts)}
            states = {key: answer.state for key, answer in self._active_answers().items()}
            optional = [{"id": d.id, "question": d.question} for d in self.snapshot.definitions
                        if d.id in supported and d.id not in self.answers
                        and d.applies(states, self.definitions)]
        return {
            "knowledge_revision": self.snapshot.revision,
            "knowledge_qualification": self.snapshot.qualification,
            "question_vocabulary_qualification": self.snapshot.question_vocabulary_qualification,
            "population_count": len(records), "candidate_count": len(eligible),
            "candidates_without_decision_facts": len(gaps),
            "decision_gap_candidates": gaps,
            "tiers": {tier: sum(item["tier"] == tier for item in records)
                      for tier in ("demonstrated", "conditional", "unresolved",
                                   "preference_conflict", "unassessed", "excluded")},
            **self._saved_inputs(),
            "next_question": next_question,
            "optional_requirements": optional,
            "complete": next_question is None,
        }

    def _revision_options(self, records, active):
        """Preview single skips using the same mandatory exclusions as the live session."""
        population = {row["id"] for row in records}
        excluded = {
            key: {row["id"] for row in records
                  if row["evaluations"][key]["outcome"] == "conflict"}
            for key, answer in active.items()
            if answer.strength == "mandatory" and answer.state != "no_preference"}
        conflicts = [key for key, ids in excluded.items() if ids]
        options = []
        for key, answer in active.items():
            if answer.state == "no_preference" or "no_preference" not in self.definitions[key].options:
                continue
            revised = self._active_answers({
                **self.answers, key: SelectionAnswer(key, "no_preference", answer.strength)})
            remaining = population.copy()
            for detail, choice in revised.items():
                if choice.strength != "mandatory" or choice.state == "no_preference":
                    continue
                # A revision may revive a previously inactive saved detail.
                if detail not in excluded:
                    excluded[detail] = {
                        item.id for item in self.snapshot.candidates if item.id in population
                        and _evaluate_one(item, choice, include_evidence=False)["outcome"] == "conflict"}
                remaining.difference_update(excluded[detail])
            if remaining:
                options.append({"attribute": key, "state": "no_preference",
                                "candidate_count": len(remaining),
                                "deactivated": sorted(active.keys() - revised.keys()),
                                "reactivated": sorted(revised.keys() - active.keys())})
        return conflicts, options

    def comparison_eligibility(self, candidate_id):
        """Explain mandatory exclusions even when Compare focuses on another topic."""
        active = self._active_answers()
        records = self._candidate_records(include_evidence=True, candidate_id=candidate_id)
        require(len(records) == 1, "expected one active license")
        record = records[0]
        conflicts = []
        for key, evaluation in sorted(record["evaluations"].items()):
            answer = active[key]
            if answer.strength != "mandatory" or evaluation["outcome"] != "conflict":
                continue
            evidence = [row for row in evaluation["evidence"] if row["evaluation_outcome"] == "conflict"]
            prior = answer.applicability_confirmation
            decisions = prior if isinstance(prior, list) else [prior] if prior else []
            claims = [row["claim"] for row in evidence if row.get("claim")]
            if any(item.get("confirmed") for item in decisions):
                candidate = next(c for c in self.snapshot.candidates if c.id == candidate_id)
                confirmed = [detail["claim"] for _, detail in _confirmed_terms(candidate, answer)
                             if detail["matches_confirmation"] and detail["evaluation_outcome"] == "conflict"]
            else:
                confirmed = []
            conflicts.append({"attribute_id": key, "requested": answer.state,
                              "conditions": list(answer.conditions), "reason": evaluation["reason"],
                              **({"confirmed_claims": confirmed} if confirmed else {}),
                              "claims": claims, "rejected_grants": [
                                  dict(item["claim"]) for item in decisions
                                  if item.get("reject_grant") and item["claim"] in claims]})
        return {"candidate_id": candidate_id, "tier": record["tier"], "mandatory_conflicts": conflicts}

    def comparison_candidates(self):
        remaining, leaders, _ = self.comparison_standings()
        return remaining, leaders

    def comparison_standings(self):
        """Resolve remaining editions and evidence leaders in a single ranking pass."""
        active = self._active_answers()
        if not any(answer.state != "no_preference" for answer in active.values()):
            return self.remaining_ids(), [], {}
        records = self._candidate_records(include_evidence=False, summary=True)
        eligible, _, _, _, count, _ = self._ranking(records, active)
        scores = {r["id"]: _evidence_score(r) for r in eligible}
        return set(scores), eligible[:count] if count > 1 else [], scores

    @staticmethod
    def comparison_ranking(scores, left, right):
        """Describe only the requested pair, without implying overall leadership."""
        a, b = scores[left], scores[right]
        basis = next((field for field, x, y in zip(_EVIDENCE_FIELDS, a, b, strict=True)
                      if x != y), None)
        return {"ahead": None if a == b else left if a < b else right, "ranking_basis": basis}

    def example_tied_pair(self, leaders):
        require(len(leaders) > 1, "No tied leaders to inspect. Use compare FIRST SECOND for a specific pair.")
        contrast = self._tie_comparison(leaders, self._active_answers())
        examples = contrast["examples"] if contrast else leaders[:2]
        return [row["id"] for row in examples]

    def tied_requirement(self, leaders, *, attribute=None):
        """Return an inspection example, never a score or an inferred answer."""
        # An unrelated evidence gap can leave the whole edition unresolved.
        # Require conditional outcomes on the actual topic for every leader.
        if len(leaders) > 1 and leaders[0]["tier"] in {"conditional", "unresolved"}:
            return self._tie_comparison(leaders, self._active_answers(), conditional_requirement=True,
                                        attribute=attribute)
        return None

    @staticmethod
    def _answer_contrast(definition, scope, entries):
        """Look for a supported or conditional alternative to a conflict, with or without scope."""
        best = None
        for state in definition.options:
            if state in {"conditional", "no_preference"}:
                continue
            probe = SelectionAnswer(definition.id, state, context=dict(scope),
                                    direction=_question_direction(definition))
            groups = {}
            for candidate, fact in entries:
                groups.setdefault(_fact_outcome(fact, probe), []).append((candidate, fact))
            if not groups.get("conflict"):
                continue
            alternative = groups.get("supported") or groups.get("conditional")
            if not alternative:
                continue
            priority = ("supported" not in groups, -len(groups["conflict"]) * len(alternative))
            if best is None or priority < best[0]:
                best = priority, probe, [alternative, groups["conflict"]]
        return best

    def _diagnose_tie(self, left_id, right_id, leaders, *, pair=None, remaining=None):
        """Explain one tied pair without granting a score to a missing answer."""
        if pair is None:
            pair = self.compare_profiles(left_id, right_id)
        active = self._active_answers()
        states = {key: item.state for key, item in active.items()}
        reasons = {}
        scoped_only = []
        candidates = {c.id: c for c in self.snapshot.candidates}
        sides = {"left": candidates[left_id], "right": candidates[right_id]}
        for row in pair["rows"]:
            key, kind = row["attribute_id"], row["classification"]
            if row["relevance"] != "other":
                if kind == "edition_label_only":
                    cause = "edition_label_only"
                elif kind == "equivalent_findings":
                    cause = "matching_evaluated_findings"
                elif kind in {"insufficient_evidence", "unresolved"}:
                    cause = "insufficient_evidence"
                elif kind in {"conditional_difference", "scope_difference", "textual_treatment"}:
                    cause = "scope_or_detail_review"
                else:
                    cause = "ranking_review"
            elif (kind == "unresolved" and key not in self.answers
                  and self.definitions[key].applies(states, self.definitions)
                  and any(len(c.facts.get(key, ())) > 1 for c in sides.values())):
                # The whole row stays unresolved. Only an isolated term may
                # distinguish a narrower, explicitly stated situation.
                scoped_only.append(key)
                continue
            elif (kind in {"insufficient_evidence", "unresolved", "equivalent_findings"}
                  or row["comparison"] == "candidate_name_only_in_wording"):
                continue
            elif key in active:
                cause = "no_preference"
            elif self.definitions[key].applies(states, self.definitions):
                cause = "unanswered_difference"
            else:
                cause = "outside_active_questions"
            reasons.setdefault(cause, []).append(key)
        diagnosis = {"left": left_id, "right": right_id, "reasons": reasons}
        # Different observations need not be distinguishable by a catalog
        # answer. Probe only active, unanswered questions with no invented
        # context, applicability confirmation or acceptance of conditions.
        for key in (*reasons.get("unanswered_difference", ()), *scoped_only):
            definition = self.definitions[key]
            question = self._question_content(definition)
            outcomes = []
            uncertain = False
            for state in (() if key in scoped_only else definition.options):
                if state == "no_preference":
                    continue
                probe = SelectionAnswer(key, state, direction=_question_direction(definition))
                values = {side: _evaluate_one(candidates[diagnosis[side]], probe,
                                              include_evidence=False)["outcome"]
                          for side in ("left", "right")}
                if set(values.values()) & {"unknown", "inapplicable"}:
                    uncertain = True
                elif values["left"] != values["right"]:
                    counts = Counter(_evaluate_one(candidates[row["id"]], probe,
                                                   include_evidence=False)["outcome"] for row in leaders)
                    outcomes.append({"state": state, "label": question["option_labels"].get(state, state),
                                     "tied_outcomes": dict(sorted(counts.items())), **values})
            if outcomes:
                diagnosis.setdefault("question_previews", []).append({
                    "attribute_id": key, "question": definition.question, "answers": outcomes})
            else:
                if key not in scoped_only:
                    reason = "needs_scope_or_evidence" if uncertain else "same_basic_outcomes"
                    diagnosis.setdefault("question_limits", {}).setdefault(reason, []).append(key)
                probes = {}
                if key not in self.answers:
                    left, right = (dict(_isolated_findings(c.facts.get(key, ()))) for c in sides.values())
                    for scope in sorted(left.keys() & right.keys()):
                        entries = [(sides["left"], left[scope]), (sides["right"], right[scope])]
                        contrast = scope and self._answer_contrast(definition, scope, entries)
                        if contrast:
                            probes[scope] = contrast
                if probes:
                    # Keep the example aligned with the population-wide tie
                    # when two editions differ in several distinct situations.
                    preferred = None
                    if len(probes) > 1:
                        example = self._tie_comparison(leaders, active)
                        if example and example["attribute_id"] == key:
                            preferred = tuple(sorted(example["required_context"].items()))
                    scope = preferred if preferred in probes else min(probes, key=lambda k: (probes[k][0], len(k), k))
                    _, probe, _ = probes[scope]
                    # The lead can move outside the inspected group. Use the
                    # normal interview transition and rank the entire snapshot.
                    branch = SelectionSession(self.snapshot)
                    branch.answers = deepcopy(self.answers)
                    branch.context_skips = self.context_skips.copy()
                    branch.answer(key, probe.state, strength="preference", context=probe.context)
                    records = branch._candidate_records(include_evidence=False, summary=True)
                    original = {r["id"] for r in leaders}
                    results = {r["id"]: r["evaluations"][key]["outcome"]
                               for r in records if r["id"] in original}
                    if remaining is None:
                        remaining = self.remaining_ids()
                    diagnosis.setdefault("scoped_questions", []).append({
                        "attribute_id": key, "question": definition.question,
                        "state": probe.state, "label": question["option_labels"].get(probe.state, probe.state),
                        "context": dict(scope),
                        "tied_outcomes": dict(sorted(Counter(results.values()).items())),
                        "projected_result": self._projected_ranking(branch, records, remaining),
                        **{side: results[c.id] for side, c in sides.items()}})
                if key in scoped_only:
                    continue
                if key in self.answers or "conditional" not in definition.options:
                    continue
                proposal = SelectionAnswer(key, "conditional", direction=_question_direction(definition))
                future = {**active, key: proposal}
                for side in ("left", "right"):
                    candidate = candidates[diagnosis[side]]
                    other = "right" if side == "left" else "left"
                    for option in self._conditional_revisions(candidate, proposal, future):
                        action = {**option["action"], "action": "answer"}
                        trial = dataclass_replace(proposal, conditions=tuple(action["conditions"]),
                                                  context=action["context"])
                        evaluation = _evaluate_one(candidates[diagnosis[other]], trial, include_evidence=False)
                        if evaluation["outcome"] not in {"conditional", "conflict"}:
                            continue
                        # An edition-specific condition can single out its source
                        # without establishing a conflict anywhere else. Measure
                        # the proposed answer over the original tie, before any
                        # reranking or changes to the user's answers.
                        outcomes = Counter(_evaluate_one(candidates[row["id"]], trial,
                                                         include_evidence=False)["outcome"]
                                           for row in leaders)
                        menu = diagnosis.setdefault("conditional_questions", [])
                        menu.append({"side": side, "number": len(menu) + 1, "question": definition.question,
                                     "action": action, "claim": option["claim"], "other_evaluation": evaluation,
                                     "tied_outcomes": dict(sorted(outcomes.items()))})
        for rows, field in (("context_comparisons", "context_terms"), ("version_comparisons", "version_elections")):
            for comparison in pair.get(rows, ()):
                if (comparison["classification"] == "textual_treatment"
                        and not _matching_descriptions(pair, comparison["topic"], field=field)):
                    diagnosis.setdefault("unscored_context", []).append(comparison["topic"])
        for side in ("left", "right"):
            candidate = candidates[diagnosis[side]]
            evaluations = {r["attribute_id"]: r[side + "_evaluation"] for r in pair["rows"]
                           if "requirement" in r}
            menu = self._revision_menu(candidate, active, evaluations)
            # Link to a read-only combined preview only when there is no
            # choice between alternatives and no prerequisite changes.
            keys = [item["action"]["attribute_id"] for item in menu]
            if len(keys) > 1 and len(set(keys)) == len(keys):
                trial_answers = self.answers.copy()
                for key, proposal in zip(keys, menu, strict=True):
                    trial_answers[key] = dataclass_replace(active[key], state=proposal["action"]["state"])
                    if self._active_answers(trial_answers).keys() != active.keys():
                        break
                else:
                    diagnosis.setdefault("combined_previews", []).append({
                        "side": side, "numbers": list(range(1, len(keys) + 1)),
                        "attributes": keys,
                        "other_open_answers": [k for k, v in evaluations.items() if k not in keys
                                               and v["outcome"] in {"unknown", "inapplicable", "conditional"}]})
            for number, option in enumerate(menu, 1):
                action = option["action"]
                key = action["attribute_id"]
                trial = dataclass_replace(active[key], state=action["state"], context=action["context"],
                                          conditions=tuple(action["conditions"]), applicability_confirmation=None)
                outcomes = {s: _evaluate_one(candidates[diagnosis[s]], trial, include_evidence=False)
                            for s in ("left", "right")}
                if outcomes["left"]["outcome"] != outcomes["right"]["outcome"]:
                    diagnosis.setdefault("conditional_previews", []).append({
                        "side": side, "number": number, **option, "evaluations": outcomes})
        return diagnosis

    def _tie_comparison(self, leaders, active, *, conditional_requirement=False, attribute=None):
        """Pick an evidence contrast for inspection only, after ranking is final."""
        by_id = {item.id: item for item in self.snapshot.candidates}
        evaluations = {row["id"]: row["evaluations"] for row in leaders}
        states = {key: answer.state for key, answer in active.items()}
        best = None
        for definition in self.snapshot.definitions:
            key = definition.id
            if attribute is not None and attribute != key:
                continue
            answer = active.get(key)
            if conditional_requirement and (
                    answer is None or answer.strength != "mandatory" or answer.state == "no_preference"
                    or not all(row["evaluations"][key]["outcome"] == "conditional" for row in leaders)):
                continue
            if answer is None:
                if not definition.applies(states, self.definitions):
                    continue
            elif answer.state == "no_preference":
                continue
            groups = {}
            for row in leaders:
                candidate = by_id[row["id"]]
                facts = candidate.facts.get(key, ())
                if answer and row["evaluations"][key]["outcome"] in {"unknown", "inapplicable"}:
                    continue
                for scope, fact in _isolated_findings(facts):
                    if answer and len(facts) > 1 and dict(scope) != answer.context:
                        continue
                    groups.setdefault(scope, []).append((candidate, fact))
            for scope, entries in groups.items():
                if len(entries) < 2:
                    continue
                labels = Counter(fact.state for _, fact in entries)
                subjects = Counter(_grant_or_restriction(fact) for _, fact in entries)
                directional = len(labels) == 1 and {"permission", "restriction"} <= subjects.keys()
                buckets = {}
                for candidate, fact in entries:
                    if directional:
                        signature = _grant_or_restriction(fact)
                        if not signature:
                            continue
                    else:
                        signature = fact.state if len(labels) > 1 else _condition_signature(candidate, fact)
                    buckets.setdefault(signature, []).append((candidate, fact))
                if len(buckets) < 2:
                    continue
                # A different predicate can still produce the same evaluation
                # for everyone. Prefer an actual difference on an answer, then
                # an unanswered question with a demonstrated conflict.
                contrast = (self._answer_contrast(definition, scope, entries)
                            if key not in self.answers and len(labels) > 1 else None)
                outcomes = ({c.id: evaluations[c.id][key]["outcome"]
                             for group in buckets.values() for c, _ in group} if answer else {})
                different = len(set(outcomes.values())) > 1
                priority = (0 if different else 1 if contrast else 2,
                            len(labels) == 1 and not directional,
                            2 if answer is None else int(answer.strength != "mandatory"),
                            contrast[0] if contrast else (2, 0), len(scope) if contrast else 0,
                            -len(entries), definition.complexity, key, scope)
                if best is not None and priority >= best[0]:
                    continue
                groups_by_size = contrast[2] if contrast else sorted(buckets.values(), key=lambda group: -len(group))
                first, second = groups_by_size[0][0], groups_by_size[1][0]
                if different:
                    # A third group may contain the only supported answer.
                    # If all other groups agree with the first representative,
                    # the differing outcome must occur within the first group.
                    other = next((entry for group in groups_by_size[1:] for entry in group
                                  if outcomes[entry[0].id] != outcomes[first[0].id]), None)
                    if other is not None:
                        second = other
                    else:
                        first = next(entry for entry in groups_by_size[0]
                                     if outcomes[entry[0].id] != outcomes[second[0].id])
                if (len(labels) == 1 and not directional
                        and sorted(first[1].conditions) == sorted(second[1].conditions)):
                    continue
                examples = [{"id": candidate.id, "name": candidate.name,
                             "edition": candidate.edition, "state": fact.state,
                             **({"answer_outcome": outcomes[candidate.id]} if answer else {}),
                             **({"source_predicate": _grant_or_restriction(fact)} if directional else {}),
                             "conditions": list(fact.conditions), **candidate.documentary_fields()}
                            for candidate, fact in (first, second)]
                best = priority, {"attribute_id": key, "question": definition.question,
                                  "comparison": ("different_states" if len(labels) > 1 else
                                                 "different_source_predicates" if directional else "different_conditions"),
                                  "required_context": dict(scope), "compared_count": len(entries),
                                  "state_counts": dict(sorted(labels.items())), "examples": examples}, entries
        if best is None:
            return None
        _, comparison, entries = best
        # Group only the chosen scope. Labels alone can conceal hundreds of
        # different conditions. This is a reading aid, never a ranking input.
        groups = {}
        for candidate, fact in entries:
            signature = (fact.state, _grant_or_restriction(fact), _condition_signature(candidate, fact))
            groups.setdefault(signature, []).append(candidate.id)
        shown = {item["id"] for item in comparison["examples"]}
        comparison["wording_groups"] = [
            {"representative": next((i for i in ids if i in shown), ids[0]),
             "edition_count": len(ids), "edition_ids": ids}
            for ids in sorted(groups.values(), key=lambda ids: -len(ids))]
        compared = {candidate.id for candidate, _ in entries}
        comparison["uncompared_leader_ids"] = [row["id"] for row in leaders if row["id"] not in compared]
        return comparison

    @staticmethod
    def _partial_answer(evaluation):
        return evaluation["outcome"] == "unknown" and any(
            fact["evaluation_outcome"] == "unknown" and fact["state"] == "unresolved"
            and fact.get("projection", {}).get("source_predicate") == "partial-coverage"
            for fact in evaluation["evidence"])

    @staticmethod
    def _open_reason(evaluation):
        """Describe the edition's open answer without resolving it or guessing intent."""
        if evaluation["outcome"] != "unknown":
            return evaluation["outcome"]
        if not evaluation["evidence"]:
            return "no_finding"
        states = {fact["state"] for fact in evaluation["evidence"]
                  if fact["evaluation_outcome"] != "inapplicable"}
        if states == {"not_addressed"}:
            return "textual_silence"
        if states == {"unresolved"}:
            return "unresolved_finding"
        return "other_uncertainty"

    @staticmethod
    def _uncertainty_review(uncertain, active):
        """Count open comparisons across the population, before display truncation."""
        rows = {}
        findings = {}
        partial_ids = {}
        for item in uncertain:
            pending = [(key, evaluation["outcome"])
                       for key, evaluation in item["evaluations"].items()
                       if evaluation["outcome"] in {"unknown", "conditional", "inapplicable"}]
            gaps = [key for key, outcome in pending if active[key].strength == "mandatory"
                    and _mandatory_gap(item["evaluations"][key])]
            for key, outcome in pending:
                row = rows.setdefault(key, {
                    "attribute": key, "strength": active[key].strength,
                    "unknown": 0, "conditional": 0, "inapplicable": 0,
                    "edition_count": 0, "only_open_answer": 0, "example_id": item["id"],
                })
                row[outcome] += 1
                row["edition_count"] += 1
                if gaps == [key] and SelectionSession._partial_answer(item["evaluations"][key]):
                    partial_ids.setdefault(key, []).append(item["id"])
                reason = SelectionSession._open_reason(item["evaluations"][key])
                detail = findings.setdefault(key, {}).setdefault(reason, {
                    "count": 0, "example_id": item["id"], "only_open_answer": 0})
                detail["count"] += 1
                if len(pending) == 1:
                    if not detail["only_open_answer"]:
                        detail["example_id"] = item["id"]
                    detail["only_open_answer"] += 1
                    if not row["only_open_answer"]:
                        row["example_id"] = item["id"]
                    row["only_open_answer"] += 1
        ordered = sorted(rows.values(), key=lambda row: (
            row["strength"] != "mandatory", -row["only_open_answer"],
            -row["edition_count"], row["attribute"]))
        return ordered, [{**row, "reasons": findings[row["attribute"]],
                          **({"single_partial_gap_ids": partial_ids[row["attribute"]]}
                             if row["attribute"] in partial_ids else {})} for row in ordered]

    def _ranking(self, records, active):
        """The same decision rule for a preview and a committed interview."""
        eligible = [item for item in records if item["tier"] != "excluded"]
        demonstrated = sorted((item for item in eligible if item["tier"] == "demonstrated"),
                              key=_rank_key)
        uncertain = [item for item in eligible if item["tier"] not in
                     {"demonstrated", "preference_conflict"}]
        substantive = any(answer.state != "no_preference" for answer in active.values())
        front_runners = []
        if substantive and demonstrated:
            top = _match_score(demonstrated[0])
            front_runners = [item for item in demonstrated if _match_score(item) == top]
        unique = (substantive and len(front_runners) == 1 and not uncertain
                  and self.snapshot.qualification != "archive-observation")
        recommended = front_runners[0] if unique else None
        top_count = 0
        # A group consisting only of known preference conflicts has no
        # supported leader to break a tie between. Keep it available to Compare.
        if substantive and (demonstrated or uncertain):
            best = _evidence_score(eligible[0])
            top_count = sum(_evidence_score(item) == best for item in eligible)
        status = ("no_substantive_answers" if not substantive
                  else "unverified_archive" if self.snapshot.qualification == "archive-observation"
                  else "no_candidate" if not eligible else "unique_supported" if unique
                  else "supported_with_uncertainty" if len(front_runners) == 1
                  else "unresolved_or_tied")
        return eligible, uncertain, front_runners, recommended, top_count, status

    def _rank_comparison(self, first, alternative):
        """Explain an existing ranking with the same observations as standalone Compare."""
        pair = self.compare_profiles(first["id"], alternative["id"])
        differences = []
        for row in pair["rows"]:
            if "requirement" not in row:
                continue
            left, right = row["left_evaluation"], row["right_evaluation"]
            if (left["outcome"] == right["outcome"]
                    and left.get("possible_conflict") == right.get("possible_conflict")
                    and left.get("grant_evidence_gap") == right.get("grant_evidence_gap")
                    and left.get("restriction_evidence_gap") == right.get("restriction_evidence_gap")
                    and left.get("duty_evidence_gap") == right.get("duty_evidence_gap")):
                continue
            # Each candidate's evaluations already carry the complete evidence.
            # Link to those records without duplicating the full profiles.
            difference = {field: row[field] for field in (
                "attribute_id", "question", "relevance", "classification", "comparison",
                "left_evaluation", "right_evaluation")}
            difference["requested"] = row["requirement"]["state"]
            for side, candidate in (("left", first), ("right", alternative)):
                evidence = candidate["evaluations"][row["attribute_id"]]["evidence"]
                difference[side + "_claims"] = [fact["claim"] for fact in evidence
                                               if fact.get("claim") and fact["evaluation_outcome"] != "inapplicable"]
                outside = [fact["claim"] for fact in evidence
                           if fact.get("claim") and fact["evaluation_outcome"] == "inapplicable"]
                if outside:
                    difference[side + "_outside_scope_claims"] = outside
            differences.append(difference)
        scores = {item["id"]: _evidence_score(item) for item in (first, alternative)}
        basis = self.comparison_ranking(scores, first["id"], alternative["id"])["ranking_basis"]
        return {"left": first["id"], "right": alternative["id"], "ranking_basis": basis,
                "left_tier": first["tier"], "right_tier": alternative["tier"],
                "differences": differences}

    def _conditional_review_counts(self, leaders, active, keys):
        """Explain unresolved scope and terms once per edition, without rescoring."""
        candidates = {candidate.id: candidate for candidate in self.snapshot.candidates}
        counts = {}
        for key in sorted(keys):
            answer = active[key]
            missing = Counter()
            terms = conflicts = 0
            for leader in leaders:
                evaluation = leader["evaluations"][key]
                if evaluation["outcome"] != "conditional":
                    continue
                conflicts += bool(evaluation.get("possible_conflict"))
                dimensions = set()
                conditional = False
                facts = candidates[leader["id"]].facts[key]
                for fact, evidence in zip(facts, evaluation["evidence"], strict=True):
                    if evidence["evaluation_outcome"] != "conditional":
                        continue
                    scope = _confirmed_scope(fact, answer)
                    context = answer.context if scope is None else scope
                    dimensions.update(_required_context(fact, answer.context_actions).keys() - context.keys())
                    conditional |= bool(fact.conditions) or fact.state == "conditional"
                missing.update(dimensions)
                terms += conditional
            counts[key] = {"missing_scope": dict(sorted(missing.items())),
                           "conditional_terms": terms, "possible_conflicts": conflicts}
        return counts

    def result(self):
        records = self.inspect_candidates()
        active = self._active_answers()
        eligible, uncertain, front_runners, recommended, top_count, status = self._ranking(records, active)
        if recommended is not None:
            candidate = next(item for item in self.snapshot.candidates
                             if item.id == recommended["id"])
            recommended = {**recommended,
                           "known_terms": {key: [fact.to_dict() for fact in values]
                                           for key, values in sorted(candidate.facts.items())}}
        conflicts = []
        revision_options = []
        if not eligible:
            conflicts, revision_options = self._revision_options(records, active)
        contrast = self._tie_comparison(eligible[:top_count], active) if top_count > 1 else None
        # Keep inspection separate from the recommendation and from the
        # shared ranked records to which the CLI must not attach retrieval data.
        inspection = {}
        gaps = {}
        for key, answer in active.items():
            if answer.strength == "mandatory":
                count = sum(bool(row["evaluations"][key].get("grant_evidence_gap")) for row in uncertain)
                if count:
                    gaps[key] = count
        if gaps:
            inspection["mandatory_grant_gaps"] = gaps
        restriction_gaps = Counter(
            key for row in uncertain for key, answer in active.items()
            if answer.strength == "mandatory" and row["evaluations"][key].get("restriction_evidence_gap"))
        if restriction_gaps:
            inspection["mandatory_restriction_gaps"] = dict(restriction_gaps)
        duty_gaps = Counter(
            key for row in uncertain for key, answer in active.items()
            if answer.strength == "mandatory" and row["evaluations"][key].get("duty_evidence_gap"))
        if duty_gaps:
            inspection["mandatory_duty_gaps"] = dict(duty_gaps)
        substantive = [key for key, answer in active.items() if answer.state != "no_preference"]
        leaders = eligible[:top_count]
        conditional = [key for key in substantive if any(
            record["evaluations"][key]["outcome"] == "conditional" for record in leaders)]
        if conditional:
            inspection["conditional_review_counts"] = self._conditional_review_counts(leaders, active, conditional)
        if conditional and len(conditional) == len(substantive) and all(
                record["evaluations"][key]["outcome"] == "conditional"
                for record in leaders for key in substantive):
            inspection["all_conditional_leaders"] = {
                "edition_count": top_count, "attribute_ids": sorted(substantive)}
        if top_count > 1:
            # A useful unanswered question can obscure a difference on a
            # mandatory term. Offer both paths without changing the ranking.
            if contrast and contrast["attribute_id"] not in active:
                review = self.tied_requirement(eligible[:top_count])
                if review:
                    inspection["conditional_requirement_comparison"] = review
            examples = contrast["examples"] if contrast else eligible[:2]
            inspection["tie_diagnosis"] = self._diagnose_tie(examples[0]["id"], examples[1]["id"],
                                                             eligible[:top_count], remaining={r["id"] for r in eligible})
        elif top_count == 1 and len(eligible) > 1:
            inspection["ranking_comparisons"] = [
                self._rank_comparison(eligible[0], other) for other in eligible[1:4]]
        if uncertain and top_count:
            check = next(self.conflict_checks(eligible), None)
            if check:
                inspection["first_conflict_check"] = check
            offer = next(self.grant_checks(eligible), None)
            if offer:
                inspection["first_grant_check"] = offer
                if pair := self.unresolved_grant_pair(eligible[:top_count]):
                    inspection["unresolved_grant_pair"] = pair
                if eligible[0]["tier"] in {"conditional", "unresolved"}:
                    periods = self.grant_period_examples(eligible[:top_count])
                    if periods:
                        inspection["grant_period_examples"] = periods
            review, inspection["open_findings"] = self._uncertainty_review(uncertain, active)
            if len(front_runners) == 1:
                inspection.update(leading_match=dict(front_runners[0]), uncertainty_review=review)
        return {
            **self._progress(records),
            **inspection,
            **({"tie_comparison": contrast} if contrast else {}),
            "status": status,
            "recommended": recommended,
            "unique": recommended is not None,
            "front_runners": front_runners,
            "best_supported": eligible[:10] if top_count else [],
            "top_evidence_tie_count": top_count,
            "top_evidence_ids": [row["id"] for row in eligible[:top_count]],
            "uncertain_alternatives_count": len(uncertain),
            "alternatives": [item for item in eligible
                             if recommended is None or item["id"] != recommended["id"]][:10],
            "conflicting_requirements": conflicts,
            "excluded_candidates": [item for item in records if item["tier"] == "excluded"]
            if not eligible else [],
            "revision_options": revision_options,
            "single_revision_suffices": bool(revision_options) if not eligible else None,
            "reconsideration": (
                "Review the effect of skipping one answer or consider custom generation."
                if revision_options else
                "Multiple mandatory requirements conflict with every candidate; review their combination or consider custom generation."
                if not eligible and conflicts else
                "No active license candidate is available for these requirements."
                if not eligible else None),
        }

    def to_dict(self):
        progress = self.progress()
        return {"knowledge_revision": self.snapshot.revision,
                "answers": progress["answers"],
                "inactive_answers": progress["inactive_answers"],
                "applicability_skips": progress["applicability_skips"],
                "history": list(self.history), "progress": progress}
