"""License-specific assessment and comparison over a checked snapshot."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace as dataclass_replace
from collections import Counter

from commons_engine.algorithms import compare_observations, question_score, tied_leaders
from commons_engine.expressions import evaluate

from .vocabulary import POLICY, QUESTION_WEIGHTS

from .licensing_framework import (
    AttributeDefinition, KnowledgeSnapshot, SUBSTANTIVE_STATES,
)
from .records import require


from .criteria import (
    SelectionAnswer,
    _NETWORK_REFERENCES,
    _condition_signature,
    _confirmed_terms,
    _context_comparisons,
    _edition_words,
    _evaluate_one,
    _evidence_rank_key,
    _evidence_score,
    _fact_outcome,
    _focus_context,
    _isolated_findings,
    _mandatory_gap,
    _match_score,
    _question_direction,
    _rank_key,
    _rejected_grant,
    _required_context,
    _term_decision,
    _usable_for_default_question,
    comparison_class,
)


class Assessment:
    """Domain views and decisions. Preferences are inputs and never change a claim."""

    def __init__(self, snapshot: KnowledgeSnapshot):
        require(isinstance(snapshot, KnowledgeSnapshot)
                and (snapshot.qualification != "selected-sces" or snapshot._validated_export)
                and (snapshot.question_vocabulary_qualification != "selected-sces"
                     or (snapshot.qualification == "selected-sces"
                         and snapshot._validated_export)),
                "selected recommendations or question wording require a validated qualified export snapshot")
        snapshot.require_current_selection()
        self.snapshot = snapshot
        self.definitions = {item.id: item for item in snapshot.definitions}
        self.answers: dict[str, SelectionAnswer] = {}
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
        rule = POLICY["related"]
        for profile in profiles:
            if attribute_id in (None, rule["topic"]):
                links.extend(term["claim"] for term in profile.get("context_terms", ())
                             if term["topic"] == rule["topic"]
                             and term["scope"]["edition"] == rule["edition"]
                             and term["claim"]["id"] in rule["claims"]
                             and term["claim"]["revision"] == rule["revision"])
            if attribute_id in (None, rule["attribute"]) and profile.get("edition") in _NETWORK_REFERENCES:
                for cell in profile["cells"]:
                    if cell["attribute_id"] != rule["attribute"]:
                        continue
                    for fact in cell["facts"]:
                        claim = fact.get("claim") or {}
                        if (fact.get("scope", {}).get("edition") == profile["edition"]
                                and claim.get("id") == _NETWORK_REFERENCES[profile["edition"]]
                                and claim.get("revision") == rule["revision"]):
                            links.append(claim)
        if not links:
            return {}
        identifier = rule["identifier"]
        matches = [c for c in self.snapshot.candidates if c.kind == "license" and c.state == "active"
                   and identifier in c.identifiers]
        if len(matches) != 1:
            return {}
        candidate, = matches
        facts = [fact.to_dict() for fact in candidate.facts.get(rule["attribute"], ())]
        if not facts:
            return {}
        premises = [edge["basis"] for fact in facts for edge in fact.get("sources", ())
                    if edge.get("basis", {}).get("kind") == "claim"]
        offers = [t for t in candidate.inspection_fields().get("context_terms", ())
                  if t["claim"] in premises]
        return {"related_evidence": [{"candidate_id": candidate.id, "name": candidate.name,
                                      "source_identifier": identifier,
                                      "attribute_id": rule["attribute"], "facts": facts,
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
            def variants(mode):
                return (self._observations(candidates[left_id], key, mode),
                        self._observations(candidates[right_id], key, mode))

            status = compare_observations(x, y, variants, POLICY["patterns"])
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
        rule = POLICY["related"]
        return {
            **({"version_comparisons": elections} if elections else {}),
            **({"focused_context": attribute_id} if context_only else {}),
            **(self._related_network_offer(left, right, attribute_id=attribute_id)
               if attribute_id in (None, rule["topic"], rule["attribute"]) else {}),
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

    @staticmethod
    def _related_questions(profile, evaluations):
        """Navigate to other findings without applying them to the open question."""
        related = POLICY["navigate"]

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
            tier = evaluate(POLICY["tier"], None, {
                "conflict": has_conflict, "substantive": bool(substantive),
                "unknown": has_unknown, "mandatoryGap": bool(gap_count),
                "conditional": has_conditional, "supported": has_supported,
            })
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
        # A scoped finding can prioritize a follow-up without becoming an answer.
        detail = question_score(
            states, scoped=scoped_candidates, separation=self._scoped_split(scopes, simple_probes),
            complexity=definition.complexity, unresolved=frozenset(POLICY["unresolved"]), **QUESTION_WEIGHTS)
        return {"attribute_id": definition.id, **detail} if detail is not None else None

    def _ranking(self, records, active):
        """The same decision rule for a preview and a committed interview."""
        eligible = [item for item in records if item["tier"] != "excluded"]
        demonstrated = sorted((item for item in eligible if item["tier"] == "demonstrated"),
                              key=_rank_key)
        uncertain = [item for item in eligible if item["tier"] not in
                     {"demonstrated", "preference_conflict"}]
        substantive = any(answer.state != "no_preference" for answer in active.values())
        front_runners = tied_leaders(demonstrated, _match_score) if substantive else []
        unique = evaluate(POLICY["recommend"], None, {
            "substantive": substantive, "uniqueLeader": len(front_runners) == 1,
            "uncertain": bool(uncertain), "archive": self.snapshot.qualification == "archive-observation",
        })
        recommended = front_runners[0] if unique else None
        top_count = 0
        # A group consisting only of known preference conflicts has no
        # supported leader to break a tie between. Keep it available to Compare.
        if substantive and (demonstrated or uncertain):
            top_count = len(tied_leaders(eligible, _evidence_score))
        status = ("no_substantive_answers" if not substantive
                  else "unverified_archive" if self.snapshot.qualification == "archive-observation"
                  else "no_candidate" if not eligible else "unique_supported" if unique
                  else "supported_with_uncertainty" if len(front_runners) == 1
                  else "unresolved_or_tied")
        return eligible, uncertain, front_runners, recommended, top_count, status
