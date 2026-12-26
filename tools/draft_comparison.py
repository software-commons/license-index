"""Relate user intent, rendered wording and recorded edition evidence without inferring equivalence."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import re
from typing import Mapping

from commons_engine.adaptive import matching_groups

from .assessment import Assessment
from .clause_library import _plain, _render_clause_text
from .composition import Composition, require_generation
from .criteria import (
    SelectionAnswer, context_comparisons, evaluate_answer, question_direction, required_context,
)
from .vocabulary import POLICY


def draft_comparison_choices(spec, definitions):
    """Expand intentional category omissions for comparison only."""
    choices = [row for row in spec["decisions"] if row["decision"] != "no_preference"]
    omitted = {row["category"] for row in spec.get("category_decisions", ())
               if row["decision"] == "explicit_absence"}
    if not omitted:
        return choices
    affected = [item for item in definitions if item.category in omitted]
    require_generation({item.category for item in affected} == omitted,
            "draft omission has no corresponding comparison attributes")
    require_generation(not {item.id for item in affected}.intersection(row["attribute"] for row in choices),
            "draft comparison has an individual choice in an omitted category")
    return choices + [{"attribute": item.id, "decision": "explicit_absence",
                       "parameters": {}, "omitted_category": item.category}
                      for item in affected]


def _label_bucket(facts, decision):
    if not facts:
        return "missing"
    if len(facts) > 1:
        return "multiple"
    if facts[0].state in {"unresolved", "not_addressed"}:
        return facts[0].state
    return "matching" if facts[0].state == decision else "other_label"


def draft_search_gaps(snapshot, choices):
    """Explain an empty search without treating missing evidence as disagreement."""
    population = [c for c in snapshot.candidates if c.kind == "license" and c.state == "active"]
    matching, counts, manual = {}, {}, []
    for row in sorted(choices, key=lambda r: r["attribute"]):
        key, decision = row["attribute"], row["decision"]
        if row["parameters"] or decision == "conditional":
            manual.append(key)
            continue
        totals = dict(matching=0, missing=0, multiple=0, unresolved=0,
                      not_addressed=0, other_label=0)
        matching[key] = set()
        for candidate in population:
            bucket = _label_bucket(candidate.facts.get(key, ()), decision)
            if bucket == "matching":
                matching[key].add(candidate.id)
            totals[bucket] += 1
        counts[key] = {"decision": decision, **totals}

    requested = set(matching) | set(manual)
    joint, groups = matching_groups({**matching, **{key: set() for key in manual}})
    subsets = [{"attributes": keys, "editions": count, "outside_subset": sorted(requested.difference(keys))}
               for keys, count in groups]
    return {"knowledge_revision": snapshot.revision,
            "knowledge_qualification": snapshot.qualification,
            "active_editions": len(population), "manual_review": manual,
            "inspection_subsets": subsets,
            "label_counts": counts, "unmatched_combination": joint,
            "note": "Counts compare individual labels only. Scope and conditions can differ. "
                    "An empty search does not prove incompatibility or rule out an edition."}


def _unmatched_draft_dimensions(facts, context):
    """Different free-text labels can overlap. Require review without inferring conflict."""
    return sorted({name for fact in facts for name, value in context.items()
                   if fact.applicability.get(name, fact.scope.get(name)) != value})


def _wording_pattern(entry):
    # The policy supplies literal phrases only. Never execute package regexes.
    alternatives = "|".join(re.escape(term) for term in entry["phrases"])
    return re.compile(r"\b(?:" + alternatives + r")\b" if entry["wholeWords"] else alternatives)


_DRAFT_SEARCH = {key: _wording_pattern(entry) for key, entry in POLICY["wordingSearch"].items()}


def draft_wording_locations(evidence, clauses, key):
    """Locate literal wording only. Never assign a decision or interpret a clause."""
    pattern = _DRAFT_SEARCH.get(key)
    if pattern is None:
        return []
    locations = []
    for unit in evidence:
        if clauses[unit["id"]]["variables"]:
            continue  # Author-supplied values are not clause wording.
        offset = unit["license_utf8_range"]["start"]
        for line in unit["rendered_text"].split("\n"):
            raw = line.encode("utf-8")
            if pattern.search(line.casefold()):
                locations.append({"clause_id": unit["id"], "version": unit["version"],
                                  "start": offset, "end": offset + len(raw),
                                  "sha256": sha256(raw).hexdigest(), "text": line})
            offset += len(raw) + 1
    return locations


def _additional_permissions(effects, choices):
    """Keep rendered permissions separate from the author's decisions."""
    extra = {}
    for effect in effects:
        key = effect["attribute"]
        if key not in choices:
            extra.setdefault(key, []).append(effect["id"])
    return extra


def _search_disclosures(extra, decisions):
    return {"additional_permissions": [
        {"attribute_id": key, "rendered_permission": "permit", "effect_ids": extra[key],
         "searched": key in decisions} for key in sorted(extra)]} if extra else {}


def draft_comparison_candidates(snapshot, spec, *, attributes=None, effects=()):
    """Find editions worth inspecting, without creating an equivalence record."""
    require_generation(snapshot.revision == spec["knowledge_revision"],
            "draft and search use different knowledge releases")
    choices = draft_comparison_choices(spec, snapshot.definitions)
    extra = _additional_permissions(effects, {r["attribute"] for r in choices})
    if attributes is not None:
        require_generation(isinstance(attributes, (list, tuple)) and attributes
               and all(isinstance(key, str) and key for key in attributes)
               and len(set(attributes)) == len(attributes),
               "choose one or more distinct draft attributes")
        selected = set(attributes)
        omitted = sorted(r["attribute"] for r in choices if r["attribute"] not in selected)
        choices = [r for r in choices if r["attribute"] in selected]
        choices.extend({"attribute": key, "decision": "permit", "parameters": {}}
                       for key in sorted(selected.intersection(extra)))
        missing = selected.difference(r["attribute"] for r in choices)
        require_generation(not missing, "no explicit active decision or rendered permission for " + ", ".join(sorted(missing)))
        complex_choices = sorted(r["attribute"] for r in choices
                                 if r["parameters"] or r["decision"] == "conditional")
        require_generation(not complex_choices, "compare conditions or parameters directly for "
               + ", ".join(complex_choices))
    decisions = {r["attribute"]: r["decision"] for r in choices}
    # A bare conditional label can denote either a permission or a
    # restriction. An unanswered condition is not a discovery criterion.
    if not decisions or any(r["parameters"] or r["decision"] == "conditional" for r in choices):
        return None
    rows = []
    for candidate in snapshot.candidates:
        if candidate.kind != "license" or candidate.state != "active":
            continue
        # Missing, mixed-scope and incomplete evidence must not receive credit.
        if not all(_label_bucket(candidate.facts.get(key, ()), choice) == "matching"
                   for key, choice in decisions.items()):
            continue
        unmatched = {key: dims for key in sorted(decisions)
                     if (dims := _unmatched_draft_dimensions(candidate.facts[key], spec.get("context", {})))}
        # Preserve the author's search. A broad grant may also cover
        # skipped topics, which are separate checks on the rendered text.
        checks = {key: _label_bucket(candidate.facts.get(key, ()), "permit")
                  for key in sorted(extra) if attributes is None}
        rows.append({"id": candidate.id, "name": candidate.name,
                     **({"included_permission_labels": checks} if checks else {}),
                     **({"unmatched_draft_dimensions": unmatched} if unmatched else {}),
                     "check_context": sorted({dim for key in decisions
                                              for dim in required_context(candidate.facts[key][0])}),
                     "check_conditions": sorted(key for key in decisions
                                                if candidate.facts[key][0].conditions)})
    disclosures = _search_disclosures(extra, decisions)
    if attributes is not None:
        return {"attributes": sorted(decisions), "outside_search": omitted, **disclosures,
                **({"search_gaps": draft_search_gaps(snapshot, choices)} if not rows else {}),
                "knowledge_revision": snapshot.revision,
                "knowledge_qualification": snapshot.qualification,
                "profiles": sorted(rows, key=lambda r: (r["name"].casefold(), r["id"])),
                "note": "Only the requested labels were checked. Other choices may conflict. "
                        "Inspect conditions and scope before relying on any term. "
                        "This search does not establish equivalence, suitability or reuse rights."}
    if not rows:
        return None
    return {"attributes": sorted(decisions), **disclosures,
            "profiles": sorted(rows, key=lambda r: (r["name"].casefold(), r["id"])),
            "note": "Only the recorded labels for your explicit choices agree. Check scope, "
                    "conditions, other provisions and unanswered questions before choosing. "
                    "This search does not establish equivalence, suitability or reuse rights."}


def compare_generation_profile(spec, profile, definitions=()):
    """Keep every scoped observation separate from the requested draft choices."""
    require_generation(spec["knowledge_revision"] == profile["knowledge_revision"],
            "draft and comparison profile use different knowledge releases")
    cells = {cell["attribute_id"]: cell for cell in profile["cells"]}
    rows = []
    for decision in draft_comparison_choices(spec, definitions):
        key = decision["attribute"]
        require_generation(key in cells, f"unknown draft comparison attribute: {key}")
        cell = cells[key]
        row = {**cell, "draft_decision": decision["decision"],
               "draft_parameters": decision["parameters"]}
        if "omitted_category" in decision:
            row["omitted_category"] = decision["omitted_category"]
        rows.append(row)
    # Draft decisions and clauses do not establish the effect of a separate
    # activity or notice provision. Keep the draft side empty for those topics.
    comparisons = {key: context_comparisons({}, profile, field=field)
                   for key, field in (("context_comparisons", "context_terms"),
                                      ("version_comparisons", "version_elections"))
                   if profile.get(field)}
    return {**{k: v for k, v in profile.items() if k not in {"cells", "coverage_note"}},
            **comparisons,
            "draft_context": spec["context"], "decisions": rows,
            "note": "Explicit choices include every attribute in a deliberately omitted category. "
                    "Check each scope, condition "
                    "and limitation. Equal labels do not establish equivalence, compatibility "
                    "or permission to reuse wording."}


class DraftAssessment(Composition):
    """Read one draft revision against its original evidence and active answers."""

    def _comparison_snapshot(self):
        self._require_selected_library()
        require_generation(self._snapshot is not None, "draft comparisons require a knowledge snapshot")
        require_generation(self._snapshot.revision == self.knowledge_revision
               and self._snapshot.qualification == self.knowledge_qualification,
               "comparison knowledge differs from the draft")
        return self._snapshot

    @contextmanager
    def _comparison_package(self):
        """Bind a read to one draft revision, including an unfinished specification."""
        revision = self.revision
        yield self.package()
        require_generation(self.revision == revision,
               "draft changed during comparison. Compare the current draft again.")

    def review_selection(self, selection: Assessment):
        """Compare active Choose intentions with this draft without importing answers."""
        with self._comparison_package() as package:
            return self._review_selection(selection, package)

    @staticmethod
    def _comparison_fields(package):
        # Session variables can survive revisions that remove their clause.
        # Only the delivered specification identifies fields used in LICENSE.
        if package["LICENSE"] is None or "rendered_fields" not in package["license.json"]:
            return {}
        return {"rendered_fields": deepcopy(package["license.json"]["rendered_fields"])}

    @staticmethod
    def _rendered_effects(package):
        if package["LICENSE"] is None:
            return []
        return [risk for risk in package["review.json"]["risks"] if risk["id"].startswith("grant-effect:")]

    def _rendered_expressions(self, package):
        """Index emitted clauses by exact attribute and decision in document order."""
        links = {}
        if package["LICENSE"] is not None:
            for item in package["provenance.json"]["clauses"]:
                identifier = item["id"]
                for key, state in self.library.clauses[identifier]["expresses"]:
                    links.setdefault((key, state), []).append(identifier)
        return links

    def _selection_snapshot(self, selection):
        snapshot = self._comparison_snapshot()
        require_generation(isinstance(selection, Assessment) and selection.snapshot is snapshot,
               "restore Choose answers against the same knowledge snapshot as the draft")
        return snapshot

    def _selection_inputs(self, selection):
        return self._selection_snapshot(selection), selection.answer_records()

    @staticmethod
    def _selection_evidence(selection, answer):
        """Keep prior edition-specific decisions separate from proposed or rendered terms."""
        key = answer["attribute_id"]
        wording = {}
        prior = answer.get("applicability_confirmation")
        terms = prior if isinstance(prior, list) else [prior] if prior else []
        rejected = [row for row in terms if row.get("reject_grant")]
        if rejected:
            wording["rejected_grants"] = deepcopy(rejected)
            wording["rejected_grant_evidence"] = selection.rejected_grant_evidence(key)
        confirmations = [row for row in terms if row.get("confirmed")]
        if confirmations:
            wording["applicability_confirmations"] = deepcopy(confirmations)
            wording["opposing_term_evidence"] = selection.opposing_term_evidence(key)
        return wording

    def review_package_selection(self, selection, preview):
        """Inspect an exact package preview before applying changes or confirming terms."""
        self._require_selected_library()
        require_generation(isinstance(preview, Mapping), "Expected a package preview.")
        members = preview.get("member_clauses")
        require_generation(isinstance(members, (list, tuple)) and members and all(isinstance(k, str) for k in members),
               "Expected an ordered clause list in the package preview.")
        members = tuple(members)
        with self.library.composition_guard():
            # A saved preview can outlive its scope or reuse authorization.
            # Separate extensions must never be reviewed as a single offer.
            if any(rule["kind"] == "package_profile" for rule in self.library.rules):
                available = any(
                    members == tuple(unit["id"] for unit in units)
                    for rule, options in self._package_options().items()
                    if preview.get("package_rule", rule) == rule
                    for units in options.values())
            else:
                # Standalone wording libraries have no package planner.
                available = ("package_rule" not in preview and len(members) == 1
                             and any(unit["id"] == members[0]
                                     for unit in self.library._applicable_wordings(self.context)))
            require_generation(available, "The package preview does not match a current in-scope sequence.")
            return self._review_package_members(selection, members)

    def _review_package_members(self, selection, members):
        snapshot, saved = self._selection_inputs(selection)
        rows = self._package_request_rows(saved, members, mandatory_only=False)
        preferences = []
        answers = {a["attribute_id"]: a for a in saved["answers"]}
        for row in rows:
            answer = answers[row["attribute_id"]]
            row.update(self._selection_evidence(selection, answer))
            if answer["strength"] == "preference":
                preferences.append(row)
        return {"knowledge_revision": snapshot.revision, "hypothetical": True,
                "mandatory": [r for r in rows if answers[r["attribute_id"]]["strength"] == "mandatory"],
                **({"preferences": preferences} if preferences else {}),
                "note": "Proposed package decisions only. Check scope, conditions and wording before applying. "
                        "Labels alone cannot establish legal compatibility."}

    def package_coverage(self, selection):
        """Check joint coverage across exact sequences, never unions of separate options."""
        self._require_selected_library()
        _, saved = self._selection_inputs(selection)
        missing = {a["attribute_id"] for a in saved["answers"]
                   if a["strength"] == "mandatory" and a["state"] != "no_preference"}
        required = len(missing)
        count = 0
        linked = []
        confirmations = {}
        with self.library.composition_guard():
            for rule, sequences in sorted(self._package_options().items()):
                for extras, units in sorted(sequences.items()):
                    count += 1
                    rows = self._package_request_rows(saved, [unit["id"] for unit in units], mandatory_only=True)
                    missing.difference_update(row["attribute_id"] for row in rows if row["sources"])
                    if rows and all(row["sources"] for row in rows):
                        # Inspect only the decisions the package itself would ask for.
                        # Inherent permissions are links, not questionnaire answers.
                        choices = {}
                        for unit in units:
                            for key, state in unit["expresses"]:
                                if key not in unit["inherent_permissions"]:
                                    choices.setdefault(key, set()).add(state)
                        decisions = {k: next(iter(values)) for k, values in choices.items()
                                     if len(values) == 1}
                        checks = []
                        for item in self.library.matching_rules(decisions, context=self.context):
                            if item["kind"] != "require_attestation":
                                continue
                            checks.append(item["id"])
                            confirmations[item["id"]] = {k: item[k] for k in
                                                         ("message", "question_ids", "qualification")}
                        conditional = [{key: row[key] for key in ("attribute_id", "requested", "sources")}
                                       for row in rows if row["status"] == "check_conditions"]
                        linked.append({"package_rule": rule, "extensions": list(extras),
                                       **({"conditional_decisions": conditional} if conditional else {}),
                                       **({"confirmation_ids": sorted(checks)} if checks else {}),
                                       **{status: [r["attribute_id"] for r in rows if r["status"] == status]
                                          for status in ("different_label", "check_conditions")}})
        return {"mandatory_count": required, "sequences_checked": count, "unlinked_in_scope": sorted(missing),
                "jointly_linked": linked,
                **({"confirmation_previews": confirmations} if confirmations else {}),
                "note": "Checks mandatory decision links across cores and extensions in this scope. "
                        "Review each sequence for conflicts, conditions and actual wording before use."}

    def _package_request_rows(self, saved, members, *, mandatory_only):
        indexed = {}
        for identifier in members:
            unit = self.library.clauses[identifier]
            for key, state in unit["expresses"]:
                indexed.setdefault(key, []).append({
                    "clause_id": identifier, "decision": state,
                    "included_permission": key in unit["inherent_permissions"]})
        rows = []
        for answer in saved["answers"]:
            if answer["state"] == "no_preference" or (mandatory_only and answer["strength"] != "mandatory"):
                continue
            key, requested = answer["attribute_id"], answer["state"]
            sources = indexed.get(key, [])
            states = {item["decision"] for item in sources}
            if not states:
                status = "no_linked_decision"
            elif "conditional" in states or requested == "conditional" or answer["conditions"]:
                status = "check_conditions"
            elif states != {requested}:
                status = "different_label"
            elif answer["context"] or answer["context_actions"]:
                status = "check_conditions"
            else:
                status = "same_label"
            rows.append({"attribute_id": key, "requested": requested, "status": status,
                         "conditions": answer["conditions"], "context": answer["context"],
                         "context_actions": answer["context_actions"], "sources": sources})
        return sorted(rows, key=lambda item: item["attribute_id"])

    def _require_current_package(self, package):
        """A comparison can outlive the rendering it started from."""
        with self.library.composition_guard():
            self._require_selected_library()
            if package["LICENSE"] is not None:
                require_generation(all(self.library._reuse_current(self.library.clauses[row["id"]])
                           for row in package["provenance.json"]["clauses"]),
                       "bounded wording-risk decision expired or withdrawn during draft review")

    def _review_selection(self, selection, package):
        snapshot, saved = self._selection_inputs(selection)
        spec = package["license.json"]
        draft = {row["attribute"]: row for row in draft_comparison_choices(spec, snapshot.definitions)}
        effects = self._rendered_effects(package)
        expressions = self._rendered_expressions(package)
        permission_clauses = {}
        for effect in effects:
            key = effect["attribute"]
            ids = [item["id"] for item in package["provenance.json"]["clauses"]
                   if key in self.library.clauses[item["id"]]["inherent_permissions"]]
            require_generation(ids, "rendered permission has no supporting clause")
            permission_clauses[key] = ids
        linked = set()
        rows = []
        for answer in saved["answers"]:
            if answer["state"] == "no_preference":
                continue
            key = answer["attribute_id"]
            definition = self.by_id[key]
            choice = draft.get(key, {})
            decision = choice.get("decision")
            status = ("open" if decision is None else
                      "different_label" if decision != answer["state"] else
                      "same_label")
            wording = self._selection_evidence(selection, answer)
            scoped = bool(answer["context"] or answer["context_actions"])
            direct = expressions.get((key, decision), [])
            if direct:
                wording["decision_clauses"] = direct
                if ("conditional" in (answer["state"], decision) or
                        answer["conditions"] or choice.get("parameters") or
                        (scoped and decision == answer["state"])):
                    wording["check_decision_conditions"] = True
                linked.update(direct)
            grants = [effect for effect in effects if effect["attribute"] == key]
            if grants:
                ids = permission_clauses[key]
                linked.update(ids)
                wording.update({
                    "rendered_permission": "permit", "rendered_clauses": ids,
                    "grant_effects": deepcopy(grants),
                    "permission_review": ("same_label" if answer["state"] == "permit" and not scoped else
                                          "review_conditions" if answer["state"] in {"conditional", "permit"} else
                                          "different_label")})
            rows.append({"attribute_id": key, "category": definition.category,
                         "question": definition.question, "strength": answer["strength"],
                         "requested": answer["state"], "conditions": answer["conditions"],
                         "context": answer["context"], "context_actions": answer["context_actions"],
                         "draft_decision": decision, "draft_parameters": choice.get("parameters", {}),
                         "omitted_category": choice.get("omitted_category"), "status": status, **wording})
        rows.sort(key=lambda row: (row["strength"] != "mandatory", row["attribute_id"]))
        # Inspect the reverse direction as well. A clause may grant rights
        # outside every substantive Choose answer, even for a skipped category.
        requested = {r["attribute_id"] for r in rows}
        prior_states = {a["attribute_id"]: "inactive" for a in saved["inactive_answers"]}
        prior_states.update({a["attribute_id"]: "no_preference" for a in saved["answers"]
                             if a["state"] == "no_preference"})
        additions = []
        if package["LICENSE"] is not None:
            for key in sorted((draft.keys() | permission_clauses.keys()) - requested):
                choice = draft.get(key, {})
                decision = choice.get("decision")
                direct = expressions.get((key, decision), [])
                grants = permission_clauses.get(key, [])
                if not direct and not grants:
                    continue  # Omission or intent alone is not rendered wording.
                linked.update(direct)
                linked.update(grants)
                additions.append({
                    "attribute_id": key, "choose_status": prior_states.get(key, "unanswered"),
                    "draft_decision": decision, "draft_parameters": deepcopy(choice.get("parameters", {})),
                    **({"decision_clauses": direct} if direct else {}),
                    **({"rendered_permission": "permit", "rendered_clauses": grants,
                        "grant_effects": [deepcopy(e) for e in effects if e["attribute"] == key]} if grants else {}),
                })
        # Index only the evidence available for each mandatory request.
        # Even a directly linked decision still needs scope and wording review.
        mandatory = {}
        for row in rows:
            if row["strength"] != "mandatory":
                continue
            if package["LICENSE"] is None:
                reason = "text_withheld"
            elif row.get("permission_review") == "review_conditions":
                reason = "check_grant_conditions"
            elif row.get("permission_review") == "different_label":
                reason = "different_grant"
            elif row["draft_decision"] == "explicit_absence":
                reason = "intentional_omission"
            elif not (row.get("decision_clauses") or row.get("rendered_clauses")):
                reason = "no_linked_wording"
            elif row.get("check_decision_conditions"):
                reason = "check_decision_conditions"
            elif row["status"] == "different_label":
                reason = "different_decision"
            else:
                reason = "inspect_wording"
            mandatory.setdefault(reason, []).append(row["attribute_id"])
        # Keep the evidence index stable. Flag opposing instructions separately,
        # including omissions selected for an entire category.
        opposites = [{"attribute_id": row["attribute_id"], "requested": row["requested"],
                      "draft_decision": row["draft_decision"]} for row in rows
                     if package["LICENSE"] is not None and row["strength"] == "mandatory"
                     and {row["requested"], row["draft_decision"]} == {"require", "explicit_absence"}]
        result = {"knowledge_revision": snapshot.revision, "decisions": rows,
                  **self._comparison_fields(package),
                  "mandatory_review": mandatory,
                  **({"opposing_omissions": opposites} if opposites else {}),
                  "draft_confirmations": self._draft_confirmations(package),
                  "additional_terms": additions,
                  "draft_context": spec["context"], "draft_status": package["status"],
                  "license_sha256": package["provenance.json"]["license_sha256"],
                  "draft_evidence": ([unit for unit in self._draft_evidence(package) if unit["id"] in linked]
                                     if linked else []),
                  "inactive_answers": [a["attribute_id"] for a in saved["inactive_answers"]],
                  "note": "Choose answers are reminders only. Review the draft scope, conditions and "
                          "wording separately. Matching labels do not establish that a requirement is met."}
        self._require_current_package(package)
        return result

    def comparison_candidates(self):
        """Find editions for inspection without changing answers or claiming equivalence."""
        with self._comparison_package() as package:
            return self._comparison_candidates(package)

    def _comparison_candidates(self, package):
        return self._find_terms(None, package)

    def comparison_gaps(self):
        """Report label coverage and any combination that needs separate inspection."""
        with self._comparison_package() as package:
            return self._comparison_gaps(package)

    def _comparison_gaps(self, package):
        snapshot = self._comparison_snapshot()
        choices = draft_comparison_choices(package["license.json"], snapshot.definitions)
        if not choices:
            return None
        extra = _additional_permissions(self._rendered_effects(package), {r["attribute"] for r in choices})
        result = {**draft_search_gaps(snapshot, choices), **_search_disclosures(extra, ())}
        self._require_current_package(package)
        return result

    def find_terms(self, attributes):
        """Limit inspection to named choices without relaxing the draft itself."""
        with self._comparison_package() as package:
            return self._find_terms(attributes, package)

    def _find_terms(self, attributes, package):
        result = draft_comparison_candidates(self._comparison_snapshot(), package["license.json"],
                                              attributes=attributes, effects=self._rendered_effects(package))
        self._require_current_package(package)
        return result

    def compare_profile(self, candidate_id, *, selection=None):
        """Compare the current specification to one exact edition, even before completion."""
        with self._comparison_package() as package:
            return self._compare_package(candidate_id, package, selection=selection)

    def _draft_evidence(self, package):
        """Locate each already emitted unit in LICENSE without splitting on internal paragraphs."""
        if package["LICENSE"] is None:
            return []
        provenance = package["provenance.json"]
        raw = package["LICENSE"].encode("utf-8")
        require_generation(sha256(raw).hexdigest() == provenance["license_sha256"], "draft digest mismatch")
        evidence = []
        start = 0
        for row in provenance["clauses"]:
            clause = self.library.clauses[row["id"]]
            text = _render_clause_text(clause, provenance["applied_variables"])
            content = text.encode("utf-8")
            end = start + len(content)
            require_generation(raw[start:end] == content and sha256(content).hexdigest() == row["rendered_sha256"],
                   "rendered clause differs from draft evidence")
            evidence.append({**{key: deepcopy(row[key]) for key in
                                ("id", "version", "rendered_sha256", "qualifications")},
                             "license_utf8_range": {"start": start, "end": end},
                             "rendered_text": text})
            separator = b"\n" if len(evidence) == len(provenance["clauses"]) else b"\n\n"
            require_generation(raw.startswith(separator, end), "draft clause separator mismatch")
            start = end + len(separator)
        require_generation(start == len(raw), "draft contains unbound text")
        return evidence

    def _draft_confirmations(self, package):
        # A broad decision can require a narrower delivery or scope choice.
        # Keep author confirmations separate from the edition's evidence.
        confirmations = []
        if package["LICENSE"] is not None:
            rules = {rule["id"]: rule for rule in self.library.matching_rules(
                self._rule_decisions(), context=self.context) if rule["kind"] == "require_attestation"}
            answers = package["license.json"].get("attestations", ())
            require_generation([item["rule_id"] for item in answers] == sorted(rules),
                   "The draft confirmations differ from the active rules.")
            for answer in answers:
                key = answer["rule_id"]
                rule = rules.get(key)
                require_generation(answer["answer"] == self._attestation_answer(key) == "confirm"
                       and answer.get("basis_sha256") == self.attestation_basis[key],
                       "The draft confirmation does not match the current answers.")
                confirmations.append({
                    "rule_id": key, "question_ids": list(rule["question_ids"]),
                    "message": rule["message"], "basis_sha256": answer["basis_sha256"],
                    "rule_sha256": rule["rule_sha256"], "qualification": _plain(rule["qualification"])})
        return confirmations

    def _compare_package(self, candidate_id, package, *, selection=None):
        snapshot = self._comparison_snapshot()
        chooser = Assessment(snapshot)
        profile = chooser.inspect_profile(candidate_id)
        candidate = next(item for item in snapshot.candidates if item.id == candidate_id)
        report = compare_generation_profile(package["license.json"], profile, snapshot.definitions)
        report.update(chooser._related_network_offer(profile))
        rendered = package["LICENSE"] is not None
        provenance = package["provenance.json"]
        report.update(draft_status=package["status"], license_sha256=provenance["license_sha256"],
                      comparison_basis="rendered_specification" if rendered else "intent_only")
        report["draft_evidence"] = self._draft_evidence(package)
        report.update(self._comparison_fields(package))
        checks = [{"identifier": row["identifier"], "qualification": _plain(row["qualification"]),
                   "differences": differences}
                  for row, differences in self._alternative_checks(
                      package["license.json"], provenance["license_sha256"],
                      provenance["applied_variables"], candidate_id)]
        report["existing_license_check"] = {
            "status": ("intent_only" if not rendered else "no_mapping" if not checks else
                       "exact_match" if any(not item["differences"] for item in checks) else "no_exact_match"),
            "synthetic": self.library.synthetic, "checks": checks}
        report["draft_confirmations"] = self._draft_confirmations(package)
        expressions = self._rendered_expressions(package)
        report["effect_limit"] = (
            "The comparison tests your choices against existing terms. It does not establish "
            "the legal effect of the draft or whether it can replace the existing license.")
        choices = {}
        for row in report["decisions"]:
            key, state = row["attribute_id"], row["draft_decision"]
            condition = row["draft_parameters"].get("condition")
            choices[key] = SelectionAnswer(key, state, "mandatory",
                                           (condition,) if isinstance(condition, str) and condition else (),
                                           direction=question_direction(self.by_id[key]))
        active = chooser._active_answers(choices)
        report["inherent_effects"] = self._rendered_effects(package)
        # A grant can cover a use even when the author skipped its question.
        # Keep these evaluations out of user intent and question activation.
        extra = _additional_permissions(report["inherent_effects"], choices)
        report["additional_permissions"] = [
            {**cell, "rendered_permission": "permit", "effect_ids": extra[cell["attribute_id"]]}
            for cell in profile["cells"] if cell["attribute_id"] in extra]
        require_generation(len(report["additional_permissions"]) == len(extra),
               "rendered permission lacks a comparison attribute")
        # An edition may impose conditions the author never asked about.
        # Keep the whole cell (including conflicting or unresolved siblings).
        # No answer, omission, or conclusion about draft wording follows.
        report["other_edition_terms"] = []
        report["other_edition_observations"] = []
        if rendered:
            for cell in profile["cells"]:
                key = cell["attribute_id"]
                if key in choices or key in extra:
                    continue
                substantive = any(fact["state"] in {"permit", "require", "prohibit", "conditional"}
                                  for fact in cell["facts"])
                bucket = "other_edition_terms" if substantive else "other_edition_observations"
                entry = {**cell, "comparison": "unassessed_draft_effect"}
                matches = draft_wording_locations(report["draft_evidence"], self.library.clauses, key)
                if matches:
                    entry["draft_wording_matches"] = matches
                report[bucket].append(entry)
        for row in [*report["decisions"], *report["additional_permissions"]]:
            key = row["attribute_id"]
            answer = (choices[key] if key in choices else
                      SelectionAnswer(key, row["rendered_permission"], "mandatory", direction="grant"))
            state = answer.state
            evaluation = evaluate_answer(candidate, answer, include_evidence=False)
            row["comparison"] = evaluation["outcome"]
            row["explanation"] = evaluation["reason"]
            # Retain the general label comparison for discovery. Evaluate
            # the exact draft separately, without confirming any prerequisites.
            context = report["draft_context"]
            # Generation context accepts free text, unlike the exact scope
            # choices in Choose. Unequal labels need not be disjoint.
            unmatched = _unmatched_draft_dimensions(candidate.facts.get(key, ()), context)
            row["unmatched_draft_dimensions"] = unmatched
            if unmatched:
                scoped = {"outcome": "unknown",
                          "reason": "Check the recorded scope against the draft for "
                                    + ", ".join(unmatched) + ". Different labels may overlap."}
            else:
                scoped = (evaluate_answer(candidate, replace(answer, context=context), include_evidence=False)
                          if context else evaluation)
            row["draft_scope_comparison"] = scoped["outcome"]
            row["draft_scope_explanation"] = scoped["reason"]
            # Keep Choose's warnings tied to the evaluation that produced them.
            # A general conflict warning cannot establish overlap in draft scope.
            for flag in ("possible_conflict", "grant_evidence_gap", "restriction_evidence_gap"):
                if flag in evaluation:
                    row[flag] = evaluation[flag]
                if flag in scoped:
                    row["draft_scope_" + flag] = scoped[flag]
            # Start from the requested decision alone. This answers a
            # separate question about the existing license, never a
            # translation or confirmation of free-form draft scope.
            row["edition_scope_previews"] = []
            row["edition_conditional_terms"] = []
            if scoped["outcome"] in {"unknown", "conditional"}:
                row["edition_scope_previews"] = [
                    option for option in chooser._scope_previews(candidate, answer)
                    if option["details"] != context]
                if key in active and not row["draft_parameters"]:
                    for option in chooser._conditional_revisions(candidate, answer, active, answers=choices):
                        action = option["action"]
                        row["edition_conditional_terms"].append({
                            "claim": option["claim"], "direction": answer.direction,
                            "conditions": action["conditions"], "context": action["context"]})
            row["rendered_clauses"] = expressions.get((key, state), [])
        if selection is not None:
            self._selection_snapshot(selection)
            # Evaluate the existing edition independently of the draft. Keep
            # requests even when the draft has no corresponding decision.
            report["choose_evaluations"] = [
                {"answer": answer.to_dict(), **evaluate_answer(candidate, answer)}
                for answer in selection._active_answers().values()
                if answer.state != "no_preference"]
        self._require_current_package(package)
        return report
