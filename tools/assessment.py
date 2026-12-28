"""License-specific assessment and comparison over a checked snapshot."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace as dataclass_replace
from collections import Counter

from commons_engine.adaptive import Question, choose_question
from commons_engine.algorithms import compare_observations, question_score, tied_leaders
from commons_engine.expressions import evaluate

from .criteria import (
    NEGATIVE_PREDICATES, SelectionAnswer, comparison_class, confirmed_scope, context_comparisons,
    edition_words, evaluate_answer, evidence_score, fact_outcome, focus_context, isolated_findings,
    mandatory_gap, question_direction, rejected_grant, requested_term, required_context,
    _EVIDENCE_FIELDS, _NETWORK_REFERENCES, _condition_signature, _confirmed_terms,
    _evidence_rank_key, _grant_or_restriction, _match_score, _rank_key, _term_decision,
    _usable_for_default_question,
)
from .licensing_framework import AttributeDefinition, KnowledgeSnapshot, SUBSTANTIVE_STATES
from .records import require
from .vocabulary import FOLLOWUP_WEIGHTS, POLICY, QUESTION_WEIGHTS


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
                column = {item.id: evaluate_answer(item, answer, include_evidence=False)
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
            contexts = sorted({key for fact in facts for key in required_context(fact)})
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
            observations = tuple((fact.state, tuple(sorted(required_context(fact).items())),
                                  _condition_signature(candidate, fact))
                                 for fact in candidate.facts.get(key, ()))
            self._comparison_observations[cache_key] = observations
            return observations

        def wording(value):
            if split is None:
                return value
            # Splitting preserves the number and position of every label.
            labels = candidate.identifiers if split == "identifier" else (candidate.name,)
            return edition_words(labels, value)

        observations = tuple(
            (fact.state, tuple(sorted(required_context(fact).items())),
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
            left, right, field = focus_context(left, right, attribute_id)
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
                    evaluation = evaluate_answer(candidate, answer, include_evidence=False)
                    # A second potentially applicable finding can leave the result
                    # open. Keep the actual decision tied to this side and scope.
                    if answer.applicability_confirmation:
                        rejected = [deepcopy(_term_decision(fact, answer))
                                    for fact in candidate.facts.get(key, ()) if rejected_grant(fact, answer)]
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
        contexts = context_comparisons(left, right, field=field) if attribute_id is None or context_only else []
        elections = (context_comparisons(left, right, field="version_elections")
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
            evaluations = ({key: evaluate_answer(candidate, answer, include_evidence=include_evidence)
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
            gap_count = sum(mandatory_gap(item) for _, item in mandatory)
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
                        if fact_outcome(fact, answer) == "supported":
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
                counts = Counter(fact_outcome(fact, scoped) for fact in relevant)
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
        direction = question_direction(definition)
        simple_probes = tuple(SelectionAnswer(definition.id, option, direction=direction)
                              for option in definition.options if option != "no_preference")
        conditional = next((p for p in simple_probes if p.state == "conditional"), None)
        condition_keys = None
        for record in candidates:
            candidate = by_id[record["id"]]
            facts = candidate.facts.get(definition.id, ())
            qualified = [fact for fact in facts
                         if fact.state not in {"unresolved", "not_addressed", "inapplicable"}]
            single_scope = (required_context(facts[0]) if qualified and len(facts) == 1 else None)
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
                    for scope, fact in isolated_findings(facts):
                        if scope:
                            scopes.setdefault(scope, []).append(fact)
                states.append(None)
                continue
            outcomes = [evaluate_answer(candidate, answer, include_evidence=False)["outcome"]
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
                            overrides[key] = evaluate_answer(candidate, probe, include_evidence=False)["outcome"]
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
            top_count = len(tied_leaders(eligible, evidence_score))
        status = ("no_substantive_answers" if not substantive
                  else "unverified_archive" if self.snapshot.qualification == "archive-observation"
                  else "no_candidate" if not eligible else "unique_supported" if unique
                  else "supported_with_uncertainty" if len(front_runners) == 1
                  else "unresolved_or_tied")
        return eligible, uncertain, front_runners, recommended, top_count, status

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
                         if rejected_grant(fact, answer)]
            else:
                facts = [{**fact.to_dict(), "evaluation_outcome": detail["evaluation_outcome"],
                          "matches_confirmation": detail["matches_confirmation"]}
                         for fact, detail in _confirmed_terms(candidate, answer)]
            if facts:
                evaluation = evaluate_answer(candidate, answer, include_evidence=False)
                offers.append({"candidate_id": candidate.id, "name": candidate.name,
                               "edition": candidate.edition, "facts": facts,
                               "outcome": evaluation["outcome"], "reason": evaluation["reason"]})
        return offers

    def inspect_candidates(self):
        return self._candidate_records(include_evidence=True)

    def remaining_ids(self):
        """Check eligibility without constructing every edition's evidence."""
        return {row["id"] for row in self._candidate_records(include_evidence=False)
                if row["tier"] != "excluded"}

    @staticmethod
    def _scope_previews(candidate, answer):
        """Try each compatible finding's missing details against the entire edition."""
        if answer.context_actions:
            return []
        resets = bool(answer.applicability_confirmation)
        if resets:
            if not any(rejected_grant(f, answer) for f in candidate.facts.get(answer.attribute_id, ())):
                return []
            # A real scope edit invalidates every prior decision on this answer.
            answer = dataclass_replace(answer, applicability_confirmation=None)
        previews = []
        seen = set()
        for fact in candidate.facts.get(answer.attribute_id, ()):
            if (fact.qualification not in {"synthetic", "selected-sces"}
                    or fact.state in {"unresolved", "not_addressed"}
                    or fact_outcome(fact, answer) == "inapplicable"):
                continue
            required = required_context(fact)
            missing = tuple(sorted((k, v) for k, v in required.items() if k not in answer.context))
            if not missing or missing in seen:
                continue
            seen.add(missing)
            trial = dataclass_replace(answer, context={**answer.context, **dict(missing)})
            evaluation = evaluate_answer(candidate, trial, include_evidence=False)
            remaining = []
            if evaluation["outcome"] in {"conditional", "unknown"}:
                for finding in candidate.facts[answer.attribute_id]:
                    if (finding.conditions and required_context(finding).keys() <= trial.context.keys()
                            and fact_outcome(finding, trial) == "conditional"):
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
        negative = answer.state in NEGATIVE_PREDICATES
        target = answer.state if negative else "conditional"
        if target not in self.definitions[key].options or answer.context_actions:
            return []
        if not negative and (
                answer.direction not in {"grant", "duty"}
                or answer.state not in {"conditional", requested_term("conditional", answer.direction)}):
            return []
        revisions = []
        for fact in candidate.facts.get(key, ()):
            if (fact.qualification not in {"synthetic", "selected-sces"} or not fact.conditions
                    or (fact.state != target if negative else fact.state not in {"conditional", "permit", "require"})
                    or (fact.state == "permit" and answer.direction != "grant")
                    or (fact.state == "require" and answer.direction != "duty")):
                continue
            context = {**required_context(fact), **answer.context}
            # A different requirement needs fresh claim-specific review. Never
            # reuse confirmations or offer clearing them as the only change.
            trial = dataclass_replace(answer, state=target, conditions=tuple(fact.conditions),
                                      context=context, applicability_confirmation=None)
            if (answer.state == trial.state and answer.context == context
                    and set(answer.conditions) == set(trial.conditions)):
                continue
            if (fact_outcome(fact, trial) != "supported"
                    or evaluate_answer(candidate, trial, include_evidence=False)["outcome"] != "supported"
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
        scores = {r["id"]: evidence_score(r) for r in eligible}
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
                                    direction=question_direction(definition))
            groups = {}
            for candidate, fact in entries:
                groups.setdefault(fact_outcome(fact, probe), []).append((candidate, fact))
            if not groups.get("conflict"):
                continue
            alternative = groups.get("supported") or groups.get("conditional")
            if not alternative:
                continue
            priority = ("supported" not in groups, -len(groups["conflict"]) * len(alternative))
            if best is None or priority < best[0]:
                best = priority, probe, [alternative, groups["conflict"]]
        return best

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
                for scope, fact in isolated_findings(facts):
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
                    and mandatory_gap(item["evaluations"][key])]
            for key, outcome in pending:
                row = rows.setdefault(key, {
                    "attribute": key, "strength": active[key].strength,
                    "unknown": 0, "conditional": 0, "inapplicable": 0,
                    "edition_count": 0, "only_open_answer": 0, "example_id": item["id"],
                })
                row[outcome] += 1
                row["edition_count"] += 1
                if gaps == [key] and Assessment._partial_answer(item["evaluations"][key]):
                    partial_ids.setdefault(key, []).append(item["id"])
                reason = Assessment._open_reason(item["evaluations"][key])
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
        scores = {item["id"]: evidence_score(item) for item in (first, alternative)}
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
                    scope = confirmed_scope(fact, answer)
                    context = answer.context if scope is None else scope
                    dimensions.update(required_context(fact, answer.context_actions).keys() - context.keys())
                    conditional |= bool(fact.conditions) or fact.state == "conditional"
                missing.update(dimensions)
                terms += conditional
            counts[key] = {"missing_scope": dict(sorted(missing.items())),
                           "conditional_terms": terms, "possible_conflicts": conflicts}
        return counts

    def answer_records(self):
        """Serialize only active and suspended user inputs without evaluating another interview."""
        active = self._active_answers()
        return {"answers": [answer.to_dict() for answer in active.values()],
                "inactive_answers": [answer.to_dict() for key, answer in self.answers.items()
                                     if key not in active]}

    def prioritize(self, score, split):
        """Apply the reviewed interpretation of states before resolving joint prerequisites."""
        self.snapshot.require_current_selection()

        def usable(child, group):
            return {key: frozenset(option for option in self.definitions[key].options
                                   if child.prerequisite_matches(key, option, self.definitions,
                                                                 states=states))
                    for key, states in group.items()}

        questions = {key: Question(frozenset(item.options), item.complexity,
                                   usable(item, item.activate_when), usable(item, item.activate_any))
                     for key, item in self.definitions.items()}
        answers = {key: item.state for key, item in self.answers.items()}
        return choose_question(questions, answers, score, split=split,
                               difficulty_weight=QUESTION_WEIGHTS["difficulty_weight"],
                               **FOLLOWUP_WEIGHTS)
