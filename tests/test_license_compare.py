"""Pair comparison invariants on synthetic examples and local registry descriptions."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tools.index import execute, parser
from tools.benchmark_compare import check_population
from tools.licensing_cli import _compare_remaining, _comparison_passages, _identified_pair, _legal_view, _pair_summary
from tools.licensing_framework import AttributeDefinition, KnowledgeSnapshot
from tools.records import Catalog, DataError, ROOT, encode
from tools.selection_engine import SelectionSession


class CompareTests(TestCase):
    def test_overview_counts_activity_and_version_gaps_separately_from_attributes(self):
        from tools.selection_engine import _context_comparisons
        definition = AttributeDefinition("use", "example", "Use?", 1, ("permit", "no_preference"))
        session = SelectionSession(KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"use": "permit"}} for key in ("A", "B")]))
        term = {"predicate": "term", "claim": {"id": "test", "revision": 1}, "modality": "may",
                "statement": "Synthetic option", "conditions": [], "limitations": [], "sources": []}
        for first, second in (("A", "B"), ("B", "A")):
            pair = session.compare_profiles(first, second)
            side = pair["left" if first == "A" else "right"]
            for field, rows, topic in (("version_elections", "version_comparisons", "example-version"),
                                       ("context_terms", "context_comparisons", "notice-content")):
                side[field] = [dict(term, topic=topic)]
                pair[rows] = _context_comparisons(pair["left"], pair["right"], field=field)
                for detailed in (False, True):
                    text = _pair_summary(pair, detailed=detailed)
                    self.assertIn("1 version choice", text)
                    self.assertNotIn("findings match or differ only in presentation", text)
            self.assertIn("0 attributes, 1 activity topic, 1 version choice", text)
            self.assertIn("Only one edition has version findings", _pair_summary(pair))
            other = pair["right" if first == "A" else "left"]
            other["version_elections"] = [dict(term, topic="different-choice")]
            pair["version_comparisons"] = _context_comparisons(
                pair["left"], pair["right"], field="version_elections")
            overview = _pair_summary(pair)
            self.assertIn("Both editions address version choices", overview)
            self.assertIn("Some questions lack paired evidence", overview)
            self.assertIn("2 version choices", overview)
            pair["focused_attribute"] = "use"
            self.assertIn("Unresolved or missing findings (0 attributes)", _pair_summary(pair))

    def test_version_navigation_keeps_separate_notices_and_exact_editions(self):
        from tools.licensing_cli import _version_links

        a, b = "choose-gplv2-or-fsf-published-later-version", "stated-later-edition-election"
        common, proxy = "unnumbered-version-choice", "proxy-version-acceptance"
        versions = {a: "insufficient_evidence", b: "insufficient_evidence",
                    proxy: "insufficient_evidence", common: "textual_treatment",
                    "version-election": "equivalent_findings"}

        def profile(label, keys):
            return dict(name=label, compared_as=label, identifiers=[label],
                        version_elections=[dict(topic=key) for key in keys])

        first = profile("A-only", (a, common, "version-election"))
        second = profile("B-only", (b, proxy, common, "version-election"))
        for x, y in ((first, second), (second, first)):
            lines = _version_links(dict(left=x, right=y), versions)
            text = " ".join(lines)
            self.assertIn(f"keeps {x['name']} and {y['name']} fixed", text)
            self.assertEqual(text.count("Does the notice allow later versions?"), 1)
            self.assertIn(f"A-only [--attribute {a}]", text)
            self.assertIn(f"B-only [--attribute {b}]", text)
            self.assertIn(f"B-only [--attribute {proxy}]", text)
            self.assertIn(f"Both editions [--attribute {common}]", text)
            self.assertIn("Unpaired terms remain unresolved", text)
            self.assertEqual(text.count("--attribute"), 4)
            self.assertFalse(_version_links(dict(left=x, right=y), {"version-election": "equivalent_findings"}))

    def test_context_sweep_checks_missing_sides_and_reference_ownership(self):
        from tools.benchmark_compare import _check_context
        ref = {"id": "network", "revision": 1}
        left = {"context_terms": [{"topic": "offer", "claim": ref}]}
        row = {"topic": "offer", "left": [ref], "right": [], "classification": "insufficient_evidence"}
        reverse = dict(row, left=[], right=[ref])
        _check_context(left, {}, [row], [reverse])
        with self.assertRaises(DataError):
            _check_context(left, {}, [row], [row])
        with self.assertRaises(DataError):
            _check_context(left, {}, [dict(row, classification="equivalent_findings")],
                           [dict(reverse, classification="equivalent_findings")])
        with self.assertRaises(DataError):
            _check_context(left, {}, [], [])
        left["context_terms"][0]["predicate"] = "explicit-absence"
        both = dict(row, right=[ref], classification="unresolved")
        _check_context(left, left, [both], [both])
        for classification in ("equivalent_findings", "textual_treatment"):
            incorrect = dict(both, classification=classification)
            with self.assertRaisesRegex(DataError, "unresolved contextual"):
                _check_context(left, left, [incorrect], [incorrect])

    def test_comparison_headings_cover_the_shared_questions_without_changing_priority(self):
        import json
        from tools.licensing_cli import _COMPARISON_TOPICS, _PRIORITY_TOPICS

        definitions = json.loads((ROOT / "licensing/attributes/v1.json").read_bytes())["attributes"]
        for definition in definitions:
            heading = _COMPARISON_TOPICS[definition["id"]]
            self.assertNotIn("draft", heading)
            self.assertNotEqual(heading, definition["question"])
        self.assertNotIn("liability_limit", _PRIORITY_TOPICS)

    def test_reference_identity_and_evidence_controls(self):
        definition = AttributeDefinition("use", "example", "Use the paper?", 1,
                                         ("permit", "prohibit", "no_preference"))

        def session(red, blue):
            return SelectionSession(KnowledgeSnapshot.from_fixture((definition,), [
                {"id": "R", "identifiers": ["RedAlias"], "name": "Red", "facts": red},
                {"id": "B", "name": "Blue", "facts": blue}]))

        grant = {"use": {"state": "permit", "statement": "You may use the paper."}}
        # The registry has one record per edition. Compare identity both
        # before and after evidence becomes available, never across snapshots.
        for facts in ({}, grant):
            for other in ("R", "RedAlias"):
                pair = _identified_pair(session(facts, {}), ["R", other])
                self.assertTrue(pair["same_edition"])
                self.assertIn("same edition", _pair_summary(pair))
                self.assertEqual(pair["classifications"],
                                 {"equivalent_findings" if facts else "insufficient_evidence": 1})
        empty = session({}, {}).compare_profiles("R", "B")
        self.assertEqual(empty["classifications"], {"insufficient_evidence": 1})
        self.assertIn("insufficient", _pair_summary(empty))
        for pair, expected in ((empty, "Evidence is insufficient"),
                               (session(grant, grant).compare_profiles("R", "B"), "assessed findings match")):
            _comparison_passages(SimpleNamespace(packaged={}), pair)
            self.assertIn(expected, _legal_view(pair))
        empty["focused_attribute"] = "use"
        self.assertEqual(_legal_view(empty).count("No source reference for this topic."), 2)
        for left, right in (("R", "B"), ("B", "R")):
            sparse = session({}, grant).compare_profiles(left, right)
            summary = _pair_summary(sparse)
            self.assertLess(summary.index("No assessment recorded for Red"), summary.index("You may use"))
            self.assertIn("No topic has evidence for both editions", summary)
        def unresolved(condition):
            return {"use": {"state": "unresolved", "conditions": [condition],
                            "statement": "You may use the paper if " + condition + " holds."}}
        unknown = session(unresolved("A"), unresolved("B")).compare_profiles("R", "B")
        self.assertEqual(unknown["classifications"], {"unresolved": 1})
        for condition in ("A", "B"):
            self.assertIn(condition + " holds.", _pair_summary(unknown, detailed=True))
        silent = session({"use": "not_addressed"}, grant).compare_profiles("R", "B")
        self.assertEqual(silent["classifications"], {"textual_treatment": 1})
        self.assertIn("You may use the paper.", _pair_summary(silent))
        self.assertNotIn("prohibit", _pair_summary(silent))

    def setUp(self):
        definitions = tuple(AttributeDefinition(k, "example", k + "?", 1,
                            ("permit", "prohibit", "no_preference"))
                            for k in ("use", "same", "gap", "silent", "unknown", "scope", "terms"))
        self.snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "identifiers": [key + "-alias"], "facts": {
                "use": state, "same": "permit", "unknown": "unresolved",
                "silent": "not_addressed" if key == "a" else "permit",
                "scope": {"state": "permit", "applicability": {"activity": key}},
                "terms": {"state": "permit", "conditions": ["notice" if key == "a" else "payment"]}}}
            for key, state in (("a", "permit"), ("b", "prohibit"))])

    def test_tie_omits_matching_descriptions_but_preserves_different_conditions(self):
        from dataclasses import replace

        def candidate(original):
            terms = []
            for topic in ("notice-content", "reuse-and-sale"):
                conditions = ["on redistribution"] if topic == "notice-content" else [original.id]
                terms.append({"topic": topic, "predicate": "condition", "modality": "conditional",
                              "claim": {"id": original.id + topic, "revision": 1},
                              "scope": {"activity": "copy", "material": "software", "edition": original.id},
                              "statement": "Check the notice.", "conditions": conditions,
                              "limitations": ["Covered software only."], "sources": []})
            return replace(original, context_terms=tuple(terms))

        snap = replace(self.snapshot, candidates=tuple(map(candidate, self.snapshot.candidates)))
        session = SelectionSession(snap)
        leaders = [{"id": c.id} for c in snap.candidates]
        for left, right in (("a", "b"), ("b", "a")):
            diagnosis = session._diagnose_tie(left, right, leaders)
            self.assertEqual(diagnosis["unscored_context"], ["reuse-and-sale"])
            pair = session.compare_profiles(left, right)
            self.assertEqual([r["classification"] for r in pair["context_comparisons"]],
                             ["textual_treatment", "textual_treatment"])
        self.assertEqual(session.answers, {})

    def test_focus_on_one_sided_activity_preserves_uncertainty_and_limits_legal_view(self):
        from dataclasses import replace
        left, right = self.snapshot.candidates
        topic = "notice-additions"
        term = {"topic": topic, "predicate": "permission", "modality": "conditional",
                "claim": {"id": "one", "revision": 1}, "statement": "Include an attribution.",
                "conditions": ["Only for copies."], "limitations": ["Check the notices."],
                "scope": {"activity": "copy", "material": "software", "edition": "1",
                          "authority": "fixture", "revision": "1"},
                "sources": [{"basis": {"kind": "source", "id": "fixture", "revision": 1},
                             "citation": {"locator": "Section A"}}]}
        other = dict(term, topic="another-topic", statement="Unrelated statement.")
        snap = replace(self.snapshot, candidates=(replace(left, context_terms=(term, other)), right))
        session = SelectionSession(snap)
        pair = _compare_remaining(session, ["a-alias", "b"], attribute=topic)
        self.assertEqual(pair["context_comparisons"][0]["classification"], "insufficient_evidence")
        self.assertFalse(pair["rows"])
        summary = _pair_summary(pair)
        self.assertIn("One-sided evidence", summary)
        self.assertIn("Only for copies.", summary)
        self.assertNotIn("Unrelated", summary)
        self.assertEqual(pair["left"], _identified_pair(session, ["b", "a-alias"], attribute=topic)["right"])
        _comparison_passages(SimpleNamespace(packaged=set()), pair)
        self.assertEqual(pair["context_legal"]["right"]["excerpt_status"], "unassessed")
        self.assertIn("No assessment for this topic", _legal_view(pair))
        self.assertIn("Section A", _legal_view(pair))
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile
        draft = dict(session.inspect_profile("a"), draft_context={}, note="Example",
                     decisions=[{"attribute_id": "use"}])
        before = encode(draft)
        view = _focus_generation_profile(draft, topic)
        self.assertEqual(view["draft_topic_status"], "unassessed")
        self.assertEqual(view["context_comparisons"][0]["left"], [])
        self.assertEqual(view["context_comparisons"][0]["right"], [term["claim"]])
        self.assertEqual(view["context_terms"], pair["left"]["context_terms"])
        rendered = _format_generation_profile(view)
        self.assertIn("No gain or loss", rendered)
        self.assertIn("Only for copies.", rendered)
        self.assertNotIn("Unrelated", rendered)
        self.assertEqual(before, encode(draft))

    def test_repeated_comparisons_recheck_answers_and_snapshot_identity(self):
        session = SelectionSession(self.snapshot)
        def compare():
            return session.compare_profiles("a", "b", attribute_id="use")["rows"][0]

        first = compare()
        first["left"]["facts"].clear()
        session.answer("use", "permit")
        self.assertEqual(compare()["left_evaluation"]["outcome"], "supported")
        session.revise("use", "prohibit", strength="mandatory")
        revised = compare()
        self.assertEqual(revised["relevance"], "mandatory")
        self.assertEqual(revised["left_evaluation"]["outcome"], "conflict")
        self.assertEqual(revised["comparison"], "different_states")
        session.snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
            {"id": key, "name": key, "facts": {"use": "prohibit"}} for key in ("a", "b")])
        self.assertEqual(session.snapshot.revision, self.snapshot.revision)
        self.assertEqual(compare()["classification"], "equivalent_findings")
        self.assertEqual(compare()["left_evaluation"]["outcome"], "supported")

    def test_names_inside_words_preserve_conditions_and_tie_contrasts(self):
        for template, embedded in (("Credit {}.", False), ("If {}d externally", True),
                                   ("Apply {}.2", True)):
            snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
                {"id": key, "name": name, "facts": {
                    "same": "permit", "terms": {"state": "conditional",
                        "conditions": [template.format(name)], "statement": template.format(name)}}}
                for key, name in (("a", "use"), ("b", "share"))])
            session = SelectionSession(snapshot)
            session.answer("same", "permit", strength="mandatory")
            result = session.result()
            self.assertFalse(result["unique"])
            self.assertEqual("tie_comparison" in result, embedded)
            for ids in (("a", "b"), ("b", "a")):
                pair = session.compare_profiles(*ids, attribute_id="terms")
                self.assertEqual(pair["rows"][0]["comparison"],
                                 "different_conditions" if embedded else "candidate_name_only_in_wording")
                if embedded:
                    summary = _pair_summary(pair)
                    for name in ("use", "share"):
                        self.assertIn(template.format(name), summary)

    def test_publisher_markdown_requires_exact_subrange_and_rights_pin(self):
        catalog = Catalog(ROOT)
        identifier = "PolyForm-Noncommercial-1.0.0"
        raw, package = catalog.text(catalog.resolve(identifier))
        pair = SelectionSession(self.snapshot).compare_profiles("a", "b")
        pair["left"]["identifiers"] = [identifier]
        row = pair["rows"][0]
        citation = {"start": 992, "end": 1347, "sha256": sha256(raw[992:1347]).hexdigest()}
        row["left"]["facts"][0]["sources"] = [{"basis": {"kind": "source"}, "citation": citation}]
        _comparison_passages(catalog, pair)
        self.assertEqual(row["legal"]["left"]["excerpt_status"], "verified")
        passage, = row["legal"]["left"]["passages"]
        self.assertEqual(passage["text"].encode(), raw[992:1347])
        self.assertEqual(passage["rights"], package["rights"])
        citation.update(start=0, end=len(raw), sha256=package["sha256"])
        _comparison_passages(catalog, pair)
        self.assertEqual(row["legal"]["left"]["excerpt_status"], "no_verified_subrange")
        self.assertFalse(row["legal"]["left"]["passages"])
        with patch.dict(catalog.packaged[identifier], rights_sha256="0" * 64):
            with self.assertRaisesRegex(DataError, "rights"):
                _comparison_passages(catalog, pair)

    def test_generate_passages_resolve_the_requested_variant_and_preserve_gaps(self):
        from tools.licensing_cli import _attach_generation_passages
        catalog = Catalog(ROOT)
        identifier = "PolyForm-Noncommercial-1.0.0"
        raw, package = catalog.text(catalog.resolve(identifier))
        ref = {"start": 992, "end": 1347, "sha256": sha256(raw[992:1347]).hexdigest()}
        report = {"focused_attribute": "use", "name": "example", "knowledge_qualification": "synthetic",
                  "identifiers": [identifier, "other"], "draft_evidence": [], "license_sha256": None,
                  "decisions": [{"attribute_id": "use", "facts": [{"sources": [
                      {"basis": {"kind": "source"}, "citation": ref}]}]}]}
        _attach_generation_passages(catalog, report, "canonical")
        self.assertEqual(report["legal"]["edition"]["excerpt_status"], "ambiguous_identifier")
        _attach_generation_passages(catalog, report, identifier.lower())
        self.assertEqual(report["legal"]["draft"]["excerpt_status"], "intent_only")
        passage, = report["legal"]["edition"]["passages"]
        self.assertEqual(passage["text"].encode(), raw[992:1347])
        self.assertEqual(passage["rights"], package["rights"])
        ref["sha256"] = "0" * 64
        _attach_generation_passages(catalog, report, identifier)
        self.assertEqual(report["legal"]["edition"]["excerpt_status"], "no_verified_subrange")
        self.assertFalse(report["legal"]["edition"]["passages"])
        with patch.dict(catalog.packaged[identifier], rights_sha256="0" * 64):
            with self.assertRaisesRegex(DataError, "rights"):
                _attach_generation_passages(catalog, report, identifier)

    def test_pair_classification_and_symmetry(self):
        session = SelectionSession(self.snapshot)
        session.answer("use", "permit", strength="mandatory")
        before = session.result()
        pair = session.compare_profiles("a", "b")
        reverse = session.compare_profiles("b", "a")
        self.assertEqual([r["classification"] for r in pair["rows"]], [
            "restriction_difference", "equivalent_findings", "insufficient_evidence",
            "textual_treatment", "unresolved", "scope_difference", "conditional_difference"])
        self.assertEqual(pair["rows"][0]["relevance"], "mandatory")
        for x, y in zip(pair["rows"], reverse["rows"], strict=True):
            self.assertEqual(x["left"], y["right"])
            self.assertEqual(x["classification"], y["classification"])
        self.assertEqual(session.result(), before)

    def test_summary_keeps_scope_and_partial_findings_distinct_from_established_differences(self):
        pair = SelectionSession(self.snapshot).compare_profiles("a", "b")
        rows = {row["attribute_id"]: row for row in pair["rows"]}
        partial = rows["silent"]
        partial["left"]["facts"][0].update(state="unresolved", projection={"source_predicate": "partial-coverage"})
        partial.update(classification="unresolved", attribute_id="network_source_offer")
        pair["rows"] = [rows["scope"], partial]
        pair["context_comparisons"] = [{"topic": "organizational-scope", "classification": "textual_treatment"}]
        for side in ("left", "right"):
            pair[side]["context_terms"] = [{"topic": "organizational-scope", "statement": side,
                                           "conditions": ["control"], "claim": {"id": side, "revision": 1}}]
        text = _pair_summary(pair)
        self.assertIn("partial answer, broader effect unresolved", text)
        self.assertLess(text.index("scope?"), text.index("Which affiliates"))
        self.assertLess(text.index("hosted version"), text.index("scope?"))
        self.assertIn("a (unresolved)", text)
        self.assertIn("different circumstances", text)
        self.assertIn("legal effect under matching conditions open", text)

    def test_reuse_overview_groups_only_matching_descriptions_and_keeps_omissions(self):
        from tools.licensing_cli import _activity_summary, _reuse_overview
        topics = ["reuse-and-sale", "promotional-names", "default-warranty", "damages-coverage"]
        classes = dict.fromkeys(topics, "textual_treatment")
        pair = {side: {"name": side, "context_terms": [
            {"topic": key, "claim": {"id": side + key, "revision": 1}, "statement": "Record " + key,
             "conditions": ["on distribution"], "limitations": ["local scope"], "predicate": "condition",
             "modality": "conditional", "scope": {"edition": side, "material": "software", "activity": key}}
            for key in topics]} for side in ("left", "right")}
        pair["rows"] = []
        pair["left"]["context_terms"][1]["predicate"] = "explicit-absence"
        pair["right"]["context_terms"][2]["scope"]["material"] = "documentation"
        pair["right"]["context_terms"][3]["conditions"] = ["on receipt"]
        lines = _activity_summary(pair, topics, classes)
        text = "\n".join(lines)
        self.assertNotIn("reuse-and-sale", text)
        self.assertLess(text.index("Record promotional-names"), text.index("scoped description matches"))
        self.assertIn("does not establish legal equivalence", text)
        self.assertIn("legal effect of an omission", text)
        self.assertIn("on receipt", text)
        for key in topics[1:]:
            self.assertEqual(text.count("Record " + key), 2)
        # A scoped notice comparison supersedes a narrower textual lead only
        # in the overview. Keep the scored question when the user answered it.
        view = SelectionSession(self.snapshot).compare_profiles("a", "b")
        row = next(r for r in view["rows"] if r["attribute_id"] == "silent")
        row.update(attribute_id="preserve_copyright_notice", classification="textual_treatment")
        view["rows"] = [row]
        for side in ("left", "right"):
            view[side]["context_terms"] = [*pair[side]["context_terms"], dict(
                pair[side]["context_terms"][1], topic="notice-content", statement=side + " notice scope")]
        view["context_comparisons"] = [dict(topic=k, classification="textual_treatment")
                                       for k in (*topics, "notice-content")]
        overview = _pair_summary(view)
        self.assertIn("left notice scope", overview)
        self.assertNotIn("Check which copyright notices", overview)
        answered = SelectionSession(self.snapshot)
        answered.answer("silent", "permit", strength="mandatory")
        row.update(next(r for r in answered.compare_profiles("a", "b")["rows"] if r["attribute_id"] == "silent"))
        row.update(attribute_id="preserve_copyright_notice", classification="textual_treatment")
        self.assertIn("Check which copyright notices", _pair_summary(view))
        pair["rows"] = [{"requirement": "prefer", "relevance": "preference"}]
        self.assertFalse(_reuse_overview(pair, classes))
        pair["rows"] = []
        classes["reuse-and-sale"] = "unresolved"
        self.assertFalse(_reuse_overview(pair, classes))

    def test_activity_summary_preserves_limits_and_labels_deferred_and_single_topics(self):
        from tools.licensing_cli import _activity_summary
        topics = ["contribution-terms", "derivative-boundary", "patent-litigation-termination", "voluntary-support"]
        classes = dict.fromkeys(topics, "textual_treatment")
        classes["derivative-boundary"] = "insufficient_evidence"
        pair = {side: {"name": side, "context_terms": [
            {"topic": key, "claim": {"id": key, "revision": 1}, "statement": key,
             "conditions": ["trigger"], "limitations": ["Shared caveat", side + " " + key]}
            for key in topics if side == "left" or key != "derivative-boundary"]}
            for side in ("left", "right")}
        text = "\n".join(_activity_summary(pair, topics, classes))
        self.assertTrue(text.startswith("Before filing"))
        self.assertIn("right patent-litigation-termination", text)
        self.assertEqual(text.count("Shared caveat"), 1)
        self.assertIn("Only left assessed here", text)
        self.assertIn("Other comparisons:", text)
        self.assertIn("support or warranties", text)
        self.assertNotIn("voluntary-support@1", text)
        for topic in ("patent-acts", "notice-content"):
            topics.append(topic)
            classes[topic] = "textual_treatment"
            for side in ("left", "right"):
                pair[side]["context_terms"].append(dict(
                    pair[side]["context_terms"][0], topic=topic, statement=side + " " + topic,
                    claim={"id": topic, "revision": 1}))
        text = "\n".join(_activity_summary(pair, topics, classes))
        for topic in ("patent-acts", "notice-content", "patent-litigation-termination"):
            self.assertEqual(text.count(topic + "@1"), 2)
        self.assertIn("--attribute contribution-terms", text)
        compact = "\n".join(_activity_summary(pair, topics, classes, index_only=True))
        for topic in topics:
            self.assertIn(topic, compact)
            self.assertNotIn(topic + "@1", compact)

    def test_activity_overview_fits_both_sides_with_their_exceptions_or_neither(self):
        from tools.licensing_cli import _activity_summary
        topic = "notice-content"
        classes = {topic: "textual_treatment", "notice-additions": "insufficient_evidence"}
        pair = {side: {"name": side, "context_terms": [
            {"topic": topic, "statement": side + " finding", "conditions": [side + " trigger"],
             "limitations": [side + " exception"], "scope": {}, "modality": "conditional",
             "predicate": "obligation", "claim": {"id": side, "revision": 1}}]}
            for side in ("left", "right")}
        pair["left"]["context_terms"].append({"topic": "notice-additions"})
        for order in (pair, {"left": pair["right"], "right": pair["left"]}):
            text = "\n".join(_activity_summary(order, list(classes), classes, overview_words=120))
            self.assertIn("Only left assessed on 1 activity topic", text)
            self.assertIn("--attribute notice-content", text)
            for name in ("left", "right"):
                for suffix in (" finding", " trigger", " exception", "@1"):
                    self.assertIn(name + suffix, text)
            links = ["Inspect another question " * 40]
            before = encode(order)
            compact = "\n".join(_activity_summary(
                order, list(classes), classes, overview_words=120, followups=links))
            self.assertEqual(compact, text)
            self.assertEqual(encode(order), before)
            roomy = _activity_summary(order, list(classes), classes, overview_words=300, followups=links)
            self.assertIn(links[0], roomy)
            self.assertIn(text, "\n".join(roomy))
            short = "\n".join(_activity_summary(
                order, list(classes), classes, overview_words=1, followups=links))
            self.assertIn(links[0], short)
            self.assertIn("--attribute notice-content", short)
            self.assertNotIn(" finding", short)
            self.assertNotIn("@1", short)

    def test_related_offer_requires_selected_origin_and_unique_active_target(self):
        from tools.licensing_cli import _related_evidence_lines
        origin = {"id": "gnu-gpl3-context-supplementary-terms-permissions", "revision": 1}
        left = {"candidate_id": "first", "context_terms": [
            {"claim": origin, "scope": {"edition": "gnu-gpl-3.0"}, "topic": "supplementary-terms"}]}
        right = {"candidate_id": "second"}
        fact = {"statement": "Separate term.", "conditions": ["Trigger."], "limitations": ["Limit."],
                "state": "conditional", "claim": {"id": "linked", "revision": 1}}
        target = SimpleNamespace(id="third", name="Third", identifiers=["AGPL-3.0-only"],
                                 kind="license", state="active",
                                 inspection_fields=lambda: {},
                                 facts={"network_source_offer": [SimpleNamespace(to_dict=lambda: fact)]})
        snapshot = SimpleNamespace(qualification="selected-sces", candidates=[target])

        def evidence():
            return SelectionSession._related_network_offer(SimpleNamespace(snapshot=snapshot), left, right)

        self.assertEqual(evidence()["related_evidence"][0]["referenced_by"], [origin])
        rendered = "\n".join(_related_evidence_lines(evidence()))
        for item in ("Third", "Trigger.", "Limit.", "linked@1", "Separate term."):
            self.assertIn(item, rendered)
        snapshot.candidates.append(target)
        self.assertEqual(evidence(), {})
        snapshot.candidates.pop()
        snapshot.qualification = "archive-observation"
        self.assertEqual(evidence(), {})
        snapshot.qualification = "selected-sces"
        origin["revision"] = 2
        self.assertEqual(evidence(), {})

    def test_long_activity_index_groups_only_the_supplied_topics_once(self):
        from tools.licensing_cli import _activity_index
        keys = ["patent-acts", "source-format", "supplementary-terms", "damages-coverage",
                "forward-source-offer", "installation-information", "copy-fees-and-recipients"]
        lines = _activity_index(keys).splitlines()
        self.assertIn("Deliver source — forward-source-offer, source-format, installation-information", lines[1])
        self.assertCountEqual([key for line in lines[1:] for key in line.split(" — ")[1].split(", ")], keys)

    def test_deadlines_stay_visible_when_patent_detail_is_available(self):
        from tools.licensing_cli import _activity_order
        keys = ("patent-acts", "written-source-offer", "noncompliance-reinstatement", "supplementary-terms")
        classes = dict.fromkeys(keys, "textual_treatment")
        shown, deferred = _activity_order(keys, classes)
        self.assertEqual(shown, ["written-source-offer", "noncompliance-reinstatement"])
        self.assertEqual(deferred, ["patent-acts", "supplementary-terms"])
        classes["written-source-offer"] = "insufficient_evidence"
        self.assertEqual(_activity_order(keys, classes)[0], ["noncompliance-reinstatement", "patent-acts"])

    def test_paired_patent_overview_keeps_trigger_scope_and_notices_together(self):
        for first, second in (("a", "b"), ("b", "a")):
            pair = SelectionSession(self.snapshot).compare_profiles(first, second)
            pair["knowledge_qualification"] = "selected-sces"
            topics = ("notice-content", "patent-litigation-termination", "patent-acts")
            pair["context_comparisons"] = [{"topic": k, "classification": "textual_treatment"} for k in topics]
            for side in ("left", "right"):
                name = pair[side]["name"]
                pair[side]["context_terms"] = [
                    dict(topic=k, statement=name + " " + k, conditions=[name + " trigger"],
                         limitations=[name + " limit"], sources=[], modality="conditional",
                         scope={}, predicate="condition", claim=dict(id=name + "-" + k, revision=1))
                    for k in topics]
            rows = {r["attribute_id"]: r for r in pair["rows"]}
            patent, changes = rows["use"], rows["silent"]
            patent.update(attribute_id="patent_grant", classification="textual_treatment")
            changes.update(attribute_id="mark_changes", classification="textual_treatment")
            changes["left"]["facts"][0]["state"] = "require"
            changes["right"]["facts"][0]["state"] = "conditional"
            pair["rows"] = [patent, changes]
            before = encode(pair)
            text = _pair_summary(pair)
            for key in ("mark_changes", "patent_grant", *topics):
                self.assertIn("--attribute " + key, text)
            for name in ("a", "b"):
                for key in topics:
                    self.assertIn(name + "-" + key + "@1", text)
                self.assertIn(name + " trigger", text)
                self.assertIn(name + " limit", text)
            self.assertEqual(text.count("--detailed"), 1)
            self.assertIn("2 attributes deferred", text)
            self.assertEqual(before, encode(pair))
            changes["relevance"] = "mandatory"
            self.assertIn("identify changes", _pair_summary(pair))

    def test_dense_activity_view_keeps_change_marking_separate_from_notice_content(self):
        pair = SelectionSession(self.snapshot).compare_profiles("a", "b")
        topics = ("notice-content", "patent-litigation-termination", "patent-acts",
                  "contribution-terms", "derivative-boundary", "voluntary-support")
        pair["context_comparisons"] = [{"topic": k, "classification": "textual_treatment"} for k in topics]
        for side in ("left", "right"):
            pair[side]["context_terms"] = [
                {"topic": k, "statement": side, "conditions": ["when applicable"],
                 "modality": "conditional", "limitations": [], "sources": [],
                 "claim": {"id": k, "revision": 1}} for k in topics]
        rows = {r["attribute_id"]: r for r in pair["rows"]}
        notice = rows["silent"]
        notice["left"]["facts"][0]["state"] = "require"
        notice["right"]["facts"][0]["state"] = "conditional"
        notice.update(attribute_id="mark_changes", classification="textual_treatment")
        pair["rows"] = [rows["use"], notice]
        rows["use"]["attribute_id"] = "patent_grant"
        summary = _pair_summary(pair)
        self.assertIn("identify changes", summary)
        self.assertIn("contribution-terms, derivative-boundary, voluntary-support", summary)
        self.assertIn("identify changes", _pair_summary(pair, detailed=True))
        notice["classification"] = "restriction_difference"
        self.assertIn("identify changes", _pair_summary(pair))

    def test_population_checks_include_sparse_editions_and_exclude_unresolved_equivalence(self):
        snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
            {"id": key, "name": key, "facts": {"use": "unresolved"} if key != "a" else {}}
            for key in ("a", "b", "c")])
        report = check_population(snapshot)
        self.assertEqual(report["pairs"], 3)
        self.assertEqual(report["comparisons"], 21)
        self.assertEqual(report["classifications"], {"insufficient_evidence": 20, "unresolved": 1})
        self.assertEqual(check_population(snapshot), report)

    def test_population_rejects_symmetric_context_injection(self):
        original = SelectionSession.compare_profiles

        def inject(session, *args):
            pair = original(session, *args)
            for side in ("left", "right"):
                pair[side]["version_elections"] = [{"statement": "Unsupported election"}]
            return pair

        with patch.object(SelectionSession, "compare_profiles", inject):
            with self.assertRaisesRegex(DataError, "context differs from source"):
                check_population(self.snapshot)

    def test_population_rejects_symmetric_evidence_substitution(self):
        original = SelectionSession.compare_profiles

        def swapped(session, *args):
            pair = original(session, *args)
            row = pair["rows"][0]
            row["left"], row["right"] = row["right"], row["left"]
            return pair

        with patch.object(SelectionSession, "compare_profiles", swapped):
            with self.assertRaisesRegex(DataError, "comparison evidence differs"):
                check_population(self.snapshot)

    def test_standalone_alias_and_unknown(self):
        with patch("tools.licensing_cli.load_knowledge", return_value=(self.snapshot, {})):
            def run(*args):
                return execute(SimpleNamespace(root=Path(".")), parser().parse_args(
                    ["compare", *args, "--policy", "fixture"]))
            pair, text = run("a", "b-alias")
            self.assertNotIn("same?", text)
            self.assertEqual(encode(pair), encode(run("a", "b-alias", "--json")[0]))
            self.assertTrue(run("A-alias", "a")[0]["same_edition"])
            with self.assertRaises(DataError):
                run("a", "unknown")

    def test_compare_tied_previews_respect_focused_question(self):
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("permit", "conditional", "prohibit", "no_preference"))
                            for k in ("use", "copy"))
        session = SelectionSession(KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {"use": "permit", "copy": {
                "state": "permit", "conditions": [condition], "applicability": {"activity": key}}}}
            for key, condition in (("a", "Keep notice"), ("b", "Include instructions"))]))
        session.answer("use", "permit")
        session.answer("copy", "permit")
        for attribute in (None, "copy", "use"):
            pair = _compare_remaining(session, ["tied"], attribute=attribute)
            self.assertEqual("tie_diagnosis" in pair, attribute != "use")
            self.assertEqual("consider a 1" in _pair_summary(pair), attribute != "use")
            self.assertEqual("falls outside this scope" in _pair_summary(pair), attribute != "use")

    def test_tied_pair_distinguishes_missing_questions_from_skipped_differences(self):
        session = SelectionSession(self.snapshot)
        session.answer("same", "permit", strength="mandatory")
        result = session.result()
        self.assertFalse(result["unique"])
        tied = _compare_remaining(session, ["tied"])
        for side in ("left", "right"):
            self.assertEqual(tied[side]["candidate_id"], result["tie_diagnosis"][side])
        self.assertEqual(session.result(), result)
        with self.assertRaisesRegex(DataError, "No tied leaders"):
            _compare_remaining(SelectionSession(self.snapshot), ["tied"])
        causes = result["tie_diagnosis"]["reasons"]
        self.assertEqual(causes["matching_evaluated_findings"], ["same"])
        self.assertIn("use", causes["unanswered_difference"])
        session.answer("use", "no_preference")
        session.answer("unknown", "permit")
        causes = session.result()["tie_diagnosis"]["reasons"]
        self.assertIn("use", causes["no_preference"])
        self.assertIn("unknown", causes["insufficient_evidence"])

    def test_legal_terms_align_by_topic_and_keep_export_intact(self):
        raw = b"First Second Shared"
        package = {"rights": "example", "source": "publisher", "sha256": sha256(raw).hexdigest(),
                   "representation": "publisher plain text"}
        catalog = SimpleNamespace(packaged={"a", "b"}, resolve=lambda k: k, text=lambda k: (raw, package))

        def term(topic, start, end, digest=None):
            citation = {"start": start, "end": end, "locator": topic,
                        "sha256": digest or sha256(raw[start:end]).hexdigest()}
            return {"topic": topic, "sources": [{"basis": {"kind": "source"}, "citation": citation}]}

        shared = term("shared", 13, 19)
        pair = {"knowledge_qualification": "selected-sces", "same_edition": False, "rows": [],
                "left": {"name": "a", "context_terms": [shared, term("delivery", 0, 5)]},
                "right": {"name": "b", "context_terms": [term("scope", 6, 12), shared,
                                                         term("delivery", 6, 12, "0" * 64)]},
                "context_comparisons": [{"topic": "delivery", "classification": "textual_treatment"},
                                        {"topic": "shared", "classification": "equivalent_findings"},
                                        {"topic": "scope", "classification": "insufficient_evidence"}]}
        for _ in range(2):
            _comparison_passages(catalog, pair)
            before = encode(pair)
            view = _legal_view(pair)
            self.assertEqual(before, encode(pair))
            self.assertNotIn("Shared", view)
            delivery, scope = view.split("Scope [insufficient_evidence]")
            self.assertIn("First", delivery)
            self.assertNotIn("Second", delivery)
            self.assertIn("No verified excerpt range", delivery)
            self.assertIn("Second", scope)
            self.assertIn("No assessment for this topic", scope)
            self.assertNotIn("First", scope)
            pair["left"], pair["right"] = pair["right"], pair["left"]

    def test_matching_range_required_for_legal_display(self):
        raw = "prefix Original words suffix§".encode()
        package = {"rights": "example", "source": "publisher", "sha256": sha256(raw).hexdigest(),
                   "representation": "publisher plain text"}
        catalog = SimpleNamespace(packaged={"a"}, resolve=lambda key: key, text=lambda key: (raw, package))
        pair = SelectionSession(self.snapshot).compare_profiles("a", "b")
        pair["left"]["identifiers"] = ["a"]
        row = pair["rows"][0]
        citation = {"start": 7, "end": 21, "sha256": sha256(raw[7:21]).hexdigest(), "locator": "grant"}
        row["left"]["facts"][0]["sources"] = [{"basis": {"kind": "source"}, "citation": citation}]
        row["left"]["facts"][0]["sources"].append({
            "basis": {"kind": "source"},
            "citation": {"start": len(raw) - 1, "end": len(raw), "locator": "second reference",
                         "sha256": sha256(raw[-1:]).hexdigest()}})
        _comparison_passages(catalog, pair)
        self.assertIn("Original words", _legal_view(pair))
        self.assertIn("second reference", _legal_view(pair))
        self.assertEqual(len(row["legal"]["left"]["passages"]), 1)
        repeated = {**row, "attribute_id": "other"}
        view = {**pair, "rows": [row, repeated]}
        before = encode(view)
        text = _legal_view(view)
        self.assertEqual(text.count("Original words"), 1)
        self.assertIn("See passage P1.", text)
        self.assertIn("See references R1, R2.", text)
        self.assertEqual(encode(view), before)
        self.assertIn("Original words", _legal_view({**pair, "rows": [repeated]}))
        mirrored = {**row, "legal": dict.fromkeys(("left", "right"), row["legal"]["left"])}
        self.assertEqual(_legal_view({**pair, "rows": [mirrored]}).count("Original words"), 2)
        citation["end"] += 1
        _comparison_passages(catalog, pair)
        self.assertFalse(row["legal"]["left"]["passages"])

    def test_shared_edition_does_not_substitute_a_different_application_variant(self):
        snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [{
            "id": "edition", "name": "Example", "identifiers": ["old", "new"]}])
        catalog = SimpleNamespace(root=Path("."), packaged={"old"}, text=None)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})):
            pair, text = execute(catalog, parser().parse_args(
                ["compare", "old", "new", "--policy", "fixture"]))
        self.assertIn("Distinct identifiers", text)
        self.assertEqual(pair["right"]["compared_as"], "new")
        pair["left"]["compared_as"] = "edition"
        _comparison_passages(catalog, pair)
        self.assertTrue(all(not r["legal"]["right"]["passages"] for r in pair["rows"]))

    def test_same_condition_with_identifier_substitution_only_is_hidden_in_summary(self):
        def compare(extra):
            snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
                {"id": key, "name": "Edition " + key, "identifiers": [key + "-1.0"],
                 "facts": {"use": "permit", "terms": {"state": "permit", "conditions": [
                     "Under " + key + "-1.0 with notice" + (extra if key == "b" else "")]}}}
                for key in ("a", "b")])
            session = SelectionSession(snapshot)
            session.answer("use", "permit")
            self.assertEqual("tie_comparison" in session.result(), bool(extra))
            return session.compare_profiles("a", "b")
        pair = compare("")
        self.assertEqual(pair["rows"][-1]["classification"], "edition_label_only")
        self.assertIn("matching recorded terms apart from the edition label", _pair_summary(pair, detailed=True))
        self.assertEqual(compare(" and attribution")["rows"][-1]["classification"], "conditional_difference")
        self.assertNotIn("terms?", _pair_summary(pair))
        self.assertIn("Under b-1.0 with notice", _pair_summary(pair, detailed=True))
        self.assertIn("terms?", _pair_summary(compare(" and attribution")))

    def test_matching_attribute_does_not_hide_a_one_sided_context_term(self):
        pair = SelectionSession(self.snapshot).compare_profiles("a", "b", attribute_id="same")
        pair["left"]["context_terms"] = [{"topic": "delivery"}]
        pair["context_comparisons"] = [{"topic": "delivery", "classification": "insufficient_evidence"}]
        text = _pair_summary(pair)
        self.assertIn("Check the activity-specific terms separately", text)
        self.assertNotIn("findings match", text)

    def test_summary_does_not_describe_different_absence_scopes_as_matching(self):
        snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions[:1], [
            {"id": key, "name": key, "facts": {"use": {
                "state": "explicit_absence", "statement": "No term found.",
                "applicability": {"activity": activity}}}}
            for key, activity in (("a", "copy"), ("b", "modify"))])
        for ids in (("a", "b"), ("b", "a")):
            pair = SelectionSession(snapshot).compare_profiles(*ids)
            self.assertEqual(pair["classifications"], {"scope_difference": 1})
            text = _pair_summary(pair)
            self.assertIn("different situations or conditions", text)
            self.assertNotIn("findings match", text)
            self.assertIn("copy", _pair_summary(pair, detailed=True))

    def test_paired_silence_and_absence_cannot_establish_a_distinction(self):
        snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
            {"id": key, "name": key, "facts": {"use": state, "terms": {
                "state": "explicit_absence", "statement": statement}}}
            for key, state, statement in (("a", "not_addressed", "No term found."),
                                          ("b", "explicit_absence", "The text omits this provision."))])
        for ids in (("a", "b"), ("b", "a")):
            pair = SelectionSession(snapshot).compare_profiles(*ids)
            for row in pair["rows"]:
                if row["attribute_id"] in {"use", "terms"}:
                    self.assertEqual(row["classification"], "unresolved")
            self.assertNotIn("difference in wording or coverage", _pair_summary(pair, detailed=True))

    def test_distribution_links_keep_unresolved_attributions_separate_from_license_delivery(self):
        keys = ("provide_license_text_with_copies", "preserve_copyright_notice", "carry_notice_attributions")
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("require", "explicit_absence", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {
                keys[0]: state, keys[1]: state,
                keys[2]: {"state": scope, "statement": statement}}}
            for key, state, scope, statement in (
                ("a", "require", "conditional", "Include applicable credits when supplied."),
                ("b", "explicit_absence", "unresolved", "Separate credits remain unclear."))])
        session = SelectionSession(snapshot)
        for ids in (("a", "b"), ("b", "a")):
            text = _pair_summary(session.compare_profiles(*ids))
            self.assertIn("(unresolved) Separate credits remain unclear.", text)
            self.assertEqual(text.count("Include applicable credits when supplied."), 1)
            self.assertEqual(text.count("Separate credits remain unclear."), 1)
            self.assertEqual(text.count("Check --attribute carry_notice_attributions"), 2)
            self.assertNotIn("Separate credits", _pair_summary(_identified_pair(session, ids, attribute=keys[0])))
            pair = session.compare_profiles(*ids)
            pair["context_comparisons"] = [{"topic": "notice-content", "classification": "textual_treatment"}]
            for side in ("left", "right"):
                pair[side]["context_terms"] = [{"topic": "notice-content", "statement": "Notice terms " + side,
                                               "conditions": ["Distribution"], "claim": {"id": side, "revision": 1}}]
            grouped = _pair_summary(pair)
            self.assertIn("broader attribution question remains open for b.", grouped)
            self.assertEqual(grouped.count("Notice terms"), 2)
            self.assertEqual(grouped.count("Check --attribute carry_notice_attributions"), 1)

    def test_patent_links_only_quote_a_bound_same_side_breach_limitation(self):
        from tools.licensing_cli import _patent_termination_lines
        fact = {"state": "explicit_absence", "claim": {"id": "breach", "revision": 3},
                "statement": "No general breach term found.",
                "limitations": ["Patent termination differs.", "Another limitation."]}
        row = {"left": {"facts": [fact]}, "right": {"facts": []}, "classification": "scope_difference"}
        by_topic = {"termination_for_breach": row}
        self.assertEqual(_patent_termination_lines(by_topic, "left"),
                         ["    General breach and patent termination: No general breach term found. "
                          "Patent termination differs. (breach@3)"])
        self.assertEqual(_patent_termination_lines(by_topic, "right"), [])
        for state in ("not_addressed", "unresolved", "inapplicable"):
            fact["state"] = state
            self.assertEqual(_patent_termination_lines(by_topic, "left"), [])

    def test_peer_delivery_cannot_supply_a_missing_receipt_finding(self):
        from tools.licensing_cli import _download_context
        def term(topic, text):
            return {"topic": topic, "statement": text, "conditions": ["Specific route only."],
                    "limitations": [], "claim": {"id": text, "revision": 1}, "sources": []}
        a, b = [{"name": name, "context_terms": [term("designated-place-source-access", name)]}
                for name in ("A", "B")]
        b["context_terms"].extend([term("peer-source-directions", "Send."),
                                   term("incidental-peer-receipt", "Receive.")])
        for first, second in ((a, b), (b, a)):
            pair = {"left": first, "right": second}
            text = "\n".join(_download_context(pair))
            self.assertIn("B — Send.", text)
            self.assertIn("B — Receive.", text)
            self.assertEqual(text.count("Specific route only."), 2)
            self.assertEqual(text.count("No corresponding finding"), 2)
            pair["context_comparisons"] = [{"topic": "incidental-peer-receipt",
                                            "classification": "equivalent_findings"}]
            self.assertNotIn("Receive.", "\n".join(_download_context(pair)))
        a["context_terms"].append(dict(term("peer-source-directions", "No separate procedure."),
                                       predicate="explicit-absence"))
        for first, second in ((a, b), (b, a)):
            text = "\n".join(_download_context({"left": first, "right": second}))
            self.assertIn("--attribute peer-source-directions", text)
            self.assertIn("A — No separate procedure.", text)
            self.assertIn("neither permission nor prohibition", text)
            self.assertEqual(text.count("No corresponding finding"), 1)

    def test_conditional_scope_note_folds_only_exact_suffixes_for_the_same_question(self):
        from tools.licensing_cli import _short_finding
        suffix = (" For the shared mark_changes question, this conditional answer applies only to the stated "
                  "activity, material and conditions.")
        statement = "Mark files when distributing modified source."
        fact = {"state": "conditional", "statement": statement + suffix}
        self.assertEqual(_short_finding("mark_changes", fact), statement)
        self.assertEqual(_short_finding("other", fact), statement + suffix)
        self.assertEqual(_short_finding("mark_changes", dict(fact, state="unresolved")), statement + suffix)
        fact["statement"] += " Check the exception."
        self.assertEqual(_short_finding("mark_changes", fact), fact["statement"])

    def test_distribution_groups_skipped_notice_duties_but_never_matching_findings(self):
        keys = ("patent_grant", "source_disclosure", "provide_license_text_with_copies",
                "mark_changes", "preserve_copyright_notice")
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("require", "explicit_absence", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {
                k: {"state": state if k != keys[-1] else "conditional", "statement": key + " " + k,
                    "applicability": {"material": key},
                    "conditions": ["Except to correct a mistake." if k == keys[-1] else "Source only."]}
                for k in keys}} for key, state in (("a", "require"), ("b", "explicit_absence"))])
        session = SelectionSession(snapshot)
        for ids in (("a", "b"), ("b", "a")):
            pair = session.compare_profiles(*ids)
            text = _pair_summary(pair)
            for k in keys[3:]:
                self.assertIn("Check --attribute " + k, text)
                for key in ids:
                    self.assertEqual(text.count(key + " " + k), 1)
            self.assertIn("Source only.", _pair_summary(pair, detailed=True))
            self.assertIn("Except to correct a mistake.", text)
            self.assertNotIn("Changed files.", _pair_summary(pair, detailed=True))
            for row in pair["rows"]:
                if row["attribute_id"] in keys[3:]:
                    row["classification"] = "edition_label_only"
            self.assertNotIn("Changed files.", _pair_summary(pair))

    def test_scope_limits_follow_the_correct_party_without_repeating_general_caveats(self):
        keys = ("network_source_offer", "mark_changes", "reciprocity_file")
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("require", "explicit_absence", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "a", "name": "First", "facts": {key: {
                "state": "require", "statement": "A term applies.",
                "conditions": ["When shared."],
                "limitations": ["General caveat.", "Limited to " + key + "."]} for key in keys}},
            {"id": "b", "name": "Second", "facts": dict.fromkeys(keys, "not_addressed")}])
        for ids in (("a", "b"), ("b", "a")):
            pair = SelectionSession(snapshot).compare_profiles(*ids)
            text = _pair_summary(pair)
            for key in keys:
                self.assertEqual(text.count("Limited to " + key + "."), 1)
            self.assertIn("When shared.", text)
            self.assertNotIn("General caveat.", text)
            self.assertIn("General caveat.", _pair_summary(pair, detailed=True))

    def test_cure_summary_links_general_scope_only_when_both_procedures_are_shown(self):
        pair = SelectionSession(self.snapshot).compare_profiles("a", "b")
        row = next(r for r in pair["rows"] if r["attribute_id"] == "scope")
        row.update(attribute_id="reinstatement_after_cure", classification="scope_difference")
        pair["rows"] = [row]
        pair["context_comparisons"] = []
        for topic in ("noncompliance-reinstatement", "notice-content", "patent-litigation-termination"):
            pair["context_comparisons"].append({"topic": topic, "classification": "textual_treatment"})
            for side in ("left", "right"):
                pair[side].setdefault("context_terms", []).append({
                    "topic": topic, "statement": side + " " + topic, "conditions": ["trigger"],
                    "claim": {"id": topic, "revision": 1}, "sources": [], "limitations": [],
                    "modality": "conditional"})
            text = _pair_summary(pair)
            if topic == "noncompliance-reinstatement":
                self.assertIn("--attribute reinstatement_after_cure", text)
                self.assertIn("left noncompliance-reinstatement", text)
                self.assertIn("right noncompliance-reinstatement", text)
                self.assertIn("Can you regain rights", _pair_summary(pair, detailed=True))
        self.assertIn("Can you regain rights", text)
        self.assertNotIn("general cure assessments", text)

    def test_summary_keeps_related_limits_without_expanding_a_focused_query(self):
        keys = ("reciprocity_file", "reciprocity_work", "reinstatement_after_cure", "termination_for_breach")
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("require", "explicit_absence", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {
                "reciprocity_file": {"state": state, "statement": "Modified files.",
                                     "conditions": ["See the exception for linking."]},
                "reciprocity_work": {"state": "conditional", "statement": "Separate terms for combinations.",
                                     "conditions": ["Preserve the ability to relink."]},
                "reinstatement_after_cure": state,
                "termination_for_breach": {"state": "conditional", "statement": "Rights terminate.",
                                           "conditions": ["Downstream protection requires compliance."]}}}
            for key, state in (("a", "require"), ("b", "explicit_absence"))])
        session = SelectionSession(snapshot)
        text = _pair_summary(session.compare_profiles("a", "b"))
        self.assertIn("See the exception for linking.", text)
        self.assertIn("Separate terms for combinations.", text)
        self.assertIn("Preserve the ability to relink.", text)
        self.assertIn("Downstream protection requires compliance.", text)
        focused = _identified_pair(session, ["a", "b"], attribute="reciprocity_file")
        self.assertNotIn("Separate terms for combinations.", _pair_summary(focused))
        pair = session.compare_profiles("a", "b")
        topic = "combined-work-terms"
        pair["context_comparisons"] = [{"topic": topic, "classification": "textual_treatment"}]
        for side in ("left", "right"):
            pair[side]["context_terms"] = [{
                "topic": topic, "predicate": "condition" if side == "left" else "explicit-absence",
                "statement": side + " linking test.", "claim": {"id": side, "revision": 1},
                "conditions": ["Only for the stated activity."], "limitations": ["Scope limit."],
                "modality": "conditional", "sources": []}]
        short = _pair_summary(pair)
        for side in ("left", "right"):
            self.assertEqual(short.count(side + " linking test."), 1)
        self.assertIn("legal effect of an omission", short)
        self.assertIn("--attribute reciprocity_work", short)
        self.assertNotIn("Separate terms for combinations.", short)
        self.assertIn("Modified files.", _pair_summary(pair, detailed=True))
        work = _identified_pair(session, ["a", "b"], attribute="reciprocity_work")
        self.assertIn("Separate terms for combinations.", _pair_summary(work))

    def test_long_overview_defers_whole_secondary_rows_without_changing_evidence(self):
        keys = ("patent_grant", "redistribute_binary", "copyright_grant")
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("permit", "prohibit", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": name, "name": name, "facts": {
                k: {"state": state, "statement": name + "/" + k + " detail" * 160 + " end."}
                for k in keys}} for name, state in (("A", "permit"), ("B", "prohibit"))])
        session = SelectionSession(snapshot)
        for ids in (("A", "B"), ("B", "A")):
            pair = session.compare_profiles(*ids)
            before = encode(pair)
            short = _pair_summary(pair)
            full = _pair_summary(pair, detailed=True)
            deferred = [k for k in keys if f"[--attribute {k}]" in short]
            self.assertEqual(len(deferred), 2)
            for row in pair["rows"]:
                for side in ("left", "right"):
                    statement = row[side]["facts"][0]["statement"]
                    self.assertIn(statement, full)
                    self.assertEqual(statement in short, row["attribute_id"] not in deferred)
            self.assertEqual(encode(pair), before)
            for row in pair["rows"]:
                row["relevance"] = "preference"
            self.assertEqual(_pair_summary(pair).count(" end."), 6)

    def test_overview_accounts_for_both_upcoming_statements_and_keeps_silence_distinct(self):
        keys = ("patent_grant", "mark_changes")
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("permit", "prohibit", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": name, "name": name, "facts": {
                "patent_grant": {"state": grant, "statement": name + " patent" * 40},
                "mark_changes": {"state": marking, "statement": name + " modification" * 80}}}
            for name, grant, marking in (("A", "not_addressed", "not_addressed"), ("B", "permit", "require"))])
        session = SelectionSession(snapshot)
        for ids in (("A", "B"), ("B", "A")):
            pair = session.compare_profiles(*ids)
            brief = _pair_summary(pair)
            self.assertIn("[--attribute mark_changes]", brief)
            self.assertIn("A — text silent", brief)
            self.assertIn("B — requirement", brief)
            self.assertEqual(brief.count(" patent" * 40), 2)
            self.assertNotIn(" modification" * 80, brief)
            self.assertEqual(_pair_summary(pair, detailed=True).count(" modification" * 80), 2)

    def test_distribution_summary_keeps_conditions_without_repeating_them(self):
        keys = ("copyright_grant", "redistribute_binary")
        definitions = tuple(AttributeDefinition(key, "example", key, 1,
                            ("permit", "prohibit", "no_preference")) for key in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {attr: {"state": "permit",
             "conditions": [condition]} for attr in keys}}
            for key, condition in (("R", "Retain notice."), ("B", "Include instructions."))])
        pair = SelectionSession(snapshot).compare_profiles("R", "B")
        text = _pair_summary(pair)
        self.assertEqual(text.count("Retain notice."), 1)
        self.assertEqual(text.count("Include instructions."), 1)
        self.assertEqual(text.count("Same recorded conditions as for copyright grant."), 2)
        self.assertEqual(_pair_summary(pair, detailed=True).count("Retain notice."), 2)

    def test_summary_groups_repeated_extra_conditions_and_preserves_direction(self):
        snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
            {"id": key, "name": "Edition " + key, "identifiers": [key + "-1.0"],
             "facts": {attr: {"state": "permit", "conditions": [
                 "Under " + key + "-1.0 with notice", *extra]} for attr in ("use", "terms")}}
            for key, extra in (("a", []), ("b", ["Get permission for endorsements."]))])
        session = SelectionSession(snapshot)
        for a, b in (("a", "b"), ("b", "a")):
            pair = session.compare_profiles(a, b)
            text = _pair_summary(pair)
            self.assertEqual(text.count("Get permission for endorsements."), 1)
            self.assertIn("Additional recorded condition for Edition b", text)
            self.assertNotIn("with notice", text)
            self.assertIn("with notice", _pair_summary(pair, detailed=True))

    def test_extra_condition_does_not_hide_a_different_grant(self):
        snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
            {"id": key, "name": key, "facts": {"terms": {
                "state": "conditional", "statement": grant, "conditions": ["Keep notice.", *extra]}}}
            for key, grant, extra in (("a", "Copy the source.", []),
                                      ("b", "Copy the binary.", ["Include instructions."]))])
        session = SelectionSession(snapshot)
        for ids in (("a", "b"), ("b", "a")):
            text = _pair_summary(session.compare_profiles(*ids))
            for value in ("Copy the source.", "Copy the binary.", "Include instructions."):
                self.assertIn(value, text)
            self.assertNotIn("Additional recorded condition", text)
            self.assertNotIn("Keep notice.", text)
            self.assertIn("Keep notice.", _pair_summary(session.compare_profiles(*ids), detailed=True))

    def test_remaining_pair_reflects_preferences_and_exclusions(self):
        with patch("tools.licensing_cli.load_knowledge", return_value=(self.snapshot, {})):
            args = parser().parse_args(["choose", "--answers", "input.json", "--compare", "a", "b", "--json"])
            answer = {"attribute_id": "use", "state": "permit", "strength": "preference"}
            with patch("tools.licensing_cli._answer_actions", return_value=[answer]):
                pair, human = execute(SimpleNamespace(root=Path(".")), args)
                self.assertIsNone(human)
                self.assertEqual(pair["rows"][0]["relevance"], "preference")
                row = pair["rows"][0]
                self.assertEqual(row["requirement"]["state"], "permit")
                self.assertEqual(row["left_evaluation"]["outcome"], "supported")
                self.assertEqual(row["right_evaluation"]["outcome"], "conflict")
                args.attribute = "use"
                args.json = False
                focused, text = execute(SimpleNamespace(root=Path(".")), args)
                self.assertEqual(focused["rows"], [row])
                self.assertIn("Your answer: permit", text)
                self.assertIn("b [conflict]", text)
                self.assertNotIn("scope?", text)
                args.attribute = "same"
                matched, text = execute(SimpleNamespace(root=Path(".")), args)
                self.assertEqual(matched["classifications"], {"equivalent_findings": 1})
                self.assertIn("records match on this topic", text)
                self.assertNotIn("identify gaps", text)
                args.attribute = "use"
                answer["strength"] = "mandatory"
                with self.assertRaisesRegex(DataError, "remaining"):
                    execute(SimpleNamespace(root=Path(".")), args)
                args.attribute = "same"
                args.include_excluded = True
                report, text = execute(SimpleNamespace(root=Path(".")), args)
                self.assertEqual(report["eligibility"]["left"]["mandatory_conflicts"], [])
                conflict, = report["eligibility"]["right"]["mandatory_conflicts"]
                self.assertEqual(conflict["attribute_id"], "use")
                self.assertIn("b was excluded", text)
                self.assertIn("records match on this topic", text)
                args.compare = None
                with self.assertRaisesRegex(DataError, "requires --compare"):
                    execute(SimpleNamespace(root=Path(".")), args)

    def test_focused_comparison_preserves_scope_and_checks_other_requirements(self):
        session = SelectionSession(self.snapshot)
        session.answer("scope", "permit", context={"activity": "a"}, strength="mandatory")
        before = session.checkpoint()
        with patch.object(session, "inspect_candidates", side_effect=AssertionError("full inventory read")):
            pair = _compare_remaining(session, ["a", "b"], attribute="scope")
            reverse = _compare_remaining(session, ["b", "a"], attribute="scope")
        row, = pair["rows"]
        self.assertEqual(row["requirement"]["context"], {"activity": "a"})
        self.assertEqual(row["left_evaluation"]["outcome"], "supported")
        self.assertEqual(row["right_evaluation"]["outcome"], "inapplicable")
        self.assertEqual(row["right_evaluation"], reverse["rows"][0]["left_evaluation"])
        self.assertIn("different circumstances", _pair_summary(pair))
        self.assertEqual(session.checkpoint(), before)
        session.answer("use", "permit", strength="mandatory")
        with self.assertRaisesRegex(DataError, "remaining"):
            _compare_remaining(session, ["a", "b"], attribute="scope")
        session.remove("use")
        self.assertEqual(session.remaining_ids(), {"a", "b"})

    def test_provisional_version_election_pairs_source_fields_without_rewriting_records(self):
        for a, b in (("GPL-2.0-only", "GPL-3.0-only"), ("GPL-3.0-only", "GPL-2.0-only")):
            pair, text = execute(Catalog(ROOT), parser().parse_args(["compare", a, b, "--detailed"]))
            version, = [r for r in pair["rows"] if r["attribute_id"].startswith("version_")]
            self.assertEqual(version["classification"], "textual_treatment")
            for side, record in zip(("left", "right"), pair["records"], strict=True):
                self.assertEqual(version[side], record["dimensions"][version["source_attributes"][side]])
                self.assertIn(version[side]["text"], text)

    def test_provisional_preserves_existing_records(self):
        catalog = Catalog(ROOT)
        pair, text = execute(catalog, parser().parse_args(["compare", "MIT", "Apache-2.0"]))
        self.assertEqual(pair["status"], "provisional")
        self.assertEqual(len(pair["records"]), 2)
        self.assertIn("Provisional", text)
        self.assertIn("patent", text)
        focused, detail = execute(catalog, parser().parse_args(
            ["compare", "MIT", "Apache-2.0", "--attribute", "patent_grant"]))
        self.assertEqual([row["attribute_id"] for row in focused["rows"]], ["patent_grant"])
        self.assertEqual(focused["records"], pair["records"])
        self.assertIn("https://", detail)
        with self.assertRaisesRegex(DataError, "unknown comparison attribute"):
            execute(catalog, parser().parse_args(["compare", "MIT", "Apache-2.0", "--attribute", "invalid"]))
        result, legal = execute(catalog, parser().parse_args(["compare", "MIT", "Apache-2.0", "--legal"]))
        row = next(r for r in result["rows"] if r["attribute_id"] == "patent_grant")
        self.assertFalse(row["legal"]["left"]["passages"])
        passage, = row["legal"]["right"]["passages"]
        self.assertIn("Grant of Patent License", legal)
        self.assertEqual(passage["text"].encode(), (ROOT / "LICENSE").read_bytes()[passage["start"]:passage["end"]])

    def test_one_sided_evidence_is_visible_without_inferring_an_opposite_term(self):
        catalog = Catalog(ROOT)
        for left, right, topic in (("BSD-2-Clause", "BSD-3-Clause", "endorsement"),
                                   ("GPL-3.0-only", "LGPL-3.0-only", "linked_works")):
            pair, text = execute(catalog, parser().parse_args(["compare", left, right]))
            row = next(r for r in pair["rows"] if r["attribute_id"] == topic)
            self.assertEqual(row["classification"], "insufficient_evidence")
            self.assertIn(row["right"]["text"], text)
            self.assertIn("No assessment recorded", text)
