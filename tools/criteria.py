"""Interpret the Index's scoped claims and map user criteria to assessment outcomes."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from collections import Counter
from functools import lru_cache
import re
from typing import Mapping

from commons_engine.algorithms import score_tuple

from .licensing_framework import AttributeFact, LicenseCandidate, _question_direction as _question_direction
from .records import require
from .vocabulary import POLICY


STRENGTHS = frozenset({"mandatory", "preference"})
# Only these reviewed source-term revisions explicitly refer to the other
# instrument. An unresolved network answer alone is not a cross-reference.
_NETWORK_REFERENCES = POLICY["networkReferences"]
_NUMBERED_PERIOD = re.compile(
    r"\b[0-9]+(?:[ -]+(?:consecutive|calendar|business|working)){0,2}[ -]+"
    r"(?:hours?|days?|weeks?|months?|years?)\b", re.IGNORECASE)
_OUTCOMES = frozenset({"supported", "conflict", "conditional", "unknown", "inapplicable"})
_CONDITIONAL_SUPPORT_PREDICATES = {name: frozenset(values) for name, values in POLICY["conditionalSupport"].items()}


_SCOPE_METADATA_FIELDS = frozenset(POLICY["scopeMetadata"])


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


_NEGATIVE_PREDICATES = POLICY["negativePredicates"]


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
    penalties = len(item["possible_conflicts"]) if item["tier"] == "conditional" else 0
    return (*score_tuple(item, POLICY["rank"]), penalties)


def _rank_key(item):
    """Use identity only to make display order stable within a tie."""
    return (*_match_score(item), item["name"].casefold(), item["edition"], item["id"])


_TIER_ORDER = POLICY["tierOrder"]

_CONTEXT_QUESTIONS = POLICY["contextQuestions"]
_CONTEXT_LABELS = POLICY["contextLabels"]
_CONTEXT_ORDER = POLICY["contextOrder"]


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
