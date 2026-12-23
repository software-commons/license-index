"""Scripted comparisons use synthetic candidates only."""
import json
from unittest import TestCase
from unittest.mock import patch

from tools import benchmark_choice, benchmark_compare
from tools.benchmark_choice import measure, measure_scenarios
from tools.licensing_framework import AttributeDefinition, AttributeFact, KnowledgeSnapshot, LicenseCandidate
from tools.records import DataError
from tools.selection_engine import SelectionSession


class ChoiceBenchmarkTests(TestCase):
    @staticmethod
    def _two_editions():
        definition = AttributeDefinition("use", "sample", "Use", 1, ("permit", "prohibit", "no_preference"))
        return KnowledgeSnapshot.from_fixture((definition,), [
            {"id": "a", "name": "A", "facts": {"use": {"state": "permit"}}},
            {"id": "b", "name": "B", "facts": {"use": {"state": "prohibit"}}}])

    def test_combined_population_uses_one_selection_per_invocation(self):
        snapshot = self._two_editions()
        args = ["benchmark_choice", "--policy", "policy", "--compare-population", "a"]
        with patch("sys.argv", args), patch.object(benchmark_choice, "Catalog"), \
                patch.object(benchmark_choice, "load_knowledge", return_value=(snapshot, {})) as load, \
                patch("builtins.print") as emit:
            benchmark_choice.main()
            load.assert_called_once()
            emit.assert_called_once()
            report = json.loads(emit.call_args.args[0])
            self.assertEqual(report["compare"]["pairs"], 1)
            self.assertEqual(report["choose"]["profile_coverage"], report["compare"]["profile_coverage"])
            self.assertEqual(len(report["choose"]["runs"]), 1)
            emit.reset_mock()
            with patch.object(benchmark_compare, "check_population",
                              return_value={"revision": "changed"}):
                with self.assertRaisesRegex(DataError, "selections differ"):
                    benchmark_choice.main()
            self.assertEqual(load.call_count, 2)
            emit.assert_not_called()

    def test_expiry_during_serialization_suppresses_standalone_and_combined_results(self):
        from datetime import datetime, timezone
        serialize = json.dumps

        def expire(value, **kwargs):
            output = serialize(value, **kwargs)
            if isinstance(value, dict) and "indent" in kwargs and expected_key in value:
                object.__setattr__(snapshot, "_selected_deadline", datetime(2000, 1, 1, tzinfo=timezone.utc))
            return output

        for module, arguments, expected_key in (
                (benchmark_choice, ["--compare-population", "a"], "shared_load_seconds"),
                (benchmark_choice, ["a"], "runs"),
                (benchmark_compare, [], "pairs")):
            snapshot = self._two_editions()
            with self.subTest(expected_key), patch("sys.argv", ["benchmark", "--policy", "policy", *arguments]), \
                    patch.object(module, "Catalog"), patch("json.dumps", side_effect=expire), \
                    patch.object(module, "load_knowledge", return_value=(snapshot, {})), \
                    patch("builtins.print") as emit:
                with self.assertRaisesRegex(DataError, "deadline"):
                    module.main()
                emit.assert_not_called()

    def test_shared_scope_replay_returns_directly_to_individual_interview(self):
        definitions = tuple(AttributeDefinition(k, "sample", k, 1, ("permit", "prohibit", "no_preference"))
                            for k in ("first", "second", "third"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "target", "name": "Target", "facts": {
                k: {"state": "permit", "applicability": {"activity": "run" if k == "first" else "copy"}}
                for k in ("first", "second", "third")}}])
        report = measure(snapshot, ["target"], topics_first=True)
        for mode in ("shared", "fixed_shared"):
            run = report["runs"][0][mode]
            self.assertEqual(run["shared_groups"], 1)
            self.assertEqual(run["answer_prompts"], 8)
            self.assertEqual(run["trace"][-2]["attributes"], ["second", "third"])
            self.assertEqual(run["trace"][-1]["question"], "first.context.activity")
            self.assertEqual(report["answer_prompts"][mode]["median"], 8)

    def test_alternative_scope_shortcut_counts_only_exact_displayed_context(self):
        definitions = tuple(AttributeDefinition(k, "sample", k, 1, ("permit", "prohibit", "no_preference"))
                            for k in ("first", "second"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": name, "name": name, "facts": {
                k: {"state": "permit", "applicability": {"activity": "copy", "material": name}}
                for k in ("first", "second")}} for name in ("source", "binary")])
        report = measure(snapshot, ["binary"], topics_first=True)
        for mode in ("combined", "fixed_combined"):
            self.assertEqual(report["answer_prompts"][mode]["total"], 6)
        for mode in ("shared", "fixed_shared"):
            self.assertEqual(report["answer_prompts"][mode]["total"], 5)
            self.assertEqual(report["runs"][0][mode]["shared_groups"], 1)

    def test_topics_first_keeps_scope_pending_and_rechecks_surviving_candidates(self):
        definitions = tuple(AttributeDefinition(k, "sample", k, 1,
                            ("permit", "prohibit", "no_preference")) for k in ("a", "b"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": str(i), "name": str(i), "facts": {
                "a": {"state": "permit" if i == 0 else "prohibit",
                      "applicability": {"activity": "copy" if i < 2 else "run"}},
                "b": "permit" if i < 2 else "prohibit"}} for i in range(3)])
        session = SelectionSession(snapshot)
        session.answer("a", "permit")
        self.assertEqual(session.next_question()["kind"], "applicability")
        before = session.inspect_candidates()
        session.topics_first = True
        self.assertEqual(session.next_question()["id"], "b")
        self.assertEqual(session.inspect_candidates(), before)
        progress = session.answer("b", "permit", strength="mandatory")
        self.assertFalse(progress["complete"])
        self.assertIn("copy", progress["next_question"]["options"])
        self.assertNotIn("run", progress["next_question"]["options"])
        self.assertFalse(session.context_skips)
        script = {"both": [{"attribute_id": k, "state": "permit", "strength": "mandatory"}
                           for k in ("a", "b")]}
        run = measure_scenarios(snapshot, script, topics_first=True)["runs"][0]
        for mode in ("adaptive", "fixed"):
            self.assertEqual(run[mode]["trace"][-1]["state"], "unsure")
            self.assertEqual(run[mode]["last_requirement_prompt"], 2)
        self.assertTrue(run["same_ranking_and_outcomes"])

    def test_topic_batches_preserve_substantive_choices_and_count_menu_inputs(self):
        keys = ("a", "b", "c", "d", "e")
        definitions = tuple(AttributeDefinition(key, "sample", key, 1,
                            ("permit", "prohibit", "no_preference")) for key in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": name, "name": name, "facts": dict.fromkeys(keys, name)}
            for name in ("permit", "prohibit")])
        script = {"use": [{"attribute_id": "e", "strength": "mandatory", "state": "permit"}]}
        report = measure_scenarios(snapshot, script, group_topics=True)
        self.assertTrue(report["runs"][0]["same_ranking_and_outcomes"])
        for mode in ("fixed", "adaptive"):
            run = report["runs"][0][mode]
            self.assertEqual(run["questions"], 5)
            self.assertEqual(run["answer_prompts"], 3)
            self.assertEqual(report["metrics"][mode]["mean_exclusion_prompt"], 3)
            metrics = report["metrics"][mode]
            self.assertEqual(metrics["median_answer_prompts"], 3)
            self.assertEqual(metrics["worst_answer_prompts"], 3)
            self.assertEqual(metrics["prompts_with_exclusions"], 1)
            self.assertEqual(metrics["prompts_without_exclusions"], 2)
            self.assertEqual(metrics["eliminated_per_answer_prompt"], 1 / 3)
            self.assertEqual(metrics["cases_without_recommendation"], 0)
            self.assertEqual(report["metrics"][mode]["last_exclusion_prompt"], 3)
            self.assertEqual(report["metrics"][mode]["median_last_requirement_prompt"], 3)
            self.assertEqual(report["metrics"][mode]["cases_with_all_requirements"], 1)
            self.assertEqual(run["trace"][0]["attributes"], list(keys[:4]))
            self.assertEqual(run["trace"][0]["after"], 2)
            self.assertEqual(run["recommended"], "permit")

    def test_exclusion_position_counts_each_candidate_in_a_batch(self):
        definitions = tuple(AttributeDefinition(k, "sample", k, 1,
                            ("permit", "prohibit", "no_preference")) for k in ("a", "b"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": str(i), "name": str(i), "facts": {
                "a": "permit" if i < 2 else "prohibit", "b": "permit" if i == 0 else "prohibit"}}
            for i in range(4)])
        report = measure_scenarios(snapshot, {"both": [
            {"attribute_id": k, "state": "permit", "strength": "mandatory"} for k in ("a", "b")]})
        fixed = report["metrics"]["fixed"]
        self.assertEqual(fixed["mean_exclusion_prompt"], 4 / 3)
        self.assertEqual(fixed["last_exclusion_prompt"], 2)
        self.assertEqual(fixed["prompts_with_exclusions"], 2)
        self.assertEqual(fixed["eliminated_per_answer_prompt"], 1.5)

    def test_only_actual_recommendations_count_against_references(self):
        definition = AttributeDefinition("use", "sample", "Allow use?", 1, ("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": state, "name": state, "facts": {"use": state}} for state in ("permit", "prohibit")])
        action = {"attribute_id": "use", "state": "permit", "strength": "mandatory"}
        report = measure_scenarios(snapshot, {"covered": [action], "other": [action],
                                             "open": [dict(action, state="no_preference")]},
                                   references={"covered": {"permit": "suitable"}, "other": {"prohibit": "conflict"},
                                               "open": {"permit": "uncertain"}})
        for metrics in report["metrics"].values():
            self.assertEqual(metrics["recommended_by_reference_verdict"], {"suitable": 1})
            self.assertEqual(metrics["recommendations_outside_reference"], 1)
            self.assertEqual(metrics["cases_without_recommendation"], 1)

    def test_reference_coverage_includes_ties_and_excludes_empty_groups(self):
        definition = AttributeDefinition("use", "sample", "Allow use?", 1,
                                         ("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"use": "prohibit" if key == "d" else "permit"}}
            for key in ("c", "a", "b", "d")])
        action = {"attribute_id": "use", "state": "permit", "strength": "mandatory"}
        report = measure_scenarios(
            snapshot, {"partial": [action], "full": [action], "none": [dict(action, state="no_preference")]},
            references={"partial": {"b": "uncertain"}, "full": dict.fromkeys("abc", "suitable"),
                        "none": {"a": "uncertain"}}, ask_mandatory=True)
        for mode, metrics in report["metrics"].items():
            self.assertEqual(metrics["leader_coverage"], {
                "leaders": 6, "outside_reference": 2, "cases_with_leaders": 2, "fully_reviewed_cases": 1})
            self.assertEqual(report["runs"][0][mode]["unreviewed_leader_ids"], ["a", "c"])
            self.assertEqual(metrics["recommendations_outside_reference"], 0)

    def setUp(self):
        definition = AttributeDefinition("share", "sample", "Share copies?", 1,
                                         ("permit", "prohibit", "no_preference"))
        self.snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"share": {
                "state": state, "applicability": {"activity": key, "material": "software"}}}}
            for key, state in (("copy", "permit"), ("publish", "prohibit"))
        ])

    def test_distinct_targets_and_explicit_complete_scopes(self):
        output = measure(self.snapshot, ["copy", "publish"])
        self.assertEqual(output["qualification"], "synthetic")
        self.assertEqual(output["metrics"]["fixed"], {"total": 6, "median": 3, "worst": 3})
        self.assertEqual(output["metrics"]["adaptive"], output["metrics"]["fixed"])
        self.assertEqual(output["metrics"]["combined"], {"total": 4, "median": 2, "worst": 2})
        self.assertEqual(output["metrics"]["fixed_combined"], output["metrics"]["combined"])
        self.assertEqual(output["answer_prompts"]["fixed"]["total"], 8)
        self.assertEqual(output["answer_prompts"]["combined"]["total"], 6)
        for row in output["runs"]:
            self.assertEqual(row["combined"]["remaining"], 2)
            self.assertTrue(row["combined"]["trace"][-1]["combined_scope"])

    def test_condition_menu_can_supply_scope_but_still_requires_strength(self):
        definition = AttributeDefinition("share", "sample", "Share copies?", 1,
                                         ("permit", "conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": "copy", "name": "Copy", "facts": {"share": {
                "state": "permit", "conditions": ["retain notice"],
                "applicability": {"activity": "copy", "material": "software"}}}}
        ])
        row = measure(snapshot, ["copy"])["runs"][0]
        for mode in ("fixed_combined", "combined"):
            self.assertEqual(row[mode]["questions"], 1)
            self.assertEqual(row[mode]["answer_prompts"], 3)
            self.assertEqual(row[mode]["trace"][0]["followups"], ["conditions", "mandatory"])
            self.assertTrue(row[mode]["trace"][0]["combined_scope"])

    def test_fixed_order_revisits_newly_applicable_earlier_definition(self):
        options = ("permit", "prohibit", "no_preference")
        child = AttributeDefinition("child", "sample", "Modify?", 1, options,
                                    activate_when={"parent": ("permit",)})
        parent = AttributeDefinition("parent", "sample", "Use?", 1, options)
        snapshot = KnowledgeSnapshot.from_fixture((child, parent), [
            {"id": "copy", "name": "Copy", "facts": {"parent": {"state": "permit"}}}
        ])
        row = measure(snapshot, ["copy"])["runs"][0]
        for mode in ("fixed", "fixed_combined"):
            self.assertEqual([item["question"] for item in row[mode]["trace"]], ["parent", "child"])
            self.assertEqual(row[mode]["answer_prompts"], 3)

    def test_unknown_empty_and_repeated_ids_do_not_change_the_denominator(self):
        for ids in ([], ["copy", "copy"], ["absent"]):
            with self.assertRaises(DataError):
                measure(self.snapshot, ids)

    def test_mandatory_filter_and_conditional_scope_are_measured_separately(self):
        script = {"require": [{"attribute_id": "share", "state": "permit",
                               "strength": "mandatory", "context": {"activity": "publish", "material": "software"}}],
                  "unknown": [{"attribute_id": "share", "state": "permit", "strength": "mandatory"}]}
        report = measure_scenarios(self.snapshot, script)
        for mode in ("fixed", "adaptive"):
            first, second = [row[mode] for row in report["runs"]]
            self.assertEqual(first["eliminated"], 1)
            self.assertEqual(first["trace"][0]["before"], 2)
            self.assertEqual(first["trace"][0]["after"], 1)
            self.assertEqual(second["eliminated"], 0)
            self.assertEqual([q["state"] for q in second["trace"]], ["permit", "unsure", "unsure"])
            self.assertEqual(report["metrics"][mode]["eliminated_per_question"], 0.25)
            self.assertEqual(report["metrics"][mode]["mean_exclusion_prompt"], 1)
            self.assertEqual(report["metrics"][mode]["last_exclusion_prompt"], 1)
        self.assertTrue(all(row["same_ranking_and_outcomes"] for row in report["runs"]))

    def test_checklist_binds_answers_and_preserves_selected_context(self):
        session = SelectionSession(self.snapshot)
        session.answer("share", "permit")
        before = session.scope_checklist()
        session.answer("share", "permit", strength="mandatory")
        with self.assertRaises(DataError):
            session.leave_scope_uncertain(before)
        self.assertFalse(session.context_skips)
        session.answer_applicability("share", "activity", "copy")
        groups = session.scope_checklist()
        self.assertEqual(groups[0]["dimensions"], ["material"])
        prior = session.inspect_candidates()
        session.leave_scope_uncertain(groups)
        self.assertEqual(session.inspect_candidates(), prior)
        self.assertEqual(session.answers["share"].context, {"activity": "copy"})
        self.assertEqual(session.context_skips, {("share", "material")})
        self.assertEqual(SelectionSession.from_saved(self.snapshot, session.result()).result(), session.result())
        with self.assertRaises(DataError):
            session.leave_scope_uncertain(groups)

    def test_checklist_counts_every_scope_group_and_one_answer_prompt(self):
        keys = ("use", "share")
        defs = tuple(AttributeDefinition(k, "sample", k, 1,
                     ("permit", "prohibit", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(defs, [
            {"id": key, "name": key, "facts": {k: {
                "state": state, "applicability": {"activity": key, "material": "software"}}
                for k in keys}} for key, state in (("copy", "permit"), ("publish", "prohibit"))])
        script = {"both": [{"attribute_id": k, "state": "permit"} for k in keys]}
        report = measure_scenarios(snapshot, script, topics_first=True, group_unsure=True)
        for mode in ("adaptive", "fixed"):
            result = report["runs"][0][mode]
            self.assertEqual(result["answer_prompts"], 3)
            self.assertEqual(result["questions"], 4)
            self.assertEqual(result["last_requirement_prompt"], 2)
            self.assertEqual(len(result["trace"][-1]["groups"]), 2)
        session = SelectionSession(snapshot)
        for key in keys:
            session.answer(key, "permit")
        with self.assertRaises(DataError):
            session.leave_scope_uncertain(session.scope_checklist()[:1])
        self.assertFalse(session.context_skips)

    def test_explicit_grouped_uncertainty_is_replayable_and_bound_to_current_menu(self):
        session = SelectionSession(self.snapshot)
        original = session.answer("share", "permit", strength="mandatory")
        dimensions = original["next_question"]["skippable_dimensions"]
        for key, values in (("absent", dimensions), ("share", dimensions[:1]), ("share", None)):
            with self.assertRaises(DataError):
                session.skip_scope(key, values)
            self.assertEqual(session.progress(), original)
        session.skip_scope("share", dimensions)
        saved = session.result()
        self.assertEqual(SelectionSession.from_saved(self.snapshot, saved).result(), saved)
        self.assertEqual(saved["candidate_count"], 2)
        with self.assertRaises(DataError):
            session.skip_scope("share", dimensions)
        self.assertEqual(session.answer_applicability("share", "activity", "copy")["candidate_count"], 2)
        self.assertEqual(session.answers["share"].context, {"activity": "copy"})
        script = {"case": [{"attribute_id": "share", "state": "permit", "strength": "mandatory"}]}
        report = measure_scenarios(self.snapshot, script, group_unsure=True)
        for mode in ("fixed", "adaptive"):
            run = report["runs"][0][mode]
            self.assertEqual(run["questions"], 2)
            self.assertEqual(run["trace"][1]["dimensions"], dimensions)
            self.assertEqual(run["remaining"], 2)

    def test_term_decisions_are_additional_to_prompts(self):
        key = "redistribute_source"
        definition = AttributeDefinition(key, "sample", "Share source?", 1,
                                         ("permit", "prohibit", "conditional", "no_preference"))
        scope = {"material": "source"}
        facts = [AttributeFact("conditional", conditions=("Include notice.",), applicability=scope,
                               claim={"kind": "claim", "id": name, "revision": 1},
                               projection={"source_predicate": "permission"}) for name in ("first", "second")]
        snapshot = KnowledgeSnapshot(self.snapshot.revision, (definition,), (
            LicenseCandidate("a", "A", "1", (), {key: (facts[0],)}),
            LicenseCandidate("b", "B", "1", (), {key: (facts[1],)}),
            LicenseCandidate("c", "C", "1", (), {})), "synthetic")
        decisions = [{"claim": dict(f.claim), "context": scope, "conditions": list(f.conditions), flag: True}
                     for f, flag in zip(facts, ("reject_grant", "confirmed"))]
        for value, count in ((decisions[0], 1), (decisions, 2)):
            report = measure_scenarios(snapshot, {"terms": [
                {"attribute_id": key, "state": "prohibit", "strength": "mandatory",
                 "applicability_confirmation": value}]})
            for mode in ("fixed", "adaptive"):
                metrics = report["metrics"][mode]
                self.assertEqual(metrics["term_decisions"], count)
                self.assertEqual(metrics["grant_rejections"], 1)
                self.assertEqual(metrics["prompts_plus_term_decisions"], metrics["answer_prompts"] + count)

    def test_reference_verdicts_are_scored_after_ranking_and_preserve_uncertainty(self):
        script = {"share": [{"attribute_id": "share", "state": "permit", "strength": "mandatory",
                             "context": {"activity": "publish", "material": "software"}}]}
        labels = {"share": {"publish": "conflict", "copy": "uncertain"}}
        report = measure_scenarios(self.snapshot, script, references=labels)
        for mode in ("fixed", "adaptive"):
            row = report["runs"][0][mode]
            by_id = {item["id"]: item for item in row["comparisons"]}
            self.assertEqual(by_id["publish"]["outcomes"]["share"], "conflict")
            self.assertFalse(by_id["publish"]["recommended"])
            self.assertFalse(by_id["publish"]["leading"])
            self.assertTrue(by_id["copy"]["leading"])
            self.assertEqual(report["metrics"][mode]["leading_by_reference_verdict"],
                             {"conflict": 0, "uncertain": 1})
            table = report["metrics"][mode]["tiers_by_reference_verdict"]
            self.assertEqual(table["conflict"], {"excluded": 1})
            self.assertEqual(table["uncertain"], {by_id["copy"]["tier"]: 1})
        reversed_labels = {"share": {"publish": "suitable", "copy": "conditional"}}
        alternative = measure_scenarios(self.snapshot, script, references=reversed_labels)
        self.assertEqual(alternative["metrics"]["adaptive"]["tiers_by_reference_verdict"]["suitable"],
                         {"excluded": 1})
        for invalid in ({}, {"other": labels["share"]}, {"share": {}},
                        {"share": {"missing": "conflict"}}, {"share": {"copy": "unknown"}}):
            with self.assertRaises(DataError):
                measure_scenarios(self.snapshot, script, references=invalid)

    def test_missing_requirement_is_visible_even_if_no_question_separates_candidates(self):
        snapshot = KnowledgeSnapshot.from_fixture(self.snapshot.definitions, [
            {"id": key, "name": key, "facts": {"share": "permit"}} for key in ("a", "b")])
        answer = {"attribute_id": "share", "state": "prohibit", "strength": "mandatory"}
        report = measure_scenarios(snapshot, {"both": [answer]}, references={"both": {"a": "conflict"}})
        self.assertEqual(report["metrics"]["fixed"]["leading_by_reference_verdict"], {"conflict": 0})
        run, = report["runs"]
        self.assertEqual(run["adaptive"]["unasked_requirements"], ["share"])
        self.assertEqual(run["fixed"]["status"], "no_candidate")
        self.assertFalse(run["same_ranking_and_outcomes"])
        self.assertIsNone(report["metrics"]["adaptive"]["eliminated_per_question"])
        self.assertIsNone(report["metrics"]["adaptive"]["mean_exclusion_prompt"])
        self.assertIsNone(report["metrics"]["adaptive"]["last_exclusion_prompt"])
        assisted = measure_scenarios(snapshot, {"both": [answer]}, ask_mandatory=True,
                                     references={"both": {"a": "conflict"}})
        self.assertEqual(assisted["runs"][0]["adaptive"], run["adaptive"])
        self.assertEqual(assisted["runs"][0]["fixed"], run["fixed"])
        extra = assisted["runs"][0]["assisted"]
        self.assertEqual(extra["unasked_requirements"], [])
        self.assertEqual(extra["status"], "no_candidate")
        self.assertEqual(extra["manual_requests"], 1)
        self.assertEqual(extra["questions"], 1)
        self.assertEqual(extra["answer_prompts"], 2)
        self.assertEqual(extra["last_requirement_prompt"], 2)
        self.assertEqual(assisted["metrics"]["assisted"]["mean_exclusion_prompt"], 2)
        self.assertEqual(assisted["metrics"]["assisted"]["leading_by_reference_verdict"], {"conflict": 0})
        for answers in ([], [answer, answer], [dict(answer, attribute_id="typo")], [dict(answer, action="remove")]):
            with self.assertRaises(DataError):
                measure_scenarios(snapshot, {"invalid": answers})

    def test_requested_topics_exclude_preferences_and_unavailable_requirements(self):
        missing = AttributeDefinition("copy", "sample", "Copy?", 1, ("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((*self.snapshot.definitions, missing), [
            {"id": key, "name": key, "facts": {"share": "permit"}} for key in ("a", "b")])
        answer = {"attribute_id": "share", "state": "prohibit", "strength": "preference"}
        scenarios = {"prefer": [answer], "missing": [
            {"attribute_id": missing.id, "state": missing.options[0], "strength": "mandatory"}]}
        for run in measure_scenarios(snapshot, scenarios, ask_mandatory=True)["runs"]:
            self.assertEqual(run["adaptive"], run["assisted"])
            self.assertEqual(run["assisted"]["manual_requests"], 0)
            self.assertTrue(run["assisted"]["unasked_requirements"])
