"""Adaptive, reproducible selection over qualified License Index attributes.

The engine operates on a KnowledgeSnapshot and has no license-specific branches.
Unknown evidence is retained as uncertainty, never treated as a contrary fact.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from collections import Counter
from typing import Mapping

from .licensing_framework import (
    AttributeDefinition, AttributeFact, KnowledgeSnapshot, LicenseCandidate,
)
from .records import require


STRENGTHS = frozenset({"mandatory", "preference"})
_OUTCOMES = frozenset({"supported", "conflict", "conditional", "unknown", "inapplicable"})
_SCOPE_METADATA_FIELDS = frozenset({
    "authority", "edition", "revision", "provenance", "representation",
    "source-revision", "source-commit", "source-artifact", "wiki-revision",
    "licensing-attribute",
})


def _scope_fields(fact: AttributeFact):
    # Unknown future scope dimensions remain decision-relevant until an exact
    # reviewed applicability translation says otherwise.
    return fact.scope.keys() - _SCOPE_METADATA_FIELDS


@dataclass(frozen=True)
class SelectionAnswer:
    attribute_id: str
    state: str
    strength: str = "preference"
    conditions: tuple[str, ...] = ()
    context: Mapping[str, str] = field(default_factory=dict)
    applicability_confirmation: Mapping[str, object] | None = None

    def to_dict(self):
        return {
            "attribute_id": self.attribute_id, "state": self.state,
            "strength": self.strength, "conditions": list(self.conditions),
            "context": dict(self.context),
            "applicability_confirmation": self.applicability_confirmation,
        }


def _fact_outcome(fact: AttributeFact, answer: SelectionAnswer) -> str:
    if fact.state == "unresolved":
        return "unknown"
    if fact.state == "inapplicable":
        return "inapplicable"
    confirmation = answer.applicability_confirmation
    confirmed = (fact.state == "prohibit" and bool(fact.conditions)
                 and answer.state == "permit" and answer.strength == "mandatory"
                 and confirmation is not None and confirmation["claim"] == fact.claim
                 and set(confirmation["conditions"]) == set(fact.conditions))
    # A confirmation is scoped to its selected claim. It never changes the
    # generic comparison context used for other candidates or facts.
    context = confirmation["context"] if confirmed else answer.context
    if (fact.state == "prohibit" and fact.conditions and not confirmed
            and context == {"material": "software"}):
        return "conditional"
    # Metadata is not required for a generic question, but a caller that
    # supplies it must not match a fact from a different exact edition or
    # representation.
    for key in _SCOPE_METADATA_FIELDS & context.keys():
        if key in fact.scope and context[key] != fact.scope[key]:
            return "inapplicable"
    for key, expected in fact.applicability.items():
        actual = context.get(key)
        if actual is None:
            return "conditional"
        if actual != expected:
            return "inapplicable"
    # SCES scope can be narrower than a normalized attribute tag. A selected
    # mapping must explicitly review any translation of these dimensions into
    # applicability; otherwise require an exact context before matching.
    for key in _scope_fields(fact) - fact.applicability.keys():
        actual = context.get(key)
        if actual is None:
            return "conditional"
        if actual != fact.scope[key]:
            return "inapplicable"
    if fact.state == "conditional":
        # An explicitly requested condition is only a demonstrated match when
        # it is the exact condition assessed by the selected claim.
        if answer.state == "conditional" and answer.conditions == fact.conditions:
            return "supported"
        return "conditional"
    if fact.conditions:
        if confirmed:
            return "conflict"
        if answer.state == "conditional" and answer.conditions == fact.conditions \
                and fact.state in {"permit", "require"}:
            return "supported"
        return "conditional"
    if fact.state == answer.state:
        return "supported"
    return "conflict"


def _evaluate_one(candidate: LicenseCandidate, answer: SelectionAnswer):
    if answer.state == "no_preference":
        return {"outcome": "skipped", "evidence": [], "reason": "No preference does not filter licenses."}
    facts = candidate.facts.get(answer.attribute_id, ())
    if not facts:
        return {"outcome": "unknown", "evidence": [], "reason": "No selected claim for this attribute."}
    outcomes = [_fact_outcome(fact, answer) for fact in facts]
    # Divergent qualified facts may have different scopes. Without a checked
    # scope implication rule the result cannot be collapsed to one legal fact.
    material = {outcome for outcome in outcomes if outcome not in {"inapplicable", "unknown"}}
    if len(material) > 1:
        outcome = "unknown"
        reason = "Selected facts disagree or differ in applicability."
    elif "supported" in outcomes:
        conditional_match = any(result == "supported" and
                                (fact.state == "conditional" or fact.conditions)
                                for fact, result in zip(facts, outcomes))
        reason = ("The requested condition matches a selected conditional term; "
                  "this does not verify a particular work meets it."
                  if conditional_match else "A selected claim supports this choice.")
        outcome = "supported"
    elif "conditional" in outcomes:
        outcome, reason = "conditional", "Satisfaction depends on the stated conditions or scope."
    elif "conflict" in outcomes:
        outcome = "conflict"
        reason = ("Under your confirmed applicability and conditions, a selected claim conflicts with this choice."
                  if any(fact.state == "prohibit" and fact.conditions
                         for fact, result in zip(facts, outcomes) if result == "conflict")
                  else "A selected claim conflicts with this choice.")
    elif "inapplicable" in outcomes and "unknown" not in outcomes:
        outcome, reason = "inapplicable", "The selected fact does not apply in this context."
    else:
        outcome, reason = "unknown", "The selected evidence does not resolve this choice."
    assert outcome in _OUTCOMES
    return {"outcome": outcome, "evidence": [fact.to_dict() for fact in facts], "reason": reason}


def _rank_key(item):
    """Higher qualification support first; opaque identity gives stable ties."""
    return (-item["preference_matches"], item["preference_conflicts"],
            -item["mandatory_matches"], item["unknown_count"],
            item["name"].casefold(), item["edition"], item["id"])


def _usable_for_default_question(fact: AttributeFact) -> bool:
    default_context = {"material": "software"}
    return (all(default_context.get(key) == value
                for key, value in fact.applicability.items())
            and all(key in fact.applicability or default_context.get(key) == fact.scope[key]
                    for key in _scope_fields(fact)))


class SelectionSession:
    """Mutable answers over an immutable, pinned knowledge snapshot."""

    def __init__(self, snapshot: KnowledgeSnapshot):
        self.snapshot = snapshot
        self.definitions = {item.id: item for item in snapshot.definitions}
        self.answers: dict[str, SelectionAnswer] = {}
        self.history: list[dict] = []

    def _active_answers(self) -> dict[str, SelectionAnswer]:
        active: dict[str, SelectionAnswer] = {}
        pending = dict(self.answers)
        while pending:
            states = {key: answer.state for key, answer in active.items()}
            ready = [key for key in pending if self.definitions[key].applies(states)]
            if not ready:
                break
            for key in ready:
                active[key] = pending.pop(key)
        return active

    def answer(self, attribute_id: str, state: str, *, strength: str = "preference",
               conditions=(), context=None, applicability_confirmation=None):
        require(attribute_id in self.definitions, f"unknown attribute: {attribute_id}")
        definition = self.definitions[attribute_id]
        require(state in definition.options, f"invalid answer for {attribute_id}: {state}")
        require(strength in STRENGTHS, f"invalid requirement strength: {strength}")
        require(attribute_id in self.answers
                or definition.applies({key: answer.state for key, answer in self._active_answers().items()}),
                f"question is not active: {attribute_id}")
        require(isinstance(conditions, (list, tuple))
                and all(isinstance(item, str) and item.strip() for item in conditions),
                "answer conditions must be nonempty strings")
        context = {"material": "software"} if context is None else context
        require(isinstance(context, dict) and all(isinstance(key, str) and isinstance(value, str)
                                                  for key, value in context.items()),
                "invalid answer context")
        if applicability_confirmation is not None:
            require(state == "permit" and strength == "mandatory"
                    and isinstance(applicability_confirmation, dict)
                    and applicability_confirmation.keys() == {"claim", "conditions", "context", "confirmed"}
                    and applicability_confirmation["confirmed"] is True,
                    "applicability confirmation requires an explicit mandatory permit assertion")
            claim = applicability_confirmation["claim"]
            checked_conditions = applicability_confirmation["conditions"]
            checked_context = applicability_confirmation["context"]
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
            require(any(fact.claim == claim and fact.state == "prohibit" and fact.conditions
                        for candidate in self.snapshot.candidates
                        for fact in candidate.facts.get(attribute_id, ())),
                    "applicability confirmation does not identify a selected prohibition")
            applicability_confirmation = {"claim": dict(claim), "conditions": list(checked_conditions),
                                          "context": dict(checked_context), "confirmed": True}
        previous = self.answers.get(attribute_id)
        self.answers[attribute_id] = SelectionAnswer(
            attribute_id, state, strength, tuple(conditions), dict(context), applicability_confirmation
        )
        # A dependent question that becomes inactive must be reconfirmed if it
        # later becomes active. Keep its preference, but discard the assertion.
        active_ids = set(self._active_answers())
        for key, prior in tuple(self.answers.items()):
            if key not in active_ids and prior.applicability_confirmation is not None:
                self.answers[key] = replace(prior, applicability_confirmation=None)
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
        kwargs.setdefault("conditions", previous.conditions if state == "conditional" else ())
        kwargs.setdefault("context", dict(previous.context))
        # Every revision is a replacement answer. Confirmation requires a new
        # explicit assertion, even when the selected state is unchanged.
        kwargs.setdefault("applicability_confirmation", None)
        return self.answer(attribute_id, state, **kwargs)

    def remove(self, attribute_id: str):
        require(attribute_id in self.answers, f"no earlier answer for {attribute_id}")
        del self.answers[attribute_id]
        progress = self.progress()
        self.history.append({"action": "remove", "attribute_id": attribute_id,
                             "candidate_count": progress["candidate_count"]})
        return progress

    def inspect_candidates(self):
        active = self._active_answers()
        population = [item for item in self.snapshot.candidates
                      if item.kind == "license" and item.state == "active"]
        records = []
        substantive = {key: answer for key, answer in active.items()
                       if answer.state != "no_preference"}
        for candidate in population:
            evaluations = {key: _evaluate_one(candidate, answer)
                           for key, answer in active.items()}
            mandatory = [(active[key], evaluation) for key, evaluation in evaluations.items()
                         if active[key].strength == "mandatory" and active[key].state != "no_preference"]
            preferences = [(active[key], evaluation) for key, evaluation in evaluations.items()
                           if active[key].strength == "preference" and active[key].state != "no_preference"]
            has_conflict = any(item["outcome"] == "conflict" for _, item in mandatory)
            has_unknown = any(evaluations[key]["outcome"] in {"unknown", "inapplicable"}
                              for key in substantive)
            has_conditional = any(evaluations[key]["outcome"] == "conditional"
                                  for key in substantive)
            if has_conflict:
                tier = "excluded"
            elif not substantive:
                tier = "unassessed"
            elif has_unknown:
                tier = "unresolved"
            elif has_conditional:
                tier = "conditional"
            else:
                tier = "demonstrated"
            record = {
                "id": candidate.id, "name": candidate.name, "edition": candidate.edition,
                "identifiers": list(candidate.identifiers), "tier": tier,
                "mandatory_matches": sum(item["outcome"] == "supported" for _, item in mandatory),
                "preference_matches": sum(item["outcome"] == "supported" for _, item in preferences),
                "preference_conflicts": sum(item["outcome"] == "conflict" for _, item in preferences),
                "unknown_count": sum(item["outcome"] in {"unknown", "inapplicable"}
                                     for item in evaluations.values()),
                "evaluations": evaluations,
            }
            records.append(record)
        return sorted(records, key=lambda item: (_rank_key(item), item["id"]))

    def _score_question(self, definition: AttributeDefinition, candidates: list[dict]):
        if len(candidates) <= 1:
            return None
        states = []
        scoped_candidates = 0
        by_id = {item.id: item for item in self.snapshot.candidates}
        for record in candidates:
            candidate = by_id[record["id"]]
            facts = candidate.facts.get(definition.id, ())
            qualified = [fact for fact in facts
                         if fact.state not in {"unresolved", "inapplicable"}]
            # Narrow qualified facts may distinguish a candidate even when a
            # generic answer can establish only a conditional match.
            values = {fact.state for fact in qualified}
            if qualified and all(not _usable_for_default_question(fact)
                                 for fact in qualified):
                scoped_candidates += 1
            states.append(next(iter(values)) if len(values) == 1 else None)
        total_pairs = len(states) * (len(states) - 1) / 2
        counts = Counter(state for state in states if state is not None)
        known = sum(counts.values())
        unknown = len(states) - known
        distinct = (known * known - sum(count * count for count in counts.values())) / 2
        known_unknown = known * unknown
        # Known/unknown pairs are informative for a qualified front runner but
        # cannot eliminate the unknown side, so their weight stays modest.
        information = (distinct + 0.2 * known_unknown) / total_pairs
        if information <= 0:
            return None
        score = information / (1 + 0.3 * (definition.complexity - 1))
        return {
            "attribute_id": definition.id, "score": score,
            "information": information, "known_candidates": sum(value is not None for value in states),
            "unknown_candidates": sum(value is None for value in states),
            "distinct_known_states": len({value for value in states if value is not None}),
            "complexity": definition.complexity,
            "scoped_candidates": scoped_candidates,
        }

    def next_question(self):
        active = self._active_answers()
        states = {key: answer.state for key, answer in active.items()}
        candidates = [item for item in self.inspect_candidates() if item["tier"] != "excluded"]
        scores = []
        for definition in self.snapshot.definitions:
            if definition.id in self.answers or not definition.applies(states):
                continue
            item = self._score_question(definition, candidates)
            if item is not None:
                scores.append(item)
        if not scores:
            return None
        best = max(item["score"] for item in scores)
        # Comparable information values favor shorter, simpler questions.
        near = [item for item in scores if item["score"] >= 0.95 * best]
        chosen = min(near, key=lambda item: (item["complexity"], -item["score"], item["attribute_id"]))
        return {**self.definitions[chosen["attribute_id"]].to_dict(),
                "selection_score": round(chosen["score"], 8),
                "known_candidates": chosen["known_candidates"],
                "unknown_candidates": chosen["unknown_candidates"],
                "distinct_known_states": chosen["distinct_known_states"],
                "scoped_candidates": chosen["scoped_candidates"]}

    def progress(self):
        records = self.inspect_candidates()
        eligible = [item for item in records if item["tier"] != "excluded"]
        active = self._active_answers()
        next_question = self.next_question()
        return {
            "knowledge_revision": self.snapshot.revision,
            "knowledge_qualification": self.snapshot.qualification,
            "population_count": len(records), "candidate_count": len(eligible),
            "tiers": {tier: sum(item["tier"] == tier for item in records)
                      for tier in ("demonstrated", "conditional", "unresolved",
                                   "unassessed", "excluded")},
            "answers": [answer.to_dict() for answer in active.values()],
            "inactive_answers": [answer.to_dict() for key, answer in self.answers.items()
                                 if key not in active],
            "next_question": next_question,
            "complete": next_question is None,
        }

    def result(self):
        records = self.inspect_candidates()
        eligible = [item for item in records if item["tier"] != "excluded"]
        demonstrated = sorted((item for item in eligible if item["tier"] == "demonstrated"),
                              key=_rank_key)
        uncertain = [item for item in eligible if item["tier"] != "demonstrated"]
        active = self._active_answers()
        substantive = any(answer.state != "no_preference" for answer in active.values())
        front_runners = []
        if substantive and demonstrated:
            top = _rank_key(demonstrated[0])[:4]
            front_runners = [item for item in demonstrated if _rank_key(item)[:4] == top]
        unique = substantive and len(front_runners) == 1 and not uncertain
        recommended = front_runners[0] if unique else None
        if recommended is not None:
            candidate = next(item for item in self.snapshot.candidates
                             if item.id == recommended["id"])
            recommended = {**recommended,
                           "known_terms": {key: [fact.to_dict() for fact in values]
                                           for key, values in sorted(candidate.facts.items())}}
        conflicts = []
        if not eligible:
            for key, answer in active.items():
                if answer.strength != "mandatory" or answer.state == "no_preference":
                    continue
                if any(all(other_key == key or other_answer.state == "no_preference"
                           or other_answer.strength != "mandatory"
                           or _evaluate_one(candidate, other_answer)["outcome"] != "conflict"
                           for other_key, other_answer in active.items())
                       for candidate in self.snapshot.candidates
                       if candidate.kind == "license" and candidate.state == "active"):
                    conflicts.append(key)
            if not conflicts:
                conflicts = [key for key, answer in active.items()
                             if answer.strength == "mandatory" and answer.state != "no_preference"]
        return {
            **self.progress(),
            "status": ("no_substantive_answers" if not substantive
                       else "no_candidate" if not eligible else "unique_supported" if unique
                       else "supported_with_uncertainty" if len(front_runners) == 1
                       else "unresolved_or_tied"),
            "recommended": recommended,
            "unique": unique,
            "front_runners": front_runners,
            "best_supported": sorted(eligible, key=_rank_key)[:10] if substantive else [],
            "uncertain_alternatives_count": len(uncertain),
            "alternatives": sorted((item for item in eligible
                                    if recommended is None or item["id"] != recommended["id"]),
                                   key=_rank_key)[:10],
            "conflicting_requirements": conflicts,
            "reconsideration": ("Revise a mandatory answer or consider custom generation."
                                if not eligible else None),
        }

    def to_dict(self):
        return {"knowledge_revision": self.snapshot.revision,
                "answers": [answer.to_dict() for answer in self.answers.values()],
                "history": list(self.history), "progress": self.progress()}
