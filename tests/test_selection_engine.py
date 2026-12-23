"""Synthetic qualification scenarios for adaptive selection.

No fixture in this module represents a claim about an actual license.
"""

import json
import random
import time
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from tools.licensing_framework import (
    AttributeDefinition, KnowledgeSnapshot, load_attribute_bindings, load_category_prompts, load_definitions,
)
from tools.records import DataError, encode
from tools.licensing_cli import _format_selection, _read_condition_choice
from tools.selection_engine import SelectionSession


def definition(identifier, *, complexity=1, options=None, activate_when=None, direction=None):
    return AttributeDefinition(
        id=identifier, category="synthetic", question=f"What about {identifier}?",
        complexity=complexity,
        options=tuple(options or ("permit", "prohibit", "conditional", "no_preference")),
        activate_when=activate_when or {},
        direction=direction,
    )


def fixture():
    definitions = (
        definition("commercial_use"),
        definition("notice", complexity=2,
                   options=("require", "explicit_absence", "no_preference")),
        definition("revenue_threshold", complexity=4,
                   activate_when={"commercial_use": ("conditional",)}),
    )
    candidates = (
        {"id": "a", "name": "A", "edition": "1", "facts": {
            "commercial_use": "permit", "notice": "require"}},
        {"id": "b", "name": "B", "edition": "2", "facts": {
            "commercial_use": "prohibit", "notice": "explicit_absence"}},
        {"id": "c", "name": "C", "edition": "3", "facts": {
            "commercial_use": {"state": "conditional", "conditions": ["below threshold"]},
            "notice": "require", "revenue_threshold": "conditional"}},
        {"id": "d", "name": "D", "edition": "4", "facts": {
            "notice": "explicit_absence"}},
        {"id": "x", "name": "Exception", "kind": "exception", "facts": {
            "commercial_use": "permit"}},
        {"id": "h", "name": "Historical", "state": "historical", "facts": {
            "commercial_use": "permit"}},
    )
    return KnowledgeSnapshot.from_fixture(definitions, candidates)


class FrameworkTests(unittest.TestCase):
    def test_version_election_needs_the_matching_edition_and_support_and_never_scores(self):
        from tools.licensing_cli import _pair_summary
        identifier = uuid4().hex
        identity = dict(edition="1", authority="fixture", revision="sha256:" + "a" * 64)
        entity = dict(id=identifier, name="Example", kind="license", state="active",
                      identity_scope=identity, crosswalks=[{"origin": "spdx", "key": "Example-1.0-only"}])
        ref = dict(kind="claim", id="election", revision=1)
        scope = dict(**identity, activity="select-version", material="covered-work")
        claim = dict(**ref, category="normative", modality="conditional",
                     predicate="permission", value="version-election",
                     subject="e-" + identifier, polarity="affirmative", scope=scope,
                     statement="Later editions are available under the stated notice.",
                     conditions=["Only with an express option."], limitations=["Check project notices."])
        edge = dict(claim=ref, relation="support", basis=dict(kind="source", id="s", revision=1),
                    citation=dict(locator="Section 1", modality="conditional"))
        export = dict(entities=[entity], claims=[dict(claim=claim, dependencies=[edge])],
                      release=dict(repository="software-commons/license-index", synthetic=False,
                                   outcome="structure-and-recorded-review-qualified",
                                   release="fixture", source_commit="a" * 40))
        def load():
            return KnowledgeSnapshot.from_qualified_export(export, (definition("use_software"),))

        snapshot = load()
        session = SelectionSession(snapshot)
        pair = session.compare_profiles(identifier, identifier)
        pair["left"]["compared_as"] = "Example-1.0-only"
        self.assertIn("a different notice", _pair_summary(pair))
        self.assertEqual(pair["classifications"], {"insufficient_evidence": 1})
        self.assertEqual(_pair_summary(pair).count(claim["statement"]), 1)
        self.assertEqual(pair["left"]["version_elections"][0]["sources"][0]["basis"], edge["basis"])
        self.assertNotIn("version_elections", snapshot.to_dict()["candidates"][0])
        self.assertFalse(snapshot.candidates[0].facts)
        from tools.licensing_cli import _identified_pair, _format_profile_comparison
        election = _identified_pair(session, ["Example-1.0-only", identifier], attribute="version-election")
        self.assertEqual(election["focused_context"], "version-election")
        self.assertEqual(pair["version_comparisons"], election["context_comparisons"])
        self.assertEqual(pair["knowledge_qualification"], "archive-observation")
        self.assertEqual(pair["version_comparisons"][0]["classification"], "unresolved")
        from tools.benchmark_compare import check_population
        from tools.licensing_cli import _legal_topics
        other = uuid4().hex
        export["entities"].append(dict(entity, id=other, name="Other", crosswalks=[]))
        try:
            population = load()
        finally:
            export["entities"].pop()
        separate = SelectionSession(population)
        before = separate.result()
        mixed = separate.compare_profiles(identifier, other)
        reverse = separate.compare_profiles(other, identifier)
        self.assertEqual(mixed["version_comparisons"], [
            dict(topic="version-election", classification="insufficient_evidence", left=[ref], right=[])])
        self.assertEqual(reverse["version_comparisons"], [
            dict(topic="version-election", classification="insufficient_evidence", left=[], right=[ref])])
        self.assertEqual(mixed["version_comparisons"], separate.compare_profiles(
            identifier, other, attribute_id="version-election")["context_comparisons"])
        self.assertIn("Only one edition has version findings here. The other remains unresolved.", _pair_summary(mixed))
        self.assertEqual(before, separate.result())
        self.assertEqual(check_population(population)["pairs"], 1)
        mixed["version_election_legal"] = {s: dict(passages=[], excerpt_status="no_reference")
                                           for s in ("left", "right")}
        topic, = _legal_topics(mixed, rows="version_comparisons", field="version_elections",
                               legal="version_election_legal")
        self.assertEqual(topic["legal"]["right"]["excerpt_status"], "unassessed")
        self.assertTrue(topic["legal"]["left"]["references"])
        self.assertEqual(election["left"]["version_elections"], pair["left"]["version_elections"])
        self.assertIn("does not override", _pair_summary(election))
        self.assertNotIn("context_terms", election["left"])
        physical = "physical-object-code-source-option"
        original = dict(claim)
        for value in (physical, "section-6a-" + physical):
            claim.update(value=value, predicate="source-disclosure", modality="required",
                         statement="If you choose this option, supply source on physical media.",
                         scope=dict(scope, activity="convey-physical-object-code", material="covered-object-code"))
            delivery = load()
            self.assertFalse(delivery.candidates[0].facts)
            term, = delivery.candidates[0].context_terms
            self.assertEqual(term["topic"], physical)
            self.assertEqual(term["statement"], claim["statement"])
            self.assertEqual(term["claim"], ref)
            self.assertEqual(term["sources"][0]["citation"]["locator"], "Section 1")
            claim.update(scope=scope)
            self.assertFalse(load().candidates[0].context_terms)
        claim.update(original)
        for topic in ("source-contents", "written-source-offer", "forward-source-offer",
                      "source-format", "installation-information", "noncompliance-reinstatement",
                      "peer-source-directions", "technological-measures", "acceptance-and-sublicensing",
                      "copy-fees-and-recipients", "modified-interface-notices", "running-and-contractors",
                      "verbatim-copy-notices", "whole-work-and-aggregation", "geographical-distribution-limit",
                      "brand-rights", "support-responsibility", "secondary-and-later-versions",
                      "legal-impediments", "litigation-forum", "license-document",
                      "notice-content", "derivative-boundary", "promotional-names",
                      "reuse-and-sale", "patent-arrangement-scope", "supplementary-terms", "library-version-choice",
                      "combined-work-terms", "library-relinking", "library-header-material",
                      "library-input-dependency", "side-by-side-libraries"):
            with self.subTest(topic=topic):
                predicate = {"geographical-distribution-limit": "permission",
                             "notice-content": "notice-obligation"}.get(topic, "condition")
                claim.update(value=topic, predicate=predicate, statement="Applies to the stated route.")
                delivery = load()
                self.assertEqual(delivery.to_dict(), snapshot.to_dict())
                self.assertFalse(delivery.candidates[0].facts)
                view = _identified_pair(SelectionSession(delivery), [identifier, identifier], attribute=topic)
                self.assertEqual(view["focused_context"], topic)
                self.assertIn(claim["statement"], _pair_summary(view))
                claim.update(predicate="explicit-absence", statement="No express provision found.")
                missing = load()
                if topic in {"source-format", "installation-information", "noncompliance-reinstatement",
                             "peer-source-directions", "technological-measures", "running-and-contractors",
                             "brand-rights", "support-responsibility", "secondary-and-later-versions",
                             "legal-impediments", "litigation-forum", "license-document",
                             "notice-content", "derivative-boundary", "promotional-names",
                             "geographical-distribution-limit", "patent-arrangement-scope", "supplementary-terms",
                             "combined-work-terms", "library-relinking", "library-header-material",
                             "library-input-dependency", "side-by-side-libraries"}:
                    view = _identified_pair(SelectionSession(missing), [identifier, identifier], attribute=topic)
                    self.assertEqual(view["context_comparisons"][0]["classification"], "unresolved")
                    self.assertIn("[no express provision in scope]", _pair_summary(view))
                    self.assertNotIn("[conditional]", _pair_summary(view))
                else:
                    self.assertFalse(missing.candidates[0].context_terms)
        offer = "offer-modified-version-corresponding-source-to-interacting-remote-users"
        claim.update(predicate="source-disclosure", value=offer, modality="required",
                     statement="Offer source to remote users.")
        network = load()
        self.assertEqual(network.to_dict(), snapshot.to_dict())
        view = _identified_pair(SelectionSession(network), [identifier, identifier], attribute=offer)
        self.assertIn(claim["statement"], _pair_summary(view))
        claim.update(modality="conditional")
        self.assertFalse(load().candidates[0].context_terms)
        claim.update(predicate="condition", value="designated-place-source-access",
                     statement="Offer source at the designated place.")
        context = load()
        candidate = context.candidates[0]
        self.assertFalse(candidate.facts)
        self.assertFalse(candidate.version_elections)
        self.assertNotIn("context_terms", candidate.to_dict())
        comparison = SelectionSession(context).compare_profiles(identifier, identifier)
        from functools import lru_cache
        scoped_session = SelectionSession(context)
        scoped_session.inspect_profile = lru_cache(maxsize=1)(scoped_session.inspect_profile)
        focused = _identified_pair(scoped_session, ["Example-1.0-only", identifier], attribute=claim["value"])
        self.assertEqual(focused["focused_context"], claim["value"])
        self.assertFalse(focused["rows"])
        self.assertEqual(focused["context_comparisons"], comparison["context_comparisons"])
        self.assertEqual(_pair_summary(focused).count(claim["statement"]), 1)
        self.assertIn("Section 1", _format_profile_comparison(focused, detailed=True))
        self.assertIn("comparison unresolved", _pair_summary(focused))
        with self.assertRaisesRegex(DataError, "unknown comparison attribute"):
            scoped_session.compare_profiles(identifier, identifier, attribute_id="missing-activity")
        self.assertEqual(scoped_session.compare_profiles(identifier, identifier), comparison)
        self.assertEqual(comparison["left"]["context_terms"][0]["topic"], claim["value"])
        self.assertNotIn(claim["statement"], _pair_summary(comparison, detailed=True))
        comparison["same_edition"] = False
        comparison["right"].pop("context_terms")
        from tools.selection_engine import _context_comparisons
        def recompute():
            comparison["context_comparisons"] = _context_comparisons(comparison["left"], comparison["right"])
            return comparison["context_comparisons"][0]["classification"]

        self.assertEqual(recompute(), "insufficient_evidence")
        self.assertIn(claim["statement"], _pair_summary(comparison, detailed=True))
        self.assertIn("Unresolved or missing findings (1 attribute, 1 activity topic)", _pair_summary(comparison))
        self.assertNotIn(claim["statement"], _pair_summary(comparison))
        from tools.licensing_cli import _download_context
        self.assertFalse(_download_context(comparison))
        term = comparison["left"]["context_terms"][0]
        comparison["right"]["context_terms"] = [dict(term)]
        self.assertFalse(_download_context(comparison))
        comparison["right"]["context_terms"][0]["statement"] = "Other delivery option."
        rendered = "\n".join(_download_context(comparison))
        self.assertIn("Other delivery option.", rendered)
        self.assertIn(term["statement"], rendered)
        self.assertIn("--detailed", rendered)
        from tools.licensing_cli import _related_context_lines
        claim.update(value="offer-modified-version-corresponding-source-to-interacting-remote-users",
                     predicate="source-disclosure", modality="required",
                     statement="Make this version available to remote users.")
        edge["citation"]["modality"] = "required"
        hosted = load()
        self.assertEqual(hosted.to_dict(), context.to_dict())
        self.assertFalse(hosted.candidates[0].facts)
        comparison["left"] = SelectionSession(hosted).inspect_profile(identifier)
        comparison["right"].pop("context_terms")
        self.assertEqual(recompute(), "insufficient_evidence")
        self.assertIn(claim["statement"], _related_context_lines(comparison, "left", "network_source_offer")[0])
        self.assertFalse(_related_context_lines(comparison, "right", "network_source_offer"))
        self.assertFalse(_related_context_lines(comparison, "left", "mark_changes"))
        claim.update(modality="conditional")
        edge["citation"]["modality"] = "conditional"
        self.assertFalse(load().candidates[0].context_terms)
        claim.update(value="organizational-scope", predicate="explicit-absence",
                     statement="No express affiliate definition.")
        missing = SelectionSession(load()).compare_profiles(identifier, identifier)
        self.assertEqual(missing["context_comparisons"][0]["classification"], "unresolved")
        comparison["left"] = missing["left"]
        claim.update(predicate="condition", statement="Includes controlling affiliates.")
        comparison["right"] = SelectionSession(load()).compare_profiles(identifier, identifier)["right"]
        self.assertEqual(recompute(), "textual_treatment")
        self.assertIn("Which affiliates", _pair_summary(comparison))
        self.assertIn("No express affiliate definition.", _pair_summary(comparison))
        self.assertIn("Includes controlling affiliates.", _pair_summary(comparison))
        self.assertEqual(_context_comparisons(comparison["right"], comparison["left"])[0]["classification"],
                         "textual_treatment")
        claim.update(predicate="permission")
        self.assertFalse(load().candidates[0].context_terms)
        claim.update(value="patent-litigation-termination", predicate="explicit-absence",
                     statement="No express filing trigger.")
        comparison["left"] = SelectionSession(load()).inspect_profile(identifier)
        claim.update(predicate="condition", statement="Filing triggers termination.",
                     limitations=["Existing end-user licenses may survive."])
        comparison["right"] = SelectionSession(load()).inspect_profile(identifier)
        self.assertEqual(recompute(), "textual_treatment")
        summary = _pair_summary(comparison)
        for phrase in ("Before filing", "No express filing", "Filing triggers", "end-user", "omission"):
            self.assertIn(phrase, summary)
        claim.update(value="notice-additions", predicate="explicit-absence")
        self.assertFalse(load().candidates[0].context_terms)
        claim.update(predicate="permission", statement="An attribution may be added.")
        comparison["right"] = SelectionSession(load()).inspect_profile(identifier)
        self.assertEqual(recompute(), "insufficient_evidence")
        self.assertIn("end-user", " ".join(_related_context_lines(
            comparison, "right", "provide_license_text_with_copies")))
        for topic, predicate in (("default-warranty", "warranty-disclaimer"),
                                 ("damages-coverage", "liability-limitation"),
                                 ("patent-acts", "patent-grant"),
                                 ("notice-content", "notice-obligation"),
                                 ("contributor-identity", "condition")):
            claim.update(value=topic, predicate=predicate)
            selected = load().candidates[0]
            self.assertEqual(selected.context_terms[0]["topic"], topic)
            self.assertFalse(selected.facts)
            claim.update(predicate="permission")
            self.assertFalse(load().candidates[0].context_terms)
        claim.update(value="proxy-version-acceptance")
        self.assertTrue(load().candidates[0].version_elections)
        scope["revision"] = "sha256:" + "b" * 64
        self.assertFalse(load().candidates[0].version_elections)
        scope.update(identity)
        edge["claim"] = dict(ref, revision=2)
        with self.assertRaisesRegex(DataError, "exact owner"):
            load()

    def test_documentary_choice_never_adds_a_term_or_removes_an_edition(self):
        from tools.licensing_cli import _candidate_lines
        identifier = uuid4().hex
        digest = "sha256:" + "a" * 64
        identity = dict(edition="1", authority="fixture", revision=digest)
        entity = dict(id=identifier, name="Invitation", kind="license", state="active",
                      identity_scope=identity, crosswalks=[])
        ref = dict(kind="claim", id="procedure", revision=1)
        scope = {**identity, "source-revision": digest, "provenance": digest,
                 "activity": "select-license-for-application"}
        claim = dict(**ref, category="documented", modality="descriptive",
                     predicate="application-procedure", value="recipient-choice-of-other-license",
                     subject="e-" + identifier, polarity="affirmative", scope=scope,
                     statement="Choose another instrument.", conditions=["This edition only."],
                     limitations=["No default inferred."])
        edge = dict(claim=ref, relation="support", basis=dict(kind="source", id="s", revision=1),
                    citation=dict(locator="Section 1", modality="descriptive"))
        export = dict(entities=[entity], claims=[dict(claim=claim, dependencies=[edge])],
                      release=dict(repository="software-commons/license-index", synthetic=False,
                                   outcome="structure-and-recorded-review-qualified",
                                   release="fixture", source_commit="a" * 40))

        def load():
            return KnowledgeSnapshot.from_qualified_export(export, (definition("use_software"),))

        snapshot = load()
        session = SelectionSession(snapshot)
        self.assertFalse(snapshot.candidates[0].facts)
        report = session.browse_candidates()
        self.assertEqual(report["candidate_count"], 1)
        self.assertIn("Choose another instrument.", "\n".join(_candidate_lines(report)))
        self.assertEqual(session.inspect_profile(identifier)["choice_notice"]["source"], edge["basis"])
        from tools.licensing_cli import _format_selection
        from dataclasses import replace
        other = replace(snapshot.candidates[0], id=uuid4().hex, name="Alternative", choice_notice=None)
        tied = SelectionSession(replace(snapshot, candidates=(*snapshot.candidates, other)))
        tied.answer("use_software", "permit", strength="mandatory")
        result = tied.result()
        self.assertEqual(result["top_evidence_tie_count"], 2)
        self.assertIsNone(result["recommended"])
        rendered = _format_selection(result)
        self.assertEqual(rendered.count("Choose another instrument."), 1)
        self.assertIn("No default inferred.", rendered)
        self.assertIn("procedure r1", rendered)
        from tools.licensing_cli import _format_assessment
        self.assertEqual([row["id"] for row in result["decision_gap_candidates"]],
                         sorted([identifier, other.id]))
        self.assertEqual(result["knowledge_qualification"], "archive-observation")
        self.assertIn("choose --profile " + identifier, rendered)
        assessment = _format_assessment(tied.assess_candidate(identifier))
        self.assertIn("No decision-supporting findings", assessment)
        self.assertIn("Choose another instrument.", assessment)
        self.assertIn("procedure r1", assessment)
        self.assertNotIn("Choose another instrument.", _format_assessment(tied.assess_candidate(other.id)))
        self.assertEqual(KnowledgeSnapshot.from_dict(snapshot.to_dict(), verified_manifest=True)
                         .to_dict(), snapshot.to_dict())
        scope["edition"] = "2"
        self.assertNotIn("choice_notice", load().candidates[0].to_dict())
        scope["edition"] = "1"
        edge["relation"] = "challenge"
        with self.assertRaisesRegex(DataError, "invalid documentary"):
            load()

    def test_activation_chain_has_reported_depth_limit_before_recursion(self):
        definitions = tuple(definition(
            f"q{index}", activate_when=(
                {f"q{index - 1}": ("permit",)} if index else {}))
            for index in range(65))
        with self.assertRaisesRegex(DataError, "supported depth 64"):
            load_definitions(encode({
                "version": "1.0.0",
                "attributes": [item.to_dict() for item in definitions]}))
        with self.assertRaisesRegex(DataError, "supported depth 64"):
            KnowledgeSnapshot.from_fixture(definitions, [])

    def test_shared_ancestors_do_not_multiply_question_search(self):
        definitions = []
        for level in range(32):
            parents = ({f"layer{level - 1}{side}": ("permit",)
                        for side in ("a", "b")} if level else {})
            for side in ("a", "b"):
                definitions.append(definition(
                    f"layer{level}{side}", activate_when=parents))
        snapshot = KnowledgeSnapshot.from_fixture(tuple(definitions), [
            {"id": "a", "name": "A", "facts": {"layer31a": "permit"}},
            {"id": "b", "name": "B", "facts": {"layer31a": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        started = time.monotonic()
        question = session.next_question()
        self.assertIn(question["id"], {"layer0a", "layer0b"})
        self.assertLess(time.monotonic() - started, 15)

    def test_offline_condition_menu_labels_archive_observations_on_revision(self):
        from types import SimpleNamespace
        session = SimpleNamespace(
            snapshot=SimpleNamespace(qualification="archive-observation"),
            condition_set_details=lambda _attribute: (
                {"conditions": ("retain notice",), "scopes": ()},))
        with patch("tools.licensing_cli._print_line") as printed, patch(
                "tools.licensing_cli._read_line", return_value=""):
            self.assertEqual(_read_condition_choice(
                session, "use", prior=("older choice",)), ("older choice",))
        self.assertIn("Unverified archived condition sets for this question:",
                      [call.args[0] for call in printed.call_args_list])

    def test_progress_and_result_disclose_question_vocabulary_status(self):
        snapshot = KnowledgeSnapshot("fixture", (definition("use"),), (),
                                     "synthetic", "a" * 40,
                                     "unqualified-working-tree")
        session = SelectionSession(snapshot)
        for record in (session.progress(), session.result()):
            self.assertEqual(record["question_vocabulary_qualification"],
                             "unqualified-working-tree")

    def test_archive_cannot_claim_selected_question_wording(self):
        snapshot = KnowledgeSnapshot("archive", (definition("use_software"),), (),
                                     "archive-observation", "a" * 40, "selected-sces")
        with self.assertRaisesRegex(DataError, "question wording"):
            SelectionSession(snapshot)

    def test_each_fact_retains_its_own_applicability_outcome(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use_software"),
                                                   definition("commercial_use")), (
            {"id": "a", "name": "Synthetic A", "facts": {
                "use_software": [
                    {"state": "permit", "scope": {"material": "software"},
                     "statement": "Software grant"},
                    {"state": "permit", "scope": {"material": "documentation"},
                     "statement": "Documentation grant"},
                ],
                "commercial_use": {"state": "permit", "statement": "Commercial fixture term",
                                   "scope": {"activity": "hosted-use"},
                                   "applicability": {"activity": "hosted-use"}}}},
        ))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory",
                       context={"material": "software"})
        evaluation = session.result()["recommended"]["evaluations"]["use_software"]
        self.assertEqual(evaluation["outcome"], "supported")
        self.assertEqual([item["evaluation_outcome"] for item in evaluation["evidence"]],
                         ["supported", "inapplicable"])
        displayed = _format_selection(session.result())
        self.assertIn("[supported]: Software grant", displayed)
        self.assertIn("[inapplicable]: Documentation grant", displayed)
        self.assertIn('Scope: {"material": "documentation"}', displayed)
        self.assertIn("Synthetic fixture", displayed)
        self.assertIn("Other synthetic fixture term, commercial_use", displayed)
        self.assertIn("Commercial fixture term", displayed)
        other_term = displayed.split("Other synthetic fixture term, commercial_use", 1)[1]
        self.assertIn('Scope: {"activity": "hosted-use"}', other_term)
        self.assertIn('Applicability: {"activity": "hosted-use"}', other_term)
        self.assertNotIn("Selected SCES", displayed)

    def test_caller_supplied_export_cannot_claim_selected_status(self):
        identifier = uuid4().hex
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False,
                              "outcome": "structure-and-recorded-review-qualified",
                              "release": "fixture", "source_commit": "a" * 40},
                  "entities": [{"id": identifier, "name": "Synthetic", "kind": "license",
                                "state": "active", "identity_scope": {}, "crosswalks": []}],
                  "claims": []}
        snapshot = KnowledgeSnapshot.from_qualified_export(
            export, (definition("use"),), validated=True)
        self.assertEqual(snapshot.qualification, "archive-observation")
        self.assertFalse(getattr(snapshot, "_validated_export", False))
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.result()["status"], "unverified_archive")

    def test_tagged_selected_claim_with_unknown_question_fails_closed(self):
        identifier = uuid4().hex
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False,
                              "outcome": "structure-and-recorded-review-qualified",
                              "release": "fixture", "source_commit": "a" * 40},
                  "entities": [{"id": identifier, "name": "Synthetic", "kind": "license",
                                "state": "active", "identity_scope": {}, "crosswalks": []}],
                  "claims": [{"id": "tagged-typo", "revision": 1,
                              "subject": "e-" + identifier, "predicate": "permission",
                              "category": "normative", "polarity": "affirmative",
                              "modality": "permitted",
                              "scope": {"licensing-attribute": "misspelled_use"}}]}
        with self.assertRaisesRegex(DataError, "unknown selected licensing attribute"):
            KnowledgeSnapshot._from_pinned_export(export, (definition("use"),))

    def test_direct_qualified_scope_cannot_be_generalized_to_software(self):
        identifier = uuid4().hex
        claim = {"id": "document-only", "revision": 1, "predicate": "permission",
                 "category": "normative", "polarity": "affirmative", "modality": "permitted",
                 "subject": "e-" + identifier,
                 "scope": {"licensing-attribute": "use_software",
                           "material": "documentation"},
                 "value": json.dumps({"schema": "software-commons/license-attribute-v1",
                                      "state": "permit", "conditions": [],
                                      "applicability": {}}),
                 "statement": "Synthetic document-only grant.",
                 "conditions": [], "limitations": []}
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False, "outcome": "structure-and-recorded-review-qualified", "release": "fixture",
                              "source_commit": "a" * 40},
                  "entities": [{"id": identifier, "name": "Synthetic",
                                "kind": "license", "state": "active",
                                "identity_scope": {}, "crosswalks": []}],
                  "claims": [{"claim": claim, "dependencies": []}]}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        self.assertIsNone(session.result()["recommended"])
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"],
                         "conditional")
        session.revise("use_software", "permit", strength="mandatory",
                       context={"material": "software"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"],
                         "inapplicable")
        session.revise("use_software", "permit", strength="mandatory",
                       context={"material": "documentation"})
        self.assertTrue(session.result()["unique"])

    def test_index_lifecycle_is_bound_to_identity_and_not_a_developer_choice(self):
        field = "index-lifecycle-decision"
        identity = {"authority": "exact-source-representation", "edition": "one",
                    "revision": "sha256:" + "a" * 64, field: "documentary-cohort"}
        entity = dict(id=uuid4().hex, kind="license", state="active", name="Example",
                      identity_scope=identity, crosswalks=[])
        term = dict(schema="software-commons/license-attribute-v1", state="permit", applicability={})
        claim = dict(id="grant", revision=1, subject="e-" + entity["id"], predicate="permission",
                     category="normative", polarity="affirmative", modality="permitted",
                     scope={**identity, "licensing-attribute": "use_software", "activity": "run"},
                     statement="May run the software.", conditions=[], limitations=[])
        export = dict(entities=[entity], claims=[dict(claim=claim, dependencies=[])],
                      release=dict(repository="software-commons/license-index", synthetic=False,
                                   outcome="structure-and-recorded-review-qualified",
                                   release="fixture", source_commit="a" * 40))
        def load():
            claim["value"] = json.dumps(term)
            return KnowledgeSnapshot._from_pinned_export(export, (definition("use_software"),))
        snapshot = load()
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        self.assertEqual(session._context_values("use_software"), {"activity": {"run"}})
        session.revise("use_software", "permit", strength="mandatory", context={"activity": "run"})
        row = session.inspect_candidates()[0]["evaluations"]["use_software"]
        self.assertEqual(row["outcome"], "supported")
        self.assertEqual(row["evidence"][0]["scope"][field], identity[field])
        saved = session.checkpoint()
        saved["applicability_skips"] = [{"attribute_id": "use_software", "dimension": field}]
        self.assertEqual(SelectionSession.from_checkpoint(snapshot, saved).checkpoint(), saved)
        session.revise("use_software", "permit", context={"activity": "run"},
                       context_actions={field: [identity[field]]})
        restored = SelectionSession.from_checkpoint(snapshot, session.checkpoint())
        self.assertEqual(restored.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"],
                         "inapplicable")
        session.revise("use_software", "permit", context={"activity": "run", field: "another"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"],
                         "inapplicable")
        term["applicability"][field] = identity[field]
        explicit = SelectionSession(load())
        explicit.answer("use_software", "permit")
        self.assertIn(field, explicit._context_values("use_software"))
        term["applicability"][field] = "contradictory-cohort"
        with self.assertRaisesRegex(DataError, "normalized applicability conflicts"):
            load()
        term["applicability"].clear()
        identity[field] = "different-cohort"
        self.assertFalse(load().candidates[0].facts)
        del identity[field]
        self.assertFalse(load().candidates[0].facts)
        for invalid in (None, "", "   ", True, 1):
            with self.subTest(invalid=invalid):
                claim["scope"][field] = identity[field] = invalid
                self.assertFalse(load().candidates[0].facts)

    def test_qualified_projection_rejects_claim_for_different_entity_edition(self):
        identifier = uuid4().hex
        claim = {"id": "wrong-edition", "revision": 1, "predicate": "permission",
                 "category": "normative", "polarity": "affirmative", "modality": "permitted",
                 "subject": "e-" + identifier,
                 "scope": {"licensing-attribute": "use_software", "edition": "edition-a",
                           "authority": "publisher-a"},
                 "value": json.dumps({"schema": "software-commons/license-attribute-v1",
                                      "state": "permit", "conditions": [],
                                      "applicability": {}}),
                 "statement": "Synthetic edition-specific grant.",
                 "conditions": [], "limitations": []}
        entity = {"id": identifier, "name": "Synthetic", "kind": "license",
                  "state": "active", "identity_scope": {
                      "edition": "edition-b", "authority": "publisher-a"},
                  "crosswalks": []}
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False,
                              "outcome": "structure-and-recorded-review-qualified",
                              "release": "fixture", "source_commit": "a" * 40},
                  "entities": [entity], "claims": [{"claim": claim, "dependencies": []}]}
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),)).candidates[0].facts)
        entity["identity_scope"]["edition"] = "edition-a"
        entity["identity_scope"]["authority"] = "publisher-b"
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),)).candidates[0].facts)
        entity["identity_scope"] = {"authority": "publisher-a"}
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),)).candidates[0].facts)
        entity["identity_scope"] = {"edition": "edition-a"}
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),)).candidates[0].facts)
        claim["scope"]["revision"] = "a" * 64
        entity["identity_scope"] = {"edition": "edition-a", "authority": "publisher-a",
                                    "revision": "b" * 64}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        self.assertFalse(snapshot.candidates[0].facts)
        entity["identity_scope"].pop("revision")
        missing_canonical = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        self.assertFalse(missing_canonical.candidates[0].facts)
        entity["identity_scope"]["revision"] = "b" * 64
        claim["scope"]["provenance"] = "b" * 64
        # Two explicit digests on one selected claim must agree. The bare
        # revision for A cannot be rescued by provenance for canonical B.
        conflicting = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        self.assertFalse(conflicting.candidates[0].facts)
        claim["scope"]["revision"] = "dated-publisher-edition"
        bridged = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        self.assertEqual(bridged.candidates[0].facts["use_software"][0].state, "permit")
        claim["scope"].pop("provenance")
        entity["identity_scope"]["revision"] = "a" * 64
        self.assertEqual(KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),)).candidates[0].id, identifier)
        entity["identity_scope"]["revision"] = "epl-20"
        claim["scope"]["revision"] = "epl-20"
        claim["scope"]["provenance"] = "sha256:" + "c" * 64
        token_bound = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        self.assertEqual(token_bound.candidates[0].facts["use_software"][0].state,
                         "permit")
        claim["scope"]["revision"] = "epl-10"
        claim["scope"]["provenance"] = "epl-20"
        wrong_token = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        self.assertFalse(wrong_token.candidates[0].facts)
        claim["scope"].pop("revision")
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),)).candidates[0].facts)

    def test_historical_tagged_term_does_not_disable_active_selection(self):
        active_id, historical_id = uuid4().hex, uuid4().hex
        claim = {"id": "historical-grant", "revision": 1,
                 "predicate": "permission", "category": "normative",
                 "polarity": "affirmative", "modality": "permitted",
                 "subject": "e-" + historical_id,
                 "scope": {"licensing-attribute": "use_software"},
                 "value": json.dumps({"schema": "software-commons/license-attribute-v1",
                                      "state": "permit", "conditions": [],
                                      "applicability": {}}),
                 "statement": "Synthetic historical term."}
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False,
                              "outcome": "structure-and-recorded-review-qualified",
                              "release": "fixture", "source_commit": "a" * 40},
                  "entities": [
                      {"id": active_id, "name": "Active", "kind": "license",
                       "state": "active", "identity_scope": {}, "crosswalks": []},
                      {"id": historical_id, "name": "Historical", "kind": "license",
                       "state": "historical", "identity_scope": {}, "crosswalks": []}],
                  "claims": [{"claim": claim, "dependencies": []}]}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        self.assertEqual([item.id for item in snapshot.candidates], [active_id])
        self.assertFalse(snapshot.candidates[0].facts)

    def test_expression_scoped_claim_cannot_become_base_license_grant(self):
        identifier = uuid4().hex
        claim = {"id": "expression-grant", "revision": 1, "predicate": "permission",
                 "category": "normative", "polarity": "affirmative", "modality": "permitted",
                 "subject": "e-" + identifier,
                 "scope": {"licensing-attribute": "use_software",
                           "edition": "fixture-1", "authority": "fixture-publisher",
                           "expression": "Fixture-1 WITH Exception"},
                 "value": json.dumps({"schema": "software-commons/license-attribute-v1",
                                      "state": "permit", "conditions": [],
                                      "applicability": {}}),
                 "statement": "Synthetic exception-scoped grant.",
                 "conditions": [], "limitations": []}
        entity = {"id": identifier, "name": "Synthetic base license", "kind": "license",
                  "state": "active", "identity_scope": {
                      "edition": "fixture-1", "authority": "fixture-publisher"},
                  "crosswalks": [{"origin": "spdx", "key": "Fixture-1"}]}
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False,
                              "outcome": "structure-and-recorded-review-qualified",
                              "release": "fixture", "source_commit": "a" * 40},
                  "entities": [entity], "claims": [{"claim": claim, "dependencies": []}]}
        with self.assertRaisesRegex(DataError, "expression differs from canonical entity"):
            KnowledgeSnapshot._from_pinned_export(export, (definition("use_software"),))

        claim["scope"]["expression"] = "Fixture-1"
        snapshot = KnowledgeSnapshot._from_pinned_export(export, (definition("use_software"),))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        evaluation = session.inspect_candidates()[0]["evaluations"]["use_software"]
        self.assertEqual(evaluation["outcome"], "conditional")
        session.revise("use_software", "permit", strength="mandatory",
                       context={"expression": "Fixture-1 WITH Exception"})
        evaluation = session.inspect_candidates()[0]["evaluations"]["use_software"]
        self.assertEqual(evaluation["outcome"], "inapplicable")
        session.revise("use_software", "permit", strength="mandatory",
                       context={"expression": "Fixture-1"})
        evaluation = session.inspect_candidates()[0]["evaluations"]["use_software"]
        self.assertEqual(evaluation["outcome"], "supported")
        claim["scope"].pop("expression")
        claim["value"] = json.dumps({
            "schema": "software-commons/license-attribute-v1",
            "state": "permit", "conditions": [],
            "applicability": {"expression": "Fixture-1 WITH Exception"}})
        with self.assertRaisesRegex(DataError, "expression differs from canonical entity"):
            KnowledgeSnapshot._from_pinned_export(export, (definition("use_software"),))

    def test_exact_conditional_request_matches_conditioned_permission(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use_software"),), (
            {"id": "a", "name": "Synthetic A", "facts": {
                "use_software": {"state": "permit", "conditions": ["include notice"]}}},
            {"id": "b", "name": "Synthetic B", "facts": {"use_software": "prohibit"}},
        ))
        session = SelectionSession(snapshot)
        session.answer("use_software", "conditional", strength="mandatory",
                       conditions=["include notice"])
        self.assertEqual(session.result()["recommended"]["id"], "a")
        self.assertIn("does not verify a particular work",
                      session.result()["recommended"]["evaluations"]["use_software"]["reason"])

    def test_preference_gap_cannot_demote_a_supported_requirement_below_a_conditional_one(self):
        conditional = {"state": "permit", "conditions": ["When shared."]}
        rows = [{"id": "a", "name": "Preferred", "facts": {"use": conditional, "copy": "permit"}},
                {"id": "b", "name": "Required", "facts": {"use": "permit"}},
                {"id": "c", "name": "Missing", "facts": {"copy": "permit"}},
                {"id": "d", "name": "Excluded", "facts": {"use": "prohibit", "copy": "permit"}}]
        for order in (rows, rows[::-1]):
            snap = KnowledgeSnapshot.from_fixture((definition("use"), definition("copy")), order)
            session = SelectionSession(snap)
            session.answer("use", "permit", strength="mandatory")
            session.answer("copy", "permit", strength="preference")
            for s in (session, SelectionSession.from_checkpoint(snap, session.checkpoint())):
                result = s.result()
                self.assertEqual([r["id"] for r in result["best_supported"]], ["b", "a", "c"])
                self.assertEqual([r["id"] for r in s.leading_check_records()], ["b"])
                self.assertEqual(result["best_supported"][0]["tier"], "unresolved")
                self.assertIsNone(result["recommended"])
                self.assertEqual(result["ranking_comparisons"][0]["ranking_basis"], "mandatory_matches")
                self.assertIn("more supported mandatory requirements", _format_selection(result))
                self.assertEqual(s.remaining_ids(), {"a", "b", "c"})
            session.revise("copy", "permit", strength="mandatory")
            self.assertEqual([r["id"] for r in session.leading_check_records()], ["a"])

    def test_unresolved_preference_and_unresolved_requirement_do_not_tie(self):
        session = SelectionSession(KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy")), [
                {"id": "a", "name": "Missing grant", "facts": {"copy": "permit"}},
                {"id": "b", "name": "Scoped grant", "facts": {
                    "use": {"state": "permit", "conditions": ["Internal use only."]}}},
            ]))
        session.answer("use", "permit", strength="mandatory")
        session.answer("copy", "permit", strength="preference")
        result = session.result()
        self.assertIsNone(result["recommended"])
        self.assertEqual(result["top_evidence_tie_count"], 1)
        self.assertEqual(result["ranking_comparisons"][0]["ranking_basis"], "mandatory_evidence_gap")
        self.assertIn("evidence for every mandatory requirement", _format_selection(result))
        self.assertEqual([(r["id"], r["rank"], r["mandatory_evidence_gap"], r["tier"])
                          for r in session.browse_candidates()["candidates"]],
                         [("b", 1, False, "unresolved"), ("a", 2, True, "unresolved")])

    def test_choose_pair_explains_relative_support_even_below_tied_leaders(self):
        from tools.licensing_cli import _compare_remaining, _pair_summary
        session = SelectionSession(KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy")), [
                {"id": "a", "name": "Missing", "facts": {"copy": "permit"}},
                {"id": "b", "name": "Scoped", "facts": {
                    "use": {"state": "permit", "conditions": ["Internal only."]}}},
                *[{"id": k, "name": k, "facts": {"use": "permit", "copy": "permit"}}
                  for k in ("c", "d")]]))
        self.assertNotIn("answer_ranking", _compare_remaining(session, ["a", "b"]))
        session.answer("use", "permit", strength="mandatory")
        session.answer("copy", "permit", strength="preference")
        before = session.checkpoint()
        for ids, position in [(["a", "b"], "second"), (["b", "a"], "first")]:
            pair = _compare_remaining(session, ids)
            self.assertEqual(pair["answer_ranking"], {"ahead": "b", "ranking_basis": "mandatory_evidence_gap"})
            self.assertIn(f"the {position} edition ranks higher", _pair_summary(pair))
        tied = _compare_remaining(session, ["c", "d"])
        self.assertIsNone(tied["answer_ranking"]["ahead"])
        self.assertIn("rank equally", _pair_summary(tied))
        self.assertNotIn("answer_ranking", _compare_remaining(session, ["a", "b"], attribute="copy"))
        self.assertEqual(before, session.checkpoint())

    def test_supported_requirement_precedes_preference_within_same_evidence_tier(self):
        conditional = {"state": "permit", "conditions": ["When shared."]}
        rows = [{"id": "a", "name": "Preferred", "facts": {"use": conditional, "copy": "permit"}},
                {"id": "b", "name": "Required", "facts": {"use": "permit", "copy": conditional}}]
        for order in (rows, rows[::-1]):
            s = SelectionSession(KnowledgeSnapshot.from_fixture((definition("use"), definition("copy")), order))
            s.answer("use", "permit", strength="mandatory")
            s.answer("copy", "permit", strength="preference")
            result = s.result()
            self.assertEqual(result["candidate_count"], 2)
            self.assertIsNone(result["recommended"])
            self.assertEqual([row["id"] for row in s.leading_check_records()], ["b"])
            comparison, = result["ranking_comparisons"]
            self.assertEqual(comparison["ranking_basis"], "mandatory_matches")
            self.assertIn("more supported mandatory requirements", _format_selection(result))
            s.revise("copy", "permit", strength="mandatory")
            self.assertEqual(s.result()["top_evidence_tie_count"], 2)
            s.revise("use", "permit", strength="preference")
            self.assertEqual([row["id"] for row in s.leading_check_records()], ["a"])

    def test_conditional_leader_review_counts_scope_terms_and_opposition_per_edition(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        scoped = AttributeFact("prohibit", applicability={"material": "software"},
                               conditions=("on distribution",),
                               claim={"kind": "claim", "id": "scope-limit", "revision": 1},
                               projection={"source_predicate": "restriction"})
        other = AttributeFact("prohibit", applicability={"material": "documentation"})
        snapshot = KnowledgeSnapshot("fixture", (definition("share"),), (
            LicenseCandidate("a", "A", "1", (), {"share": (scoped, other)}),
            LicenseCandidate("b", "B", "1", (), {"share": (scoped,)}),
            LicenseCandidate("c", "C", "1", (), {})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer("share", "permit", strength="mandatory")
        before = session.checkpoint()
        result = session.result()
        self.assertEqual(result["conditional_review_counts"]["share"], {
            "missing_scope": {"material": 2}, "conditional_terms": 2, "possible_conflicts": 2})
        self.assertIn("material unspecified for 2", _format_selection(result))
        self.assertIn("possible conflicts for 2", _format_selection(result))
        self.assertEqual(session.checkpoint(), before)
        session.revise("share", "permit", strength="mandatory", context={"material": "software"})
        revised = session.result()
        self.assertEqual(revised["conditional_review_counts"]["share"]["missing_scope"], {})
        self.assertNotIn("material unspecified", _format_selection(revised))

    def test_conditional_review_survives_unknown_answers_on_different_topics(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        fact = AttributeFact("permit", applicability={"material": "software"},
                             conditions=("on distribution",))
        snapshot = KnowledgeSnapshot("fixture", (definition("share"), definition("copy")), (
            LicenseCandidate("a", "A", "1", (), {"share": (fact,)}),
            LicenseCandidate("b", "B", "1", (), {"copy": (fact,)})), "synthetic")
        session = SelectionSession(snapshot)
        for key in ("share", "copy"):
            session.answer(key, "permit", strength="mandatory")
        before = session.checkpoint()
        result = session.result()
        self.assertEqual(set(result["top_evidence_ids"]), {"a", "b"})
        self.assertNotIn("all_conditional_leaders", result)
        self.assertEqual(result["conditional_review_counts"], {
            key: {"missing_scope": {"material": 1}, "conditional_terms": 1, "possible_conflicts": 0}
            for key in ("share", "copy")})
        text = _format_selection(result)
        self.assertIn("copy, share — material unspecified for 1", text)
        self.assertNotIn("Every stated choice is conditional", text)
        self.assertEqual(before, session.checkpoint())

    def test_possible_opposition_orders_conditional_peers_without_certifying_a_match(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.licensing_cli import _candidate_lines, _format_assessments
        def candidate(key, state):
            fact = AttributeFact(state, conditions=("on distribution",),
                                 claim={"kind": "claim", "id": key, "revision": 1},
                                 projection={"source_predicate": (
                                     "permission" if state == "permit" else "restriction")})
            return LicenseCandidate(key, key, "1", (), {"share": (fact,)})
        snapshot = KnowledgeSnapshot("fixture", (definition("share"), definition("missing")), (
            candidate("a", "prohibit"), candidate("b", "permit"), candidate("c", "permit"),
            LicenseCandidate("d", "d", "1", (), {})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer("share", "permit", strength="mandatory")
        result = session.result()
        report = session.assess_candidates(["a", "b"])
        first, second = report["assessment_rows"][0]["cells"]
        self.assertTrue(first["possible_conflict"])
        self.assertNotIn("grant_evidence_gap", first)
        self.assertNotIn("possible_conflict", second)
        self.assertNotIn("grant_evidence_gap", second)
        self.assertIn("1. conditional (possible conflict) | 2. conditional",
                      _format_assessments(report))
        self.assertEqual(result, session.result())
        self.assertEqual(result["candidate_count"], 4)
        self.assertEqual(result["top_evidence_tie_count"], 2)
        self.assertIsNone(result["recommended"])
        self.assertIn("No answer has a confirmed match", _format_selection(result))
        self.assertEqual(result["all_conditional_leaders"], {"edition_count": 2, "attribute_ids": ["share"]})
        self.assertIn("conditional for all 2 leading editions", _format_selection(result))
        listing = session.browse_candidates()
        self.assertIn("No confirmed matches.", "\n".join(_candidate_lines(listing)))
        self.assertEqual([(x["id"], x["rank"]) for x in listing["candidates"]],
                         [("b", 1), ("c", 1), ("a", 3), ("d", 4)])
        self.assertIn("Possible conflicts with mandatory answers: share",
                      "\n".join(_candidate_lines(listing)))
        self.assertEqual(listing["candidates"][2]["possible_conflicts"], ["share"])
        self.assertFalse(any(x["mandatory_matches"] for x in listing["candidates"]))
        session.answer("missing", "permit", strength="mandatory")
        self.assertEqual(session.result()["top_evidence_tie_count"], 3)
        session.remove("missing")
        session.revise("share", "permit", strength="preference")
        self.assertEqual(session.result()["top_evidence_tie_count"], 3)
        self.assertFalse(any(x["possible_conflicts"] for x in session.browse_candidates()["candidates"]))
        revised = session.assess_candidates(["b", "a"])["assessment_rows"][0]["cells"]
        self.assertNotIn("possible_conflict", revised[1])

    def test_inventory_digest_preserves_complete_ordered_encoding_across_batches(self):
        from hashlib import sha256
        from tools.licensing_framework import selected_inventory_digest

        for claims in (False, True):
            rows = []
            for i in range(513):
                item = {"id": f"record-{i:04}", "text": "Résumé 漢字 \n]"}
                if claims:
                    item.update(id=f"record-{i // 2:04}", revision=i % 2 + 1)
                    item = {"claim": item, "dependencies": [{"id": "source", "revision": i}]}
                rows.append(item)
            for size in (0, 1, 255, 256, 257, 512, 513):
                with self.subTest(claims=claims, size=size):
                    self.assertEqual(selected_inventory_digest(reversed(rows[:size]), claims=claims),
                                     sha256(encode(rows[:size])).hexdigest())
            with self.assertRaisesRegex(DataError, "duplicate selected inventory"):
                selected_inventory_digest(rows + [rows[0]], claims=claims)

    def test_review_absence_only_for_mandatory_express_grants(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.selection_engine import SelectionAnswer, _evaluate_one, _opposing_terms

        claim = dict(kind="claim", id="absence", revision=1)
        fact = AttributeFact("explicit_absence", conditions=("Exact edition adopted",),
                             applicability={"activity": "distribution"}, claim=claim,
                             projection={"source_predicate": "explicit-absence"})
        confirmation = dict(claim=claim, context={"activity": "distribution"},
                            conditions=list(fact.conditions), confirmed=True)
        for key in ("patent_grant", "trademark_use", "promotional_name_use", "commercial_use"):
            candidate = LicenseCandidate("id", "Example", "1", (), {key: (fact,)})
            express = key in {"patent_grant", "trademark_use"}
            terms = _opposing_terms([candidate], key, "permit", {})
            self.assertEqual(bool(terms), express)
            self.assertFalse(_opposing_terms([candidate], key, "permit", {}, conditional=True))
            answer = SelectionAnswer(key, "permit", "mandatory")
            result = _evaluate_one(candidate, answer)
            self.assertEqual(result["outcome"], "conditional")
            self.assertEqual(result.get("possible_conflict", False), express)
            if express:
                self.assertTrue(terms[0]["missing_express_grant"])
                self.assertIn("missing express grant", result["reason"])
            for strength, state in (("mandatory", "permit"), ("preference", "permit"),
                                    ("mandatory", "conditional"), ("mandatory", "prohibit")):
                probe = SelectionAnswer(key, state, strength, direction="grant",
                                        applicability_confirmation=confirmation)
                result = _evaluate_one(candidate, probe)
                conflict = express and strength == "mandatory" and state == "permit"
                self.assertEqual(result["outcome"], "conflict" if conflict else "conditional")
                if conflict:
                    self.assertIn("Legal permission remains open", result["reason"])

    def test_review_filter_resolves_canonical_id_before_similar_labels(self):
        from unittest.mock import patch
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.selection_engine import _opposing_terms
        from tools.licensing_cli import _confirm_packages

        target = "ab" * 16
        candidates = []
        for number in range(6):
            fact = AttributeFact("require", conditions=("Exact edition adopted",),
                                 claim=dict(kind="claim", id=f"duty-{number}", revision=1))
            candidates.append(LicenseCandidate(
                target if number == 5 else f"{number:032x}",
                target if number == 0 else "Common name", f"edition-{number}", (),
                {"source_disclosure": (fact,)}))
        packages = _opposing_terms(candidates, "source_disclosure", "explicit_absence", {})
        for query in (target.upper(), "TION-5"):
            with patch("tools.licensing_cli._read_line", side_effect=[query, "1", "yes"]), \
                    patch("tools.licensing_cli._print_line") as output:
                decision = _confirm_packages(packages, "explicit_absence", None)
            self.assertEqual(decision["claim"]["id"], "duty-5")
            self.assertTrue(decision["confirmed"])
            self.assertNotIn("candidate_id", decision)
            output.assert_any_call("     Canonical ID: " + target)
        with patch("tools.licensing_cli._read_line", side_effect=[target, "1", ""]), \
                patch("tools.licensing_cli._print_line"):
            self.assertIsNone(_confirm_packages(packages, "explicit_absence", None))

    def test_possible_opposing_terms_are_explained_without_exclusion(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.selection_engine import SelectionAnswer, _evaluate_one

        for state, request, predicate, label in (
            ("prohibit", "permit", "prohibition", "a prohibition"),
            ("permit", "prohibit", "permission", "a permission"),
            ("explicit_absence", "require", "explicit-absence", "an explicit absence"),
        ):
            with self.subTest(request=request):
                fact = AttributeFact(state, conditions=("in this edition",),
                                     claim={"kind": "claim", "id": "example", "revision": 1},
                                     projection={"source_predicate": predicate})
                for extra in ((), (AttributeFact("unresolved"),)):
                    candidate = LicenseCandidate("sample", "Example", "1", (),
                                                 {"term": (fact, *extra)})
                    result = _evaluate_one(candidate, SelectionAnswer("term", request, "mandatory"))
                    self.assertEqual(result["outcome"], "unknown" if extra else "conditional")
                    self.assertIn("Check whether " + label, result["reason"])
                    self.assertEqual(result["evidence"][0]["evaluation_outcome"], "conditional")
                    preference = _evaluate_one(candidate, SelectionAnswer("term", request))
                    self.assertNotIn("could conflict", preference["reason"])
                    for direction in ("grant", "duty", None):
                        conditional = SelectionAnswer("term", "conditional", "mandatory",
                                                      conditions=("another situation",),
                                                      direction=direction)
                        evaluated = _evaluate_one(candidate, conditional)
                        self.assertEqual(evaluated["outcome"], result["outcome"])
                        self.assertEqual("could conflict" in evaluated["reason"],
                                         (direction, request) in {("grant", "permit"),
                                                                  ("duty", "require")})

    def test_unreachable_question_prerequisites_are_rejected(self):
        rows = [
            {"id": "parent", "category": "example", "question": "Parent?",
             "complexity": 1, "options": ["permit", "prohibit", "no_preference"]},
            {"id": "child", "category": "example", "question": "Child?",
             "complexity": 1, "options": ["require", "no_preference"],
             "activate_when": {"parent": ["require"]}},
        ]
        for state in ("require", "explicit_absence"):
            rows[1]["activate_when"] = {"parent": [state]}
            with self.assertRaisesRegex(DataError, "unreachable licensing question activation"):
                load_definitions(json.dumps({"version": "1.0.0",
                                             "attributes": rows}).encode())
        rows[0]["options"].append("conditional")
        rows[1]["activate_when"] = {"parent": ["require"]}
        with self.assertRaisesRegex(DataError, "unreachable licensing question activation"):
            load_definitions(json.dumps({"version": "1.0.0",
                                         "attributes": rows}).encode())
        rows[1]["activate_when"] = {"parent": ["permit"]}
        loaded = load_definitions(json.dumps({
            "version": "1.0.0", "attributes": rows}).encode())
        self.assertEqual(len(loaded), 2)
        by_id = {item.id: item for item in loaded}
        self.assertTrue(by_id["child"].applies({"parent": "conditional"}, by_id))
        rows[0]["options"] = ["require", "conditional", "no_preference"]
        rows[1]["activate_when"] = {"parent": ["require"]}
        loaded = load_definitions(json.dumps({
            "version": "1.0.0", "attributes": rows}).encode())
        by_id = {item.id: item for item in loaded}
        self.assertTrue(by_id["child"].applies({"parent": "conditional"}, by_id))

    def test_binding_manifest_is_release_pinned(self):
        path = Path(__file__).resolve().parent.parent / "licensing/attribute-bindings/v1.json"
        self.assertIsInstance(load_attribute_bindings(path, json.loads(path.read_text(encoding="utf-8"))["knowledge_revision"]), tuple)
        with self.assertRaisesRegex(DataError, "mismatched"):
            load_attribute_bindings(path, "another-release")
        revision = json.loads(path.read_bytes())["knowledge_revision"]
        malformed = json.dumps({
            "schema_version": "1.0.0", "knowledge_revision": revision,
            "bindings": {},
        }).encode("utf-8")
        with self.assertRaisesRegex(DataError, "invalid"):
            load_attribute_bindings(malformed, revision)

    def test_versioned_definitions_load(self):
        path = Path(__file__).resolve().parent.parent / "licensing/attributes/v1.json"
        definitions = load_definitions(path)
        self.assertGreaterEqual(len(definitions), 20)
        self.assertTrue(all("no_preference" in item.options for item in definitions))

    def test_parameter_rules_reject_invalid_bounds_and_patterns(self):
        for rule in (
            {"type": "string", "prompt": "Value?", "min": -1},
            {"type": "string", "prompt": "Value?", "pattern": "["},
            {"type": "integer", "prompt": "Value?", "min": 2.5},
            {"type": "number", "prompt": "Value?", "min": float("nan")},
            {"type": "number", "prompt": "Value?", "min": 10, "max": 1},
            {"type": "integer", "prompt": "Value?", "pattern": "[0-9]+"},
        ):
            with self.subTest(rule=rule), self.assertRaises(DataError):
                AttributeDefinition(
                    id="parameterized", category="synthetic", question="Value?",
                    complexity=1, options=("permit", "no_preference"),
                    parameters={"value": rule},
                )

    def test_unverified_archive_defers_regex_compilation(self):
        pattern = "a{9999999999999999999999999999999999999}"
        source = {"version": "1.0.0", "attributes": [{
            "id": "format_rule", "category": "synthetic", "question": "What format?",
            "complexity": 1, "options": ["permit", "no_preference"],
            "parameters": {"value": {"type": "string", "prompt": "Value?",
                                     "pattern": pattern}},
        }]}
        source["categories"] = {"synthetic": "Set format terms?"}
        raw = encode(source)
        with self.assertRaisesRegex(DataError, "invalid parameter regex"):
            load_definitions(raw)
        deferred = load_definitions(raw, compile_patterns=False)
        self.assertEqual(load_category_prompts(raw, compile_patterns=False),
                         {"synthetic": "Set format terms?"})
        with self.assertRaisesRegex(DataError, "invalid parameter regex"):
            load_category_prompts(raw)
        self.assertEqual(deferred[0].parameters["value"]["pattern"], pattern)
        archived = fixture().to_dict()
        archived["qualification"] = "selected-sces"
        archived["question_vocabulary_qualification"] = "selected-sces"
        archived["definitions"] = [deferred[0].to_dict()]
        archived["candidates"] = []
        archived["source_commit"] = "a" * 40
        restored = KnowledgeSnapshot.from_dict(archived, verified_manifest=True)
        self.assertEqual(restored.qualification, "archive-observation")
        self.assertEqual(restored.question_vocabulary_qualification,
                         "archive-observation")

    def test_roundtrip_requires_explicit_fixture_gate(self):
        snapshot = fixture()
        with self.assertRaises(DataError):
            KnowledgeSnapshot.from_dict(snapshot.to_dict())
        restored = KnowledgeSnapshot.from_dict(snapshot.to_dict(), allow_synthetic=True)
        self.assertEqual(restored.to_dict(), snapshot.to_dict())

    def test_qualified_projection_ignores_legacy_prose_and_requires_validation(self):
        identifier = uuid4().hex
        report = {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified", "release": "fixture",
            "source_commit": "a" * 40,
        }
        tagged = {
            "claim": {
                "id": "qualified-commercial-use", "revision": 2,
                "predicate": "permission", "category": "normative", "polarity": "affirmative", "modality": "permitted",
                "subject": "e-" + identifier,
                "scope": {"licensing-attribute": "commercial_use", "edition": "fixture-1",
                          "material": "fixture-code", "activity": "commercial-use"},
                "value": json.dumps({"schema": "software-commons/license-attribute-v1",
                                     "state": "permit", "conditions": [], "applicability": {}}),
                "statement": "Synthetic grant for parser qualification.",
                "conditions": [], "limitations": ["Only this synthetic fixture."],
            },
            "dependencies": [{"claim": {"kind": "claim", "id": "tagged", "revision": 1},
                              "basis": {"kind": "source", "id": "synthetic", "revision": 1},
                              "relation": "support", "citation": {"locator": "fixture", "modality": "permitted"}}],
        }
        tagged["dependencies"][0]["claim"]["id"] = tagged["claim"]["id"]
        tagged["dependencies"][0]["claim"]["revision"] = tagged["claim"]["revision"]
        legacy = {"claim": {**tagged["claim"], "id": "legacy", "scope": {}, "value": "permit"}}
        export = {"release": report, "entities": [{
            "id": identifier, "name": "Synthetic", "kind": "license", "state": "active",
            "identity_scope": {"edition": "fixture-1"}, "crosswalks": []
        }], "claims": [tagged, legacy]}
        unchecked = KnowledgeSnapshot.from_qualified_export(export, (definition("commercial_use"),))
        self.assertEqual(unchecked.qualification, "archive-observation")
        for outcome in ("unqualified", "provisionally-qualified", "qualified"):
            with self.subTest(outcome=outcome), self.assertRaisesRegex(
                    DataError, "invalid qualified License Index export"):
                KnowledgeSnapshot._from_pinned_export(
                    {**export, "release": {**report, "outcome": outcome}},
                    (definition("commercial_use"),))
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("commercial_use"),))
        self.assertEqual(snapshot.candidates[0].facts["commercial_use"][0].claim["revision"], 2)
        source = snapshot.candidates[0].facts["commercial_use"][0].sources[0]
        self.assertEqual(source["owner_claim"],
                         {"kind": "claim", "id": "qualified-commercial-use", "revision": 2})
        self.assertEqual(source["relation"], "support")
        self.assertEqual(source["basis"]["id"], "synthetic")
        self.assertEqual(snapshot.candidates[0].facts["commercial_use"][0].qualification,
                         "selected-sces")
        for modality in ("unspecified", "prohibited", "obligatory"):
            ungrounded = json.loads(json.dumps(export))
            ungrounded["claims"][0]["claim"]["modality"] = modality
            with self.subTest(modality=modality), self.assertRaisesRegex(
                    DataError, "state or modality"):
                KnowledgeSnapshot._from_pinned_export(
                    ungrounded, (definition("commercial_use"),))
        conflicting_export = json.loads(json.dumps(export))
        conflicting_claim = conflicting_export["claims"][0]["claim"]
        conflicting_claim["value"] = json.dumps({
            "schema": "software-commons/license-attribute-v1", "state": "permit",
            "conditions": [], "applicability": {"material": "different-material"}})
        with self.assertRaisesRegex(DataError, "applicability conflicts"):
            KnowledgeSnapshot._from_pinned_export(
                conflicting_export, (definition("commercial_use"),))
        tagged["claim"]["scope"]["material"] = "changed-after-validation"
        fact = snapshot.candidates[0].facts["commercial_use"][0]
        self.assertEqual(fact.scope["material"], "fixture-code")
        with self.assertRaises(TypeError):
            fact.scope["material"] = "changed-in-session"
        with self.assertRaises(TypeError):
            snapshot.candidates[0].facts["commercial_use"] = ()
        with self.assertRaises(DataError):
            KnowledgeSnapshot.from_dict(snapshot.to_dict())
        archived = KnowledgeSnapshot.from_dict(snapshot.to_dict(), verified_manifest=True)
        self.assertEqual(archived.qualification, "archive-observation")
        self.assertEqual(archived.candidates[0].facts["commercial_use"][0].qualification,
                         "archive-observation")
        session = SelectionSession(archived)
        session.answer("commercial_use", "permit", strength="mandatory",
                       context={"edition": "fixture-1", "material": "fixture-code",
                                "activity": "commercial-use"})
        self.assertEqual(session.result()["status"], "unverified_archive")
        reason = session.inspect_candidates()[0]["evaluations"]["commercial_use"]["reason"]
        self.assertIn("archived observation", reason)
        self.assertNotIn("selected claim", reason)
        self.assertIsNone(session.result()["recommended"])

    def test_explicit_null_parameter_bound_or_pattern_is_rejected(self):
        for kind, key in (("string", "max"), ("string", "min"),
                          ("string", "pattern"), ("number", "max"),
                          ("integer", "min")):
            with self.subTest(kind=kind, key=key), self.assertRaisesRegex(
                    DataError, "null parameter bound or pattern"):
                AttributeDefinition(
                    id="limit", category="synthetic", question="Set a limit?",
                    complexity=1, options=("conditional", "no_preference"),
                    parameters={"threshold": {"type": kind,
                                              "prompt": "Which limit?", key: None}})

    def test_selected_embedded_attribute_json_rejects_duplicate_keys(self):
        identifier = uuid4().hex
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": [{"id": identifier, "name": "Fixture", "kind": "license",
                          "state": "active", "identity_scope": {}, "crosswalks": []}],
            "claims": [{"claim": {
                "id": "duplicate-attribute-value", "revision": 1,
                "predicate": "permission", "category": "normative",
                "polarity": "affirmative", "modality": "permitted",
                "subject": "e-" + identifier,
                "scope": {"licensing-attribute": "use_software"},
                "value": ('{"schema":"software-commons/license-attribute-v1",'
                          '"state":"permit","conditions":[],"applicability":'
                          '{"activity":"covered-use"},"applicability":{}}'),
                "statement": "Synthetic term.", "conditions": [],
                "limitations": []}, "dependencies": []}]}
        with self.assertRaisesRegex(DataError, "duplicate JSON field: applicability"):
            KnowledgeSnapshot._from_pinned_export(
                export, (definition("use_software"),))

    def test_selected_representation_scope_requires_exact_context(self):
        identifier = uuid4().hex
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": [{"id": identifier, "name": "Scoped fixture", "kind": "license",
                          "state": "active", "identity_scope": {}, "crosswalks": []}],
            "claims": [{"claim": {
                "id": "representation-permission", "revision": 1,
                "predicate": "permission", "category": "normative",
                "polarity": "affirmative", "modality": "permitted",
                "subject": "e-" + identifier,
                "scope": {"licensing-attribute": "use_software",
                          "representation": "source-form"},
                "value": json.dumps({
                    "schema": "software-commons/license-attribute-v1",
                    "state": "permit", "conditions": [], "applicability": {}}),
                "statement": "Synthetic representation-scoped grant.",
                "conditions": [], "limitations": []}, "dependencies": []}]}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        def outcome():
            return session.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"]
        self.assertEqual(outcome(), "conditional")
        self.assertEqual(session.next_question()["dimension"], "representation")
        session.answer_applicability("use_software", "representation", "source-form")
        self.assertEqual(outcome(), "supported")
        mismatch = SelectionSession(snapshot)
        mismatch.answer("use_software", "permit", strength="mandatory",
                        context={"representation": "binary-form"})
        self.assertEqual(mismatch.inspect_candidates()[0]["evaluations"]
                         ["use_software"]["outcome"], "inapplicable")

    def test_documentary_edition_and_representation_are_not_user_followups(self):
        identifier = uuid4().hex
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": [{"id": identifier, "name": "Documentary fixture",
                          "kind": "license", "state": "active",
                          "identity_scope": {"edition": "edition-1"},
                          "crosswalks": []}],
            "claims": [{"claim": {
                "id": "documentary-permission", "revision": 1,
                "predicate": "permission", "category": "normative",
                "polarity": "affirmative", "modality": "permitted",
                "subject": "e-" + identifier,
                "scope": {"licensing-attribute": "use_software",
                          "edition": "edition-1", "representation": "publisher-text",
                          "provenance": "sha256:fixture", "source-revision": "fixture"},
                "value": json.dumps({
                    "schema": "software-commons/license-attribute-v1",
                    "state": "permit", "conditions": [],
                    "applicability": {"edition": "edition-1"}}),
                "statement": "Synthetic documentary fixture.",
                "conditions": [], "limitations": []}, "dependencies": []}]}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        self.assertIsNone(session.next_question())
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]
                         ["use_software"]["outcome"], "supported")
        session.revise("use_software", "permit", context={"edition": "edition-2"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]
                         ["use_software"]["outcome"], "inapplicable")
        session.revise("use_software", "permit", context={"representation": "other"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]
                         ["use_software"]["outcome"], "inapplicable")
        scoped = json.loads(json.dumps(export))
        scoped["claims"][0]["claim"]["value"] = json.dumps({
            "schema": "software-commons/license-attribute-v1",
            "state": "permit", "conditions": [],
            "applicability": {"edition": "edition-1",
                              "representation": "publisher-text"}})
        scoped_session = SelectionSession(KnowledgeSnapshot._from_pinned_export(
            scoped, (definition("use_software"),)))
        scoped_session.answer("use_software", "permit", strength="mandatory")
        self.assertEqual(scoped_session.next_question()["dimension"], "representation")

        digest = "sha256:" + "a" * 64
        scope = export["claims"][0]["claim"]["scope"]
        del scope["source-revision"]
        scope.update(revision=digest, provenance=digest)
        export["entities"][0]["identity_scope"]["revision"] = digest

        def revised_session():
            return SelectionSession(KnowledgeSnapshot._from_pinned_export(
                export, (definition("use_software"),)))

        for label in ("exact-project-file", "bounded-notice-10-300", "publisher-legal-code-html"):
            scope["representation"] = label
            revised = revised_session()
            revised.answer("use_software", "permit", strength="mandatory")
            self.assertIsNone(revised.next_question())
            self.assertEqual(revised.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"],
                             "supported")
            saved = revised.checkpoint()
            saved["applicability_skips"] = [{"attribute_id": "use_software", "dimension": "representation"}]
            resumed = SelectionSession.from_checkpoint(revised.snapshot, saved)
            self.assertEqual(resumed.checkpoint(), saved)
            resumed.answer_applicability("use_software", "representation", label)
            self.assertEqual(resumed.answers["use_software"].context["representation"], label)
            revised.revise("use_software", "permit", context={"representation": "different"})
            self.assertEqual(revised.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"],
                             "inapplicable")
            revised.revise("use_software", "permit", context={}, context_actions={"representation": [label]})
            self.assertEqual(revised.inspect_candidates()[0]["evaluations"]["use_software"]["outcome"],
                             "inapplicable")
        for label, provenance in (("source-form", digest), ("bounded-notice-100-10", digest),
                                  ("exact-project-file", "unbound")):
            scope.update(representation=label, provenance=provenance)
            revised = revised_session()
            revised.answer("use_software", "permit")
            self.assertEqual(revised.next_question()["dimension"], "representation")

    def test_publisher_documents_preserve_explicit_constraints_and_saved_interviews(self):
        from tools.selection_engine import _required_context
        from tools.licensing_framework import AttributeFact
        digest = "sha256:" + "a" * 64
        scope = {"authority": "publisher", "edition": "edition-1", "revision": "2024-01",
                 "representation": "publisher-english-plaintext", "provenance": digest}
        for label, revision in (("publisher-english-plaintext", "2024-01"),
                                ("publisher-plain-text", "edition-v2"),
                                ("bounded-notice-20-300", "1001"),
                                ("osi-cms-content-rendered", "record-2024-01-01T13:00:00"),
                                ("publisher-api-content-rendered", "record-2024-01-01T13:00:00Z")):
            documentary = dict(scope, representation=label, revision=revision)
            fact = AttributeFact("permit", scope=documentary)
            self.assertEqual(_required_context(fact), {})
            self.assertEqual(_required_context(fact, ("representation",)), {"representation": label})
            restricted = AttributeFact("permit", scope=documentary,
                                       applicability={"representation": label})
            self.assertEqual(_required_context(restricted), {"representation": label})
        for change in ({"authority": ""}, {"edition": " "}, {"revision": ""},
                       {"revision": "sha256:" + "b" * 64}, {"revision": "B" * 64},
                       {"revision": "SHA256:" + "b" * 64}, {"revision": "unbound:token"},
                       {"provenance": "not-a-digest"}, {"representation": "binary-form"}):
            fact = AttributeFact("permit", scope={**scope, **change})
            self.assertIn("representation", _required_context(fact))

        snapshot = KnowledgeSnapshot.from_fixture((definition("copy"),), [
            {"id": "a", "name": "One", "facts": {"copy": {"state": "permit", "scope": scope}}}])
        session = SelectionSession(snapshot)
        session.answer("copy", "permit", strength="mandatory")
        saved = session.checkpoint()
        saved["applicability_skips"] = [{"attribute_id": "copy", "dimension": "representation"}]
        resumed = SelectionSession.from_checkpoint(snapshot, saved)
        self.assertEqual(resumed.checkpoint(), saved)
        resumed.answer_applicability("copy", "representation", scope["representation"])
        for context, actions, outcome in (({"representation": "other"}, {}, "inapplicable"),
                                          ({}, {"representation": [scope["representation"]]}, "inapplicable"),
                                          ({"representation": scope["representation"]}, {}, "supported")):
            resumed.revise("copy", "permit", context=context, context_actions=actions)
            restored = SelectionSession.from_checkpoint(snapshot, resumed.checkpoint())
            self.assertEqual(restored.inspect_candidates()[0]["evaluations"]["copy"]["outcome"], outcome)

    def test_conditional_only_revenue_question_uses_explicit_grant_direction(self):
        catalog = load_definitions(Path(__file__).resolve().parent.parent /
                                   "licensing/attributes/v1.json")
        revenue = next(item for item in catalog
                       if item.id == "commercial_revenue_threshold")
        self.assertEqual(revenue.direction, "grant")
        self.assertEqual(AttributeDefinition.from_dict(revenue.to_dict()), revenue)
        candidates = []
        claims = []
        for predicate in ("permission", "restriction"):
            identifier = uuid4().hex
            candidates.append({"id": identifier, "name": predicate,
                               "kind": "license", "state": "active",
                               "identity_scope": {}, "crosswalks": []})
            claims.append({"claim": {
                "id": f"revenue-{predicate}", "revision": 1,
                "predicate": predicate, "category": "normative",
                "polarity": "affirmative", "modality": "conditional",
                "subject": "e-" + identifier,
                "scope": {"licensing-attribute": "commercial_revenue_threshold"},
                "value": json.dumps({
                    "schema": "software-commons/license-attribute-v1",
                    "state": "conditional", "conditions": ["below $1 million"],
                    "applicability": {}}),
                "statement": "Synthetic revenue-conditioned term.",
                "conditions": ["below $1 million"], "limitations": []},
                "dependencies": []})
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": candidates, "claims": claims}
        standalone = AttributeDefinition.from_dict({**revenue.to_dict(),
                                                    "activate_when": {}})
        session = SelectionSession(KnowledgeSnapshot._from_pinned_export(
            export, (standalone,)))
        session.answer("commercial_revenue_threshold", "conditional",
                       strength="mandatory", conditions=["below $1 million"])
        outcomes = {row["name"]: row["evaluations"]["commercial_revenue_threshold"]["outcome"]
                    for row in session.inspect_candidates()}
        self.assertEqual(outcomes, {"permission": "supported", "restriction": "conditional"})

    def test_prohibition_needs_more_than_conditional_permissions(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate

        def term(name, predicate):
            return AttributeFact("conditional", conditions=("For this purpose.",),
                                 claim={"kind": "claim", "id": name, "revision": 1},
                                 projection={"source_predicate": predicate})

        permit = term("grant", "permission")
        restrict = term("limit", "restriction")
        snapshot = KnowledgeSnapshot("test", (definition("share"), definition("sell")), (
            LicenseCandidate("a", "A", "1", (), {"share": (permit,), "sell": (permit,)}),
            LicenseCandidate("b", "B", "1", (), {"share": (restrict,)}),
            LicenseCandidate("c", "C", "1", (), {"share": (permit, restrict)})), "synthetic")
        session = SelectionSession(snapshot)
        for key in ("share", "sell"):
            session.answer(key, "prohibit", strength="mandatory")
        rows = {r["id"]: r for r in session.inspect_candidates()}
        self.assertEqual(rows["a"]["mandatory_gap_count"], 2)
        self.assertEqual(rows["b"]["mandatory_gap_count"], 1)
        self.assertNotIn("restriction_evidence_gap", rows["c"]["evaluations"]["share"])
        self.assertTrue(rows["a"]["evaluations"]["share"]["possible_conflict"])
        result = session.result()
        self.assertIsNone(result["recommended"])
        self.assertEqual(result["top_evidence_ids"], ["b", "c"])
        self.assertEqual(set(session.remaining_ids()), set("abc"))
        self.assertEqual(result["mandatory_restriction_gaps"], {"share": 1, "sell": 1})
        from tools.licensing_cli import _candidate_lines
        listing = session.browse_candidates()
        indexed = {r["id"]: r for r in listing["candidates"]}
        self.assertEqual(indexed["a"]["mandatory_gaps"], dict(share="permission_only", sell="permission_only"))
        self.assertEqual(indexed["b"]["mandatory_gaps"], {"sell": "unknown"})
        self.assertEqual(indexed["c"]["mandatory_gaps"], {"sell": "unknown"})
        self.assertEqual(indexed["a"]["outcomes"]["share"], "conditional")
        lines = "\n".join(_candidate_lines(listing))
        self.assertIn("Required prohibition unresolved (only permissions recorded)", lines)
        self.assertIn("Required answer unresolved: sell", lines)
        self.assertEqual(session.result(), result)
        self.assertIn("Only permissions were found", _format_selection(result))
        self.assertEqual(session.progress()["tiers"], result["tiers"])
        pair = session.compare_profiles("a", "b", attribute_id="share")
        self.assertEqual(pair["rows"][0]["left_evaluation"]["restriction_evidence_gap"],
                         "permission_only")
        session.revise("share", "prohibit", strength="preference")
        session.revise("sell", "no_preference")
        self.assertNotIn("mandatory_restriction_gaps", session.result())
        self.assertFalse(any("mandatory_gaps" in row for row in session.browse_candidates()["candidates"]))

    def test_conditional_restriction_is_not_a_matching_permission(self):
        candidates = []
        claims = []
        for predicate in ("permission", "restriction", "condition", "notice-obligation"):
            identifier = uuid4().hex
            candidates.append({"id": identifier, "name": predicate,
                               "kind": "license", "state": "active",
                               "identity_scope": {}, "crosswalks": []})
            claims.append({"claim": {
                "id": f"conditional-{predicate}", "revision": 1,
                "predicate": predicate, "category": "normative",
                "polarity": "affirmative", "modality": "conditional",
                "subject": "e-" + identifier,
                "scope": {"licensing-attribute": "use_software"},
                "value": json.dumps({
                    "schema": "software-commons/license-attribute-v1",
                    "state": "conditional", "conditions": ["research only"],
                    "applicability": {}}),
                "statement": "Synthetic conditional source term.",
                "conditions": ["research only"], "limitations": []},
                "dependencies": []})
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": candidates, "claims": claims}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("use_software"),))
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertIsNotNone(question)
        self.assertEqual(question["id"], "use_software")
        self.assertEqual(question["distinct_known_states"], 2)
        session.answer("use_software", "conditional", strength="mandatory",
                       conditions=["research only"])
        outcomes = {row["name"]: row["evaluations"]["use_software"]["outcome"]
                    for row in session.inspect_candidates()}
        self.assertEqual(outcomes, {"permission": "supported",
                                    "restriction": "conditional",
                                    "condition": "conditional",
                                    "notice-obligation": "conditional"})
        self.assertEqual(session.result()["status"], "supported_with_uncertainty")
        self.assertIsNone(session.result()["recommended"])
        restriction = next(row for row in snapshot.candidates
                           if row.name == "restriction")
        self.assertEqual(restriction.facts["use_software"][0]
                         .projection["source_predicate"], "restriction")
        for record in session.inspect_candidates():
            evaluation = record["evaluations"]["use_software"]
            if record["name"] == "restriction":
                self.assertEqual(evaluation["grant_evidence_gap"], "restriction_only")
                self.assertIn("neither the requested permission nor a blanket prohibition", evaluation["reason"])
                self.assertNotIn("possible_conflict", evaluation)
            else:
                self.assertNotIn("grant_evidence_gap", evaluation)
        # A restriction alone is weaker evidence than an offered grant
        # even when both findings are conditional on unconfirmed details.
        review = SelectionSession(snapshot)
        review.answer("use_software", "permit", strength="mandatory")
        rows = {r["name"]: r for r in review.inspect_candidates()}
        self.assertEqual(rows["restriction"]["tier"], "unresolved")
        self.assertEqual(rows["permission"]["tier"], "conditional")
        self.assertEqual(review.progress()["tiers"], review.result()["tiers"])
        self.assertIn(restriction.id, review.remaining_ids())
        self.assertNotIn(restriction.id, {r["id"] for r in review.leading_check_records()})
        self.assertIsNone(review.result()["recommended"])
        # The two "conditional" evaluations differ on the evidence for permission.
        from tools.licensing_cli import _compare_remaining, _pair_summary
        both = SelectionSession(KnowledgeSnapshot._from_pinned_export(
            {**export, "entities": candidates[:2], "claims": claims[:2]},
            (definition("use_software"),)))
        both.answer("use_software", "permit", strength="mandatory")
        answer = both.result()
        comparison, = answer["ranking_comparisons"]
        difference, = comparison["differences"]
        self.assertEqual(difference["right_evaluation"]["grant_evidence_gap"], "restriction_only")
        self.assertEqual(difference["right_claims"][0]["id"], "conditional-restriction")
        self.assertIn("neither the requested permission", _format_selection(answer))
        for order in (candidates[:2], candidates[:2][::-1]):
            pair = _compare_remaining(both, [item["id"] for item in order])
            self.assertIn("neither the requested permission", _pair_summary(pair))
        self.assertIsNone(answer["recommended"])
        review.revise("use_software", "permit", strength="preference")
        self.assertEqual(next(r["tier"] for r in review.inspect_candidates()
                              if r["id"] == restriction.id), "conditional")
        scoped_export = json.loads(json.dumps(export))
        for item in scoped_export["claims"]:
            item["claim"]["scope"]["activity"] = "covered-use"
        scoped_snapshot = KnowledgeSnapshot._from_pinned_export(
            scoped_export, (definition("use_software"),))
        direct = SelectionSession(scoped_snapshot)
        direct.answer("use_software", "conditional", strength="mandatory",
                      conditions=["research only"],
                      context={"activity": "covered-use"})
        followup = SelectionSession(scoped_snapshot)
        followup.answer("use_software", "conditional", strength="mandatory",
                        conditions=["research only"])
        followup.answer_applicability("use_software", "activity", "covered-use")
        def outcomes(session):
            return {row["name"]: row["evaluations"]["use_software"]["outcome"]
                    for row in session.inspect_candidates()}
        self.assertEqual(outcomes(direct), outcomes(followup))
        self.assertEqual(direct.result()["status"], followup.result()["status"])

    def test_conditioned_obligation_direction_drives_question_and_evaluation(self):
        candidates = []
        claims = []
        for predicate in ("condition", "notice-obligation"):
            identifier = uuid4().hex
            candidates.append({"id": identifier, "name": predicate,
                               "kind": "license", "state": "active",
                               "identity_scope": {}, "crosswalks": []})
            claims.append({"claim": {
                "id": f"bounded-{predicate}", "revision": 1,
                "predicate": predicate, "category": "normative",
                "polarity": "affirmative", "modality": "required",
                "subject": "e-" + identifier,
                "scope": {"licensing-attribute": "source_disclosure"},
                "value": json.dumps({
                    "schema": "software-commons/license-attribute-v1",
                    "state": "require", "conditions": ["on distribution"],
                    "applicability": {}}),
                "statement": "Synthetic conditioned term.",
                "conditions": ["on distribution"], "limitations": []},
                "dependencies": []})
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": candidates, "claims": claims}
        terms = definition("source_disclosure", options=(
            "require", "conditional", "explicit_absence", "no_preference"))
        session = SelectionSession(KnowledgeSnapshot._from_pinned_export(
            export, (terms,)))
        self.assertIsNone(session.next_question())
        self.assertIsNone(session._score_question(
            terms, session.inspect_candidates()))
        session.answer("source_disclosure", "conditional", strength="mandatory",
                       conditions=["on distribution"])
        outcomes = {row["name"]: row["evaluations"]["source_disclosure"]["outcome"]
                    for row in session.inspect_candidates()}
        self.assertEqual(outcomes, {"condition": "supported",
                                    "notice-obligation": "supported"})

    def test_selected_normative_explicit_absence_keeps_its_conditions(self):
        identifier = uuid4().hex
        conditions = ["Only when this exact notice governs the work."]
        claim = {"id": "bounded-absence", "revision": 1,
                 "predicate": "explicit-absence", "category": "normative",
                 "polarity": "affirmative", "modality": "conditional",
                 "subject": "e-" + identifier,
                 "scope": {"licensing-attribute": "warranty_disclaimer",
                           "activity": "supplying-covered-software"},
                 "value": json.dumps({
                     "schema": "software-commons/license-attribute-v1",
                     "state": "explicit_absence", "conditions": conditions,
                     "applicability": {"activity": "supplying-covered-software"}}),
                 "statement": "Synthetic scoped absence.",
                 "conditions": conditions, "limitations": []}
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": [{"id": identifier, "name": "Scoped fixture",
                          "kind": "license", "state": "active",
                          "identity_scope": {}, "crosswalks": []}],
            "claims": [{"claim": claim, "dependencies": []}]}
        question = definition("warranty_disclaimer", options=(
            "require", "explicit_absence", "no_preference"))
        snapshot = KnowledgeSnapshot._from_pinned_export(export, (question,))
        fact = snapshot.candidates[0].facts["warranty_disclaimer"][0]
        self.assertEqual(fact.state, "explicit_absence")
        self.assertEqual(list(fact.conditions), conditions)
        self.assertEqual(fact.applicability["activity"],
                         "supplying-covered-software")
        session = SelectionSession(snapshot)
        session.answer("warranty_disclaimer", "explicit_absence", strength="mandatory")
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]
                         ["warranty_disclaimer"]["outcome"], "conditional")
        with self.assertRaisesRegex(DataError, "invalid normalized claim state or modality"):
            KnowledgeSnapshot._from_pinned_export(
                {**export, "claims": [{"claim": {**claim, "modality": "descriptive"},
                                       "dependencies": []}]}, (question,))

    def test_predicate_state_mismatch_is_rejected(self):
        identifier = uuid4().hex
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False, "outcome": "structure-and-recorded-review-qualified", "release": "fixture",
                              "source_commit": "a" * 40},
                  "entities": [{"id": identifier, "kind": "license", "state": "active",
                                "name": "Fixture", "identity_scope": {}, "crosswalks": []}],
                  "claims": [{"claim": {"id": "bad", "revision": 1, "predicate": "permission",
                                        "category": "normative", "polarity": "affirmative", "modality": "permitted",
                                        "subject": "e-" + identifier,
                                        "scope": {"licensing-attribute": "commercial_use"},
                                        "value": json.dumps({"schema": "software-commons/license-attribute-v1",
                                                             "state": "prohibit"}),
                                        "statement": "Synthetic invalid fact."}}]}
        with self.assertRaises(DataError):
            KnowledgeSnapshot._from_pinned_export(
                export, (definition("commercial_use"),))

    def test_archive_schema_checks_reference_siblings_and_string_constraints(self):
        from tools.generated_schema import _check
        definitions = {"field": {"type": "string"}}
        schema = {"$ref": "#/$defs/field", "minLength": 2}
        _check(schema, "ok", definitions, "example")
        with self.assertRaisesRegex(DataError, "too short"):
            _check(schema, "x", definitions, "example")
        with self.assertRaisesRegex(DataError, "must be string"):
            _check(schema, 1, definitions, "example")
        with self.assertRaisesRegex(DataError, "unsupported schema keyword"):
            _check({"type": "string", "unsupported": True}, "x", definitions, "example")
        with self.assertRaisesRegex(DataError, "must be string"):
            _check({"type": "object", "additionalProperties": {"type": "string"}},
                   {"field": 1}, definitions, "example")

    def test_reviewed_legacy_binding_gate_and_exact_claim(self):
        identifier = uuid4().hex
        claim = {"kind": "claim", "id": "synthetic-legacy-claim", "revision": 1,
                 "predicate": "permission", "category": "normative",
                 "polarity": "affirmative", "modality": "permitted", "subject": "e-" + identifier,
                 "scope": {"edition": "fixture", "material": "fixture", "activity": "use"},
                 "value": "legacy free text", "statement": "Synthetic statement.",
                 "conditions": [], "limitations": []}
        source_ref = {"kind": "claim", "id": claim["id"], "revision": 1}
        mapping_ref = {"kind": "claim", "id": "synthetic-selected-mapping", "revision": 1}
        mapping_value = {"schema": "software-commons/attribute-binding-v1",
                         "source_claim": source_ref,
                         "attribute_id": "commercial_use", "state": "permit",
                         "conditions": [], "applicability": {}}
        mapping_claim = {"kind": "claim", "id": mapping_ref["id"], "revision": 1,
                         "predicate": "attribute-mapping", "category": "derived",
                         "polarity": "affirmative", "modality": "descriptive", "subject": "e-" + identifier,
                         "scope": {}, "value": json.dumps(mapping_value),
                         "statement": "Synthetic selected mapping."}
        export = {"release": {"repository": "software-commons/license-index",
                              "synthetic": False, "outcome": "structure-and-recorded-review-qualified", "release": "fixture",
                              "source_commit": "a" * 40},
                  "entities": [{"id": identifier, "kind": "license", "state": "active",
                                "name": "Fixture", "identity_scope": {"edition": "fixture"},
                                "candidate_ids": [identifier], "crosswalks": []}],
                  "claims": [{"claim": claim, "dependencies": [{
                      "kind": "dependency", "id": "synthetic-source-dependency",
                      "revision": 1, "claim": source_ref,
                      "basis": {"kind": "source", "id": "synthetic-source", "revision": 1},
                      "relation": "support", "citation": {"locator": "source text", "modality": "permitted"}}]},
                             {"claim": mapping_claim,
                              "dependencies": [{"kind": "dependency",
                                                "id": "synthetic-mapping-dependency",
                                                "revision": 1, "claim": mapping_ref,
                                                "basis": source_ref,
                                                "relation": "premise"}]}]}
        for row in export["claims"]:
            claim_record = row["claim"]
            if not claim_record.get("scope"):
                claim_record["scope"] = {"edition": "fixture"}
            claim_record.setdefault("risks", [])
            claim_record.setdefault("conditions", [])
            claim_record.setdefault("limitations", [])
            claim_record.setdefault("corroboration_required", False)
            claim_record.setdefault("revalidation", {
                "due": "2027-12-13T00:00:00Z", "triggers": ["Source change"]})
        from tools.qualification import _binding_specs
        entity = export["entities"][0]
        entity.update({"identity_claim": {"kind": "claim", "id": "fixture-identity",
                                          "revision": 1},
                       "aliases": [], "relations": []})
        identity_ref, predicate, value, scope = next(_binding_specs(entity))
        export["claims"].append({"claim": {
            **identity_ref, "predicate": predicate, "value": value, "scope": scope,
            "subject": "e-" + identifier, "polarity": "affirmative",
            "category": "documented", "modality": "descriptive",
            "statement": "Synthetic fixture identity.", "conditions": [],
            "limitations": [], "risks": [], "corroboration_required": False,
            "revalidation": {"due": "2027-12-13T00:00:00Z",
                             "triggers": ["Source change"]}},
            "dependencies": []})
        binding = {"claim": source_ref, "mapping_claim": mapping_ref,
                   "attribute_id": "commercial_use", "state": "permit",
                   "conditions": [], "applicability": {}}
        stable_header = encode({"schema_version": "1.0.0",
                                "knowledge_revision": "fixture", "bindings": []})
        self.assertEqual(load_attribute_bindings(stable_header, "fixture",
                                                 selected_claims=export["claims"]), (binding,))
        self.assertEqual(load_attribute_bindings(stable_header, "fixture"), ())
        from hashlib import sha256
        from tools.distribution import licensing_projection_artifacts
        from tools.records import decode
        clause_header = encode({"schema_version": "1.0.0", "knowledge_revision": "fixture",
                                "clauses": [], "rules": [], "equivalences": []})
        catalogs = {"licensing/attributes/v1.json":
                    (Path(__file__).resolve().parent.parent / "licensing/attributes/v1.json").read_bytes(),
                    "licensing/attribute-bindings/v1.json": stable_header,
                    "licensing/clauses/v1.json": clause_header}
        with patch("tools.distribution.qualified_export", return_value=export):
            artifacts = licensing_projection_artifacts(
                None, export["release"], export["claims"], catalog_bytes=catalogs)
        projected = decode(artifacts["licensing/qualified-snapshot-v1.json"])
        projected_fact = projected["candidates"][0]["facts"]["commercial_use"][0]
        self.assertEqual(projected_fact["projection"]["mapping_claim"], mapping_ref)
        self.assertEqual(projected_fact["projection"]["source_predicate"], "permission")
        self.assertEqual([(edge["owner_claim"], edge["relation"])
                          for edge in projected_fact["sources"]],
                         [(source_ref, "support"), (mapping_ref, "premise")])
        archive_manifest = decode(artifacts["licensing/qualified-snapshot-manifest-v1.json"])
        self.assertEqual(archive_manifest["bindings_sha256"], sha256(stable_header).hexdigest())
        self.assertEqual(archive_manifest["selected_claims_sha256"],
                         sha256(artifacts["licensing/selected-claims-v1.json"]).hexdigest())
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from zipfile import ZipFile
        from tools.distribution import bundle
        from tools.licensing_cli import load_knowledge
        with TemporaryDirectory() as directory, TemporaryDirectory() as extracted:
            root = Path(directory).resolve()
            for name, payload in {**catalogs, **artifacts}.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            for name in ("research/sources/offline.json",
                         "registry/coverage/snapshots/offline.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"{}\n")
            offline = SimpleNamespace(root=root, candidates={}, packaged={}, profiles={})
            from tools.coverage_context import COVERAGE, _SCOPE_FIELDS
            predecessor = "registry/coverage/snapshots/prior.json"
            prior = encode({"snapshot": predecessor})
            (root / predecessor).write_bytes(prior)
            count = len(export["claims"])
            coverage = {"schema_version": "4.0.0",
                        "assessment": {"catalog": {"accepted_entities": 1},
                                       "qualification": {"selected_claims": count,
                                                         "recorded_claim_revisions": count,
                                                         "status": "qualified-selection"}},
                        "research_scope": {field: ["fixture"] for field in _SCOPE_FIELDS},
                        "predecessor": {"snapshot": predecessor, "commit": "a" * 40,
                                        "sha256": sha256(prior).hexdigest()},
                        "source_manifest": "research/sources/offline.json",
                        "snapshot": "registry/coverage/snapshots/offline.json"}
            for path in (COVERAGE, coverage["snapshot"]):
                (root / path).write_bytes(encode(coverage))
            with patch("tools.distribution._has_active_selection", return_value=False), \
                    patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                    patch("tools.distribution.discovery_export", return_value={}), \
                    patch("tools.distribution.BUNDLE_SUPPORT", set(catalogs) | {COVERAGE}):
                bundle(offline, root / "rebuilt.zip")
            with ZipFile(root / "rebuilt.zip") as archive:
                for name, payload in artifacts.items():
                    self.assertEqual(archive.read(name), payload)
                archive.extractall(extracted)
            from tools.records import decode
            with patch("tools.licensing_framework.decode", wraps=decode) as parse:
                restored, _ = load_knowledge(SimpleNamespace(root=Path(extracted).resolve()), None)
            mapping_bytes = mapping_claim["value"].encode("utf-8")
            self.assertEqual(sum(call.args == (mapping_bytes,) for call in parse.call_args_list), 1)
            self.assertEqual(len(restored.candidates), 1)
            self.assertEqual(restored.candidates[0].id, identifier)
            archived_fact = restored.candidates[0].facts["commercial_use"][0]
            self.assertEqual(archived_fact.qualification, "archive-observation")
            self.assertEqual(archived_fact.projection["mapping_claim"], mapping_ref)
            session = SelectionSession(restored)
            before = session.checkpoint()
            confirmation = {"claim": source_ref, "conditions": ["recorded terms"],
                            "context": dict(archived_fact.applicability), "confirmed": True}
            for payload in (confirmation, [confirmation]):
                with self.assertRaisesRegex(DataError, "commercial_use.*archive.*--policy"):
                    session.answer("commercial_use", "permit", strength="mandatory",
                                   applicability_confirmation=payload)
                self.assertEqual(session.checkpoint(), before)
            session.answer("commercial_use", "permit", strength="mandatory")
            self.assertEqual(session.result()["status"], "unverified_archive")
        source_only = {**export, "claims": [export["claims"][0]]}
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            source_only, (definition("commercial_use"),)).candidates[0].facts)
        with self.assertRaises(DataError):
            KnowledgeSnapshot._from_pinned_export(
                export, (definition("commercial_use"),),
                bindings=[binding])
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("commercial_use"),),
            bindings=[binding], bindings_reviewed=True)
        fact = snapshot.candidates[0].facts["commercial_use"][0]
        excluded_session = SelectionSession(snapshot)
        excluded_session.answer("commercial_use", "prohibit", strength="mandatory",
                                context={"edition": "fixture", "material": "fixture",
                                         "activity": "use"})
        excluded = excluded_session.result()
        self.assertEqual(excluded["status"], "no_candidate")
        self.assertEqual(excluded["excluded_candidates"][0]["evaluations"]
                         ["commercial_use"]["evidence"][0]["claim"], source_ref)
        self.assertIn("synthetic-legacy-claim@1", _format_selection(excluded))
        self.assertEqual(fact.state, "permit")
        self.assertEqual(fact.projection["kind"], "reviewed-binding")
        self.assertEqual(fact.projection["mapping_claim"], mapping_ref)
        qualified_source = json.loads(json.dumps(export))
        qualified_source["claims"][0]["claim"]["value"] = json.dumps({
            "schema": "software-commons/license-attribute-v1",
            "state": "permit", "conditions": ["covered source activity"],
            "applicability": {"representation": "source-form"}})
        projected = KnowledgeSnapshot._from_pinned_export(
            qualified_source, (definition("commercial_use"),))
        qualified_fact = projected.candidates[0].facts["commercial_use"][0]
        self.assertEqual(qualified_fact.conditions, ("covered source activity",))
        self.assertEqual(qualified_fact.applicability, {"representation": "source-form"})
        conflicting = json.loads(json.dumps(qualified_source))
        mapped = json.loads(conflicting["claims"][1]["claim"]["value"])
        mapped["applicability"] = {"representation": "binary-form"}
        conflicting["claims"][1]["claim"]["value"] = json.dumps(mapped)
        with self.assertRaisesRegex(DataError, "conflicts with normalized premise"):
            KnowledgeSnapshot._from_pinned_export(
                conflicting, (definition("commercial_use"),))
        tagged = json.loads(json.dumps(export))
        tagged["claims"][1]["claim"]["scope"] = {
            "licensing-attribute": "commercial_use"}
        tagged_fact = KnowledgeSnapshot._from_pinned_export(
            tagged, (definition("commercial_use"),)).candidates[0].facts["commercial_use"][0]
        self.assertEqual(tagged_fact.state, "permit")
        cross_attribute = json.loads(json.dumps(export))
        cross_attribute["claims"][0]["claim"]["scope"]["licensing-attribute"] = "use_software"
        cross_attribute["claims"][0]["claim"]["value"] = json.dumps({
            "schema": "software-commons/license-attribute-v1", "state": "permit",
            "conditions": [], "applicability": {}})
        cross_attribute["claims"][1]["claim"]["scope"] = {
            "licensing-attribute": "commercial_use"}
        cross_snapshot = KnowledgeSnapshot._from_pinned_export(
            cross_attribute, (definition("use_software"), definition("commercial_use")))
        cross_facts = cross_snapshot.candidates[0].facts
        self.assertEqual(cross_facts["use_software"][0].scope["licensing-attribute"],
                         "use_software")
        self.assertEqual(cross_facts["commercial_use"][0].scope["licensing-attribute"],
                         "commercial_use")
        cross_attribute["claims"][1]["claim"]["scope"]["material"] = "other"
        with self.assertRaisesRegex(DataError, "mapping scope conflicts"):
            KnowledgeSnapshot._from_pinned_export(
                cross_attribute, (definition("use_software"), definition("commercial_use")))
        tagged["claims"][1]["claim"]["scope"]["licensing-attribute"] = "wrong_question"
        with self.assertRaisesRegex(DataError, "unknown selected licensing attribute"):
            KnowledgeSnapshot._from_pinned_export(tagged, (definition("commercial_use"),))
        # A selected mapping claim carries the entire binding. A new one must
        # work without editing the release-wide legacy manifest.
        from_claim = KnowledgeSnapshot._from_pinned_export(
            export, (definition("commercial_use"),))
        self.assertEqual(from_claim.candidates[0].facts["commercial_use"][0].to_dict(),
                         fact.to_dict())
        self.assertEqual(len(snapshot.candidates[0].facts["commercial_use"]), 1)
        wrong_premise_owner = json.loads(json.dumps(export))
        wrong_premise_owner["claims"][1]["dependencies"][0]["claim"] = source_ref
        with self.assertRaisesRegex(DataError, "does not bind its source"):
            KnowledgeSnapshot._from_pinned_export(
                wrong_premise_owner, (definition("commercial_use"),))
        wrong_source_owner = json.loads(json.dumps(export))
        wrong_source_owner["claims"][0]["dependencies"][0]["claim"] = mapping_ref
        with self.assertRaisesRegex(DataError, "exact owner"):
            KnowledgeSnapshot._from_pinned_export(
                wrong_source_owner, (definition("commercial_use"),))
        # Separate reviewed mapping claims can project one source term to
        # different applicability scopes without collapsing either fact.
        scoped = json.loads(json.dumps(export))
        source_form = scoped["claims"][1]["claim"]
        source_value = json.loads(source_form["value"])
        source_value["applicability"] = {"representation": "source-form"}
        source_form["value"] = json.dumps(source_value)
        binary_form = json.loads(json.dumps(scoped["claims"][1]))
        binary_form["claim"]["id"] = "synthetic-selected-mapping-binary"
        binary_form["dependencies"][0]["claim"]["id"] = binary_form["claim"]["id"]
        binary_value = json.loads(binary_form["claim"]["value"])
        binary_value["applicability"] = {"representation": "binary-form"}
        binary_form["claim"]["value"] = json.dumps(binary_value)
        scoped["claims"].append(binary_form)
        scoped_snapshot = KnowledgeSnapshot._from_pinned_export(
            scoped, (definition("commercial_use"),))
        scoped_facts = scoped_snapshot.candidates[0].facts["commercial_use"]
        self.assertEqual(len(scoped_facts), 2)
        self.assertEqual({fact.applicability["representation"] for fact in scoped_facts},
                         {"source-form", "binary-form"})
        self.assertEqual({fact.projection["mapping_claim"]["id"] for fact in scoped_facts},
                         {"synthetic-selected-mapping", "synthetic-selected-mapping-binary"})
        unbound_digest = json.loads(json.dumps(export))
        unbound_digest["claims"][0]["claim"]["scope"]["provenance"] = "sha256:" + "a" * 64
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            unbound_digest, (definition("commercial_use"),)).candidates[0].facts)
        direct_digest = json.loads(json.dumps(export))
        direct_digest["claims"][1]["claim"]["scope"] = {
            "licensing-attribute": "commercial_use", "provenance": "sha256:" + "a" * 64}
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            direct_digest, (definition("commercial_use"),)).candidates[0].facts)
        different_revision = json.loads(json.dumps(export))
        different_revision["entities"][0]["identity_scope"]["revision"] = "b" * 64
        different_revision["claims"][0]["claim"]["scope"]["revision"] = "a" * 64
        different_revision["claims"][1]["claim"]["scope"]["provenance"] = "b" * 64
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            different_revision, (definition("commercial_use"),)).candidates[0].facts)
        different_revision["claims"][0]["claim"]["scope"].pop("revision")
        bridged = KnowledgeSnapshot._from_pinned_export(
            different_revision, (definition("commercial_use"),))
        self.assertEqual(bridged.candidates[0].facts["commercial_use"][0].state, "permit")
        different_revision["entities"][0]["identity_scope"]["revision"] = "a" * 64
        different_revision["claims"][0]["claim"]["scope"]["provenance"] = "a" * 64
        different_revision["claims"][1]["claim"]["scope"] = {"revision": "b" * 64}
        self.assertFalse(KnowledgeSnapshot._from_pinned_export(
            different_revision, (definition("commercial_use"),)).candidates[0].facts)
        for revision in (True, 1.0, "1"):
            forged_source = json.loads(json.dumps(export))
            forged_source["claims"][1]["claim"]["value"] = json.dumps({
                **mapping_value,
                "source_claim": {**source_ref, "revision": revision}})
            with self.subTest(revision=revision), self.assertRaisesRegex(
                    DataError, "invalid selected attribute mapping source reference"):
                KnowledgeSnapshot._from_pinned_export(
                    forged_source, (definition("commercial_use"),))
        no_premise = json.loads(json.dumps(export))
        no_premise["claims"][1]["dependencies"] = []
        with self.assertRaisesRegex(DataError, "does not bind its source"):
            KnowledgeSnapshot._from_pinned_export(
                no_premise, (definition("commercial_use"),))
        unselected_source = json.loads(json.dumps(export))
        unselected_source["claims"] = [unselected_source["claims"][1]]
        with self.assertRaisesRegex(DataError, "unselected claim"):
            KnowledgeSnapshot._from_pinned_export(
                unselected_source, (definition("commercial_use"),))
        wrong_subject = json.loads(json.dumps(export))
        wrong_subject["claims"][1]["claim"]["subject"] = "e-" + uuid4().hex
        with self.assertRaisesRegex(DataError, "wrong meaning or subject"):
            KnowledgeSnapshot._from_pinned_export(
                wrong_subject, (definition("commercial_use"),))
        malformed = json.loads(json.dumps(export))
        malformed["claims"][1]["claim"]["value"] = json.dumps({
            **mapping_value, "unreviewed": True})
        with self.assertRaisesRegex(DataError, "unsupported selected attribute mapping value"):
            KnowledgeSnapshot._from_pinned_export(
                malformed, (definition("commercial_use"),))
        ungrounded = json.loads(json.dumps(export))
        ungrounded["claims"][0]["claim"]["modality"] = "unspecified"
        with self.assertRaisesRegex(DataError, "misstates selected claim semantics"):
            KnowledgeSnapshot._from_pinned_export(
                ungrounded, (definition("commercial_use"),),
                bindings=[binding], bindings_reviewed=True)
        ungrounded_mapping = json.loads(json.dumps(export))
        ungrounded_mapping["claims"][1]["claim"]["modality"] = "prohibited"
        with self.assertRaisesRegex(DataError, "wrong meaning"):
            KnowledgeSnapshot._from_pinned_export(
                ungrounded_mapping, (definition("commercial_use"),),
                bindings=[binding], bindings_reviewed=True)
        counterevidence = json.loads(json.dumps(export))
        counterevidence["claims"][1]["dependencies"][0]["relation"] = "counterevidence"
        with self.assertRaisesRegex(DataError, "does not bind its source"):
            KnowledgeSnapshot._from_pinned_export(
                counterevidence, (definition("commercial_use"),),
                bindings=[binding], bindings_reviewed=True)
        narrowed = json.loads(json.dumps(export))
        mapping = narrowed["claims"][1]["claim"]
        mapping["scope"] = {"channel": "hosted-service"}
        mapping["conditions"] = ["Only for the hosted service"]
        mapping["limitations"] = ["The mapping is limited to hosted use."]
        narrowed_snapshot = KnowledgeSnapshot._from_pinned_export(
            narrowed, (definition("commercial_use"),),
            bindings=[binding], bindings_reviewed=True)
        narrowed_fact = narrowed_snapshot.candidates[0].facts["commercial_use"][0]
        self.assertEqual(narrowed_fact.scope["channel"], "hosted-service")
        self.assertIn("Only for the hosted service", narrowed_fact.conditions)
        self.assertIn("The mapping is limited to hosted use.", narrowed_fact.limitations)
        narrowed_session = SelectionSession(narrowed_snapshot)
        narrowed_session.answer("commercial_use", "permit", context={
            "edition": "fixture", "material": "fixture", "activity": "use"})
        self.assertEqual(narrowed_session.inspect_candidates()[0]["evaluations"]
                         ["commercial_use"]["outcome"], "conditional")
        mapping["scope"] = {"material": "different-material"}
        with self.assertRaisesRegex(DataError, "mapping scope conflicts"):
            KnowledgeSnapshot._from_pinned_export(
                narrowed, (definition("commercial_use"),),
                bindings=[binding], bindings_reviewed=True)
        mapping["scope"] = {"channel": "hosted-service"}
        conflicting = {**binding, "applicability": {"channel": "local-install"}}
        mapping["value"] = json.dumps({**mapping_value,
                                       "applicability": conflicting["applicability"]})
        with self.assertRaisesRegex(DataError, "applicability conflicts"):
            KnowledgeSnapshot._from_pinned_export(
                narrowed, (definition("commercial_use"),),
                bindings=[conflicting], bindings_reviewed=True)
        with self.assertRaisesRegex(DataError, "not selected"):
            KnowledgeSnapshot._from_pinned_export(
                {**export, "claims": [export["claims"][0]]},
                (definition("commercial_use"),),
                bindings=[binding], bindings_reviewed=True)
        bad = {**binding, "state": "prohibit"}
        with self.assertRaises(DataError):
            KnowledgeSnapshot._from_pinned_export(
                export, (definition("commercial_use"),),
                bindings=[bad], bindings_reviewed=True)


class SelectionTests(unittest.TestCase):
    def test_only_scoped_omission_cannot_supply_a_requested_duty(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        key = "network_source_offer"
        question = definition(key, options=("require", "conditional", "explicit_absence", "no_preference"),
                              direction="duty")
        claim = {"kind": "claim", "id": "absence", "revision": 1}
        absent = AttributeFact("explicit_absence", claim=claim, conditions=("This edition applies",),
                               applicability={"activity": "hosting"},
                               projection={"source_predicate": "explicit-absence"})
        duty = AttributeFact("require", conditions=("On network use",),
                             projection={"source_predicate": "condition"})
        snapshot = KnowledgeSnapshot("fixture", (question,), tuple(
            LicenseCandidate(name, name, "1", (), {key: facts})
            for name, facts in (("absent", (absent,)), ("duty", (duty,)), ("mixed", (absent, duty)))), "synthetic")
        for state, conditions in (("require", []), ("conditional", ["On modified network use"])):
            session = SelectionSession(snapshot)
            session.answer(key, state, strength="mandatory", conditions=conditions)
            records = {r["id"]: r for r in session.inspect_candidates()}
            assessment = records["absent"]["evaluations"][key]
            self.assertEqual(assessment["outcome"], "conditional")
            self.assertEqual(assessment["duty_evidence_gap"], "absence_only")
            self.assertTrue(assessment["possible_conflict"])
            self.assertEqual(records["absent"]["tier"], "unresolved")
            self.assertEqual(records["duty"]["tier"], "conditional")
            self.assertEqual(records["mixed"]["tier"], "conditional")
            self.assertIn("absent", session.remaining_ids())
            self.assertEqual(session.result()["mandatory_duty_gaps"], {key: 1})
            listing = {row["id"]: row for row in session.browse_candidates()["candidates"]}
            self.assertEqual(listing["absent"]["mandatory_gaps"], {key: "absence_only"})
            self.assertNotIn("mandatory_gaps", listing["duty"])
            confirmation = dict(claim=claim, context={"activity": "hosting"},
                                conditions=list(absent.conditions), confirmed=True)
            if conditions:
                confirmation["overlap"] = dict(state="require", conditions=conditions)
            session.revise(key, state, strength="mandatory", conditions=conditions,
                           applicability_confirmation=confirmation)
            self.assertNotIn("absent", session.remaining_ids())
            self.assertNotIn("mandatory_duty_gaps", session.result())

    def test_protection_matches_only_its_exact_required_provision(self):
        from dataclasses import replace
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.selection_engine import SelectionAnswer, _evaluate_one, _fact_outcome

        for key, predicate in (("warranty_disclaimer", "warranty-disclaimer"),
                               ("liability_limit", "liability-limitation")):
            fact = AttributeFact("require", conditions=("Under these terms.",),
                                 applicability={"activity": "distribution"},
                                 qualification="selected-sces", statement="Provision text.",
                                 claim=dict(kind="claim", id="test", revision=1),
                                 projection=dict(kind="direct-tagged-claim", source_predicate=predicate))
            answer = SelectionAnswer(key, "conditional", conditions=fact.conditions,
                                     direction="duty", context={"activity": "distribution"})
            self.assertEqual(_fact_outcome(fact, answer), "supported")
            for different in (replace(answer, state="require", conditions=()),
                              replace(answer, conditions=("Other terms.",)),
                              replace(answer, direction="grant"), replace(answer, context={}),
                              replace(answer, attribute_id="source_disclosure"),
                              replace(answer, attribute_id=("liability_limit" if key == "warranty_disclaimer"
                                                            else "warranty_disclaimer"))):
                self.assertNotEqual(_fact_outcome(fact, different), "supported")
            self.assertEqual(_fact_outcome(fact, replace(answer, context={"activity": "use"})), "inapplicable")
            self.assertEqual(_fact_outcome(replace(fact, claim=dict(fact.claim), state="conditional"), answer),
                             "conditional")
            archive = replace(fact, claim=dict(fact.claim), qualification="archive-observation")
            self.assertEqual(_fact_outcome(archive, answer),
                             "conditional")
            candidate = LicenseCandidate("a", "A", "1", (), {key: (fact, AttributeFact("unresolved"))})
            self.assertEqual(_evaluate_one(candidate, answer)["outcome"], "unknown")

    def test_condition_preview_respects_direction_and_current_population(self):
        for direction, expected in (("grant", "permit"), ("duty", "require")):
            with self.subTest(direction=direction):
                terms = ["with credit"]
                topic = definition("copy", options=(expected, "conditional", "no_preference"),
                                   direction=direction)
                snapshot = KnowledgeSnapshot.from_fixture((definition("use"), topic), [
                    {"id": key, "name": key, "facts": {
                        "use": "prohibit" if key == "excluded" else "permit",
                        "copy": {"state": state, "conditions": terms}}}
                    for key, state in (("a", "require"), ("b", "permit"), ("excluded", expected))])
                session = SelectionSession(snapshot)
                session.answer("use", "permit", strength="mandatory")
                before = session.checkpoint()
                action = {"attribute_id": "copy", "state": "conditional", "strength": "preference",
                          "conditions": terms, "context": {}}
                preview = session.preview_conditional_action(action)
                self.assertEqual(before, session.checkpoint())
                self.assertEqual(preview["remaining"], 2)
                self.assertEqual(preview["outcomes"]["supported"], 1)
                self.assertEqual(preview["outcomes"]["conditional"], 1)
                session.answer(**action)
                for record in session.inspect_candidates():
                    if record["id"] == "excluded":
                        continue
                    matches = record["id"] == ("a" if expected == "require" else "b")
                    self.assertEqual(record["evaluations"]["copy"]["outcome"],
                                     "supported" if matches else "conditional")

    def test_named_leaders_get_their_own_tie_diagnosis_without_rebuilding_the_full_report(self):
        from tools.licensing_cli import _compare_remaining, _pair_summary
        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy"), definition("share")),
            [{"id": key, "name": key, "facts": {
                "use": "permit" if key != "d" else "prohibit",
                "copy": "permit" if key == "a" else "prohibit",
                "share": "permit" if key == "b" else "prohibit"}} for key in "abcd"])
        session = SelectionSession(snapshot)
        self.assertNotIn("tie_diagnosis", _compare_remaining(session, ["c", "b"]))
        session.answer("use", "permit", strength="preference")
        before = session.checkpoint()
        result = session.result()
        self.assertEqual(result["top_evidence_tie_count"], 3)
        with patch.object(session, "result", side_effect=AssertionError("unneeded recommendation report")):
            example = _compare_remaining(session, ["tied"])["tie_diagnosis"]
            self.assertEqual(example["reasons"], result["tie_diagnosis"]["reasons"])
            for ids in (["c", "b"], ["b", "c"]):
                pair = _compare_remaining(session, ids)
                diagnosis = pair["tie_diagnosis"]
                self.assertEqual([diagnosis["left"], diagnosis["right"]], ids)
                self.assertEqual(diagnosis["reasons"]["unanswered_difference"], ["share"])
                self.assertIn("Unanswered topics with different findings: share", _pair_summary(pair))
                focus = _compare_remaining(session, ids, attribute="share")
                self.assertEqual(focus["tie_diagnosis"]["reasons"], {"unanswered_difference": ["share"]})
            self.assertNotIn("tie_diagnosis", _compare_remaining(session, ["b", "b"]))
            self.assertNotIn("tie_diagnosis", _compare_remaining(session, ["c", "d"]))
        self.assertEqual(session.checkpoint(), before)
        self.assertEqual(session.result(), result)

    def test_tie_examples_show_the_answer_difference_that_earned_priority(self):
        from tools.licensing_cli import _compare_remaining, _format_selection
        terms = (definition("copy"), definition("use"))
        snapshot = KnowledgeSnapshot.from_fixture(terms, [
            {"id": key, "name": key, "facts": {
                "copy": {"state": "permit", "conditions": [condition]},
                "use": {"state": "permit", "conditions": ["other" if key == "e" else "needed"]}}}
            for key, condition in zip("abcde", ["first", "first", "second", "second", "needed"])])
        session = SelectionSession(snapshot)
        for key in ("copy", "use"):
            session.answer(key, "conditional", strength="mandatory", conditions=["needed"])
        before = session.checkpoint()
        result = session.result()
        self.assertEqual(result["top_evidence_tie_count"], 5)
        self.assertIsNone(result["recommended"])
        contrast = result["tie_comparison"]
        self.assertEqual(contrast["attribute_id"], "copy")
        ids = [item["id"] for item in contrast["examples"]]
        self.assertIn("e", ids)
        self.assertEqual({item["answer_outcome"] for item in contrast["examples"]},
                         {"conditional", "supported"})
        self.assertNotIn("all_conditional_leaders", result)
        self.assertIn("assessment for your answer — supported", _format_selection(result))
        pair = _compare_remaining(session, ["tied"])
        self.assertEqual([pair[side]["candidate_id"] for side in ("left", "right")], ids)
        row = next(r for r in pair["rows"] if r["attribute_id"] == "copy")
        self.assertEqual({row[side + "_evaluation"]["outcome"] for side in ("left", "right")},
                         {"conditional", "supported"})
        self.assertEqual(before, session.checkpoint())

    def test_tie_answer_contrast_inside_largest_state_group(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("copy"), definition("use")), [
            {"id": key, "name": key, "facts": {
                "copy": {"state": "conditional" if key == "d" else "permit",
                         "conditions": ["needed" if key in "bc" else "other"]},
                "use": {"state": "permit", "conditions": ["other" if key in "bc" else "needed"]}}}
            for key in "abcd"])
        session = SelectionSession(snapshot)
        for key in ("copy", "use"):
            session.answer(key, "conditional", strength="mandatory", conditions=["needed"])
        result = session.result()
        self.assertEqual(result["top_evidence_tie_count"], 4)
        contrast = result["tie_comparison"]
        self.assertEqual(contrast["attribute_id"], "copy")
        self.assertEqual([(e["state"], e["answer_outcome"]) for e in contrast["examples"]],
                         [("permit", "supported"), ("conditional", "conditional")])

    def test_unanswered_tie_previews_replay_real_decisions_and_ignore_skips(self):
        from tools.licensing_cli import _compare_remaining, _pair_summary
        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy"), definition("share")),
            [{"id": "a", "name": "One", "facts": {"use": "permit", "copy": "permit", "share": "permit"}},
             {"id": "b", "name": "Two", "facts": {"use": "permit", "copy": "prohibit", "share": "prohibit"}}])
        session = SelectionSession(snapshot)
        session.answer("use", "permit")
        before = session.checkpoint()
        result = session.result()
        diagnosis = result["tie_diagnosis"]
        self.assertEqual([item["attribute_id"] for item in diagnosis["question_previews"]], ["copy", "share"])
        for item in diagnosis["question_previews"]:
            key = item["attribute_id"]
            for choice in item["answers"]:
                trial = SelectionSession.from_saved(snapshot, result)
                trial.answer(key, choice["state"])
                records = {r["id"]: r for r in trial.inspect_candidates()}
                for side in ("left", "right"):
                    self.assertEqual(records[diagnosis[side]]["evaluations"][key]["outcome"], choice[side])
        pair = _compare_remaining(session, ["tied"], attribute="copy")
        self.assertEqual(len(pair["tie_diagnosis"]["question_previews"]), 1)
        self.assertIn("one preference at a time", _pair_summary(pair))
        self.assertEqual(session.checkpoint(), before)
        session.answer("copy", "no_preference")
        self.assertEqual([item["attribute_id"] for item in session.result()["tie_diagnosis"]["question_previews"]],
                         ["share"])

    def test_conditional_preview_restores_out_of_scope_exclusion_before_ranking(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("copy", direction="grant"),), [
            {"id": "a", "name": "A", "facts": {"copy": {
                "state": "conditional", "conditions": ["Keep credit"],
                "applicability": {"material": "source"}}}},
            {"id": "b", "name": "B", "facts": {"copy": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        session.answer("copy", "permit", strength="mandatory")
        before = session.to_dict()
        proposal, = session.assess_candidate("a")["conditional_revisions"]
        preview = session.preview_conditional_action(proposal["action"])
        self.assertEqual(session.to_dict(), before)
        self.assertEqual(preview["remaining"], 1)
        self.assertEqual(preview["outcomes"]["supported"], 1)
        projection = preview["projected_result"]
        self.assertEqual(projection["restored"], 1)
        self.assertEqual(projection["newly_excluded"], 0)
        self.assertIsNone(projection["recommended_id"])
        session.revise("copy", "conditional", context={"material": "source"}, conditions=["Keep credit"])
        actual = session.result()
        for key in ("candidate_count", "status", "top_evidence_tie_count", "uncertain_alternatives_count"):
            self.assertEqual(projection[key], actual[key])
        self.assertEqual(actual["status"], "supported_with_uncertainty")

    def test_tied_preference_counts_include_other_leaders_but_exclude_lower_ranks(self):
        from tools.licensing_cli import _compare_remaining, _pair_summary
        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy", direction="grant")),
            [{"id": key, "name": key, "facts": {"use": state, "copy": {
                "state": "conditional", "conditions": [condition]}}}
             for key, state, condition in (("a", "permit", "Retain credits"), ("b", "permit", "Share source"),
                                           ("c", "permit", "Retain credits"), ("d", "prohibit", "Share source"))])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="preference")
        before = session.checkpoint()
        pair = _compare_remaining(session, ["tied"], attribute="copy")
        previews = pair["tie_diagnosis"]["conditional_questions"]
        self.assertEqual(len(previews), 2)
        for preview in previews:
            expected = 2 if preview["action"]["conditions"] == ["Retain credits"] else 1
            self.assertEqual(preview["tied_outcomes"], {"supported": expected, "conditional": 3 - expected})
        self.assertIn("Across 3 tied editions", _pair_summary(pair))
        self.assertEqual(session.checkpoint(), before)

    def test_scoped_tie_question_matches_real_answers_without_applying_them(self):
        from tools.licensing_cli import _compare_remaining, _pair_summary
        scope = {"activity": "ship"}
        definitions = (definition("use"), definition("notice", options=(
            "require", "explicit_absence", "no_preference")))
        rows = [{"id": key, "name": key, "facts": {"use": "permit", "notice": {
            "state": state, "conditions": ["Check the release."], "applicability": {"activity": activity}}}}
                for key, state, activity in (("a", "require", "ship"), ("b", "explicit_absence", "ship"),
                                             ("c", "unresolved", "ship"), ("d", "require", "host"))]
        snap = KnowledgeSnapshot.from_fixture(definitions, rows)
        session = SelectionSession(snap)
        session.answer("use", "permit")
        before = session.checkpoint()
        pair = _compare_remaining(session, ["tied"])
        diagnosis = pair["tie_diagnosis"]
        self.assertEqual(diagnosis, session.result()["tie_diagnosis"])
        item, = diagnosis["scoped_questions"]
        self.assertEqual(item["context"], scope)
        self.assertEqual(item["state"], "explicit_absence")
        self.assertEqual(item["tied_outcomes"], {"conflict": 1, "conditional": 1,
                                                 "unknown": 1, "inapplicable": 1})
        self.assertIn("ask notice", _pair_summary(pair))
        self.assertIn("consider tied ATTRIBUTE", _pair_summary(pair))
        from tools.licensing_cli import _consider_revision, _scoped_tie_preview
        from unittest.mock import patch
        proposal, text = _scoped_tie_preview(session, "notice")
        self.assertEqual(proposal["projected_result"], item["projected_result"])
        self.assertIn("Exact scope", text)
        self.assertIn("No current leader fully supports", text)
        from types import SimpleNamespace
        from tools.index import parser
        from tools.licensing_cli import choose_command
        args = parser().parse_args(["choose", "--resume", "saved.json", "--consider", "tied", "notice", "--json"])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snap, {})), \
                patch("tools.licensing_cli._licensing_json", return_value=before):
            report, rendered = choose_command(SimpleNamespace(root=None), args)
        self.assertIsNone(rendered)
        self.assertEqual(report, proposal)
        with patch("tools.licensing_cli._print_line"), patch("tools.licensing_cli._read_line", return_value=""):
            _consider_revision(session, "consider tied notice")
        self.assertEqual(session.checkpoint(), before)
        alternate = SelectionSession(snap)
        alternate.answer("use", "permit")
        with patch("tools.licensing_cli._print_line"), patch("tools.licensing_cli._read_line", return_value="yes"):
            _consider_revision(alternate, "consider tied notice")
        self.assertEqual(alternate.answers["notice"].context, scope)
        self.assertEqual(alternate.answers["notice"].strength, "preference")
        self.assertEqual(alternate.answers["notice"].state, item["state"])
        self.assertFalse(alternate.answers["notice"].conditions)
        with self.assertRaises(DataError):
            _scoped_tie_preview(alternate, "notice")
        self.assertIn("Conditional findings still need review", _pair_summary(pair))
        self.assertIn("No tied edition has demonstrated support", _pair_summary(pair))
        reverse = _compare_remaining(session, [diagnosis["right"], diagnosis["left"]], attribute="notice")
        self.assertEqual(reverse["tie_diagnosis"]["scoped_questions"][0]["right"], item["left"])
        for other in ("c", "d"):
            view = _compare_remaining(session, ["b", other])
            self.assertNotIn("scoped_questions", view["tie_diagnosis"])
        self.assertEqual(session.checkpoint(), before)
        session.answer("notice", item["state"])
        for dimension, value in item["context"].items():
            session.answer_applicability("notice", dimension, value)
        actual = {r["id"]: r["evaluations"]["notice"]["outcome"] for r in session.inspect_candidates()}
        for side in ("left", "right"):
            self.assertEqual(actual[diagnosis[side]], item[side])
        applied = session.result()
        self.assertIsNone(applied["recommended"])
        for key in ("top_evidence_tie_count", "status", "candidate_count", "uncertain_alternatives_count"):
            self.assertEqual(item["projected_result"][key], applied[key])
        session.revise("notice", "no_preference")
        self.assertNotIn("scoped_questions", session.result()["tie_diagnosis"])

    def test_example_tie_considers_basic_questions_across_all_leaders(self):
        from tools.licensing_cli import _compare_remaining, _pair_summary
        definitions = (definition("use"), definition("copy"), definition("notice", options=(
            "require", "explicit_absence", "no_preference")))
        rows = [{"id": key, "name": key, "facts": {
            "use": "permit", "copy": "permit" if key in "ab" else "prohibit",
            "notice": {"state": "require" if key == "a" else "explicit_absence",
                       "applicability": {"activity": "ship"}} if key in "ab" else "unresolved"}}
                for key in "abcd"]
        for order in (rows, rows[::-1]):
            session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, order))
            session.answer("use", "permit")
            before = session.checkpoint()
            report = session.result()
            self.assertEqual(report["top_evidence_tie_count"], 4)
            self.assertEqual(report["tie_comparison"]["attribute_id"], "copy")
            pair = _compare_remaining(session, ["tied"])
            item, = pair["tie_diagnosis"]["question_previews"]
            self.assertEqual(item["attribute_id"], "copy")
            self.assertIn("ask copy", _pair_summary(pair))
            for answer in item["answers"]:
                self.assertEqual(sum(answer["tied_outcomes"].values()), 4)
                if answer["state"] == "permit":
                    self.assertEqual(answer["tied_outcomes"], {"supported": 2, "conflict": 2})
            self.assertEqual(session.checkpoint(), before)
            session.answer("copy", "no_preference")
            self.assertEqual(session.result()["tie_comparison"]["attribute_id"], "notice")

    def test_tied_scopes_exclude_only_disjoint_siblings_and_replay_the_preview(self):
        from tools.licensing_cli import _scoped_tie_preview

        def term(state, activity):
            return {"state": state, "applicability": {"activity": activity}}

        definitions = (definition("use"), definition("copy"))
        for sibling, isolated in ((term("unresolved", "binary"), True),
                                  (term("prohibit", "binary"), True),
                                  (term("unresolved", "source"), False),
                                  ({"state": "permit"}, False)):
            for reverse in (False, True):
                rows = [{"id": "a", "name": "A", "facts": {
                            "use": "permit", "copy": [term("permit", "source"), sibling]}},
                        {"id": "b", "name": "B", "facts": {
                            "use": "permit", "copy": term("prohibit", "source")}}]
                if reverse:
                    rows.reverse()
                session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, rows))
                session.answer("use", "permit", strength="mandatory")
                before = session.checkpoint()
                result = session.result()
                self.assertEqual(result["top_evidence_tie_count"], 2)
                if not isolated:
                    self.assertNotIn("tie_comparison", result)
                    self.assertNotIn("scoped_questions", result["tie_diagnosis"])
                    continue
                self.assertEqual(result["tie_comparison"]["required_context"], {"activity": "source"})
                report, _ = _scoped_tie_preview(session, "copy")
                action = report["proposal"]["action"]
                self.assertEqual(action["context"], {"activity": "source"})
                self.assertEqual(report["tied_outcomes"], {"supported": 1, "conflict": 1})
                self.assertEqual(session.checkpoint(), before)
                session.answer("copy", action["state"], strength="preference", context=action["context"])
                self.assertEqual(session.result()["top_evidence_tie_count"], 1)

    def test_scope_preview_tracks_the_larger_contrast_and_preserves_other_uncertainty(self):
        from tools.licensing_cli import _scoped_tie_preview
        definitions = (definition("use"), definition("copy"))
        for ids in ("abc", "cba"):
            rows = [{"id": key, "name": key, "facts": {"use": "permit", "copy": [
                {"state": "permit" if key == "a" else "prohibit", "applicability": {"activity": "source"}},
                {"state": {"a": "prohibit", "b": "permit", "c": "unresolved"}[key],
                 "applicability": {"activity": "binary"}}]}} for key in ids]
            session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, rows))
            session.answer("use", "permit")
            result = session.result()
            self.assertEqual(result["tie_comparison"]["compared_count"], 3)
            self.assertEqual(result["tie_comparison"]["required_context"], {"activity": "source"})
            report, _ = _scoped_tie_preview(session, "copy")
            self.assertEqual(report["proposal"]["action"]["context"], {"activity": "source"})
            self.assertEqual(session.compare_profiles("a", "c", attribute_id="copy")["rows"][0]["classification"],
                             "unresolved")
            session.answer("copy", "no_preference")
            self.assertNotIn("tie_comparison", session.result())

    def test_tie_prefers_actionable_scope_over_an_answer_with_identical_outcomes(self):
        definitions = (definition("use"), definition("notice", options=(
            "require", "explicit_absence", "no_preference")))
        rows = [{"id": key, "name": key, "facts": {
            "use": {"state": "conditional" if key == "a" else "permit",
                    "conditions": ["Check applicability."]},
            "notice": {"state": state, "applicability": {"activity": "ship"}}}}
                for key, state in (("a", "unresolved"), ("b", "require"), ("c", "explicit_absence"))]
        for order in (rows, rows[::-1]):
            session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, order))
            session.answer("use", "permit", strength="mandatory")
            result = session.result()
            self.assertEqual(result["top_evidence_tie_count"], 3)
            self.assertEqual(result["tie_comparison"]["attribute_id"], "notice")
            self.assertEqual({e["id"] for e in result["tie_comparison"]["examples"]}, {"b", "c"})
            item, = result["tie_diagnosis"]["scoped_questions"]
            self.assertEqual(item["tied_outcomes"], {"supported": 1, "conflict": 1, "unknown": 1})
            self.assertFalse(result["unique"])

    def test_scoped_preference_distinguishes_a_lone_leader_from_a_supported_recommendation(self):
        from tools.licensing_cli import _tie_preview_lines
        definitions = (definition("use"), definition("notice", options=(
            "require", "explicit_absence", "no_preference")))
        rows = [{"id": key, "name": key, "facts": {"use": "permit",
                 "notice": {"state": state, "applicability": {"activity": "ship"}}}}
                for key, state in (("a", "require"), ("b", "explicit_absence"), ("c", "unresolved"))]
        for size, winner in ((2, "a"), (3, None)):
            session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, rows[:size]))
            session.answer("use", "permit")
            before = session.checkpoint()
            diagnosis = session.result()["tie_diagnosis"]
            question, = diagnosis["scoped_questions"]
            self.assertEqual(question["state"], "require")
            preview = question["projected_result"]
            self.assertEqual(preview["top_evidence_tie_count"], 1)
            self.assertEqual(preview["recommended_id"], winner)
            self.assertEqual(preview["candidate_count"], size)
            message = "Unique supported recommendation" if winner else "No unique supported recommendation"
            rendered = "\n".join(_tie_preview_lines(diagnosis))
            self.assertIn(message, rendered)
            self.assertEqual("Editions with open questions: 1." in rendered, not winner)
            self.assertEqual(before, session.checkpoint())
            session.answer("notice", question["state"], context=question["context"])
            applied = session.result()
            self.assertEqual(applied["unique"], bool(winner))
            self.assertEqual(preview["status"], applied["status"])

    def test_new_conditional_tie_preference_requires_explicit_confirmation(self):
        from tools.licensing_cli import _consider_revision, _compare_remaining, _pair_summary
        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy", direction="grant")),
            [{"id": key, "name": name, "facts": {"use": "permit", "copy": {
                "state": "conditional", "conditions": [condition]}}}
             for key, name, condition in (("a", "One", "Retain credits"), ("b", "Two", "Share source"))])
        session = SelectionSession(snapshot)
        session.answer("use", "permit")
        before = session.checkpoint()
        pair = _compare_remaining(session, ["tied"])
        self.assertIn("consider a add-1", _pair_summary(pair))
        proposal = pair["tie_diagnosis"]["conditional_questions"][0]
        self.assertEqual(proposal["tied_outcomes"], {"supported": 1, "conditional": 1})
        self.assertIn("an exact match alone does not rule out", _pair_summary(pair))
        preview = session.preview_conditional_action(proposal["action"])
        from tools.index import parser
        from tools.licensing_cli import choose_command
        args = parser().parse_args(["choose", "--resume", "saved.json", "--consider", "a", "add-1"])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._licensing_json", return_value=before):
            report, human = choose_command(None, args)
        self.assertEqual(report["tied_pair"], ["a", "b"])
        self.assertEqual(report["projected_result"], preview["projected_result"])
        for term in ("Retain credits", "Share source"):
            self.assertIn(term, human)
        self.assertEqual(preview["remaining"], 2)
        self.assertEqual(preview["outcomes"], {"supported": 1, "conditional": 1, "conflict": 0,
                                               "unknown": 0, "inapplicable": 0})
        with patch("tools.licensing_cli._read_line", return_value=""), patch("tools.licensing_cli._print_line"):
            _consider_revision(session, "consider a add-1")
        self.assertEqual(before, session.checkpoint())
        with self.assertRaises(DataError):
            _consider_revision(session, "consider b add-1")
        with patch("tools.licensing_cli._read_line", return_value="yes"), patch("tools.licensing_cli._print_line"):
            _consider_revision(session, "consider a add-1")
        self.assertEqual(session.answers["copy"].conditions, ("Retain credits",))
        for field in ("status", "top_evidence_tie_count", "candidate_count"):
            self.assertEqual(preview["projected_result"][field], session.result()[field])
        self.assertEqual(session.answers["copy"].strength, "preference")
        self.assertEqual(session.remaining_ids(), {"a", "b"})
        with self.assertRaises(DataError):
            _consider_revision(session, "consider a add-1")

    def test_unresolved_leaders_keep_comparable_mandatory_conditions(self):
        from tools.licensing_cli import _compare_remaining
        rows = [{"id": key, "name": key, "facts": {
            "use": {"state": "conditional", "conditions": [condition]},
            "share": {"state": state},
        }} for key, condition, state in (
            ("first", "For research only.", "permit"),
            ("second", "For teaching only.", "prohibit"))]
        for strength in ("preference", "mandatory"):
            with self.subTest(strength=strength):
                session = SelectionSession(KnowledgeSnapshot.from_fixture(
                    (definition("use"), definition("copy"), definition("share")), rows))
                session.answer("use", "permit", strength="mandatory")
                session.answer("copy", "permit", strength=strength)
                before = session.checkpoint()
                leaders = session.leading_check_records()
                self.assertEqual([r["tier"] for r in leaders], ["unresolved"] * 2)
                pair = _compare_remaining(session, ["requirement"], attribute="use")
                self.assertEqual([r["attribute_id"] for r in pair["rows"]], ["use"])
                with self.assertRaisesRegex(DataError, "No contrasting"):
                    _compare_remaining(session, ["requirement"], attribute="copy")
                result = session.result()
                self.assertEqual(result["conditional_requirement_comparison"]["attribute_id"], "use")
                self.assertNotIn("all_conditional_leaders", result)
                self.assertIsNone(result["recommended"])
                self.assertEqual(session.leading_check_records(), leaders)
                self.assertEqual(session.checkpoint(), before)

    def test_requirement_focus_changes_topic_without_reranking(self):
        from tools.licensing_cli import _compare_remaining
        rows = [{"id": key, "name": key, "facts": {
            attr: {"state": "permit" if key == exception else "conditional",
                   "conditions": ["For the stated purpose."]}
            for attr, exception in (("use", "a"), ("copy", "b"))}} for key in "abc"]
        session = SelectionSession(KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy")), rows))
        for key in ("use", "copy"):
            session.answer(key, "conditional", strength="mandatory", conditions=["Research only."])
        before = session.result()
        for key in ("use", "copy"):
            pair = _compare_remaining(session, ["requirement"], attribute=key)
            self.assertEqual([r["attribute_id"] for r in pair["rows"]], [key])
            self.assertEqual({side["state"] for side in session.tied_requirement(
                session.leading_check_records(), attribute=key)["examples"]}, {"permit", "conditional"})
        self.assertEqual(session.result(), before)

    def test_tie_offers_mandatory_review_alongside_unanswered_split(self):
        from tools.licensing_cli import _compare_remaining
        rows = [{"id": key, "name": key, "facts": {
            "use": {"state": "permit" if key == "a" else "conditional",
                    "conditions": ["For the stated purpose."]},
            "copy": "permit" if key == "a" else "prohibit"}} for key in "ab"]
        for order in (rows, rows[::-1]):
            session = SelectionSession(KnowledgeSnapshot.from_fixture(
                (definition("use"), definition("copy")), order))
            session.answer("use", "conditional", strength="mandatory", conditions=["Research only."])
            before = session.checkpoint()
            result = session.result()
            self.assertEqual(result["tie_comparison"]["attribute_id"], "copy")
            review = result["conditional_requirement_comparison"]
            self.assertEqual(review["attribute_id"], "use")
            self.assertEqual(review["state_counts"], {"conditional": 1, "permit": 1})
            ids = [x["id"] for x in review["examples"]]
            self.assertIn("compare requirement", _format_selection(result))
            pair = _compare_remaining(session, ["requirement"])
            self.assertEqual(pair, _compare_remaining(session, ids, attribute="use"))
            with self.assertRaisesRegex(DataError, "No contrasting"):
                _compare_remaining(session, ["requirement"], attribute="copy")
            self.assertEqual([row["attribute_id"] for row in pair["rows"]], ["use"])
            self.assertIsNone(result["recommended"])
            self.assertEqual(before, session.checkpoint())
            session.revise("use", "no_preference")
            self.assertNotIn("conditional_requirement_comparison", session.result())
            with self.assertRaisesRegex(DataError, "No contrasting"):
                _compare_remaining(session, ["requirement"])

    def test_tie_comparison_searches_beyond_display_and_preserves_rank(self):
        candidates = [{"id": f"c{i:02}", "name": f"Edition {i:02}", "facts": {
            "use": "permit", "copy": {"state": "permit" if i < 11 else "prohibit",
                                        "applicability": {"activity": "copy"}}}}
                      for i in range(12)]
        candidates.extend([
            {"id": "x", "name": "Other scope", "facts": {"use": "permit", "copy": "permit"}},
            {"id": "y", "name": "Unknown", "facts": {"use": "permit", "copy": "unresolved"}}])
        for rows in (candidates, list(reversed(candidates))):
            snapshot = KnowledgeSnapshot.from_fixture((definition("use"), definition("copy")), rows)
            session = SelectionSession(snapshot)
            session.answer("use", "permit", strength="mandatory")
            before = session.to_dict()
            result = session.result()
            self.assertEqual(session.to_dict(), before)
            self.assertIsNone(result["recommended"])
            self.assertEqual(result["top_evidence_tie_count"], 14)
            contrast = result["tie_comparison"]
            self.assertEqual(result["top_evidence_ids"], [f"c{i:02}" for i in range(12)] + ["x", "y"])
            self.assertEqual(contrast["uncompared_leader_ids"], ["x", "y"])
            self.assertEqual([g["edition_ids"] for g in contrast["wording_groups"]],
                             [[f"c{i:02}" for i in range(11)], ["c11"]])
            self.assertIn("2 tied editions unassessed", _format_selection(result))
            self.assertEqual(contrast["state_counts"], {"permit": 11, "prohibit": 1})
            self.assertEqual(contrast["required_context"], {"activity": "copy"})
            self.assertEqual([x["id"] for x in contrast["examples"]], ["c00", "c11"])
            self.assertIn("12 of 14 tied editions", _format_selection(result))
            session.answer("copy", "no_preference")
            self.assertNotIn("tie_comparison", session.result())

    def test_tied_grant_and_restriction_with_identical_conditions(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        def make(key, predicate):
            fact = AttributeFact("conditional", conditions=("Only during evaluation.",),
                                 projection={"source_predicate": predicate})
            return LicenseCandidate(key, key, "1", (), {"use": (fact,)})

        candidates = (make("a", "permission"), make("b", "permission"),
                      make("c", "restriction"), make("d", "condition"))
        for order in (candidates, candidates[::-1]):
            s = SelectionSession(KnowledgeSnapshot("test", (definition("use"),), order, "synthetic"))
            s.answer("use", "permit", strength="mandatory")
            mandatory = s.result()
            self.assertEqual(mandatory["top_evidence_tie_count"], 3)
            self.assertEqual({r["id"] for r in s.leading_check_records()}, {"a", "b", "d"})
            self.assertIsNone(mandatory["recommended"])
            self.assertEqual(mandatory["mandatory_grant_gaps"], {"use": 1})
            from tools.licensing_cli import _candidate_lines
            listing = s.browse_candidates("c")
            self.assertEqual(next(r for r in listing["candidates"] if r["id"] == "c")["mandatory_gaps"],
                             {"use": "restriction_only"})
            self.assertIn("Required permission unresolved (only restrictions recorded): use",
                          "\n".join(_candidate_lines(listing)))
            self.assertIn("Only conditional restrictions", _format_selection(mandatory))
            from tools.licensing_cli import _format_assessments
            report = s.assess_candidates(["c", "a"])
            cell = report["assessment_rows"][0]["cells"][0]
            self.assertEqual(cell["grant_evidence_gap"], "restriction_only")
            self.assertNotIn("possible_conflict", cell)
            self.assertIn("1. conditional (only restrictions recorded) | 2. conditional",
                          _format_assessments(report))
            # With a preference the original four-way tie still needs
            # explicit comparison of the two different source predicates.
            s.revise("use", "permit", strength="preference")
            before = s.checkpoint()
            result = s.result()
            contrast = result["tie_comparison"]
            self.assertEqual(contrast["comparison"], "different_source_predicates")
            self.assertEqual([item["source_predicate"] for item in contrast["examples"]],
                             ["permission", "restriction"])
            self.assertEqual([g["edition_count"] for g in contrast["wording_groups"]], [2, 1, 1])
            self.assertEqual(result["top_evidence_tie_count"], 4)
            self.assertIsNone(result["recommended"])
            text = _format_selection(result)
            self.assertIn("conditional restriction", text)
            self.assertIn("conditional permission", text)
            self.assertEqual(before, s.checkpoint())

    def test_tie_examples_expose_other_wording_without_changing_recommendations(self):
        from tools.licensing_cli import _compare_remaining
        rows = [{"id": key, "name": name, "facts": {
            "use": {"state": "permit", "conditions": [term]}}}
            for key, name, term in (("a", "Alpha", "Credit Alpha"), ("b", "Beta", "Credit Beta"),
                                    ("c", "Gamma", "Keep notices"), ("d", "Delta", "For research"))]
        for order in (rows, rows[::-1]):
            s = SelectionSession(KnowledgeSnapshot.from_fixture((definition("use"),), order))
            s.answer("use", "permit", strength="mandatory")
            before = s.checkpoint()
            result = s.result()
            contrast = result["tie_comparison"]
            groups = contrast["wording_groups"]
            self.assertEqual([g["edition_count"] for g in groups], [2, 1, 1])
            self.assertEqual([g["representative"] for g in groups], ["a", "d", "c"])
            self.assertIn("2 of 3 combinations", _format_selection(result))
            self.assertIn("compare a c use", _format_selection(result))
            self.assertEqual(_compare_remaining(s, ["a", "c"], attribute="use")["rows"][0]["attribute_id"], "use")
            self.assertEqual(before, s.checkpoint())
            self.assertIsNone(result["recommended"])

    def test_tie_comparison_ignores_name_only_changes_and_inactive_questions(self):
        definitions = (definition("use"), definition("copy"),
                       definition("detail", activate_when={"copy": ("permit",)}))
        for changed in (False, True):
            snapshot = KnowledgeSnapshot.from_fixture(definitions, [
                {"id": "a", "name": "Alpha", "facts": {"use": "permit", "detail": "permit",
                    "copy": {"state": "conditional", "conditions": ["Credit Alpha"]}}},
                {"id": "b", "name": "Beta", "facts": {"use": "permit", "detail": "prohibit",
                    "copy": {"state": "conditional",
                             "conditions": ["Retain notice" if changed else "Credit Beta"]}}}])
            session = SelectionSession(snapshot)
            session.answer("use", "permit")
            if not changed:
                self.assertNotIn("tie_comparison", session.result())
                continue
            contrast = session.result()["tie_comparison"]
            self.assertEqual(contrast["comparison"], "different_conditions")
            self.assertEqual(contrast["attribute_id"], "copy")
            self.assertIn("Retain notice", _format_selection(session.result()))

    def test_close_questions_prefer_a_split_within_the_current_leaders(self):
        def build(complexity=1):
            definitions = (definition("first"), definition("alpha"), definition("beta", complexity=complexity))
            return SelectionSession(KnowledgeSnapshot.from_fixture(definitions, [
                {"id": key, "name": key, "facts": {"first": first, "alpha": alpha, "beta": beta}}
                for key, first, alpha, beta in (
                    ("a", "permit", "permit", "permit"),
                    ("b", "permit", "permit", "prohibit"),
                    ("c", "prohibit", "permit", "permit"),
                    ("d", "prohibit", "prohibit", "permit"),
                )]))
        session = build()
        progress = session.answer("first", "permit", strength="preference")
        self.assertEqual(progress["candidate_count"], 4)
        self.assertEqual(progress["next_question"]["id"], "beta")
        with patch.object(session, "comparison_candidates", wraps=session.comparison_candidates) as rank:
            self.assertEqual(session.next_question(), progress["next_question"])
            rank.assert_not_called()
        self.assertEqual(session.result()["top_evidence_tie_count"], 2)
        self.assertEqual(session.revise("first", "prohibit")["next_question"]["id"], "alpha")
        self.assertEqual(session.revise("first", "permit")["next_question"]["id"], "beta")
        self.assertEqual(build(2).answer("first", "permit")["next_question"]["id"], "alpha")

    def test_direct_scores_follow_eligible_ids_including_same_size_revisions(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("copy"), definition("host")), [
                {"id": key, "name": key, "facts": {"use": use, "copy": copy, "host": host}}
                for key, use, copy, host in (
                    ("a", "permit", "permit", "permit"),
                    ("b", "permit", "prohibit", "permit"),
                    ("c", "prohibit", "permit", "prohibit"),
                    ("d", "prohibit", "permit", "permit"),
                )])
        session = SelectionSession(snapshot)
        with patch.object(session, "_score_question", wraps=session._score_question) as score:
            first = session.next_question()
            self.assertEqual(score.call_count, 3)
            self.assertEqual(first, session.next_question())
            session.answer("use", "permit")
            self.assertEqual(score.call_count, 3)
            for state, expected in (("permit", "copy"), ("prohibit", "host"), ("permit", "copy")):
                before = score.call_count
                progress = session.revise("use", state, strength="mandatory")
                self.assertEqual(progress["candidate_count"], 2)
                self.assertEqual(progress["next_question"]["id"], expected)
                self.assertEqual(score.call_count, before + 2)
                self.assertEqual(session.next_question(), progress["next_question"])
                self.assertEqual(score.call_count, before + 2)

    def test_removing_and_reanswering_after_unsure_restores_the_scope_prompt(self):
        session = SelectionSession(KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {
                "use": {"state": "permit", "applicability": {"activity": "modify"}}}}]))
        session.answer("use", "permit", context={"activity": "modify"})
        session.answer_applicability("use", "activity", None)
        self.assertIsNone(session.next_question())
        session.remove("use")
        self.assertEqual(session.answer("use", "permit")["next_question"]["dimension"], "activity")

    def test_progress_follows_edits_to_nested_scope_and_matches_fresh_evidence(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": key, "name": key, "facts": {
                "use": {"state": state, "applicability": {"activity": "modify"}}}}
            for key, state in (("a", "permit"), ("b", "prohibit"))])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory", context={"activity": "modify"})
        self.assertEqual(session.progress()["candidate_count"], 1)
        session.answers["use"].context.clear()
        result = session.progress()
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["next_question"]["dimension"], "activity")
        self.assertEqual(result["tiers"]["excluded"], sum(
            row["tier"] == "excluded" for row in session.inspect_candidates()))

    def test_progress_reuses_only_current_mandatory_exclusions(self):
        from tools import selection_engine

        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("copy"), definition("use")), [
                {"id": label, "name": label, "facts": {
                    "copy": state, "use": {
                        "state": "permit", "applicability": {"activity": label}}}}
                for label, state in (("internal", "permit"), ("external", "prohibit"))
            ])
        session = SelectionSession(snapshot)
        session.answer("copy", "permit", strength="mandatory")
        session.answer("use", "permit", strength="mandatory")
        for choice in ("permit", "prohibit", "permit"):
            session.revise("copy", choice, strength="mandatory")
            records = session._candidate_records(include_evidence=False)
            # The revision menu withdraws use while preserving the current
            # copy constraint. Both menus can reuse unchanged outcomes.
            with patch.object(selection_engine, "_evaluate_one",
                              wraps=selection_engine._evaluate_one) as evaluate:
                question = session._next_question(records)
                menu = session._context_values("use", revising_dimension="activity")
                self.assertEqual(menu["activity"], {"internal" if choice == "permit" else "external"})
                evaluate.assert_not_called()
            self.assertEqual(question, session.next_question())
            self.assertIn("internal" if choice == "permit" else "external",
                          question["options"])
            self.assertNotIn("external" if choice == "permit" else "internal",
                             question["options"])
        session.remove("copy")
        self.assertTrue({"internal", "external"} <= set(session.next_question()["options"]))

    def test_top_evidence_ties_include_unshown_candidates_and_ignore_identity(self):
        from tools.licensing_cli import _format_selection
        candidates = [{"id": f"id-{i}", "name": f"Candidate {i}", "edition": str(i),
                       "facts": {"commercial_use": "permit"}} for i in range(13)]
        snap = KnowledgeSnapshot.from_fixture(
            (definition("commercial_use"), definition("notice")), candidates)
        session = SelectionSession(snap)
        self.assertEqual(session.result()["top_evidence_tie_count"], 0)
        session.answer("commercial_use", "permit")
        session.answer("notice", "permit")
        result = session.result()
        self.assertEqual(result["top_evidence_tie_count"], 13)
        self.assertEqual(len(result["best_supported"]), 10)
        saved = session.to_dict()
        view = session.browse_candidates()
        self.assertEqual(len(view["candidates"]), 13)
        self.assertEqual({item["rank"] for item in view["candidates"]}, {1})
        last = view["candidates"][-1]
        self.assertNotIn(last["id"], {item["id"] for item in result["best_supported"]})
        self.assertEqual(session.browse_candidates(last["id"].upper())["candidates"], [last])
        self.assertEqual(last["outcomes"], {"commercial_use": "supported", "notice": "unknown"})
        self.assertEqual(session.to_dict(), saved)
        self.assertIsNone(result["recommended"])
        human = _format_selection(result)
        self.assertIn("13 candidates share the highest evidence rank", human)
        self.assertIn("Comparing three of 13", human)
        self.assertIn("Still to verify: notice", human)
        self.assertIn("unknown or outside scope 1", human)
        session.revise("commercial_use", "prohibit", strength="mandatory")
        self.assertEqual(session.result()["top_evidence_tie_count"], 0)
        self.assertEqual(session.browse_candidates()["candidates"], [])

    def test_browsing_uses_full_population_rank_and_preserves_missing_evidence(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("run"),), [
            {"id": "a", "name": "One", "facts": {"run": "permit"}},
            {"id": "b", "name": "Two", "facts": {"run": "permit"}},
            {"id": "c", "name": "Three", "facts": {}},
            {"id": "d", "name": "Four", "facts": {"run": "prohibit"}}])
        session = SelectionSession(snapshot)
        self.assertTrue(all(row["rank"] is None for row in session.browse_candidates()["candidates"]))
        session.answer("run", "permit", strength="mandatory")
        view = session.browse_candidates("three")
        self.assertEqual((view["candidate_count"], view["match_count"]), (3, 1))
        self.assertEqual(view["candidates"][0]["rank"], 3)
        self.assertEqual(view["candidates"][0]["outcomes"], {"run": "unknown"})
        self.assertEqual(session.browse_candidates("Four")["match_count"], 0)
        session.revise("run", "prohibit")
        self.assertEqual(session.browse_candidates("Four")["candidates"][0]["rank"], 1)

    def test_top_evidence_count_does_not_promote_an_uncertain_match(self):
        session = SelectionSession(fixture())
        session.answer("commercial_use", "permit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["top_evidence_tie_count"], 1)
        self.assertEqual(result["best_supported"][0]["id"], "a")
        self.assertFalse(result["unique"])
        self.assertIsNone(result["recommended"])


    def test_liability_limitation_distinguishes_required_from_conditional(self):
        identifier = uuid4().hex
        question = definition("liability_limit", options=(
            "require", "conditional", "explicit_absence", "no_preference"))
        claim = {
            "id": "fixture-loss-limit", "revision": 1, "subject": "e-" + identifier,
            "predicate": "liability-limitation", "category": "normative",
            "polarity": "affirmative", "modality": "required",
            "scope": {"licensing-attribute": question.id},
            "statement": "The fixture limits liability for specified losses.",
            "conditions": [], "limitations": ["Specified losses only."],
        }
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": [{"id": identifier, "name": "Synthetic publication",
                          "kind": "license", "state": "active",
                          "identity_scope": {}, "crosswalks": []}],
            "claims": [{"claim": claim, "dependencies": []}]}
        for state, modality in (("require", "required"), ("conditional", "conditional")):
            claim["modality"] = modality
            claim["value"] = json.dumps({
                "schema": "software-commons/license-attribute-v1", "state": state,
                "conditions": ["Only on distribution"] if state == "conditional" else [],
                "applicability": {}})
            snapshot = KnowledgeSnapshot._from_pinned_export(export, (question,))
            fact, = snapshot.candidates[0].facts[question.id]
            self.assertEqual(fact.state, state)
            self.assertIn("Specified losses only.", fact.limitations)
            claim["modality"] = "conditional" if state == "require" else "required"
            with self.assertRaisesRegex(DataError, "invalid normalized claim state or modality"):
                KnowledgeSnapshot._from_pinned_export(export, (question,))

    def test_reviewed_mapping_projects_textual_omission_without_grant(self):
        identifier = uuid4().hex
        source_ref = {"kind": "claim", "id": "bounded-topic-search", "revision": 1}
        mapping_ref = {"kind": "claim", "id": "bounded-topic-mapping", "revision": 1}
        source = {
            **source_ref, "predicate": "explicit-absence", "category": "normative",
            "polarity": "affirmative", "modality": "conditional",
            "subject": "e-" + identifier,
            "scope": {"edition": "fixture", "material": "software", "activity": "training"},
            "value": "no-express-training-term", "statement": "No express training term in this exact fixture.",
            "conditions": ["Only the exact fixture text was searched."], "limitations": [],
        }
        binding_value = {"schema": "software-commons/attribute-binding-v1",
                         "source_claim": source_ref, "attribute_id": "ai_training",
                         "state": "not_addressed", "conditions": [], "applicability": {}}
        mapping = {
            **mapping_ref, "predicate": "attribute-mapping", "category": "derived",
            "polarity": "affirmative", "modality": "descriptive",
            "subject": "e-" + identifier,
            "scope": {"edition": "fixture", "material": "software",
                      "activity": "training", "licensing-attribute": "ai_training"},
            "value": json.dumps(binding_value), "statement": "Map only the exact textual omission.",
            "conditions": [], "limitations": [],
        }
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified", "release": "fixture",
            "source_commit": "a" * 40},
            "entities": [{"id": identifier, "name": "Synthetic publication",
                          "kind": "license", "state": "active",
                          "identity_scope": {"edition": "fixture"}, "crosswalks": []}],
            "claims": [{"claim": source, "dependencies": [{
                "kind": "dependency", "id": "source-support", "revision": 1,
                "claim": source_ref,
                "basis": {"kind": "source", "id": "fixture-source", "revision": 1},
                "relation": "support", "citation": {
                    "locator": "complete fixture", "modality": "conditional"}}]},
                       {"claim": mapping, "dependencies": [{
                           "kind": "dependency", "id": "mapping-premise", "revision": 1,
                           "claim": mapping_ref, "basis": source_ref, "relation": "premise"}]}]}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, (definition("ai_training"),))
        fact = snapshot.candidates[0].facts["ai_training"][0]
        self.assertEqual((fact.state, fact.projection["kind"]),
                         ("not_addressed", "reviewed-binding"))
        session = SelectionSession(snapshot)
        session.answer("ai_training", "permit", strength="mandatory",
                       context={"edition": "fixture", "material": "software",
                                "activity": "training"})
        self.assertEqual(session.inspect_candidates()[0]["tier"], "unresolved")
        self.assertEqual(session.result()["candidate_count"], 1)

        source["predicate"] = "textual-omission"
        omitted = KnowledgeSnapshot._from_pinned_export(export, (definition("ai_training"),))
        self.assertEqual(omitted.candidates[0].facts["ai_training"][0].state, "not_addressed")
        for decision in ("permit", "prohibit"):
            session = SelectionSession(omitted)
            session.answer("ai_training", decision, strength="mandatory",
                           context={"edition": "fixture", "material": "software",
                                    "activity": "training"})
            self.assertEqual(session.inspect_candidates()[0]["tier"], "unresolved")
        for invalid in ("explicit_absence", "conditional", "unresolved", "inapplicable",
                        "permit", "require", "prohibit"):
            with self.subTest(omission_state=invalid), self.assertRaises(DataError):
                mapping["value"] = json.dumps({**binding_value, "state": invalid})
                KnowledgeSnapshot._from_pinned_export(export, (definition("ai_training"),))
        mapping["value"] = json.dumps(binding_value)

        # A reviewed partial answer to a compound question remains an
        # evidence-bearing unknown and cannot eliminate this candidate.
        source["predicate"] = "partial-coverage"
        source["category"] = "normative"
        source["modality"] = "conditional"
        source["statement"] = "The source covers only part of the training question."
        binding_value["state"] = "unresolved"
        mapping["value"] = json.dumps(binding_value)
        partial = KnowledgeSnapshot._from_pinned_export(
            export, (definition("ai_training"),))
        self.assertEqual(partial.candidates[0].facts["ai_training"][0].state,
                         "unresolved")
        session = SelectionSession(partial)
        session.answer("ai_training", "permit", strength="mandatory",
                       context={"edition": "fixture", "material": "software",
                                "activity": "training"})
        self.assertEqual(session.inspect_candidates()[0]["tier"], "unresolved")

    def test_selected_textual_omission_does_not_decide_practical_permission(self):
        identifier = uuid4().hex
        claim = {
            "id": "bounded-ai-topic-omission", "revision": 1,
            "predicate": "explicit-absence", "category": "derived",
            "polarity": "affirmative", "modality": "descriptive",
            "subject": "e-" + identifier,
            "scope": {"licensing-attribute": "ai_training"},
            "value": json.dumps({"schema": "software-commons/license-attribute-v1",
                                 "state": "not_addressed", "conditions": [],
                                 "applicability": {}}),
            "statement": "The exact publication does not address AI training.",
            "conditions": [], "limitations": ["This says nothing about practical permission."],
        }
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": "fixture", "source_commit": "a" * 40},
            "entities": [{"id": identifier, "name": "Synthetic publication",
                          "kind": "license", "state": "active",
                          "identity_scope": {}, "crosswalks": []}],
            "claims": [{"claim": claim, "dependencies": []}]}
        question = definition("ai_training")
        snapshot = KnowledgeSnapshot._from_pinned_export(export, (question,))
        session = SelectionSession(snapshot)
        session.answer("ai_training", "permit", strength="mandatory")
        evaluation = session.inspect_candidates()[0]["evaluations"]["ai_training"]
        self.assertEqual(evaluation["outcome"], "unknown")
        self.assertIn("practical permission", evaluation["reason"])
        self.assertEqual(session.result()["candidate_count"], 1)
        self.assertIsNone(session.next_question())
        self.assertEqual(session.inspect_profile(identifier)["textual_omission_attribute_count"], 1)
        self.assertEqual(session.inspect_profile(identifier)["substantive_fact_attribute_count"], 0)
        mixed = SelectionSession(KnowledgeSnapshot.from_fixture((question,), [{
            "id": "mixed", "name": "Mixed synthetic facts", "facts": {
                "ai_training": [
                    {"state": "not_addressed", "conditions": ["after notice"]},
                    {"state": "permit"},
                ]},
        }]))
        self.assertEqual(mixed.condition_sets("ai_training"), ())
        self.assertEqual(mixed.inspect_profile("mixed")["textual_omission_attribute_count"], 1)
        self.assertEqual(mixed.inspect_profile("mixed")["substantive_fact_attribute_count"], 1)
        with self.assertRaisesRegex(DataError, "invalid normalized claim state or modality"):
            KnowledgeSnapshot._from_pinned_export(
                {**export, "claims": [{"claim": {**claim, "predicate": "permission"},
                                         "dependencies": []}]}, (question,))

    def test_profile_exposes_every_cell_without_promoting_missing_or_scoped_facts(self):
        snapshot = KnowledgeSnapshot.from_fixture((
            definition("use"), definition("share"), definition("notice")), (
            {"id": "one", "name": "One", "facts": {
                "use": "permit",
                "share": {"state": "conditional", "scope": {
                    "activity": "redistribute-source", "material": "covered-source"},
                    "applicability": {"activity": "redistribute-source"}}}},
            {"id": "exception", "name": "Exception", "kind": "exception"},
        ))
        session = SelectionSession(snapshot)
        profile = session.inspect_profile("one")
        self.assertEqual(session.progress()["candidates_without_decision_facts"], 0)
        self.assertEqual(profile["attribute_count"], 3)
        self.assertEqual(profile["fact_bearing_attribute_count"], 2)
        self.assertEqual(profile["substantive_fact_attribute_count"], 2)
        self.assertEqual(profile["no_substantive_fact_attribute_count"], 1)
        self.assertEqual(profile["scoped_fact_count"], 1)
        self.assertEqual(profile["missing_fact_count"], 1)
        cells = {cell["attribute_id"]: cell for cell in profile["cells"]}
        self.assertEqual(cells["use"]["fact_status"], "unscoped_fact")
        self.assertEqual(cells["share"]["fact_status"], "scoped_fact")
        self.assertEqual(cells["share"]["required_context_dimensions"],
                         ["activity", "material"])
        self.assertEqual(cells["notice"]["fact_status"], "no_fact")
        self.assertEqual(cells["notice"]["facts"], [])
        with self.assertRaisesRegex(DataError, "unknown active license candidate"):
            session.inspect_profile("exception")

    def test_explicit_omission_conflicts_when_conditioned_duty_scope_matches(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("notice", options=(
            "require", "explicit_absence", "no_preference")),), [{
                "id": "notice-required", "name": "Synthetic Notice", "facts": {
                    "notice": {"state": "require", "conditions": ["retain notice"],
                               "scope": {"material": "covered source",
                                         "activity": "redistribute-source"}}}}])
        session = SelectionSession(snapshot)
        session.answer("notice", "explicit_absence", strength="mandatory")
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["notice"]["outcome"],
                         "conditional")
        session.revise("notice", "explicit_absence", strength="mandatory",
                       context={"material": "covered source",
                                "activity": "redistribute-source"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["notice"]["outcome"],
                         "conflict")
        self.assertEqual(session.result()["candidate_count"], 0)

    def test_inapplicable_fact_requires_its_qualified_scope(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use_software"),), [
            {"id": "network-only", "name": "Synthetic Network Only", "facts": {
                "use_software": {"state": "inapplicable",
                                 "applicability": {"activity": "network-use"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]
                         ["use_software"]["outcome"], "unknown")
        self.assertEqual(session.result()["candidate_count"], 1)
        session.revise("use_software", "permit", context={"activity": "network-use"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]
                         ["use_software"]["outcome"], "inapplicable")

    def test_matching_inapplicability_blocks_grant_but_other_scope_does_not(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use_software"),), [
            {"id": "opposed", "name": "Opposed", "facts": {"use_software": [
                {"state": "permit", "applicability": {"activity": "use"}},
                {"state": "inapplicable", "applicability": {"activity": "use"}},
            ]}},
            {"id": "other-scope", "name": "Other scope", "facts": {"use_software": [
                {"state": "permit", "applicability": {"activity": "use"}},
                {"state": "inapplicable", "applicability": {"activity": "network-use"}},
            ]}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory",
                       context={"activity": "use"})
        inspected = {row["id"]: row for row in session.inspect_candidates()}
        self.assertEqual(inspected["opposed"]["evaluations"]["use_software"]["outcome"],
                         "unknown")
        self.assertEqual(inspected["opposed"]["tier"], "unresolved")
        self.assertEqual(inspected["other-scope"]["evaluations"]["use_software"]["outcome"],
                         "supported")
        self.assertEqual(inspected["other-scope"]["tier"], "demonstrated")
        self.assertIsNone(session.result()["recommended"])
        self.assertEqual(session.result()["front_runners"][0]["id"], "other-scope")

    def test_conditional_inapplicability_does_not_hide_competing_grant(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use_software"),), [
            {"id": "conditional-absence", "name": "Conditional absence",
             "facts": {"use_software": [
                 {"state": "permit", "applicability": {"activity": "use"}},
                 {"state": "inapplicable", "conditions": ["only if archived"],
                  "applicability": {"activity": "use"}},
             ]}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory",
                       context={"activity": "use"})
        row = session.inspect_candidates()[0]
        evaluation = row["evaluations"]["use_software"]
        self.assertEqual(evaluation["outcome"], "unknown")
        self.assertEqual({item["evaluation_outcome"] for item in evaluation["evidence"]},
                         {"supported", "conditional"})
        self.assertEqual(session.result()["candidate_count"], 1)

    def test_other_situation_and_literal_context_keep_unlisted_fact_unknown(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "mixed", "name": "Mixed", "facts": {"use": [
                {"state": "permit"},
                {"state": "permit", "applicability": {"activity": "covered-use"}},
            ]}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.progress()["next_question"]["id"],
                         "use.context.activity")
        session.answer_applicability("use", "activity", "other")
        action_outcome = session.inspect_candidates()[0]["evaluations"]["use"]["outcome"]
        self.assertEqual(action_outcome, "unknown")
        session.revise("use", "permit", strength="mandatory",
                       context={"activity": "unlisted-use"})
        literal_outcome = session.inspect_candidates()[0]["evaluations"]["use"]["outcome"]
        self.assertEqual(literal_outcome, action_outcome)

    def test_partial_finding_stays_open_alongside_scoped_inapplicability(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.licensing_cli import _format_assessments
        partial = AttributeFact("unresolved", applicability={"activity": "sharing"},
                                projection={"source_predicate": "partial-coverage"},
                                statement="Only some ways of sharing changes are covered.")
        outside = AttributeFact("inapplicable", applicability={"activity": "sharing"})
        snapshot = KnowledgeSnapshot("fixture", (definition("use"),), (
            LicenseCandidate("a", "A", "1", (), {"use": (outside, partial)}),
            LicenseCandidate("b", "B", "1", (), {}),
            LicenseCandidate("c", "C", "1", (), {"use": (partial, outside)}),
        ), "synthetic")
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory", context={"activity": "sharing"})
        batch = session.assess_candidates(["a", "b", "c"])
        cells = batch["assessment_rows"][0]["cells"]
        row, = session.result()["open_findings"]
        self.assertEqual(row["single_partial_gap_ids"], ["a", "c"])
        self.assertIn("partial answer: use (2)", _format_selection(session.result()))
        self.assertEqual([c["outcome"] for c in cells], ["unknown"] * 3)
        self.assertEqual([c.get("partial_coverage", False) for c in cells], [True, False, True])
        self.assertIn("1. unknown (partial answer) | 2. unknown | 3. unknown (partial answer)",
                      _format_assessments(batch))
        self.assertEqual(session.remaining_ids(), {"a", "b", "c"})
        session.revise("use", "permit", strength="mandatory", context={"activity": "running"})
        changed = session.assess_candidates(["a", "b"])
        self.assertEqual(changed["assessment_rows"][0]["cells"][0]["outcome"], "inapplicable")
        self.assertNotIn("partial answer", _format_assessments(changed))
        self.assertNotIn("single_partial_gap_ids", session.result()["open_findings"][0])

    def test_partial_finding_does_not_hide_an_opposing_term_in_the_same_scope(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        partial = AttributeFact("unresolved", projection={"source_predicate": "partial-coverage"})
        term = AttributeFact("prohibit", applicability={"material": "covered-copy"})
        snapshot = KnowledgeSnapshot("fixture", (definition("share"),), (
            LicenseCandidate("a", "A", "1", (), {"share": (term, partial)}),
            LicenseCandidate("b", "B", "1", (), {"share": (partial,)})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer("share", "permit", strength="mandatory", context={"material": "covered-copy"})
        first = session.assess_candidate("a")["candidate"]
        self.assertEqual(first["tier"], "unresolved")
        evaluation = first["evaluations"]["share"]
        self.assertEqual(evaluation["outcome"], "unknown")
        self.assertTrue(evaluation.get("possible_conflict"))
        self.assertIn("opposes", evaluation["reason"])
        self.assertEqual(first["possible_conflicts"], ["share"])
        self.assertEqual(session.assess_candidate("b")["candidate"]["possible_conflicts"], [])
        for strength, material in (("mandatory", "separate-patch"), ("preference", "covered-copy")):
            session.revise("share", "permit", strength=strength, context={"material": material})
            self.assertEqual(session.assess_candidate("a")["candidate"]["possible_conflicts"], [])

    def test_partial_gap_index_counts_only_single_mandatory_evidence_gaps(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        partial = AttributeFact("unresolved", projection={"source_predicate": "partial-coverage"})
        restriction = AttributeFact("conditional", conditions=("For evaluation.",),
                                    projection={"source_predicate": "restriction"})
        permission = AttributeFact("conditional", conditions=("For evaluation.",),
                                   projection={"source_predicate": "permission"})
        snapshot = KnowledgeSnapshot("fixture", (definition("use"), definition("share")), tuple(
            LicenseCandidate(key, key, "1", (), {"use": (partial,), "share": facts})
            for key, facts in (("a", (permission,)), ("b", (restriction,)), ("c", (partial,)))), "synthetic")
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        session.answer("share", "permit", strength="mandatory")
        before = session.checkpoint()
        rows = {r["attribute"]: r for r in session.result()["open_findings"]}
        self.assertEqual(rows["use"]["single_partial_gap_ids"], ["a"])
        self.assertNotIn("single_partial_gap_ids", rows["share"])
        self.assertEqual(session.checkpoint(), before)
        session.revise("use", "permit", strength="preference")
        rows = {r["attribute"]: r for r in session.result()["open_findings"]}
        self.assertNotIn("single_partial_gap_ids", rows["use"])
        self.assertEqual(rows["share"]["single_partial_gap_ids"], ["c"])

    def test_scoped_absence_alone_offers_applicability_resolution(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "absence", "name": "Absence", "facts": {"use": {
                "state": "inapplicable",
                "applicability": {"activity": "covered-use"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.progress()["next_question"]["id"],
                         "use.context.activity")
        session.answer_applicability("use", "activity", "covered-use")
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use"]["outcome"],
                         "inapplicable")

    def test_unsure_activity_still_asks_material_for_scoped_fact(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "two-scopes", "name": "Two scopes", "facts": {"use": {
                "state": "permit",
                "applicability": {"activity": "covered-use",
                                  "material": "covered-source"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.next_question()["dimension"], "activity")
        session.answer_applicability("use", "activity", "unsure")
        self.assertEqual(session.next_question()["dimension"], "material")
        session.answer_applicability("use", "material", "other")
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use"]["outcome"],
                         "inapplicable")

    def test_direct_selected_snapshot_cannot_enter_selection_session(self):
        unchecked = KnowledgeSnapshot("fixture", (definition("use"),), (),
                                      "selected-sces", "a" * 40)
        with self.assertRaisesRegex(DataError, "validated qualified export"):
            SelectionSession(unchecked)

    def test_explicit_edition_context_cannot_match_another_edition(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "edition-two", "name": "Edition Two", "edition": "v2",
             "facts": {"use": {"state": "permit", "scope": {
                 "edition": "v2", "material": "software"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory",
                       context={"material": "software", "edition": "v1"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use"]["outcome"],
                         "inapplicable")
        session.revise("use", "permit", context={"material": "software", "edition": "v2"})
        self.assertEqual(session.result()["recommended"]["id"], "edition-two")

    def test_wrong_edition_is_inapplicable_before_missing_activity(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "edition-two", "name": "Edition Two", "edition": "v2",
             "facts": {"use": {"state": "conditional", "conditions": ["for covered use"],
                                "scope": {"edition": "v2"},
                                "applicability": {"activity": "covered-use"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "conditional", strength="mandatory",
                       conditions=("for covered use",),
                       context={"material": "software", "edition": "v1"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use"]["outcome"],
                         "inapplicable")

    def test_new_scope_dimensions_default_to_uncertainty(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use_software"),), (
            {"id": "a", "name": "Synthetic A", "facts": {
                "use_software": {"state": "permit",
                                 "scope": {"future-scope": "limited"}}}},
        ))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        self.assertEqual(session.inspect_candidates()[0]["tier"], "conditional")
        self.assertIsNone(session.result()["recommended"])

    def test_revision_preserves_requirement_strength_without_override(self):
        session = SelectionSession(fixture())
        session.answer("commercial_use", "permit", strength="mandatory")
        session.revise("commercial_use", "no_preference")
        self.assertEqual(session.answers["commercial_use"].strength, "mandatory")
        session.revise("commercial_use", "conditional",
                       conditions=["below threshold"])
        self.assertEqual(session.answers["commercial_use"].strength, "mandatory")
        self.assertEqual(session.answers["commercial_use"].conditions,
                         ("below threshold",))

    def test_no_substantive_answer_cannot_recommend_single_candidate(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": "permit"}},
        ])
        session = SelectionSession(snapshot)
        result = session.result()
        self.assertEqual(result["status"], "no_substantive_answers")
        self.assertIsNone(result["recommended"])
        self.assertEqual(result["tiers"]["unassessed"], 1)
        session.answer("use", "no_preference", strength="mandatory")
        result = session.result()
        self.assertEqual(result["status"], "no_substantive_answers")
        self.assertIsNone(result["recommended"])

    def test_preference_unknown_blocks_unique_superiority(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": "permit"}},
            {"id": "b", "name": "B", "facts": {}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="preference")
        result = session.result()
        self.assertEqual(result["candidates_without_decision_facts"], 1)
        self.assertEqual(result["decision_gap_candidates"], [{"id": "b", "name": "B"}])
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["status"], "supported_with_uncertainty")
        self.assertIsNone(result["recommended"])
        self.assertFalse(result["unique"])
        self.assertEqual(result["front_runners"][0]["id"], "a")
        self.assertEqual(result["best_supported"][0]["id"], "a")
        self.assertEqual(result["tiers"]["unresolved"], 1)

    def test_optional_requirements_ignore_silence_after_the_only_substantive_edition_leaves(self):
        items = [{"id": key, "name": key, "facts": {"use": use, "share": share}}
                 for key, use, share in (("silent", "permit", "not_addressed"),
                                         ("unknown", "permit", "unresolved"),
                                         ("restricted", "prohibit", "prohibit"))]
        session = SelectionSession(KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("share")), items))
        progress = session.answer("use", "permit", strength="mandatory")
        self.assertEqual(progress["candidate_count"], 2)
        self.assertIsNone(progress["next_question"])
        self.assertEqual(progress["optional_requirements"], [])
        self.assertEqual(session.result()["optional_requirements"], [])
        # An explicit request remains possible. Silence cannot eliminate either edition.
        self.assertEqual(session.answer("share", "permit", strength="mandatory")["candidate_count"], 2)
        self.assertEqual(session.remaining_ids(), {"silent", "unknown"})

    def test_tied_open_findings_distinguish_silence_scope_and_missing_evidence(self):
        candidates = [{"id": key, "name": key, "facts": {"use": value} if value else {}}
                      for key, value in (
                          ("silent", "not_addressed"), ("partial", "unresolved"), ("gap", None),
                          ("excluded", "prohibit"), ("terms", "conditional"),
                          ("mixed", ["permit", "unresolved"]),
                          ("scope", {"state": "permit", "applicability": {"activity": "copy"}}))]
        session = SelectionSession(KnowledgeSnapshot.from_fixture((definition("use"),), candidates))
        session.answer("use", "permit", strength="mandatory")
        before = session.checkpoint()
        result = session.result()
        row, = result["open_findings"]
        self.assertEqual(row["edition_count"], 6)
        self.assertEqual(row["only_open_answer"], 6)
        self.assertEqual({k: v["count"] for k, v in row["reasons"].items()},
                         {"textual_silence": 1, "no_finding": 1, "unresolved_finding": 1,
                          "conditional": 2, "other_uncertainty": 1})
        self.assertIn("1 text silent", _format_selection(result))
        self.assertIsNone(result["recommended"])
        self.assertEqual(before, session.checkpoint())
        session.revise("use", "permit", context={"activity": "run"})
        row, = session.result()["open_findings"]
        self.assertEqual(row["reasons"]["inapplicable"]["example_id"], "scope")
        session.revise("use", "no_preference")
        self.assertNotIn("open_findings", session.result())

    def test_inspection_counts_open_answers_beyond_display_without_breaking_ties(self):
        candidates = [
            {"id": "lead", "name": "Lead", "facts": {"use": "permit", "modify": "permit"}},
            {"id": "partial", "name": "Partial", "facts": {"modify": "permit",
             "use": {"state": "conditional", "conditions": ["Include notice."]}}},
            {"id": "excluded", "name": "Excluded", "facts": {"use": "prohibit"}},
            {"id": "second", "name": "Second", "facts": {"use": "permit", "modify": "prohibit"}},
            *({"id": str(i), "name": f"Unknown {i}"} for i in range(15)),
        ]
        session = SelectionSession(KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("modify")), candidates))
        session.answer("use", "permit", strength="mandatory")
        self.assertNotIn("leading_match", session.result())
        session.answer("modify", "permit", strength="preference")
        before = session.to_dict()
        result = session.result()
        self.assertEqual(result["leading_match"]["id"], "lead")
        self.assertIsNone(result["recommended"])
        self.assertFalse(result["unique"])
        self.assertEqual(result["uncertain_alternatives_count"], 16)
        required, preferred = result["uncertainty_review"]
        self.assertEqual(required, dict(attribute="use", strength="mandatory", conditional=1,
                                        unknown=15, inapplicable=0, edition_count=16,
                                        only_open_answer=1, example_id="partial"))
        self.assertEqual(preferred["edition_count"], 15)
        self.assertEqual(preferred["only_open_answer"], 0)
        text = _format_selection(result)
        self.assertIn("Leading edition for inspection only", text)
        self.assertNotIn("Other candidates: Lead", text)
        self.assertEqual(session.to_dict(), before)
        session.revise("modify", "no_preference")
        self.assertNotIn("uncertainty_review", session.result())

    def test_leader_evidence_excludes_other_scopes_and_preserves_preference_conflicts(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        def fact(identifier, state, activity):
            return AttributeFact(state, applicability={"activity": activity},
                                 claim={"id": identifier, "kind": "claim", "revision": 1},
                                 statement="Finding for " + identifier, limitations=("Shared limit.",))
        use = (fact("inside", "permit", "public"), fact("outside", "prohibit", "private"))
        copy = (fact("copy-limit", "prohibit", "public"),)
        snapshot = KnowledgeSnapshot("fixture", (definition("use"), definition("copy")), (
            LicenseCandidate("a", "A", "1", (), {"use": use, "copy": copy}),
            LicenseCandidate("b", "B", "1", (), {"use": (fact("private", "permit", "private"),)})),
            "synthetic")
        session = SelectionSession(snapshot)
        session.answer("copy", "permit", strength="preference", context={"activity": "public"})
        session.answer("use", "permit", strength="mandatory", context={"activity": "public"})
        result = session.result()
        self.assertIsNone(result["recommended"])
        contrast, = result["ranking_comparisons"]
        row, = [r for r in contrast["differences"] if r["attribute_id"] == "use"]
        self.assertEqual([r["id"] for r in row["left_claims"]], ["inside"])
        self.assertEqual([r["id"] for r in row["left_outside_scope_claims"]], ["outside"])
        self.assertEqual(row["right_claims"], [])
        self.assertEqual([r["id"] for r in row["right_outside_scope_claims"]], ["private"])
        text = _format_selection(result)
        self.assertIn("Finding for inside [inside@1]", text)
        self.assertNotIn("Finding for outside", text)
        self.assertIn("Outside this scope: outside@1", text)
        self.assertIn("preference permit · conflict", text)
        self.assertEqual(text.count("Shared limit."), 1)
        self.assertLess(text.index("mandatory permit · supported"), text.index("preference permit · conflict"))

    def test_known_preference_can_establish_unique_superiority(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": "permit"}},
            {"id": "b", "name": "B", "facts": {"use": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="preference")
        result = session.result()
        self.assertEqual(result["recommended"]["id"], "a")
        self.assertTrue(result["unique"])
        self.assertEqual([item["id"] for item in result["alternatives"]], ["b"])
        self.assertEqual(result["recommended"]["known_terms"]["use"][0]["state"], "permit")
        contrast, = result["ranking_comparisons"]
        self.assertEqual((contrast["left"], contrast["right"], contrast["ranking_basis"]), ("a", "b", "tier"))
        difference, = contrast["differences"]
        row, = session.compare_profiles("a", "b")["rows"]
        for key in ("classification", "comparison", "relevance", "left_evaluation", "right_evaluation"):
            self.assertEqual(difference[key], row[key])
        self.assertEqual(difference["relevance"], "preference")
        self.assertEqual(difference["requested"], "permit")
        self.assertIn("preference: permit", _format_selection(result))
        self.assertIn("restriction difference", _format_selection(result))

    def test_ranking_contrasts_only_use_active_differences_and_cannot_force_a_recommendation(self):
        session = SelectionSession(KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("modify"), definition("copy")), [
                {"id": "a", "name": "Same", "facts": {"use": "permit", "modify": "permit", "copy": "prohibit"}},
                {"id": "b", "name": "Same", "facts": {"use": "permit", "modify": "prohibit", "copy": "permit"}},
                {"id": "gap", "name": "Gap", "facts": {"use": "permit"}},
                {"id": "out", "name": "Out", "facts": {"use": "prohibit"}},
            ]))
        session.answer("use", "permit", strength="mandatory")
        self.assertNotIn("ranking_comparisons", session.result())
        session.answer("modify", "permit", strength="preference")
        session.answer("copy", "no_preference")
        before = session.checkpoint()
        result = session.result()
        self.assertIsNone(result["recommended"])
        first, second = result["ranking_comparisons"]
        self.assertEqual(first["ranking_basis"], "preference_matches")
        self.assertEqual([first["right"], second["right"]], ["b", "gap"])
        self.assertEqual([d["attribute_id"] for d in first["differences"]], ["modify"])
        self.assertEqual(second["differences"][0]["classification"], "insufficient_evidence")
        self.assertEqual(second["differences"][0]["right_claims"], [])
        self.assertIn("Same (a)", _format_selection(result))
        self.assertEqual(before, session.checkpoint())

    def test_question_distinguishes_conditioned_from_unconditional_permission(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "plain", "name": "Plain", "facts": {"use": "permit"}},
            {"id": "conditioned", "name": "Conditioned", "facts": {
                "use": {"state": "permit", "conditions": ["Include notice"]}}},
        ])
        session = SelectionSession(snapshot)
        self.assertEqual(session.next_question()["id"], "use")
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.inspect_candidates()[0]["id"], "plain")
        self.assertEqual(session.inspect_candidates()[1]["tier"], "conditional")

    def test_unselected_second_attribute_consequence_is_hidden(self):
        explained = AttributeDefinition(
            id="use", category="usage", question="May users run it?", complexity=1,
            options=("permit", "prohibit", "no_preference"),
            consequences={"permit": "Unqualified legal effect assertion."})
        candidates = KnowledgeSnapshot.from_fixture((explained,), [
            {"id": "a", "name": "A", "facts": {"use": "permit"}},
            {"id": "b", "name": "B", "facts": {"use": "prohibit"}},
        ]).candidates
        snapshot = KnowledgeSnapshot("synthetic-unselected", (explained,),
                                     candidates, "synthetic", None,
                                     "unqualified-working-tree")
        question = SelectionSession(snapshot).next_question()
        self.assertEqual(question["id"], "use")
        self.assertEqual(question["consequences"], {})

    def test_unselected_cure_consequence_is_hidden_in_selection(self):
        shared = load_definitions(Path(__file__).resolve().parents[1]
                                  / "licensing/attributes/v1.json")
        chosen = tuple(item for item in shared if item.id in {
            "termination_for_breach", "reinstatement_after_cure"})
        snapshot = KnowledgeSnapshot("synthetic-unselected", chosen, (
            KnowledgeSnapshot.from_fixture(chosen, [
                {"id": "one", "name": "One", "facts": {
                    "reinstatement_after_cure": "permit"}},
                {"id": "two", "name": "Two", "facts": {
                    "reinstatement_after_cure": "prohibit"}},
            ]).candidates
        ), "synthetic", None, "unqualified-working-tree")
        session = SelectionSession(snapshot)
        session.answer("termination_for_breach", "require")
        question = session.next_question()
        self.assertEqual(question["id"], "reinstatement_after_cure")
        self.assertNotIn("explicit_absence", question["consequences"])

    def test_conditional_termination_keeps_cure_choice_applicable(self):
        shared = load_definitions(Path(__file__).resolve().parents[1]
                                  / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(shared, [
            {"id": "one", "name": "One", "facts": {}}
        ])
        session = SelectionSession(snapshot)
        session.answer("termination_for_breach", "conditional")
        session.answer("reinstatement_after_cure", "permit")
        self.assertIn("reinstatement_after_cure", session.answers)

    def test_conditional_alternative_precedes_known_preference_conflict(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "contrary", "name": "A Contrary", "facts": {"use": "prohibit"}},
            {"id": "conditional", "name": "Z Conditional", "facts": {
                "use": {"state": "conditional", "conditions": ["Only for research"]}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="preference")
        result = session.result()
        self.assertEqual(result["best_supported"][0]["id"], "conditional")
        self.assertEqual(result["alternatives"][0]["id"], "conditional")
        self.assertEqual(result["best_supported"][1]["tier"], "preference_conflict")
        self.assertEqual(result["top_evidence_tie_count"], 1)
        summary = _format_selection(result)
        before, after = summary.split("Lower-ranked alternative — ")
        self.assertIn("Z Conditional", before)
        self.assertNotIn("A Contrary", before)
        self.assertIn("A Contrary", after)

    def test_full_active_population_and_adaptive_question(self):
        session = SelectionSession(fixture())
        progress = session.progress()
        self.assertEqual(progress["population_count"], 4)
        self.assertEqual(progress["candidate_count"], 4)
        self.assertEqual(progress["next_question"]["id"], "commercial_use")
        self.assertEqual(progress["next_question"]["known_candidates"], 3)

    def test_question_score_reuses_unmatched_conditions_without_losing_sibling_uncertainty(self):
        from tools import selection_engine

        question = definition("use_software", direction="grant")
        candidates = [{"id": str(i), "name": str(i), "facts": {"use_software": {
            "state": "conditional", "conditions": ["notice", str(i)]}}} for i in range(32)]
        candidates.extend([
            {"id": "same", "name": "Same", "facts": {"use_software": {
                "state": "conditional", "conditions": ["0", "notice"]}}},
            {"id": "mixed", "name": "Mixed", "facts": {"use_software": [
                {"state": "conditional", "conditions": ["notice", "1"]}, "unresolved"]}},
        ])
        session = SelectionSession(KnowledgeSnapshot.from_fixture((question,), candidates))
        with patch.object(selection_engine, "_evaluate_one", wraps=selection_engine._evaluate_one) as evaluate:
            score = session._score_question(question, candidates)
        self.assertLessEqual(evaluate.call_count, 4 * len(candidates))
        self.assertEqual(score["distinct_known_states"], 32)
        self.assertEqual(score["known_candidates"], 33)
        self.assertEqual(score["unknown_candidates"], 1)
        self.assertAlmostEqual(score["information"], (33 * 32 / 2 - 1 + 0.2 * 33) / (34 * 33 / 2))

    def test_question_score_respects_unresolved_parallel_fact(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use_software"),), [
            {"id": "mixed", "name": "Mixed", "facts": {
                "use_software": ["permit", "unresolved"]}},
            {"id": "yes", "name": "Yes", "facts": {"use_software": "permit"}},
            {"id": "no", "name": "No", "facts": {"use_software": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertEqual(question["known_candidates"], 2)
        self.assertEqual(question["unknown_candidates"], 1)
        session.answer("use_software", "permit", strength="mandatory")
        mixed = next(row for row in session.inspect_candidates() if row["id"] == "mixed")
        self.assertEqual(mixed["evaluations"]["use_software"]["outcome"], "unknown")

    def test_explicit_absence_conflicts_with_scoped_conditioned_duties(self):
        terms = definition("source_disclosure", options=(
            "require", "conditional", "explicit_absence", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((terms,), [
            {"id": "conditional-duty", "name": "Conditional duty", "facts": {
                "source_disclosure": {
                    "state": "require", "conditions": ["on distribution"],
                    "applicability": {"material": "software", "activity": "distribution"}}}},
            {"id": "unconditional-duty", "name": "Unconditional duty", "facts": {
                "source_disclosure": {
                    "state": "require",
                    "applicability": {"material": "software", "activity": "distribution"}}}},
            {"id": "conditional-state-duty", "name": "Conditional state duty", "facts": {
                "source_disclosure": {
                    "state": "conditional", "conditions": ["on distribution"],
                    "applicability": {"material": "software", "activity": "distribution"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("source_disclosure", "explicit_absence", strength="mandatory")
        self.assertEqual({row["evaluations"]["source_disclosure"]["outcome"]
                          for row in session.inspect_candidates()}, {"conditional"})
        progress = session.revise("source_disclosure", "explicit_absence",
                                  strength="mandatory",
                                  context={"material": "software", "activity": "distribution"})
        evaluations = {row["id"]: row["evaluations"]["source_disclosure"]["outcome"]
                       for row in session.inspect_candidates()}
        self.assertEqual(evaluations, {"conditional-duty": "conflict",
                                       "unconditional-duty": "conflict",
                                       "conditional-state-duty": "conflict"})
        self.assertEqual(progress["candidate_count"], 0)

    def test_explicit_absence_conflicts_with_scoped_conditional_grants(self):
        patent = definition("patent_grant", options=(
            "permit", "conditional", "explicit_absence", "no_preference"),
            direction="grant")
        scope = {"activity": "use-contributor-version"}
        projection = {"source_predicate": "patent-grant"}
        snapshot = KnowledgeSnapshot.from_fixture((patent,), [
            {"id": "conditional-grant", "name": "Conditional grant", "facts": {
                "patent_grant": {"state": "conditional", "conditions": ["contributor version"],
                                 "applicability": scope, "projection": projection}}},
            {"id": "conditioned-permit", "name": "Conditioned permit", "facts": {
                "patent_grant": {"state": "permit", "conditions": ["contributor version"],
                                 "applicability": scope, "projection": projection}}},
            {"id": "demonstrated-absence", "name": "Demonstrated absence", "facts": {
                "patent_grant": {"state": "explicit_absence", "applicability": scope}}},
            {"id": "unresolved", "name": "Unresolved", "facts": {}},
            {"id": "different-activity", "name": "Different activity", "facts": {
                "patent_grant": {"state": "conditional", "conditions": ["other"],
                                 "applicability": {"activity": "network-use"},
                                 "projection": projection}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("patent_grant", "explicit_absence", strength="mandatory")
        unscoped = {row["id"]: row["evaluations"]["patent_grant"]["outcome"]
                    for row in session.inspect_candidates()}
        self.assertEqual(unscoped["conditional-grant"], "conditional")
        self.assertEqual(unscoped["conditioned-permit"], "conditional")
        progress = session.revise("patent_grant", "explicit_absence",
                                  strength="mandatory", context=scope)
        evaluations = {row["id"]: row["evaluations"]["patent_grant"]["outcome"]
                       for row in session.inspect_candidates()}
        self.assertEqual(evaluations["conditional-grant"], "conflict")
        self.assertEqual(evaluations["conditioned-permit"], "conflict")
        self.assertEqual(evaluations["demonstrated-absence"], "supported")
        self.assertEqual(evaluations["unresolved"], "unknown")
        self.assertEqual(evaluations["different-activity"], "inapplicable")
        self.assertEqual(progress["candidate_count"], 3)

    def test_partial_patent_evidence_remains_a_useful_question(self):
        patent = definition("patent_grant", options=(
            "permit", "prohibit", "explicit_absence", "no_preference"),
            direction="grant")
        snapshot = KnowledgeSnapshot.from_fixture((patent,), [
            {"id": "documented", "name": "Documented absence", "facts": {
                "patent_grant": "explicit_absence"}},
            {"id": "unknown", "name": "No selected patent term", "facts": {}},
        ])
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertEqual(question["id"], "patent_grant")
        self.assertEqual(question["known_candidates"], 1)
        self.assertEqual(question["unknown_candidates"], 1)
        self.assertEqual(session.answer("patent_grant", "prohibit")['candidate_count'], 2)

    def test_condition_menu_respects_retained_applicability(self):
        terms = definition("redistribute_source", options=(
            "permit", "conditional", "no_preference"), direction="grant")
        snapshot = KnowledgeSnapshot.from_fixture((terms,), [{
            "id": "scoped", "name": "Scoped synthetic license", "facts": {
                "redistribute_source": [
                    {"state": "conditional", "conditions": ["source duty"],
                     "applicability": {"activity": "sharing-source-copies"}},
                    {"state": "conditional", "conditions": ["binary duty"],
                     "applicability": {"activity": "sharing-binary-copies"}},
                ]}}])
        current = SelectionSession(snapshot)
        current.answer("redistribute_source", "conditional", strength="mandatory",
                       conditions=["source duty"],
                       context={"activity": "sharing-source-copies"})
        self.assertEqual(current.condition_sets("redistribute_source"),
                         (("source duty",),))
        self.assertEqual(current.condition_set_details("redistribute_source")[0]["scopes"],
                         [{"activity": "sharing-source-copies"}])
        current.revise("redistribute_source", "permit")
        self.assertEqual(current.condition_sets("redistribute_source"),
                         (("source duty",),))

    def test_absence_distinguishes_express_wording_from_practical_permission(self):
        for key in ("commercial_use", "promotional_name_use", "trademark_use", "patent_grant"):
            question = definition(key, options=(
                "permit", "conditional", "prohibit", "explicit_absence", "no_preference"),
                direction="grant")
            snapshot = KnowledgeSnapshot.from_fixture((question,), [{
                "id": "absent", "name": "Absent provision", "facts": {key: "explicit_absence"}}])
            for choice in ("permit", "conditional", "prohibit", "explicit_absence"):
                with self.subTest(key=key, choice=choice):
                    session = SelectionSession(snapshot)
                    progress = session.answer(key, choice, strength="mandatory")
                    result = session.inspect_candidates()[0]["evaluations"][key]
                    express = choice == "permit" and key in {"patent_grant", "trademark_use"}
                    expected = ("supported" if choice == "explicit_absence" else
                                "conflict" if express else "unknown")
                    self.assertEqual(result["outcome"], expected)
                    self.assertEqual(progress["candidate_count"], int(not express))
                    if expected == "unknown":
                        self.assertIn("practical permission", result["reason"])

    def test_absent_grant_does_not_prove_express_prohibition(self):
        patent = definition("patent_grant", options=(
            "permit", "prohibit", "explicit_absence", "no_preference"),
            direction="grant")
        snapshot = KnowledgeSnapshot.from_fixture((patent,), [{
            "id": "no-express-grant", "name": "No express grant", "facts": {
                "patent_grant": {"state": "explicit_absence",
                                 "applicability": {"activity": "use-contributor-version"}}}}])
        session = SelectionSession(snapshot)
        progress = session.answer("patent_grant", "prohibit", strength="mandatory",
                                  context={"activity": "use-contributor-version"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"][
            "patent_grant"]["outcome"], "unknown")
        self.assertEqual(progress["candidate_count"], 1)

    def test_mandatory_conflict_conditional_and_unknown(self):
        session = SelectionSession(fixture())
        progress = session.answer("commercial_use", "permit", strength="mandatory")
        self.assertEqual(progress["candidate_count"], 3)
        self.assertEqual(progress["tiers"], {
            "demonstrated": 1, "conditional": 1, "unresolved": 1,
            "preference_conflict": 0, "unassessed": 0, "excluded": 1
        })
        by_name = {row["name"]: row for row in session.inspect_candidates()}
        self.assertEqual(by_name["d"]["tier"] if "d" in by_name else by_name["D"]["tier"],
                         "unresolved")
        self.assertEqual(session.result()["status"], "supported_with_uncertainty")
        self.assertFalse(session.result()["unique"])

    def test_no_preference_never_eliminates(self):
        session = SelectionSession(fixture())
        progress = session.answer("commercial_use", "no_preference", strength="mandatory")
        self.assertEqual(progress["candidate_count"], 4)

    def test_unresolved_candidate_prevents_false_impossibility(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "known", "name": "Known", "facts": {"use": "permit"}},
            {"id": "unknown", "name": "Unknown", "facts": {}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "prohibit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["tiers"]["unresolved"], 1)
        self.assertNotEqual(result["status"], "no_candidate")

    def test_preference_does_not_eliminate(self):
        session = SelectionSession(fixture())
        progress = session.answer("commercial_use", "permit", strength="preference")
        self.assertEqual(progress["candidate_count"], 4)
        records = {row["id"]: row for row in session.inspect_candidates()}
        self.assertEqual(records["a"]["preference_matches"], 1)
        self.assertEqual(records["b"]["preference_conflicts"], 1)

    def test_revision_recalculates_population(self):
        session = SelectionSession(fixture())
        session.answer("commercial_use", "permit", strength="mandatory")
        records = {row["id"]: row for row in session.inspect_candidates()}
        self.assertEqual(records["b"]["tier"], "excluded")
        progress = session.revise("commercial_use", "prohibit", strength="mandatory")
        self.assertEqual(progress["candidate_count"], 3)
        records = {row["id"]: row for row in session.inspect_candidates()}
        self.assertEqual(records["a"]["tier"], "excluded")
        self.assertEqual(records["b"]["tier"], "demonstrated")
        self.assertEqual(session.history[-1]["action"], "revise")

    def test_conditional_followup_only_when_relevant(self):
        session = SelectionSession(fixture())
        with self.assertRaises(DataError):
            session.answer("revenue_threshold", "permit")
        session.answer("commercial_use", "conditional")
        self.assertEqual(session.progress()["next_question"]["id"], "notice")
        session.answer("revenue_threshold", "permit")
        session.revise("commercial_use", "permit")
        self.assertEqual([answer["attribute_id"] for answer in session.progress()["inactive_answers"]],
                         ["revenue_threshold"])

    def test_sharing_changed_versions_can_follow_conditional_modification(self):
        definitions = load_definitions(Path(__file__).resolve().parents[1]
                                       / "licensing" / "attributes" / "v1.json")
        by_id = {definition.id: definition for definition in definitions}
        self.assertTrue(by_id["share_modifications"].applies({
            "modify_software": "conditional"}))
        self.assertTrue(by_id["share_modifications"].applies({
            "modify_software": "permit"}))
        self.assertFalse(by_id["share_modifications"].applies({
            "modify_software": "prohibit"}))

    def test_scope_context_is_not_silently_generalized(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": {
                "state": "permit", "applicability": {"territory": "zone-a"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.inspect_candidates()[0]["tier"], "conditional")
        session.revise("use", "permit", strength="mandatory",
                       context={"territory": "zone-a"})
        self.assertEqual(session.inspect_candidates()[0]["tier"], "demonstrated")
        session.revise("use", "permit", strength="mandatory",
                       context={"territory": "zone-b"})
        self.assertEqual(session.inspect_candidates()[0]["tier"], "unresolved")

    def test_known_scope_mismatch_wins_over_missing_activity(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": {
                "state": "permit", "applicability": {
                    "activity": "covered-use", "material": "covered-source"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory",
                       context={"material": "software"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use"]["outcome"],
                         "inapplicable")
        session.revise("use", "permit", strength="mandatory", context={
            "activity": "covered-use", "material": "covered-source"})
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use"]["outcome"],
                         "supported")

    def test_condition_order_does_not_change_support(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": {"state": "conditional",
                "conditions": ["retain notice", "share source"]}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "conditional", strength="mandatory",
                       conditions=["share source", "retain notice"])
        self.assertEqual(session.inspect_candidates()[0]["evaluations"]["use"]["outcome"],
                         "supported")
        self.assertEqual(session.answers["use"].conditions,
                         ("share source", "retain notice"))

    def test_interactive_condition_choice_uses_complete_relevant_evidence_tuple(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("commercial"), definition("use")), [
            {"id": "a", "name": "A", "facts": {
                "commercial": "permit", "use": {"state": "conditional",
                "conditions": ["retain notice", "share source"]}}},
            {"id": "b", "name": "B", "facts": {
                "commercial": "prohibit", "use": {"state": "conditional",
                "conditions": ["patent notice", "share source"]}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("commercial", "permit", strength="mandatory")
        self.assertEqual(session.condition_sets("use"), (("retain notice", "share source"),))
        with patch("tools.licensing_cli._print_line"), patch(
                "tools.licensing_cli._read_line", return_value="1"):
            self.assertEqual(_read_condition_choice(session, "use"),
                             ("retain notice", "share source"))
        with patch("tools.licensing_cli._print_line"), patch(
                "tools.licensing_cli._read_line", return_value="retain notice; share source"):
            self.assertEqual(_read_condition_choice(session, "use"),
                             ("retain notice", "share source"))
        with patch("tools.licensing_cli._print_line"), patch(
                "tools.licensing_cli._read_line", return_value=""):
            self.assertEqual(_read_condition_choice(
                session, "use", prior=("retain notice", "share source")),
                ("retain notice", "share source"))

    def test_other_action_stays_distinct_when_excluded_literal_returns(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("gate")), [
                {"id": "a", "name": "A", "facts": {
                    "use": {"state": "permit", "applicability": {"activity": "alpha"}},
                    "gate": "permit"}},
                {"id": "b", "name": "B", "facts": {
                    "use": {"state": "permit", "applicability": {"activity": "other"}},
                    "gate": "prohibit"}},
            ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        session.answer("gate", "permit", strength="mandatory")
        session.answer_applicability("use", "activity", "other")
        self.assertEqual(session.answers["use"].context, {})
        self.assertEqual(session.answers["use"].context_actions,
                         {"activity": ("alpha",)})
        session.remove("gate")
        returned = next(row for row in session.inspect_candidates()
                        if row["id"] == "b")
        self.assertEqual(returned["evaluations"]["use"]["outcome"],
                         "unknown")
        self.assertEqual(session.next_question()["dimension"], "activity")
        session.revise("use", "permit", strength="mandatory")
        returned = next(row for row in session.inspect_candidates()
                        if row["id"] == "b")
        self.assertEqual(returned["evaluations"]["use"]["outcome"],
                         "unknown")
        self.assertEqual(session.to_dict()["answers"][0]["context_actions"],
                         {"activity": ["alpha"]})
        session.revise("use", "permit", strength="mandatory",
                       context={"activity": "other"})
        returned = next(row for row in session.inspect_candidates()
                        if row["id"] == "b")
        self.assertEqual(returned["evaluations"]["use"]["outcome"],
                         "supported")
        self.assertEqual(session.answers["use"].context_actions, {})

    def test_repeated_other_scope_rejection_accumulates_across_revisions(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            (definition("use"), definition("gate")), [
                {"id": "a", "name": "A", "facts": {
                    "use": {"state": "permit", "applicability": {"activity": "alpha"}},
                    "gate": "permit"}},
                {"id": "b", "name": "B", "facts": {
                    "use": {"state": "permit", "applicability": {"activity": "beta"}},
                    "gate": "prohibit"}},
            ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        session.answer("gate", "permit", strength="mandatory")
        session.answer_applicability("use", "activity", "other")
        self.assertEqual(session.answers["use"].context_actions,
                         {"activity": ("alpha",)})
        session.remove("gate")
        session.answer_applicability("use", "activity", "other")
        self.assertEqual(session.answers["use"].context_actions,
                         {"activity": ("alpha", "beta")})
        restored = SelectionSession.from_saved(snapshot, session.to_dict())
        self.assertEqual(restored.answers["use"].context_actions,
                         {"activity": ("alpha", "beta")})
        self.assertTrue(all(row["evaluations"]["use"]["outcome"] != "supported"
                            for row in restored.inspect_candidates()))

    def test_browse_condition_sets_keeps_original_numbers_and_does_not_answer(self):
        from tools.licensing_cli import _read_condition_decision
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": f"key-{i}", "name": f"Edition {i}", "facts": {"use": {
                "state": "conditional", "conditions": [f"term {i}"],
                "applicability": {"activity": f"action-{i}"}}}}
            for i in range(10)
        ])
        session = SelectionSession(snapshot)
        before = session.to_dict()

        def browse(*answers):
            with patch("tools.licensing_cli._print_line") as output, patch(
                    "tools.licensing_cli._read_line", side_effect=answers):
                result = _read_condition_decision(session, "use")
            return result, [call.args[0] for call in output.call_args_list]

        selected, lines = browse("/find EDITION 9", "scope 10.1")
        self.assertIn("Showing 1–8 of 10 entries.", lines)
        self.assertNotIn('  9. ["term 8"]', lines)
        self.assertIn('  10. ["term 9"]', lines)
        self.assertEqual(selected, (("term 9",), {"activity": "action-9"}))
        self.assertEqual(browse("/next", "scope 10.1")[0], selected)
        self.assertEqual(browse("/next", "/back", "1")[0], (("term 0",), {}))
        self.assertEqual(browse("/find absent", "/all", "2")[0], (("term 1",), {}))
        self.assertEqual(browse("/literal /next")[0], (("/next",), {}))
        self.assertEqual(browse("/literal 10")[0], (("10",), {}))
        for hidden in ("1", "scope 1.1"):
            result, lines = browse("/find key-9", hidden, "scope 10.1")
            self.assertEqual(result, selected)
            self.assertTrue(any("is hidden" in line for line in lines))
        self.assertEqual(session.to_dict(), before)

    def test_supported_condition_filter_checks_siblings_and_keeps_original_scope_numbers(self):
        from dataclasses import replace
        from tools.licensing_cli import _condition_rows, _read_condition_decision
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": key, "name": key, "facts": {"use": {
                "state": state, "conditions": ["notice"], "applicability": {"activity": activity}}}}
            for key, state, activity in (("first", "prohibit", "copy"), ("second", "permit", "run"))
        ])
        second = snapshot.candidates[1]
        fact, = second.facts["use"]
        mixed = replace(second, id="mixed", name="mixed",
                        facts={"use": (fact, replace(fact, state="unresolved", conditions=()))})
        session = SelectionSession(replace(snapshot, candidates=(*snapshot.candidates, mixed)))
        before = session.checkpoint()
        details = session.condition_set_details("use")
        row, = _condition_rows(details, "", supported_only=True)
        self.assertEqual(row[:2], (1, 2))
        self.assertEqual([item["id"] for item in row[-1]], ["second"])
        self.assertFalse(list(_condition_rows(details, "mixed", supported_only=True)))
        for actions, activity in [(["/supported", "/find second", "scope 1.2"], "run"),
                                  (["/supported", "/all", "scope 1.1"], "copy")]:
            with patch("tools.licensing_cli._print_line"), patch(
                    "tools.licensing_cli._read_line", side_effect=actions):
                self.assertEqual(_read_condition_decision(session, "use"), (("notice",), {"activity": activity}))
        self.assertEqual(before, session.checkpoint())

    def test_condition_inspection_searches_statements_and_preserves_unresolved_siblings(self):
        from dataclasses import replace
        from tools.licensing_cli import _read_condition_decision
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "one", "name": "One", "facts": {"use": {
                "state": "permit", "conditions": ["notice"], "applicability": {"activity": "copy"}}}}
        ])
        candidate, = snapshot.candidates
        original, = candidate.facts["use"]
        fact = replace(original, statement="Permission for small projects.", limitations=("Local only.",))
        other = replace(original, state="unresolved", conditions=(), statement="Additional uncertainty.")
        mixed = replace(candidate, facts={"use": (fact, other)})
        session = SelectionSession(replace(snapshot, candidates=(mixed,)))
        before = session.checkpoint()
        with patch("tools.licensing_cli._print_line") as output, patch(
                "tools.licensing_cli._read_line",
                side_effect=["/find SMALL PROJECTS", "/inspect 2", "/inspect 1", "/supported", ""]):
            self.assertEqual(_read_condition_decision(session, "use"), ((), {}))
        text = "\n".join(call.args[0] for call in output.call_args_list)
        for part in ("shown on this page", "(unknown)", fact.statement, other.statement,
                     "Local only.", "do not establish support"):
            self.assertIn(part, text)
        with self.assertRaises(DataError):
            session.inspect_condition("one", "use", ["notice"], {"activity": "other"})
        self.assertEqual(before, session.checkpoint())

    def test_inspection_and_interactive_menus_stop_at_evidence_expiry(self):
        from datetime import datetime, timedelta, timezone
        from io import BytesIO
        from itertools import product
        from types import SimpleNamespace
        from tools import licensing_cli as cli
        from tools.index import parser

        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "one", "name": "One", "facts": {"use": {
                "state": "permit", "conditions": ["notice"], "applicability": {"activity": "copy"}}}}
        ])
        deadline = datetime(2099, 1, 1, tzinfo=timezone.utc)
        snapshot._restrict_live_deadline(deadline)
        session = SelectionSession(snapshot)
        with patch("tools.licensing_framework.datetime", wraps=datetime) as clock:
            clock.now.return_value = deadline
            session.inspect_condition("one", "use", ["notice"], {"activity": "copy"})
            clock.now.return_value += timedelta(microseconds=1)
            with self.assertRaisesRegex(DataError, "revalidation deadline"):
                session.inspect_condition("one", "use", ["notice"], {"activity": "copy"})

            def wait_for_input():
                clock.now.return_value = deadline + timedelta(microseconds=1)
                return "/next\n"

            def browse(*args):
                cli._read_line("Browse")
                self.fail("Expired input reached the interview")

            def render(*args):
                cli._print_line("Browse")
                clock.now.return_value = deadline + timedelta(microseconds=1)
                cli._print_line("Expired evidence")
                self.fail("Expired evidence reached the terminal")

            commands = (("choose", cli.choose_command, "_choose_request"),
                        ("generate", cli.generate_command, "_generate_with_knowledge"))
            for (command, handler, request), operation in product(commands, (browse, render)):
                clock.now.return_value = deadline
                output = BytesIO()
                with (self.subTest(command=command, operation=operation.__name__),
                      patch.object(cli, request, side_effect=operation),
                      patch.object(cli, "load_knowledge", return_value=(snapshot, {})) as load,
                      patch("sys.stdout", SimpleNamespace(buffer=output)),
                      patch("sys.stdin.readline", side_effect=wait_for_input)):
                    with self.assertRaisesRegex(DataError, "revalidation deadline"):
                        handler(None, parser().parse_args([command]))
                    load.assert_called_once()
                    cli._print_line("Outside session")
                    self.assertEqual(output.getvalue(), b"Browse\nOutside session\n")

    def test_condition_search_preserves_the_source_and_scope_of_identical_terms(self):
        from tools.licensing_cli import _read_condition_decision
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": key, "name": key, "facts": {"use": {
                "state": state, "conditions": ["notice"], "applicability": {"activity": activity}}}}
            for key, state, activity in (("first", "permit", "copy"), ("second", "prohibit", "run"))
        ])
        session = SelectionSession(snapshot)
        row, = session.condition_set_details("use")
        self.assertEqual([group[0]["id"] for group in row["sources_by_scope"]], ["first", "second"])
        with patch("tools.licensing_cli._print_line") as output, patch(
                "tools.licensing_cli._read_line", side_effect=["/find second", "scope 1.2"]):
            self.assertEqual(_read_condition_decision(session, "use"), (("notice",), {"activity": "run"}))
        self.assertTrue(any("second [second]" in call.args[0] and "prohibit" in call.args[0]
                            for call in output.call_args_list))
        session.answer("use", "conditional", conditions=["notice"], context={"activity": "copy"})
        with patch("tools.licensing_cli._print_line"), patch(
                "tools.licensing_cli._read_line", side_effect=["/find second", ""]):
            self.assertEqual(_read_condition_choice(session, "use", prior=("notice",)), ("notice",))
        self.assertEqual(session.answers["use"].context, {"activity": "copy"})

    def test_condition_menu_preserves_exact_tuple_boundaries(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": {
                "state": "conditional", "conditions": ["A; B"]}}},
            {"id": "b", "name": "B", "facts": {"use": {
                "state": "conditional", "conditions": ["A", "B"]}}},
        ])
        session = SelectionSession(snapshot)
        self.assertEqual(session.condition_sets("use"),
                         (("A", "B"), ("A; B",)))
        with patch("tools.licensing_cli._print_line") as printed, patch(
                "tools.licensing_cli._read_line", return_value="2"):
            self.assertEqual(_read_condition_choice(session, "use"), ("A; B",))
        lines = [call.args[0] for call in printed.call_args_list]
        self.assertIn('  1. ["A", "B"]', lines)
        self.assertIn('  2. ["A; B"]', lines)

    def test_scope_action_tokens_never_shadow_exact_evidence_values(self):
        values = ("other", "unsure", ":other", ":unsure")
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": str(index), "name": value, "facts": {"use": {
                "state": "permit", "applicability": {"activity": value}}}}
            for index, value in enumerate(values)
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        question = session.next_question()
        self.assertEqual(question["kind"], "applicability")
        self.assertEqual(len(question["options"]), len(set(question["options"])))
        other_action = next(value for value, label in question["option_labels"].items()
                            if label == "A different situation")
        unsure_action = next(value for value, label in question["option_labels"].items()
                             if label == "I'm not sure")
        self.assertNotIn(other_action, values)
        self.assertNotIn(unsure_action, values)
        session.answer_applicability("use", "activity", "other")
        other = next(row for row in session.inspect_candidates() if row["name"] == "other")
        self.assertEqual(other["evaluations"]["use"]["outcome"], "supported")
        session.answer_applicability("use", "activity", other_action)
        self.assertTrue(all(row["evaluations"]["use"]["outcome"] != "supported"
                            for row in session.inspect_candidates()))
        session.answer_applicability("use", "activity", "unsure")
        unsure = next(row for row in session.inspect_candidates() if row["name"] == "unsure")
        self.assertEqual(unsure["evaluations"]["use"]["outcome"], "supported")
        session.answer_applicability("use", "activity", unsure_action)
        self.assertNotIn("activity", session.answers["use"].context)

    def test_pending_scope_priority_uses_current_answers_and_exact_eligible_splits(self):
        def scoped(state, activity="copy"):
            return {"state": state, "applicability": {"activity": activity}}

        definitions = tuple(definition(key) for key in ("common", "mixed", "split", "narrow"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {
                "common": scoped("permit"),
                "mixed": scoped(state, "copy" if state == "permit" else "modify"),
                "split": scoped(state),
                "narrow": scoped("prohibit" if key == "a" else "permit")}}
            for key, state in (("a", "prohibit"), ("b", "prohibit"), ("c", "permit"), ("d", "permit"))
        ])
        session = SelectionSession(snapshot)
        for key in ("common", "mixed", "narrow", "split"):
            session.answer(key, "permit", strength="mandatory")
        before = session.checkpoint()
        self.assertEqual(session.next_question()["attribute_id"], "split")
        self.assertEqual(session.checkpoint(), before)
        self.assertEqual(len(session.remaining_ids()), 4)
        session.answer("split", "permit", strength="preference")
        self.assertEqual(session.next_question()["attribute_id"], "narrow")
        session.answer_applicability("narrow", "activity", "copy")
        self.assertEqual(len(session.remaining_ids()), 3)
        self.assertEqual(session.next_question()["attribute_id"], "split")
        session.answer("split", "no_preference")
        self.assertEqual(session.next_question()["attribute_id"], "common")
        self.assertEqual(SelectionSession.from_checkpoint(snapshot, session.checkpoint()).next_question(),
                         session.next_question())

    def test_shared_scope_split_prioritizes_a_question_without_assuming_the_scope(self):
        definitions = (definition("common"), definition("split"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {
                "common": {"state": "permit", "applicability": {"activity": "copy"}},
                "split": {"state": state, "applicability": {"activity": "copy"}}}}
            for key, state in (("a", "permit"), ("b", "prohibit"))
        ])
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertEqual(question["id"], "split")
        self.assertEqual(question["known_candidates"], 0)
        self.assertEqual(question["scoped_candidates"], 2)
        self.assertEqual(session.answers, {})
        pending = session.answer("split", "permit", strength="mandatory")
        self.assertEqual(pending["candidate_count"], 2)
        self.assertEqual(pending["next_question"]["dimension"], "activity")
        self.assertEqual(session.answer_applicability("split", "activity", "copy")["candidate_count"], 1)

    def test_distinct_condition_sets_can_separate_support_without_exclusion(self):
        def scoped(terms):
            return {"state": "conditional", "conditions": terms, "applicability": {"activity": "copy"}}

        snapshot = KnowledgeSnapshot.from_fixture((definition("common"), definition("split")), [
            {"id": key, "name": key, "facts": {
                "common": scoped(terms), "split": scoped([terms[0]])}}
            for key, terms in (("a", ["notice", "credit"]), ("b", ["credit", "notice"]))
        ])
        session = SelectionSession(snapshot)
        self.assertEqual(session.next_question()["id"], "split")
        progress = session.answer("split", "conditional", strength="mandatory",
                                  conditions=("notice",), context={"activity": "copy"})
        self.assertEqual(progress["candidate_count"], 2)
        outcomes = {row["evaluations"]["split"]["outcome"] for row in session.inspect_candidates()}
        self.assertEqual(outcomes, {"supported", "conditional"})

    def test_separate_source_and_binary_findings_inform_question_priority(self):
        def scoped(state, activity):
            return {"state": state, "applicability": {"activity": activity}}

        for sibling, expected in (
                (scoped("permit", "binary"), "split"),
                (scoped("unresolved", "binary"), "split"),
                (scoped("unresolved", "source"), "common"),
                ({"state": "unresolved", "applicability": {"material": "files"}}, "common"),
                (scoped("permit", "source"), "common")):
            with self.subTest(sibling=sibling):
                snapshot = KnowledgeSnapshot.from_fixture((definition("common"), definition("split")), [
                    {"id": "a", "name": "A", "facts": {
                        "common": scoped("permit", "source"),
                        "split": [scoped("permit", "source"), sibling]}},
                    {"id": "b", "name": "B", "facts": {
                        "common": scoped("permit", "source"),
                        "split": scoped("prohibit", "source")}},
                ])
                session = SelectionSession(snapshot)
                self.assertEqual(session.next_question()["id"], expected)
                self.assertEqual(session.next_question()["known_candidates"], 0)
                if expected == "split":
                    progress = session.answer("split", "permit", strength="mandatory")
                    self.assertEqual(progress["candidate_count"], 2)
                    progress = session.answer_applicability("split", "activity", "source")
                    self.assertEqual(progress["candidate_count"], 1)
                    self.assertEqual(session.inspect_candidates()[0]["id"], "a")

    def test_disjoint_notice_conditions_separate_support_without_eliminating_editions(self):
        def term(activity, condition):
            return {"state": "conditional", "conditions": [condition],
                    "applicability": {"activity": activity}}

        snapshot = KnowledgeSnapshot.from_fixture((definition("common"), definition("notice")), [
            {"id": key, "name": key, "facts": {
                "common": term("source", "retain"),
                "notice": [term("source", condition), term("binary", "retain")]}}
            for key, condition in (("a", "retain"), ("b", "include"))
        ])
        session = SelectionSession(snapshot)
        self.assertEqual(session.next_question()["id"], "notice")
        progress = session.answer("notice", "conditional", conditions=("retain",),
                                  context={"activity": "source"}, strength="mandatory")
        self.assertEqual(progress["candidate_count"], 2)
        self.assertEqual({r["id"]: r["evaluations"]["notice"]["outcome"]
                          for r in session.inspect_candidates()},
                         {"a": "supported", "b": "conditional"})

    def test_additional_scope_coverage_does_not_reduce_question_priority(self):
        term = {"state": "permit", "applicability": {"activity": "copy"}}
        snapshot = KnowledgeSnapshot.from_fixture((definition("half"), definition("all")), [
            {"id": str(i), "name": str(i), "facts": {"all": term, **({"half": term} if i < 3 else {})}}
            for i in range(6)])
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertEqual(question["id"], "all")
        self.assertEqual(question["known_candidates"], 0)
        self.assertEqual(question["scoped_candidates"], 6)
        self.assertEqual(question["distinct_known_states"], 0)
        self.assertEqual(session.answer("all", "prohibit", strength="mandatory")["candidate_count"], 6)

    def test_no_provision_question_scores_an_applicable_conditional_conflict(self):
        options = ("require", "explicit_absence", "no_preference")
        definitions = tuple(definition(k, options=options) for k in ("common", "split"))
        absence = {"state": "explicit_absence", "conditions": ["If adopted."],
                   "applicability": {"activity": "copy"}}
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "a", "name": "A", "facts": {"common": absence, "split": absence}},
            {"id": "b", "name": "B", "facts": {"common": absence, "split": {
                "state": "conditional", "conditions": ["If distributed."],
                "applicability": {"activity": "copy"}}}}])
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertEqual(question["id"], "split")
        self.assertEqual(question["known_candidates"], 0)
        self.assertEqual(session.answer("split", "explicit_absence", strength="mandatory")["candidate_count"], 2)
        session.answer_applicability("split", "activity", "copy")
        self.assertEqual({r["id"]: r["evaluations"]["split"]["outcome"]
                          for r in session.inspect_candidates()}, {"a": "conditional", "b": "conflict"})

    def test_unrelated_contexts_do_not_count_as_opposing_scoped_terms(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("common"), definition("split")), [
            {"id": key, "name": key, "facts": {
                "common": {"state": "permit", "applicability": {"activity": "copy"}},
                "split": {"state": state, "applicability": {"activity": activity}}}}
            for key, state, activity in (("a", "permit", "copy"), ("b", "prohibit", "modify"))
        ])
        session = SelectionSession(snapshot)
        candidates = session.inspect_candidates()
        scores = [session._score_question(item, candidates)["score"] for item in snapshot.definitions]
        self.assertEqual(scores[0], scores[1])

    def test_mixed_generic_and_scoped_unknown_still_asks_useful_question(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("commercial_use"),), [
            {"id": "a", "name": "A", "facts": {"commercial_use": [
                {"state": "permit"},
                {"state": "prohibit", "applicability": {"activity": "special-use"}}]}},
            {"id": "b", "name": "B", "facts": {"commercial_use": [
                {"state": "prohibit"},
                {"state": "permit", "applicability": {"activity": "special-use"}}]}},
        ])
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertEqual(question["id"], "commercial_use")
        self.assertEqual(question["scoped_candidates"], 2)
        session.answer("commercial_use", "permit", strength="mandatory")
        self.assertEqual(session.next_question()["dimension"], "activity")
        session.answer_applicability("commercial_use", "activity", "other")
        self.assertEqual(session.progress()["candidate_count"], 2)
        self.assertTrue(all(row["evaluations"]["commercial_use"]["outcome"] == "unknown"
                            for row in session.inspect_candidates()))
        self.assertIsNone(session.result()["recommended"])

    def test_scoped_fact_prompts_for_applicability_without_generic_proof(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": {
                "state": "conditional", "conditions": ["covered source use"],
                "applicability": {"activity": "redistribute-source",
                                  "material": "covered-source"}}}},
            {"id": "b", "name": "B"},
        ])
        session = SelectionSession(snapshot)
        question = session.next_question()
        self.assertEqual(question["id"], "use")
        self.assertEqual(question["known_candidates"], 0)
        self.assertEqual(question["scoped_candidates"], 1)
        self.assertEqual(question["unknown_candidates"], 1)
        progress = session.answer("use", "permit", strength="mandatory")
        self.assertEqual(progress["candidate_count"], 2)
        self.assertEqual({item["tier"] for item in session.inspect_candidates()},
                         {"conditional", "unresolved"})
        self.assertEqual(session.next_question()["dimension"], "activity")
        session.answer_applicability("use", "activity", "other")
        self.assertIsNone(session.next_question())
        session.answer_applicability("use", "activity", "redistribute-source")
        self.assertEqual(session.next_question()["dimension"], "material")
        session.answer_applicability("use", "material", "unsure")
        self.assertIsNone(session.next_question())
        self.assertEqual(session.to_dict()["applicability_skips"], [
            {"attribute_id": "use", "dimension": "material"}])
        self.assertIsNone(session.result()["recommended"])

    def test_exact_scope_followups_support_fact_without_asking_candidate_identity(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": {
                "state": "permit", "scope": {"expression": "A-1.0"},
                "applicability": {"expression": "A-1.0", "activity": "covered-use",
                                  "material": "covered-source"}}}},
            {"id": "b", "name": "B"},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.next_question()["dimension"], "activity")
        session.answer_applicability("use", "activity", "covered-use")
        self.assertEqual(session.next_question()["dimension"], "material")
        session.answer_applicability("use", "material", "covered-source")
        self.assertEqual(session.next_question()["dimension"], "expression")
        self.assertEqual(session.inspect_candidates()[0]["tier"], "conditional")
        session.answer_applicability("use", "expression", "A-1.0")
        self.assertIsNone(session.next_question())
        self.assertEqual(session.inspect_candidates()[0]["tier"], "demonstrated")
        self.assertEqual(session.result()["status"], "supported_with_uncertainty")
        session.answer_applicability("use", "activity", "other")
        self.assertEqual(session.inspect_candidates()[0]["tier"], "unresolved")

    def test_explicit_applicability_expression_without_scope_is_still_required(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": {
                "state": "permit", "applicability": {"expression": "A-1.0"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        self.assertEqual(session.inspect_candidates()[0]["tier"], "conditional")
        self.assertEqual(session.next_question()["dimension"], "expression")
        session.answer_applicability("use", "expression", "A-1.0")
        self.assertEqual(session.inspect_candidates()[0]["tier"], "demonstrated")

    def test_scoped_fact_is_counted_but_not_known_when_other_facts_score(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "scoped", "name": "Scoped", "facts": {"use": {
                "state": "permit", "applicability": {"activity": "redistribute-source"}}}},
            {"id": "permit", "name": "Permit", "facts": {"use": "permit"}},
            {"id": "prohibit", "name": "Prohibit", "facts": {"use": "prohibit"}},
        ])
        question = SelectionSession(snapshot).next_question()
        self.assertEqual(question["scoped_candidates"], 1)
        self.assertEqual(question["known_candidates"], 2)
        self.assertEqual(question["unknown_candidates"], 0)

    def test_preference_conflict_cannot_be_unique_demonstrated_result(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "only", "name": "Only", "facts": {"use": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="preference")
        result = session.result()
        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["tiers"]["preference_conflict"], 1)
        self.assertIsNone(result["recommended"])
        self.assertFalse(result["unique"])
        self.assertEqual(result["best_supported"], [])

    def test_conflicts_alone_do_not_create_a_recommendation_tie(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": key, "name": key.upper(), "facts": {"use": "prohibit"}}
            for key in ("a", "b")
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="preference")
        result = session.result()
        self.assertEqual(result["top_evidence_tie_count"], 0)
        self.assertNotIn("tie_diagnosis", result)
        self.assertEqual(len(result["alternatives"]), 2)
        self.assertIn("conflicts with all", _format_selection(result))
        self.assertEqual([row["rank"] for row in session.browse_candidates()["candidates"]],
                         [None, None])
        self.assertTrue(session.compare_profiles("a", "b")["rows"])

    def test_simple_question_wins_comparable_information(self):
        snapshot = KnowledgeSnapshot.from_fixture((
            definition("simple"), definition("nuanced", complexity=5),
        ), [
            {"id": "a", "name": "A", "facts": {"simple": "permit", "nuanced": "permit"}},
            {"id": "b", "name": "B", "facts": {"simple": "prohibit", "nuanced": "prohibit"}},
        ])
        self.assertEqual(SelectionSession(snapshot).next_question()["id"], "simple")

    def test_no_redundant_questions_after_elimination(self):
        session = SelectionSession(fixture())
        session.answer("commercial_use", "permit", strength="mandatory")
        session.answer("notice", "require", strength="mandatory")
        self.assertIsNone(session.next_question())
        self.assertTrue(session.progress()["complete"])

    def test_tie_is_preserved(self):
        definitions = (definition("commercial_use"),)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "a", "name": "A", "facts": {"commercial_use": "permit"}},
            {"id": "b", "name": "B", "facts": {"commercial_use": "permit"}},
        ])
        session = SelectionSession(snapshot)
        session.answer("commercial_use", "permit", strength="mandatory")
        result = session.result()
        self.assertEqual(len(result["front_runners"]), 2)
        self.assertIsNone(result["recommended"])
        self.assertEqual(result["status"], "unresolved_or_tied")

    def test_other_scope_action_rejects_only_displayed_values(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("share"),), [
            {"id": "a", "name": "A", "facts": {"share": {
                "state": "permit", "applicability": {"material": "source",
                                                    "activity": "source-share"}}}},
            {"id": "b", "name": "B", "facts": {"share": {
                "state": "permit", "applicability": {"material": "binary",
                                                    "activity": "binary-share"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("share", "permit", strength="mandatory")
        session.answer_applicability("share", "material", "source")
        question = session.next_question()
        self.assertEqual(question["dimension"], "activity")
        self.assertIn("source-share", question["options"])
        self.assertNotIn("binary-share", question["options"])
        session.answer_applicability("share", "activity", "other")
        self.assertEqual(session.answers["share"].context_actions,
                         {"activity": ("source-share",)})
        session.answer_applicability("share", "material", "binary")
        self.assertNotIn("binary-share", session.answers["share"].context_actions["activity"])
        session.answer_applicability("share", "activity", "binary-share")
        candidate_b = next(row for row in session.inspect_candidates()
                           if row["id"] == "b")
        self.assertEqual(candidate_b["evaluations"]["share"]["outcome"], "supported")

    def test_direct_scope_revision_rejects_only_current_material_choices(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("share"),), [
            {"id": "source", "name": "Source", "facts": {"share": {
                "state": "permit", "applicability": {"material": "source",
                                                    "activity": "source-share"}}}},
            {"id": "binary", "name": "Binary", "facts": {"share": {
                "state": "prohibit", "applicability": {"material": "binary",
                                                     "activity": "binary-share"}}}},
        ])
        session = SelectionSession(snapshot)
        session.answer("share", "permit", strength="mandatory")
        session.answer_applicability("share", "material", "source")
        session.answer_applicability("share", "activity", "source-share")
        session.answer_applicability("share", "activity", "other")
        self.assertEqual(session.answers["share"].context_actions,
                         {"activity": ("source-share",)})
        session.answer_applicability("share", "material", "binary")
        self.assertNotIn("binary-share",
                         session.answers["share"].context_actions["activity"])
        question = session.next_question()
        self.assertEqual(question["dimension"], "activity")
        self.assertIn("binary-share", question["options"])
        binary = next(row for row in session.inspect_candidates()
                      if row["id"] == "binary")
        self.assertNotEqual(binary["evaluations"]["share"]["outcome"],
                            "inapplicable")

    def test_definitively_other_scope_does_not_obscure_supported_fact(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("share"),), [
            {"id": "a", "name": "A", "facts": {"share": [
                {"state": "permit", "scope": {"activity": "redistribute-source"}},
                {"state": "unresolved", "scope": {"activity": "redistribute-binary"}},
            ]}},
        ])
        session = SelectionSession(snapshot)
        session.answer("share", "permit", strength="mandatory",
                       context={"activity": "redistribute-source"})
        result = session.result()
        self.assertEqual(result["recommended"]["id"], "a")
        self.assertEqual([item["evaluation_outcome"] for item in
                          result["recommended"]["evaluations"]["share"]["evidence"]],
                         ["supported", "inapplicable"])

    def test_unresolved_fact_blocks_supported_aggregate(self):
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "a", "name": "A", "facts": {"use": [
                {"state": "permit", "scope": {"material": "software"}},
                {"state": "unresolved", "scope": {"material": "software"}},
            ]}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory",
                       context={"material": "software"})
        result = session.result()
        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["front_runners"], [])
        evaluation = result["alternatives"][0]["evaluations"]["use"]
        self.assertEqual(evaluation["outcome"], "unknown")
        self.assertEqual([row["evaluation_outcome"] for row in evaluation["evidence"]],
                         ["supported", "unknown"])

    def test_impossible_combination_reports_only_evidenced_conflicts(self):
        definitions = tuple(definition(key) for key in ("a", "b", "c"))
        rows = [{"id": "one", "name": "One", "facts": {
            "a": "prohibit", "b": "prohibit", "c": "permit"}},
                {"id": "two", "name": "Two", "facts": {
            "a": "prohibit", "b": "prohibit", "c": "permit"}}]
        session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, rows))
        for key in ("a", "b", "c"):
            session.answer(key, "permit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["status"], "no_candidate")
        self.assertEqual(result["conflicting_requirements"], ["a", "b"])
        self.assertFalse(result["single_revision_suffices"])
        self.assertEqual(result["revision_options"], [])
        self.assertIn("Multiple mandatory", result["reconsideration"])
        self.assertNotIn("c", _format_selection(result).split("Evidenced conflicts:", 1)[1].split("\n", 1)[0])

    def test_revision_preview_rechecks_restored_answers_without_changing_session(self):
        definitions = (definition("parent"),
                       definition("detail", activate_when={"parent": ("no_preference",)}))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "one", "name": "One", "facts": {"parent": "prohibit", "detail": "prohibit"}},
            {"id": "two", "name": "Two", "facts": {"parent": "prohibit"}}])
        session = SelectionSession(snapshot)
        session.answer("parent", "no_preference")
        session.answer("detail", "permit", strength="mandatory")
        session.revise("parent", "permit", strength="mandatory")
        before = session.to_dict()
        option, = session.result()["revision_options"]
        self.assertEqual(session.to_dict(), before)
        self.assertEqual(option["reactivated"], ["detail"])
        self.assertEqual(option["candidate_count"], 1)
        progress = session.revise(option["attribute"], option["state"])
        self.assertEqual(progress["candidate_count"], option["candidate_count"])
        self.assertEqual(progress["tiers"]["unresolved"], 1)
        self.assertEqual(session.result()["revision_options"], [])

    def test_parent_revision_deactivates_child_when_reconsidering_conflict(self):
        definitions = (
            definition("parent"),
            definition("child", activate_when={"parent": ("permit",)}),
        )
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "one", "name": "One", "facts": {
                "parent": "prohibit", "child": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        session.answer("parent", "permit", strength="mandatory")
        session.answer("child", "permit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["status"], "no_candidate")
        self.assertTrue(result["single_revision_suffices"])
        self.assertEqual(result["candidate_count"], 0)
        session.revise("parent", "no_preference")
        self.assertEqual(session.progress()["candidate_count"], 1)
        self.assertEqual(len(session.progress()["inactive_answers"]), 1)

    def test_one_parent_revision_deactivates_two_conflicting_details(self):
        definitions = (
            definition("parent"),
            definition("first", activate_when={"parent": ("permit",)}),
            definition("second", activate_when={"parent": ("permit",)}),
        )
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "one", "name": "One", "facts": {
                "parent": "permit", "first": "prohibit", "second": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        session.answer("parent", "permit", strength="preference")
        session.answer("first", "permit", strength="mandatory")
        session.answer("second", "permit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["conflicting_requirements"], ["first", "second"])
        self.assertTrue(result["single_revision_suffices"])
        self.assertEqual(result["revision_options"], [
            {"attribute": "parent", "state": "no_preference", "candidate_count": 1,
             "deactivated": ["first", "second"], "reactivated": []}])
        self.assertIn("revise parent no_preference", _format_selection(result))
        self.assertIn("Would deactivate answers to first, second", _format_selection(result))
        self.assertEqual(session.progress()["candidate_count"], 0)
        session.revise("parent", "no_preference")
        self.assertEqual(session.progress()["candidate_count"], 1)
        self.assertEqual(len(session.progress()["inactive_answers"]), 2)

    def test_shared_prerequisite_descendants_are_scored_once(self):
        levels = [["root"]]
        definitions = [definition("root")]
        for depth in range(1, 10):
            names = [f"level_{depth}_{arm}" for arm in range(2)]
            definitions.extend(definition(
                name, activate_when={parent: ("permit",) for parent in levels[-1]})
                               for name in names)
            levels.append(names)
        snapshot = KnowledgeSnapshot.from_fixture(tuple(definitions), [
            {"id": "one", "name": "One", "facts": {}},
            {"id": "two", "name": "Two", "facts": {}},
        ])
        session = SelectionSession(snapshot)
        with patch.object(session, "_score_question",
                          wraps=session._score_question) as scorer:
            self.assertIsNone(session.next_question())
        self.assertLessEqual(scorer.call_count, len(definitions))

    def test_prohibited_other_parent_cannot_unlock_a_child(self):
        definitions = (
            definition("first"), definition("second"),
            definition("child", activate_when={"first": ("permit",),
                                               "second": ("permit",)}),
        )
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "one", "name": "One", "facts": {"child": "permit"}},
            {"id": "two", "name": "Two", "facts": {"child": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        session.answer("first", "prohibit")
        self.assertIsNone(session.next_question())
        session.revise("first", "permit")
        self.assertEqual(session.next_question()["id"], "second")

    def test_incompatible_ancestor_paths_never_unlock_a_question(self):
        impossible = (
            definition("root"),
            definition("middle", activate_when={"root": ("permit",)}),
            definition("detail", activate_when={"root": ("prohibit",),
                                                "middle": ("permit",)}),
        )
        rows = [
            {"id": "one", "name": "One", "facts": {"detail": "permit"}},
            {"id": "two", "name": "Two", "facts": {"detail": "prohibit"}},
        ]
        self.assertIsNone(SelectionSession(
            KnowledgeSnapshot.from_fixture(impossible, rows)).next_question())
        feasible = (
            impossible[0], impossible[1],
            definition("detail", activate_when={"root": ("permit",),
                                                "middle": ("permit",)}),
        )
        session = SelectionSession(KnowledgeSnapshot.from_fixture(feasible, rows))
        self.assertEqual(session.next_question()["id"], "root")
        session.answer("root", "permit")
        self.assertEqual(session.next_question()["id"], "middle")
        session.answer("middle", "permit")
        self.assertEqual(session.next_question()["id"], "detail")

    def test_conditional_parent_unlocks_distinguishing_child(self):
        definitions = (
            definition("parent", options=("conditional", "no_preference"),
                       direction="grant"),
            definition("child", activate_when={"parent": ("permit",)}),
        )
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "one", "name": "One", "facts": {"child": "permit"}},
            {"id": "two", "name": "Two", "facts": {"child": "prohibit"}},
        ])
        session = SelectionSession(snapshot)
        self.assertEqual(session.next_question()["id"], "parent")
        self.assertFalse(session.progress()["complete"])
        session.answer("parent", "conditional", conditions=("the specified use",))
        self.assertEqual(session.next_question()["id"], "child")

    def test_impossible_combination_and_new_license_without_engine_edit(self):
        definitions = (definition("use"), definition("share"))
        rows = [
            {"id": "a", "name": "A", "facts": {"use": "permit", "share": "prohibit"}},
            {"id": "b", "name": "B", "facts": {"use": "prohibit", "share": "permit"}},
        ]
        session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, rows))
        session.answer("use", "permit", strength="mandatory")
        session.answer("share", "permit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(result["status"], "no_candidate")
        self.assertTrue(result["conflicting_requirements"])
        rows.append({"id": "c", "name": "C", "facts": {"use": "permit", "share": "permit"}})
        expanded = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, rows))
        expanded.answer("use", "permit", strength="mandatory")
        expanded.answer("share", "permit", strength="mandatory")
        self.assertEqual(expanded.result()["recommended"]["id"], "c")
        self.assertTrue(expanded.result()["unique"])

    def test_deterministic_results(self):
        def run():
            session = SelectionSession(fixture())
            session.answer("commercial_use", "permit", strength="mandatory")
            session.answer("notice", "require", strength="preference")
            return session.result()
        self.assertEqual(run(), run())

    def test_seeded_revision_property_and_unknown_preservation(self):
        """Generated answer paths must equal replay from the final answer."""
        generator = random.Random(20261210)
        snapshot = KnowledgeSnapshot.from_fixture((definition("use"),), [
            {"id": "permitted", "name": "Permitted", "facts": {"use": "permit"}},
            {"id": "prohibited", "name": "Prohibited", "facts": {"use": "prohibit"}},
            {"id": "unknown", "name": "Unknown", "facts": {}},
        ])
        states = ("permit", "prohibit", "conditional", "no_preference")
        for _ in range(200):
            earlier = generator.choice(states)
            final = generator.choice(states)
            strength = generator.choice(("mandatory", "preference"))
            session = SelectionSession(snapshot)
            session.answer("use", earlier,
                           strength="preference" if earlier == "no_preference" else strength)
            session.revise("use", final,
                           strength="preference" if final == "no_preference" else strength)
            replay = SelectionSession(snapshot)
            replay.answer("use", final,
                          strength="preference" if final == "no_preference" else strength)
            self.assertEqual(session.inspect_candidates(), replay.inspect_candidates())
            rows = {row["id"]: row for row in session.inspect_candidates()}
            self.assertNotEqual(rows["unknown"]["tier"], "excluded")
            if final == "no_preference":
                self.assertEqual(session.progress()["candidate_count"], 3)


if __name__ == "__main__":
    unittest.main()
