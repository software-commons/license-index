"""CLI presentation tests with explicitly synthetic engine inputs."""

from argparse import Namespace
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, call, patch
from zipfile import ZipFile

from tools.clause_library import ClauseLibrary
from tools.generation_engine import GenerationSession
from tools.index import parser
from tools.licensing_cli import (_option_choice, _answer_actions, _append_evaluated_evidence,
                                  _format_selection, _present_question, _print_line, _offered_generation_scopes,
                                  _complete_generation_scope, _scope_menu_rows,
                                  _scope_choice,
                                 _checked_offline_clause_provenance,
                                 _checked_archived_projection,
                                 choose_command, generate_command, load_knowledge)
from tools.distribution import (bundle, legacy_licensing_inputs,
                                licensing_projection_artifacts, validate_licensing_inputs)
from tools.licensing_framework import (AttributeDefinition, AttributeFact, KnowledgeSnapshot,
                                       LicenseCandidate, load_definitions)
from tools.records import Catalog, DataError, encode
from tools.selection_engine import SelectionSession


ROOT = Path(__file__).resolve().parent.parent
REVISION = json.loads((ROOT / "licensing/clauses/v1.json").read_text(encoding="utf-8"))["knowledge_revision"]
TEST_GENERATION_PROVENANCE = {
    "claims": [],
    "clauses_bytes": (ROOT / "licensing/clauses/v1.json").read_bytes(),
    "definitions_bytes": (ROOT / "licensing/attributes/v1.json").read_bytes(),
}


class LicensingCliTests(unittest.TestCase):
    def test_draft_condition_index_keeps_distinct_limits_and_literal_markers(self):
        from tools.licensing_cli import _index_repeated_qualifications
        condition = '    conditions: ["Only for an unchanged file that was delivered with the original notice."]'
        limit = condition.replace("conditions:", "limitations:")
        other = condition.replace("unchanged", "altered")
        body = "\n".join([condition, limit, other, condition, limit, condition, limit])
        render = lambda s: _index_repeated_qualifications(s.split("\n"), draft_findings=True)
        indexed = render(body)
        self.assertEqual(indexed.count("    conditions: [Q1]"), 3)
        self.assertEqual(indexed.count("    limitations: [Q2]"), 3)
        self.assertIn(other, indexed)
        self.assertIn("[Q1] " + condition.strip(), indexed)
        self.assertIn("[Q2] " + limit.strip(), indexed)
        self.assertEqual(render(body + "[Q2]"), body + "[Q2]")
        self.assertEqual(_index_repeated_qualifications(body.split("\n")), body)

    def test_private_comparison_only_groups_complete_bound_inputs(self):
        from tools.licensing_cli import _private_draft_overview
        prefix = "original-private-v2-evaluation-"
        payload = b""
        units = []
        for role, text in (("grant", "One\n\nTwo\n\nThree\n\nFour\n\nFive\n\nSix"),
                           ("risk", "Synthetic risk"), ("coverage", "Synthetic coverage\nfile.py\x1b")):
            raw = text.encode()
            units.append(dict(id=prefix + role, version="0.1.0", rendered_text=text,
                              rendered_sha256=sha256(raw).hexdigest(),
                              license_utf8_range=dict(start=len(payload), end=len(payload) + len(raw))))
            payload += raw + b"\n\n"
        decisions = []
        for choice, keys in (
                ("prohibit", "redistribute_binary redistribute_source commercial_redistribution "
                             "share_modifications hosted_service_use"),
                ("permit", "use_software commercial_use modify_software"),
                ("require", "provide_coverage_statement termination_for_breach liability_limit warranty_disclaimer")):
            for key in keys.split():
                risk = key in {"liability_limit", "warranty_disclaimer"}
                state = ("conditional" if risk else "not_addressed" if choice == "require" else "permit")
                fact = dict(claim=dict(id=key, revision=2), state=state, statement="Example", limitations=["Limit"],
                            projection=dict(source_predicate="permission"), qualification="selected-sces")
                decisions.append(dict(attribute_id=key, draft_decision=choice, facts=[fact],
                                      rendered_clauses=[prefix + ("risk" if risk else "grant")]))
        terms = [dict(topic=k, statement=k, conditions=["When supplied"], limitations=["Check scope"],
                      claim=dict(id=k, revision=1), sources=[dict(citation=dict(locator="Example section"))])
                 for k in ("reuse-and-sale", "notice-content", "organizational-scope",
                           "default-warranty", "damages-coverage", "copyright-duration")]
        report = dict(draft_context={"activity": "private-evaluation"}, draft_status="ready", name="Example",
                      candidate_id="a", knowledge_revision="test", effect_limit="No legal conclusion.",
                      comparison_basis="rendered_specification", knowledge_qualification="selected-sces",
                      draft_evidence=units, license_sha256=sha256(payload[:-1]).hexdigest(),
                      decisions=decisions, context_terms=terms, draft_confirmations=[
                          dict(rule_id=prefix + k, message="Confirmed " + k,
                               rule_sha256="a" * 64, basis_sha256="b" * 64,
                               qualification=dict(id=prefix + k + "-composition-requirement", revision=1))
                          for k in ("authority", "copies", "limits")])
        before = encode(report)
        text = _private_draft_overview(report)
        self.assertIn("general use language to hosting is an interpretation", text)
        self.assertIn("the delivery workflow or a written record of delivery", text)
        self.assertIn("for your own staff", text)
        self.assertIn("automatic termination and continued permission unresolved", text)
        self.assertIn("liability terms continue after termination", text)
        permissions = {"commercial_use", "hosted_service_use", "redistribute_binary"}
        scoped = [dict(row, facts=[dict(row["facts"][0], conditions=[row["attribute_id"] + " only."])])
                  if row["attribute_id"] in permissions else row for row in decisions]
        separate = _private_draft_overview(report | {"decisions": scoped})
        self.assertNotIn("under the grant conditions above", separate)
        for key in permissions:
            self.assertIn(f"[{key}@2]\n  Conditions: {key} only.", separate)
        self.assertIn("qualifications for commercial use, binary redistribution and hosted service use", separate)
        distinct = [dict(row, facts=[dict(row["facts"][0], scope={"material": "only one work"})])
                    if row["attribute_id"] == "commercial_use" else row for row in decisions]
        self.assertIsNone(_private_draft_overview(report | {"decisions": distinct}))
        for phrase in ("Draft grant [0, 3) — One", "Draft grant [23, 32) — Five\n\nSix",
                       "Synthetic risk", "Synthetic coverage", "notice-content@1",
                       "termination_for_breach@2", "When supplied", "Check scope", "--detailed",
                       "confirmations about authority, copies and limits", "Draft grant [10, 15) — Three",
                       "copyright-duration@1", "organizational-scope@1"):
            self.assertIn(phrase, text)
        self.assertLess(text.index("What must the offeror deliver"), text.index("Draft grant [0, 3)"))
        self.assertLess(text.index("Draft grant [0, 3)"), text.index("Synthetic coverage"))
        for confirmation in report["draft_confirmations"]:
            self.assertNotIn(confirmation["message"], text)
        self.assertLess(text.index("Synthetic coverage"), text.index("What notices must accompany copies"))
        self.assertLess(text.index("What notices must accompany copies"), text.index("notice-content@1"))
        self.assertIn("Synthetic coverage\nfile.py\\u001b", text)
        self.assertLess(text.index("termination_for_breach@2"), text.index("Who may use"))
        omission = dict(qualification="selected-sces", state="not_addressed", scope={"edition": "E"},
                        projection={"source_predicate": "explicit-absence"}, sources=[{"id": "edge"}],
                        claim={"id": "gap", "revision": 4})
        def render_gap(**changes):
            return _private_draft_overview(report | {"edition": "E", "other_edition_observations": [
                {"attribute_id": "source_disclosure", "facts": [omission | changes]}]})
        self.assertIn("supplying source with copies within the assessed scope. [gap@4]", render_gap())
        for delta in ({"scope": {"edition": "X"}}, {"sources": []}, {"state": "unknown"},
                      {"projection": {}}, {"qualification": "unselected"}, {"claim": None}):
            self.assertNotIn("[gap@4]", render_gap(**delta))
        self.assertEqual(text.count("For both findings above — When supplied Check scope"), 1)
        common = "For Example notice, warranty and liability findings — Check scope"
        self.assertEqual(text.count(common), 1)
        for suffix in ("Check scope ", "Check scope\t", "Different limitation"):
            changed = [dict(t, limitations=[suffix]) if t["topic"] == "notice-content" else t for t in terms]
            separate = _private_draft_overview(report | {"context_terms": changed})
            self.assertNotIn(common, separate)
            self.assertIn("damages-coverage When supplied Check scope", separate)
        earlier = [dict(t, limitations=["Exception", "Check scope"]) if t["topic"] == "notice-content"
                   else t for t in terms]
        grouped = _private_draft_overview(report | {"context_terms": earlier})
        self.assertIn("notice-content When supplied Exception", grouped)
        self.assertIn(common, grouped)
        for field in ("conditions", "limitations"):
            changed = [dict(t, **{field: ["Different scope"]}) if t["topic"] == "organizational-scope"
                       else t for t in terms]
            separate = _private_draft_overview(report | {"context_terms": changed})
            self.assertNotIn("For both findings above", separate)
            self.assertIn("Different scope", separate)
            self.assertIn("copyright-duration When supplied Check scope", separate)
        self.assertEqual(encode(report), before)
        confirmations = report["draft_confirmations"]
        for change in ({"basis_sha256": ""}, {"rule_sha256": ""}, {"qualification": None},
                       {"qualification": confirmations[1]["qualification"]}):
            changed = [confirmations[0] | change, *confirmations[1:]]
            self.assertIsNone(_private_draft_overview(report | {"draft_confirmations": changed}))
        for delta in (dict(license_sha256="0" * 64), dict(context_terms=terms[:-1]), dict(legal={}),
                      dict(decisions=decisions[:-1]), dict(focused_attribute="commercial_use"),
                      dict(draft_evidence=[dict(units[0], rendered_text="Changed"), *units[1:]]),
                      dict(draft_confirmations=[]), dict(knowledge_qualification="synthetic")):
            self.assertIsNone(_private_draft_overview(report | delta))
        self.assertTrue(parser().parse_args(["generate", "--compare-profile", "MIT", "--detailed"]).detailed)

    def test_product_help_describes_output_and_comparison_scope(self):
        import contextlib
        from io import StringIO

        for command in ("choose", "generate", "compare"):
            with self.subTest(command=command), contextlib.redirect_stdout(StringIO()) as output:
                with self.assertRaises(SystemExit) as exit_status:
                    parser().parse_args([command, "--help"])
                self.assertEqual(exit_status.exception.code, 0)
                help_text = " ".join(output.getvalue().split())
                self.assertIn("return structured JSON", help_text)
                if command == "compare":
                    for text in ("MIT Apache-2.0", "provisional", "unresolved", "--legal", "--detailed"):
                        self.assertIn(text, help_text)

    def test_source_checkout_example_errors_point_to_the_correct_input(self):
        from tools.licensing_cli import compare_command
        with TemporaryDirectory() as tmp:
            saved = Path(tmp) / "draft.json"
            saved.write_bytes(encode({"kind": "generation-session-v1", "answers": {}}))
            with self.assertRaisesRegex(DataError, "generate --resume FILE"):
                _answer_actions(saved)
            saved.write_bytes(encode({"answers": []}))
            self.assertEqual(_answer_actions(saved), [])
            args = parser().parse_args(["compare", "one", "two", "--attribute", "reuse-and-sale"])
            with patch("tools.licensing_cli._provisional_pair", return_value={"rows": []}):
                with self.assertRaisesRegex(DataError, "unknown comparison attribute.*--topics.*--policy PATH"):
                    compare_command(SimpleNamespace(root=Path(tmp)), args)

    def test_compare_requirement_reopens_current_tie_without_writing(self):
        definition = AttributeDefinition("use", "sample", "Use?", 1,
                                         ("permit", "conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"use": {"state": key, "conditions": ["Personal use."]}}}
            for key in ("permit", "conditional")])
        session = SelectionSession(snapshot)
        session.answer("use", "conditional", strength="mandatory", conditions=["Research."])
        with TemporaryDirectory() as tmp, patch("tools.licensing_cli.load_knowledge",
                                                return_value=(snapshot, {})):
            saved = Path(tmp) / "session.json"
            before = encode(session.checkpoint())
            saved.write_bytes(before)
            args = parser().parse_args(["choose", "--json", "--resume", str(saved), "--compare-requirement"])
            pair, _ = choose_command(SimpleNamespace(root=ROOT), args)
            self.assertEqual([r["attribute_id"] for r in pair["rows"]], ["use"])
            focused = parser().parse_args(["choose", "--json", "--resume", str(saved),
                                           "--compare-requirement", "--attribute", "use"])
            self.assertEqual(choose_command(SimpleNamespace(root=ROOT), focused)[0], pair)
            focused.attribute = "unknown"
            with self.assertRaisesRegex(DataError, "unknown comparison attribute"):
                choose_command(SimpleNamespace(root=ROOT), focused)
            self.assertEqual(saved.read_bytes(), before)

    def test_choose_topic_menu_is_explicit_atomic_and_replayable(self):
        from tools.licensing_cli import _skip_topics
        options = ("permit", "prohibit", "no_preference")
        definitions = tuple(AttributeDefinition(key, "sample", key + "?", 1, options,
                            activate_when={"use": ("permit",)} if key == "detail" else {})
                            for key in ("use", "detail", "share", "modify"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": name, "name": name, "facts": {d.id: name for d in definitions}}
            for name in ("permit", "prohibit")])
        session = SelectionSession(snapshot)
        before = session.checkpoint()
        self.assertEqual([t["id"] for t in session.open_topics()], ["use", "share", "modify"])
        for bad in ([], ["use", "detail"], ["share", "share"], ["use", "unknown"]):
            with self.assertRaises(DataError):
                session.skip_topics(bad)
        with patch("tools.licensing_cli._print_line"), patch(
                "tools.licensing_cli._read_line", side_effect=["", "2 9", "2, 3", "all"]):
            _skip_topics(session)
            with self.assertRaises(DataError):
                _skip_topics(session)
            self.assertEqual(session.checkpoint(), before)
            _skip_topics(session)
            self.assertEqual(set(session.answers), {"share", "modify"})
            _skip_topics(session)
        self.assertEqual(session.remaining_ids(), {"permit", "prohibit"})
        self.assertTrue(all(a.state == "no_preference" for a in session.answers.values()))
        keep = SelectionSession(snapshot)
        with patch("tools.licensing_cli._print_line"), patch(
                "tools.licensing_cli._read_line", side_effect=["except", "except 9", "except 1 1",
                                                             "except 1 2 3", "except 1"]):
            for _ in range(3):
                with self.assertRaises(DataError):
                    _skip_topics(keep)
            _skip_topics(keep)
            self.assertEqual(keep.checkpoint(), before)
            _skip_topics(keep)
        self.assertEqual(set(keep.answers), {"share", "modify"})
        keep.answer("use", "permit")
        self.assertEqual([t["id"] for t in keep.open_topics()], ["detail"])
        restored = SelectionSession.from_checkpoint(snapshot, session.checkpoint())
        restored.revise("use", "permit", strength="mandatory")
        self.assertEqual(restored.remaining_ids(), {"permit"})
        self.assertEqual([t["id"] for t in restored.open_topics()], ["detail"])
        with self.assertRaises(DataError):
            restored.skip_topics(["detail", "use"])
        self.assertNotIn("detail", restored.answers)
        with TemporaryDirectory() as tmp, patch("tools.licensing_cli.load_knowledge",
                                                return_value=(snapshot, {})):
            def run(*args):
                return choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose", *args]))[0]

            saved = Path(tmp).resolve() / "saved.json"
            actions = Path(tmp) / "actions.json"
            actions.write_bytes(encode([{"action": "skip_topics", "attributes": ["share", "modify"]}]))
            with patch("tools.licensing_cli._read_line", side_effect=["skip topics", "2 3", "done"]), \
                    patch("tools.licensing_cli._print_line"):
                interactive = run("--save-session", str(saved))
            interactive.pop("saved_session")
            self.assertEqual(interactive, run("--json", "--answers", str(actions)))
            self.assertEqual(json.loads(saved.read_bytes())["answers"], interactive["answers"])
            self.assertEqual(run("--json", "--resume", str(saved))["answers"], interactive["answers"])

    def test_choose_resumes_inputs_and_recomputes_candidates_without_overwriting(self):
        from tools.li_install import InstallError
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "A", "facts": {"use_software": "permit"}},
            {"id": "b", "name": "B", "facts": {"use_software": "prohibit"}},
        ))
        with TemporaryDirectory() as tmp, patch("tools.licensing_cli.load_knowledge",
                                                return_value=(snapshot, {})):
            def run(*args):
                return choose_command(SimpleNamespace(root=ROOT),
                                      parser().parse_args(["choose", "--json", *args]))[0]

            path = Path(tmp).resolve() / "selection.json"
            actions = Path(tmp) / "actions.json"
            actions.write_bytes(encode([{"attribute_id": "use_software", "state": "permit",
                                         "strength": "mandatory"}]))
            first = run("--answers", str(actions), "--save-session", str(path))
            raw = path.read_bytes()
            self.assertEqual(first.pop("saved_session")["sha256"], sha256(raw).hexdigest())
            self.assertEqual(first["candidate_count"], 1)
            saved = json.loads(raw)
            self.assertEqual(set(saved), {"selection_session", "knowledge_revision", "source_commit",
                                          "answers", "inactive_answers", "applicability_skips"})
            self.assertEqual(run("--resume", str(path)), first)
            with patch("tools.licensing_cli._read_line", side_effect=AssertionError("unexpected interview")), \
                 patch("tools.licensing_cli._print_line"):
                for options in (["--assess", "a"], ["--assess", "a", "--assess", "b"]):
                    args = parser().parse_args(["choose", "--resume", str(path), *options])
                    assessed, text = choose_command(SimpleNamespace(root=ROOT), args)
                    self.assertEqual(assessed, run("--resume", str(path), *options))
                    self.assertIn("supported", text)
            self.assertEqual(path.read_bytes(), raw)
            actions.write_bytes(encode([{"action": "remove", "attribute_id": "use_software"}]))
            revised = run("--resume", str(path), "--answers", str(actions))
            self.assertEqual(revised["candidate_count"], 2)
            with self.assertRaises(InstallError):
                run("--save-session", str(path))
            self.assertEqual(path.read_bytes(), raw)
            for change in ({"source_commit": "bad"}, {"knowledge_revision": "bad"},
                           {"recommended": "a"}, {"selection_session": "2.0.0"}):
                path.write_bytes(encode({**saved, **change}))
                with self.assertRaises(DataError):
                    run("--resume", str(path))

    def test_archive_validation_checks_inventory_and_vocabulary_without_retaining_library(self):
        data = {"schema_version": "1.0.0", "knowledge_revision": "archive-test"}
        options = {"selected_claims": [], "eligible_entities": []}
        with (patch("tools.clause_library._freeze", side_effect=AssertionError),
              patch("tools.clause_library.selected_inventory_digest", side_effect=AssertionError)):
            self.assertIsNone(ClauseLibrary.validate_archive(data, (), **options))
            self.assertEqual(ClauseLibrary.validate_catalog(data, (), **options),
                             (data["knowledge_revision"], 0, 0))
        with self.assertRaisesRegex(DataError, "duplicate selected inventory"):
            ClauseLibrary.validate_archive(data, (), selected_claims=(),
                                           eligible_entities=iter([{"id": "a"}, {"id": "a"}]))
        with self.assertRaisesRegex(DataError, "lacks a revision"):
            ClauseLibrary.validate_archive(data, (), selected_claims=[{"id": "x", "revision": True}],
                                           eligible_entities=())
        from tools.licensing_framework import selected_inventory_digest
        with patch("tools.clause_library.selected_inventory_digest", wraps=selected_inventory_digest) as bind:
            library = ClauseLibrary(data, **options)
            self.assertEqual(bind.call_count, 2)
            self.assertEqual(library.selected_claims_digest, sha256(encode([])).hexdigest())
            self.assertEqual(library.eligible_entities_digest, sha256(encode([])).hexdigest())
        question = SimpleNamespace(id="usage")
        with self.assertRaisesRegex(DataError, "duplicate attributes"):
            ClauseLibrary.validate_archive(data, [question, question], **options)
        rule = {"kind": "claim", "id": "rule", "revision": 1, "predicate": "rule-composition"}
        with self.assertRaisesRegex(DataError, "omits or duplicates"):
            ClauseLibrary.validate_archive(data, (), selected_claims=[rule], eligible_entities=[])
        with self.assertRaisesRegex(DataError, "duplicate selected inventory"):
            ClauseLibrary.validate_archive(data, (), selected_claims=[rule, rule], eligible_entities=[])

    def test_save_and_resume_draft_without_overwriting_or_trusting_extra_fields(self):
        from tools.li_install import InstallError
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), (), revision=REVISION)
        with TemporaryDirectory() as tmp, patch("tools.licensing_cli.load_knowledge",
                return_value=(snapshot, TEST_GENERATION_PROVENANCE)):
            def run(*args):
                return generate_command(SimpleNamespace(root=ROOT),
                                        parser().parse_args(["generate", "--json", *args]))[0]
            path = Path(tmp).resolve() / "session.json"
            actions = Path(tmp) / "actions.json"
            actions.write_bytes(encode([{"question_id": "category:commercial", "decision": "specify"},
                                        {"question_id": "commercial_use", "decision": "conditional"},
                                        {"question_id": "condition:commercial_use", "decision": "Under 50 staff"}]))
            original = run("--answers", str(actions), "--save-session", str(path))
            raw = path.read_bytes()
            self.assertEqual(original.pop("saved_session")["sha256"], sha256(raw).hexdigest())
            self.assertEqual(run("--resume", str(path)), original)
            with self.assertRaises(InstallError):
                run("--save-session", str(path))
            with patch("tools.licensing_cli._read_line") as prompt, self.assertRaises(InstallError):
                generate_command(SimpleNamespace(root=ROOT),
                                 parser().parse_args(["generate", "--save-session", str(path)]))
            prompt.assert_not_called()
            self.assertEqual(path.read_bytes(), raw)
            for changes in (dict(knowledge_revision="other"), dict(attestations={"rule": "confirm"}),
                            dict(answers={"commercial_use": {"decision": [], "parameters": {}}})):
                path.write_bytes(encode({**json.loads(raw), **changes}))
                with self.assertRaises(DataError):
                    run("--resume", str(path))

    def test_draft_files_interactive_entry_and_revision(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        key = "variable:COVERED_ROWS"
        question = {"id": key, "text": "Which files?", "kind": "variable"}
        inputs = [':files ["b", "a"]', ':files ["a", "b"]',
                  'revise variable:COVERED_ROWS :files ["a", "c"]', "done"]
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._read_line", side_effect=inputs),
              patch("tools.licensing_cli._print_line") as display,
              patch.object(GenerationSession, "next_question", return_value=question),
              patch.object(GenerationSession, "answer",
                           return_value={"new_notifications": []}) as answer,
              patch.object(GenerationSession, "revise",
                           return_value={"new_notifications": []}) as revise):
            generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        answer.assert_called_once_with(key, "a\nb")
        revise.assert_called_once_with(key, "a\nc")
        self.assertTrue(any("sorted order" in c.args[0] and "Invalid answer" in c.args[0]
                            for c in display.call_args_list if c.args))

    def test_private_authority_warning_precedes_original_confirmation(self):
        from tools.generation_engine import _authority_notice
        from tools.licensing_cli import _show_generation_question
        for activity, identifier in (
                ("private-internal", "original-private-v2-internal-authority"),
                ("private-evaluation", "original-private-v2-evaluation-authority"),
                ("private-recipient-group-operations", "trial-group-operations-authority")):
            context = {"rights-holder": "requesting-individual-owner-to-rights-held", "activity": activity}
            rule = dict(id=identifier, message="Confirm identification of both organizations.")
            self.assertFalse(_authority_notice(dict(context, activity="other"), rule))
            self.assertFalse(_authority_notice(dict(context, **{"rights-holder": "organization"}), rule))
            notice = _authority_notice(context, rule)
            self.assertIn("individual rights holder", notice)
            self.assertIn("cannot_confirm", notice)
            question = dict(id="attestation:" + rule["id"], kind="attestation", text=rule["message"],
                            authority_notice=notice, options=["confirm", "cannot_confirm"], question_ids=[])
            with patch("tools.licensing_cli._print_line") as display:
                _show_generation_question(question, SimpleNamespace(variables={}, attestations={}))
            shown = [call.args[0] for call in display.call_args_list if call.args]
            self.assertLess(shown.index(notice), shown.index(rule["message"]))
            self.assertFalse(_authority_notice({}, rule))
            self.assertFalse(_authority_notice(context, dict(rule, id="other")))
            self.assertFalse(_authority_notice(context, dict(rule, message="Identify both parties.")))

    def test_draft_files_entry_and_confirmation(self):
        from tools.licensing_cli import _coverage_input, _show_generation_question
        from tools.records import DataError
        self.assertEqual(_coverage_input("src/a.py"), "src/a.py")
        paths = _coverage_input(':files ["src/a.py","src/b.py"]')
        self.assertEqual(paths, "src/a.py\nsrc/b.py")
        for invalid in ('["b","a"]', '["a","a"]', "[", "[]", "null", '[""]', '[1]', '{}',
                        '["a\\nb"]', '["a\\rb"]', '["a\\u001bb"]'):
            with self.assertRaises(DataError):
                _coverage_input(":files " + invalid)
        session = SimpleNamespace(variables={"OFFEROR_NAME": "Example",
                                             "RELEASE_ID": "v2", "COVERED_ROWS": paths},
                                  attestations={})
        question = dict(id="attestation:title", kind="attestation", text="Confirm?",
                        options=["confirm", "cannot_confirm"], question_ids=["copyright_grant"])
        with patch("tools.licensing_cli._print_line") as output:
            _show_generation_question(question, session)
        lines = [call.args[0] for call in output.call_args_list]
        for label in ("Offeror: Example", "Release: v2", "Covered files: 2",
                      "  [1] src/a.py", "  [2] src/b.py"):
            self.assertLess(lines.index(label), lines.index("Confirm?"))
        question["applied_variables"] = {"RECIPIENT_ID": "Acme", "WORKFLOW_ID": "Invoice"}
        with patch("tools.licensing_cli._print_line") as output:
            _show_generation_question(question, session)
        lines = [call.args[0] for call in output.call_args_list]
        for label in ('RECIPIENT_ID: "Acme"', 'WORKFLOW_ID: "Invoice"'):
            self.assertLess(lines.index(label), lines.index("Confirm?"))
        self.assertNotIn("Offeror: Example", lines)
        self.assertNotIn("Covered files: 2", lines)


    def test_untrusted_archive_text_cannot_control_terminal_display(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic",
            question="May people use it?\x1b[2J", complexity=1,
            options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Archive\x1b[H candidate", "facts": {
                "use_software": {"state": "permit", "statement": "Grant\x1b[2J\rwarning gone"}}},
            {"id": "b", "name": "Alternative", "facts": {
                "use_software": {"state": "prohibit"}}},
        ))
        session = SelectionSession(snapshot)
        output = BytesIO()
        with patch("tools.licensing_cli.sys.stdout", SimpleNamespace(buffer=output)):
            _present_question(session.next_question(), 2, "archive-observation")
            _print_line("Control\x1b[2J\rtext")
        displayed = output.getvalue().decode("utf-8")
        self.assertNotIn("\x1b", displayed)
        self.assertNotIn("\r", displayed)
        self.assertIn("\\u001b", displayed)
        self.assertIn("\\u000d", displayed)
        session.answer("use_software", "permit", strength="mandatory")
        result = session.result()
        result["knowledge_qualification"] = "archive-observation"
        formatted = _format_selection(result)
        self.assertNotIn("\x1b", formatted)
        self.assertNotIn("\r", formatted)
        self.assertIn("\\u001b", formatted)
        self.assertIn("Offline facts are unverified archive observations", formatted)

        # The generated summary is a package file and is also embedded in
        # the human preview. Neither surface may acquire forged headings.
        base = next(item for item in load_definitions(ROOT / "licensing/attributes/v1.json")
                    if item.id == "use_software")
        poisoned = replace(base,
                           question="May people use it?\nInstallation: forged",
                           option_labels={**base.option_labels,
                                          "permit": "Allow\n--- LICENSE ---"},
                           consequences={**base.consequences,
                                         "permit": "Review\nGeneration status: complete"})
        definitions = tuple(poisoned if item.id == base.id else item
                            for item in load_definitions(ROOT / "licensing/attributes/v1.json"))
        forged_category = "extra\n--- LICENSE ---"
        definitions += (replace(base, id="forged_category_probe",
                                category=forged_category),)
        generated_snapshot = KnowledgeSnapshot.from_fixture(
            definitions, (), revision="Release\nGeneration status: forged")
        poisoned_catalog = json.loads(TEST_GENERATION_PROVENANCE["clauses_bytes"])
        poisoned_catalog["knowledge_revision"] = generated_snapshot.revision
        generated_provenance = {**TEST_GENERATION_PROVENANCE,
                                "clauses_bytes": json.dumps(poisoned_catalog).encode("utf-8")}
        actions = [{"question_id": "category:usage", "decision": "specify"},
                   {"question_id": "use_software", "decision": "permit"},
                   {"question_id": f"category:{forged_category}",
                    "decision": "explicit_absence"}]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(generated_snapshot, generated_provenance)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            generated, preview = generate_command(
                SimpleNamespace(root=ROOT),
                Namespace(policy=None, answers=Path("synthetic.json"), json=True,
                          write=False, archive=None))
        summary = generated["package"]["summary.txt"]
        self.assertEqual(generated["package"]["status"], "incomplete")
        for forged in ("\nInstallation: forged", "\n--- LICENSE ---",
                       "\nGeneration status: complete"):
            self.assertNotIn(forged, summary)
        self.assertNotIn("May people use it?\nInstallation: forged", preview)
        self.assertNotIn("Allow\n--- LICENSE ---", preview)
        self.assertNotIn("Review\nGeneration status: complete", preview)
        self.assertEqual(preview.count("\n--- LICENSE ---"), 1)
        self.assertIn("\\u000aInstallation: forged", summary)
        self.assertIn("\\u000a--- LICENSE ---", summary)
        self.assertNotIn("Generation status: complete", summary)
        self.assertNotIn("Knowledge release: Release\nGeneration status: forged", preview)
        self.assertIn("Knowledge release: Release\\u000aGeneration status: forged", preview)
        self.assertNotIn("No provision requested for extra\n--- LICENSE ---", summary)
        self.assertIn("No provision requested for extra\\u000a--- LICENSE ---", summary)

    def test_malformed_question_parameters_raise_data_error(self):
        source = next(item.to_dict() for item in load_definitions(
            ROOT / "licensing/attributes/v1.json") if item.id == "use_software")
        source["parameters"] = []
        with self.assertRaisesRegex(DataError, "attribute parameters must be an object"):
            AttributeDefinition.from_dict(source)

    def test_digest_matching_malformed_offline_clause_header_is_rejected(self):
        clause_bytes = b"{malformed"
        entity_bytes = b"[]"
        manifest = {"clauses_sha256": sha256(clause_bytes).hexdigest(),
                    "qualified_entities_sha256": sha256(entity_bytes).hexdigest()}
        with self.assertRaisesRegex(DataError, "clause catalog"):
            _checked_offline_clause_provenance(manifest, clause_bytes, entity_bytes)

    def test_interactive_scope_collision_displays_exact_values(self):
        snapshot = KnowledgeSnapshot.from_fixture((
            AttributeDefinition(id="use_software", category="usage", question="Use?",
                                complexity=1, options=("permit", "no_preference")),
        ), (
            {"id": "hyphen", "name": "Hyphen", "facts": {"use_software":
                {"state": "permit", "applicability": {"activity": "source-code"}}}},
            {"id": "space", "name": "Space", "facts": {"use_software":
                {"state": "permit", "applicability": {"activity": "source code"}}}},
        ))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit")
        question = session.next_question()
        self.assertEqual(question["kind"], "applicability")
        output = BytesIO()
        with patch("tools.licensing_cli.sys.stdout", SimpleNamespace(buffer=output)):
            _present_question(question, 2, "synthetic")
        display = output.getvalue().decode("utf-8")
        self.assertIn("source code [exact: source-code]", display)
        self.assertIn("source code [exact: source code]", display)

        scopes = [(("material", "source-code"),),
                  (("material", "source code"),)]
        rows = _scope_menu_rows(scopes)
        self.assertEqual(len(set(rows)), 2)
        self.assertIn("[exact: material=source-code]", rows[0])
        self.assertIn("[exact: material=source code]", rows[1])
        library = SimpleNamespace(clauses={
            "hyphen": {"applicability": {"material": "source-code"},
                       "selected_scope": {}},
            "space": {"applicability": {"material": "source code"},
                      "selected_scope": {}},
        }, rules=())
        with patch("tools.licensing_cli._read_line", return_value="1"),              patch("tools.licensing_cli._print_line") as displayed:
            self.assertEqual(_complete_generation_scope(library, {}),
                             {"material": "source code"})
        lines = [call.args[0] for call in displayed.call_args_list]
        self.assertTrue(any("source code [exact: source-code]" in line for line in lines))
        self.assertTrue(any("source code [exact: source code]" in line for line in lines))

    def test_interactive_scope_offers_required_representation(self):
        catalog = SimpleNamespace(clauses={"source": {
            "applicability": {"material": "software", "activity": "use"},
            "selected_scope": {"representation": "source-form",
                               "source-commit": "documentary-pin"}}})
        self.assertEqual(_offered_generation_scopes(catalog), [
            (("activity", "use"), ("material", "software"),
             ("representation", "source-form"))])

    def test_interactive_scope_collects_compatible_clause_dimensions(self):
        library = SimpleNamespace(clauses={
            "source": {"applicability": {"material": "software", "activity": "use",
                                          "audience": "individual"},
                       "selected_scope": {}},
            "binary": {"applicability": {"material": "software", "activity": "use",
                                          "distribution": "binary"},
                       "selected_scope": {}},
            "source-package": {"applicability": {"material": "software", "activity": "use",
                                                 "distribution": "source"},
                               "selected_scope": {}},
        }, rules=())
        base = {"material": "software", "activity": "use", "audience": "individual"}
        with patch("tools.licensing_cli._read_line", return_value="1"), \
             patch("tools.licensing_cli._print_line"):
            self.assertEqual(_complete_generation_scope(library, dict(base)),
                             {**base, "distribution": "binary"})
        for skip in ("0", "00"):
            with self.subTest(skip=skip), \
                 patch("tools.licensing_cli._read_line", return_value=skip), \
                 patch("tools.licensing_cli._print_line"):
                self.assertEqual(_complete_generation_scope(library, dict(base)), base)

    def test_spdx_text_route_does_not_claim_edition_equality(self):
        result = {
            "knowledge_revision": "fixture", "candidate_count": 1,
            "population_count": 1, "knowledge_qualification": "selected-sces",
            "tiers": {}, "status": "recommended", "unique": True,
            "next_question": None, "uncertain_alternatives_count": 0,
            "front_runners": [], "alternatives": [],
            "recommended": {"id": "a" * 32, "name": "Fixture", "edition": "1",
                            "identifiers": ["Fixture-1"],
                            "text_options": [{"identifier": "Fixture-1", "bundled": True,
                                              "representation": "publisher plain text",
                                              "sha256": "a" * 64, "install_recipe": None,
                                              "provisional_explanation": False}],
                            "evaluations": {"notice": {"outcome": "skipped"}},
                            "known_terms": {"notice": [{
                                "state": "require", "statement": "Keep the notice.",
                                "claim": {"id": "notice-duty", "revision": 1},
                                "conditions": [], "limitations": ["In redistributed copies"],
                                "scope": {"activity": "redistribution"},
                                "applicability": {}}]}},
        }
        human = _format_selection(result)
        self.assertIn("Retrieve SPDX-keyed text (verify the edition and notices): "
                      "license-index text Fixture-1", human)
        self.assertNotIn("Retrieve exact text", human)
        self.assertNotIn("license-index add", human)
        self.assertIn("Other selected term, notice: require", human)
        self.assertIn("Keep the notice.", human)
        self.assertIn("In redistributed copies", human)

    def test_catalog_options_use_only_exact_identifiers_and_never_fetch(self):
        with TemporaryDirectory() as directory:
            catalog = Catalog(Path(directory))
            for identifier in ("MIT", "Example", "Historic", "Exception"):
                catalog.spdx[identifier.casefold()] = {
                    "origin": {"kind": "spdx", "identifier": identifier,
                               "list_kind": "exception" if identifier == "Exception" else "license",
                               "deprecated": identifier == "Historic", "source": "a" * 40,
                               "artifacts": {"text": {"path": f"text/{identifier}.txt",
                                                      "bytes": 1, "sha256": "b" * 64}}}}
            with patch("tools.records.build_opener") as opener:
                routes = catalog.text_options(["mit", "MIT", "Example", "Historic", "Exception", "missing"])
                opener.assert_not_called()
            self.assertEqual([(row["identifier"], row["install_recipe"]) for row in routes],
                             [("Example", None), ("Historic", None), ("MIT", "mit-notice")])
            self.assertTrue(all(not row["bundled"] for row in routes))
            catalog.packaged["MIT"] = {"path": "missing.txt"}
            self.assertEqual(catalog.text_options(["MIT"]), [])

    def test_draft_digest_checks_require_the_exact_edition_and_discovery_revision(self):
        from tools.licensing_cli import _attach_text_options, _text_option_lines
        key = "00000000000040008000000000000000"
        link = {"origin": "spdx", "key": "Sample", "revision": "a" * 40,
                "scope": {"edition": "Example", "upstream-release": "1.2"},
                "claim": {"kind": "claim", "id": "sample-link", "revision": 1}}
        entity = {"id": "one", "kind": "license", "state": "active", "candidate_ids": [key],
                  "identity_scope": {"edition": "Example"}, "crosswalks": [link]}
        with TemporaryDirectory() as directory, patch("tools.records.build_opener") as opener:
            catalog = Catalog(Path(directory))
            catalog.spdx["sample"] = {
                "id": key, "origin": {"kind": "spdx", "identifier": "Sample", "release": "1.2",
                                     "list_kind": "license", "deprecated": False, "source": "a" * 40,
                                     "artifacts": {"text": {"path": "text/Sample.txt", "bytes": 1,
                                                            "sha256": "b" * 64}}}}

            def check(record, digest="b" * 64):
                view = {"candidate_id": "one", "identifiers": ["Sample"], "license_sha256": digest,
                        "existing_license_check": {"status": "no_mapping"}}
                _attach_text_options(catalog, view, {"entities": [record]})
                self.assertEqual(view["existing_license_check"], {"status": "no_mapping"})
                return view

            verified = check(entity)
            route, = verified["draft_text_checks"]
            self.assertTrue(route["same_digest"])
            self.assertEqual(route["crosswalk_claim"], link["claim"])
            self.assertIn("matches the pinned SPDX text digest", " ".join(_text_option_lines(verified)))
            self.assertFalse(check(entity, "c" * 64)["draft_text_checks"][0]["same_digest"])
            self.assertNotIn("draft_text_checks", check(entity, None))
            for changes in ({"candidate_ids": []}, {"identity_scope": {"edition": "Other"}},
                            {"crosswalks": [link, link]}, {"crosswalks": [dict(link, revision="c" * 40)]}):
                self.assertEqual(check({**entity, **changes})["draft_text_checks"], [])
            opener.assert_not_called()

    def test_publisher_source_requires_one_bound_origin_and_matching_edition(self):
        from hashlib import sha256
        from tools.qualification import _canonical
        candidate_id = "00000000000040008000000000000000"
        url = "https://publisher.example/license/1.txt"
        origin = {"kind": "publisher", "identifier": "Example", "source": url, "revision": "1"}
        digest = sha256(_canonical({"candidate_id": candidate_id, "origin": origin})).hexdigest()
        link = {"origin": url, "key": "Example", "revision": "sha256:" + "b" * 64,
                "scope": {"edition": "one", "discovery-origin": "sha256:" + digest},
                "claim": {"kind": "claim", "id": "edition-link", "revision": 1}}
        entity = {"kind": "license", "state": "active", "id": "edition",
                  "identity_scope": {"edition": "one", "revision": link["revision"]},
                  "candidate_ids": [candidate_id], "crosswalks": [link]}
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"),
            [{"id": "edition", "name": "Example", "facts": {}}], revision=REVISION)
        with TemporaryDirectory() as directory, patch("tools.records.build_opener") as opener:
            catalog = Catalog(Path(directory))
            catalog.candidates[candidate_id] = {"origin": origin}
            for key in ("entities", "archived_publisher_entities"):
                provenance = {**TEST_GENERATION_PROVENANCE, key: [entity]}
                with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, provenance)):
                    result, human = choose_command(catalog, parser().parse_args(["choose", "--profile", "edition"]))
                source, = result["publisher_sources"]
                self.assertEqual(source["sha256"], "b" * 64)
                self.assertEqual(source["crosswalk_claim"], link["claim"])
                self.assertIn("license-index sources " + candidate_id, human)
                self.assertNotIn("license-index add", human)
                self.assertNotIn("--fetch", human)
            for fields in ({"candidate_ids": []}, {"candidate_ids": [candidate_id, candidate_id]},
                           {"state": "withdrawn"}, {"identity_scope": {"edition": "two",
                                                                        "revision": link["revision"]}}):
                self.assertFalse(catalog.publisher_sources({**entity, **fields}))
            for fields in ({"origin": "https://other.example/license"}, {"revision": "sha256:" + "a" * 64},
                           {"scope": {**link["scope"], "discovery-origin": "sha256:" + "c" * 64}}):
                self.assertFalse(catalog.publisher_sources({**entity, "crosswalks": [{**link, **fields}]}))
            opener.assert_not_called()

    def test_inspection_offers_the_leaders_text_without_promoting_it(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"),
            [{"id": "edition", "name": "Example", "identifiers": ["MIT"],
              "facts": {"use_software": "permit"}},
             {"id": "open", "name": "Unknown", "facts": {}}], revision=REVISION)
        with TemporaryDirectory() as directory, patch(
                "tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), patch(
                "tools.licensing_cli._answer_actions", return_value=[
                    {"attribute_id": "use_software", "state": "permit", "strength": "mandatory"}]):
            catalog = Catalog(Path(directory))
            catalog.spdx["mit"] = {"origin": {
                "kind": "spdx", "identifier": "MIT", "list_kind": "license",
                "deprecated": False, "source": "a" * 40,
                "artifacts": {"text": {"path": "text/MIT.txt", "bytes": 1, "sha256": "a" * 64}}}}
            result, human = choose_command(catalog, parser().parse_args(["choose", "--json"]))
            self.assertIsNone(result["recommended"])
            self.assertEqual(result["leading_match"]["text_options"], catalog.text_options(["MIT"]))
            self.assertNotIn("text_options", result["front_runners"][0])
            self.assertIn("license-index text MIT", human)
            self.assertIn("No unique qualified recommendation", human)
            self.assertNotIn("Recommended:", human)

    def test_generation_comparison_and_choose_inspection_share_text_options(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"),
            [{"id": "edition", "name": "Example", "identifiers": ["MIT"], "facts": {}}],
            revision=REVISION)
        with TemporaryDirectory() as directory, patch(
                "tools.licensing_cli.load_knowledge", return_value=(snapshot, TEST_GENERATION_PROVENANCE)):
            catalog = Catalog(Path(directory))
            catalog.spdx["mit"] = {"origin": {
                "kind": "spdx", "identifier": "MIT", "list_kind": "license",
                "deprecated": False, "source": "a" * 40,
                "artifacts": {"text": {"path": "text/MIT.txt", "bytes": 1, "sha256": "a" * 64}}}}
            profile, _ = choose_command(catalog, parser().parse_args(["choose", "--profile", "edition"]))
            result, human = generate_command(catalog, parser().parse_args(
                ["generate", "--compare-profile", "edition", "--json"]))
            self.assertEqual(result["profile_comparison"]["text_options"], profile["text_options"])
            self.assertIn("license-index add MIT --artifact-root PATH --dry-run", human)
            self.assertIsNone(result["package"]["existing_alternative"])

    def test_selection_reports_irreducible_evidence_gap(self):
        snapshot = KnowledgeSnapshot.from_fixture((
            AttributeDefinition(id="use_software", category="usage",
                                question="May recipients use it?", complexity=1,
                                options=("permit", "prohibit", "no_preference")),
        ), (
            {"id": "known", "name": "Known", "facts": {"use_software": "permit"}},
            {"id": "unknown", "name": "Unknown", "facts": {}},
        ))
        session = SelectionSession(snapshot)
        session.answer("use_software", "permit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["candidates_without_decision_facts"], 1)
        self.assertIsNone(result["recommended"])
        self.assertIn("unique recommendation is unavailable", _format_selection(result))

    def test_offline_fact_schema_matches_reviewed_projection_vocabulary(self):
        from tools.licensing_framework import ATTRIBUTE_STATES, _PREDICATE_STATES
        schema = json.loads((ROOT / "schemas/domain/licensing-snapshot-v1.schema.json").read_bytes())
        fields = schema["$defs"]["fact"]["properties"]
        self.assertCountEqual(fields["state"]["enum"], ATTRIBUTE_STATES)
        projection = fields["projection"]["properties"]
        self.assertCountEqual(projection["source_predicate"]["enum"], _PREDICATE_STATES.keys())

    def test_snapshot_contract_requires_selected_claim_and_reviewed_mapping(self):
        try:
            from jsonschema import ValidationError
            from tools.schema_check import _validate_local
        except ImportError:
            self.skipTest("schema dependency is covered by the dedicated schema validation job")
        schema = json.loads((ROOT / "schemas/domain/licensing-snapshot-v1.schema.json").read_bytes())
        complete_snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), [])
        _validate_local(schema, complete_snapshot.to_dict())
        fact_schema = {"$schema": schema["$schema"], "$defs": schema["$defs"],
                       "$ref": "#/$defs/fact"}
        claim = {"kind": "claim", "id": "source-term", "revision": 1}
        mapping = {"kind": "claim", "id": "mapping-term", "revision": 1}
        fact = AttributeFact(
            state="require", claim=claim, statement="Keep notices in copies",
            qualification="selected-sces",
            sources=({"owner_claim": claim, "relation": "support",
                      "basis": {"kind": "source", "id": "fixture", "revision": 1}},),
            projection={"kind": "reviewed-binding", "mapping_claim": mapping,
                        "source_predicate": "notice-obligation"}).to_dict()
        _validate_local(fact_schema, fact)
        for changed in ("claim", "mapping_claim", "source_predicate",
                        "edge_relation", "edge_owner"):
            invalid = json.loads(json.dumps(fact))
            if changed == "claim":
                invalid["claim"] = None
            elif changed == "mapping_claim":
                del invalid["projection"]["mapping_claim"]
            elif changed == "source_predicate":
                del invalid["projection"]["source_predicate"]
            elif changed == "edge_relation":
                del invalid["sources"][0]["relation"]
            else:
                del invalid["sources"][0]["owner_claim"]
            with self.subTest(changed=changed), self.assertRaises(ValidationError):
                _validate_local(fact_schema, invalid)
        synthetic = AttributeFact(state="permit", projection={"kind": "direct-tagged-claim"}).to_dict()
        _validate_local(fact_schema, synthetic)

    def test_offline_reviewed_mapping_is_labeled_as_archive_observation(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        fact = AttributeFact(
            state="permit", claim={"kind": "claim", "id": "source-term", "revision": 1},
            statement="Archived use observation", qualification="archive-observation",
            projection={"kind": "reviewed-binding", "mapping_claim": {
                "kind": "claim", "id": "mapping-term", "revision": 1},
                "source_predicate": "permission"})
        snapshot = KnowledgeSnapshot(
            REVISION, definitions, (LicenseCandidate(
                id="00000000000040008000000000000000", name="Archive candidate",
                edition="1", identifiers=(), facts={"use_software": (fact,)}),),
            "archive-observation", "a" * 40)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[{
                    "attribute_id": "use_software", "state": "permit", "strength": "mandatory"}]):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["status"], "unverified_archive")
        self.assertIn("Archived observation attribute mapping mapping-term@1", human)
        self.assertNotIn("Selected SCES attribute mapping", human)
        self.assertIn(result["best_supported"][0]["evaluations"]["use_software"]["reason"], human)
        self.assertIn("does not verify which license governs a particular work", human)
        qualified_lines = []
        _append_evaluated_evidence(qualified_lines, {
            "claim": {"kind": "claim", "id": "source-term", "revision": 1},
            "statement": "Qualified use term", "evaluation_outcome": "supported",
            "projection": {"kind": "reviewed-binding", "mapping_claim": {
                "kind": "claim", "id": "mapping-term", "revision": 1}}}, "Selected SCES")
        self.assertIn("  Selected SCES attribute mapping mapping-term@1", qualified_lines)

    def test_recorded_pending_selection_is_distinct_from_current_review_status(self):
        note = "Independent SCES research, review, and release selection remain pending."
        risk = "New competing rights evidence stops affected use pending review."
        evidence = {"evaluation_outcome": "unknown", "claim": {"id": "use", "revision": 1},
                    "statement": "No general grant established.", "limitations": [note, risk]}
        for label in ("Selected SCES", "Archived observation", "Finding"):
            lines = []
            _append_evaluated_evidence(lines, evidence, label)
            self.assertIn(f"{label} use@1 [unknown]", lines[0])
            self.assertIn(note + " [Recorded with the claim.", lines[1])
            self.assertIn("current review status", lines[1])
            self.assertEqual(lines[2], "  Limit: " + risk)
            self.assertEqual(evidence["limitations"], [note, risk])

    def test_interactive_archive_scoped_question_is_labeled_before_answer(self):
        definition = AttributeDefinition(
            id="use_software", category="usage", question="May recipients use it?",
            complexity=1, options=("permit", "prohibit", "conditional", "no_preference"))
        scoped = AttributeFact(
            state="permit", scope={"activity": "covered-use"},
            claim={"kind": "claim", "id": "archived-scoped", "revision": 1},
            statement="Archived scoped observation", qualification="archive-observation",
            projection={"kind": "direct-tagged-claim", "source_predicate": "permission"})
        snapshot = KnowledgeSnapshot(
            REVISION, (definition,), (LicenseCandidate(
                id="00000000000040008000000000000000", name="Scoped archive",
                edition="1", identifiers=(), facts={"use_software": (scoped,)}),
                LicenseCandidate(id="00000000000040008000000000000001",
                                 name="Unresolved archive", edition="1",
                                 identifiers=(), facts={})),
            "archive-observation", "a" * 40)
        captured = []
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._read_line", return_value="done"), \
                patch("tools.licensing_cli._print_line", side_effect=captured.append):
            choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        prompt = "\n".join(captured)
        self.assertIn("Some archived observations apply only in specific contexts", prompt)
        self.assertNotIn("Some selected evidence", prompt)

    def test_offline_archive_input_must_be_contained_regular_file(self):
        with TemporaryDirectory() as directory, TemporaryDirectory() as outside:
            root = Path(directory).resolve()
            licensing = root / "licensing"
            licensing.mkdir()
            external = Path(outside).resolve() / "snapshot.json"
            external.write_bytes(b"{}\n")
            try:
                (licensing / "qualified-snapshot-v1.json").symlink_to(external)
            except (OSError, NotImplementedError) as error:
                self.skipTest(f"symbolic links unavailable: {error}")
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(b"{}\n")
            with self.assertRaisesRegex(DataError, "escapes its storage root"):
                load_knowledge(SimpleNamespace(root=root), policy=None)

    def test_interactive_preview_preserves_pending_question_and_never_installs(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._read_line", side_effect=["preview", "package", "done"]),
              patch("tools.licensing_cli._print_line") as display,
              patch.object(GenerationSession, "install_archive") as install):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        install.assert_not_called()
        lines = [call.args[0] for call in display.call_args_list if call.args]
        self.assertIn("Draft status: " + result["package"]["status"], lines)
        self.assertEqual(lines.count(result["next_question"]["text"]), 3)
        for name in ("LICENSE", "license.json", "summary.txt", "provenance.json", "review.json"):
            self.assertIn(f"--- {name} ---", lines)
        self.assertNotIn("archive_sha256", result)
        self.assertIn("No installable ZIP is available for these choices.", lines)

    def test_choose_reuses_only_active_condition_text_and_reviews_each_answer(self):
        from tools.licensing_framework import AttributeDefinition
        definitions = tuple(AttributeDefinition(key, "synthetic", key, 1,
                                               ("permit", "conditional", "no_preference"))
                            for key in ("first", "second"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "a", "name": "Alpha", "facts": {key: "permit" for key in ("first", "second")}},
            {"id": "b", "name": "Beta", "facts": {key: "conditional" for key in ("first", "second")}},
        ])
        key = SelectionSession(snapshot).next_question()["id"]
        def drive(inputs):
            with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
                  patch("tools.licensing_cli._print_line") as display,
                  patch("tools.licensing_cli._read_line", side_effect=inputs) as prompts,
                  patch("tools.licensing_cli._review_opposing_terms", return_value=None) as reviews):
                result, _ = choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose"]))
                # Each interview owns its own deferral callback.
                requests = []
                for entry in reviews.call_args_list:
                    self.assertTrue(callable(entry.kwargs["defer"]))
                    requests.append(call(*entry.args, **{k: v for k, v in entry.kwargs.items() if k != "defer"}))
                return result, prompts.call_count, requests, str(display.call_args_list)
        start = ["preference conditional", "One; Two"]
        plain = drive([*start, "mandatory conditional", "One; Two", "done"])
        inline = drive(["preference conditional text One; Two", "mandatory conditional text One; Two", "done"])
        self.assertEqual(inline[0], plain[0])
        self.assertEqual(inline[1], plain[1] - 2)
        self.assertEqual(inline[2], plain[2])
        timed = drive(["preference conditional text 32", "mandatory conditional text",
                       "mandatory conditional text weekly use for two years", "done"])
        self.assertIn("conditions must be nonempty", timed[3])
        self.assertEqual(len(timed[2]), 2)
        self.assertEqual(timed[2][1].args[3:], ("mandatory", ("weekly use for two years",), {}))
        self.assertEqual(timed[2][0].args[3:], ("preference", ("32",), {}))
        copied = drive([*start, f"mandatory conditional from {key}", "done"])
        self.assertEqual(copied[0], plain[0])
        self.assertEqual(copied[1], plain[1] - 1)
        self.assertEqual(copied[2], plain[2])
        self.assertEqual(copied[2][-1].args[3:], ("mandatory", ("One", "Two"), {}))
        retry = drive([*start, "mandatory conditional from missing", "/conditions",
                       f"mandatory conditional from {key}", "done"])
        self.assertEqual(retry[0], plain[0])
        self.assertIn("Choose an active answer", retry[3])

    def test_copy_notice_shortens_only_exact_long_repeats(self):
        from tools.licensing_cli import _copied_condition_notice
        terms = ["Only for " + "a long project description " * 8, "One year"]
        first = _copied_condition_notice("usage", terms, ())
        self.assertIn(terms[0], first)
        previous = tuple(terms)
        second = _copied_condition_notice("modify", terms, previous)
        self.assertLess(len(second), len(first))
        self.assertIn("from modify", second)
        self.assertIn("/conditions", second)
        self.assertEqual(_copied_condition_notice("usage", terms, ()), first)
        self.assertIn("One year", _copied_condition_notice("usage", terms[::-1], previous))
        terms[1] = "Two years"
        self.assertIn("Two years", _copied_condition_notice("usage", terms, previous))
        self.assertIn("Short", _copied_condition_notice("usage", ["Short"], ("Short",)))

    def test_comparison_shows_confirmed_terms_only_for_their_edition_even_with_unresolved_siblings(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        from tools.licensing_cli import _compare_remaining, _pair_summary
        key = "use_software"
        claim = dict(kind="claim", id="limit", revision=2)
        def facts(ref):
            return (AttributeFact("prohibit", conditions=("During trial.",), claim=ref,
                                  statement="Trial restriction.", applicability={"activity": "use"}),
                    AttributeFact("unresolved", statement="Other activities open."))
        a = LicenseCandidate("a", "Alpha", "1", (), {key: facts(claim)})
        b = LicenseCandidate("b", "Beta", "1", (), {key: facts(dict(claim, id="other"))})
        snapshot = KnowledgeSnapshot(REVISION, tuple(load_definitions(ROOT / "licensing/attributes/v1.json")),
                                     (a, b), "synthetic")
        session = SelectionSession(snapshot)
        decision = dict(claim=claim, context={"activity": "use"}, conditions=["During trial."], confirmed=True)
        session.answer(key, "permit", strength="mandatory", applicability_confirmation=decision)
        saved = session.checkpoint()
        for order, side, other in ((["a", "b"], "left", "right"), (["b", "a"], "right", "left")):
            pair = _compare_remaining(session, order, attribute=key)
            row, = pair["rows"]
            evaluation = row[side + "_evaluation"]
            self.assertEqual(evaluation["outcome"], "unknown")
            self.assertEqual(evaluation["applicability_confirmations"],
                             [dict(decision, matches_confirmation=True, evaluation_outcome="conflict")])
            self.assertNotIn("applicability_confirmations", row[other + "_evaluation"])
            text = _pair_summary(pair)
            self.assertIn("Term you marked applicable for Alpha", text)
            self.assertNotIn("Term you marked applicable for Beta", text)
            self.assertIn("Other findings leave it unresolved", text)
            self.assertIn("limit@2", text)
        self.assertEqual(saved, session.checkpoint())

    def test_generate_preserves_opposing_terms_without_applying_them_to_the_draft(self):
        from tools.licensing_framework import AttributeFact, LicenseCandidate
        key = "use_software"
        claim = dict(kind="claim", id="limit", revision=2)
        fact = AttributeFact("prohibit", conditions=("During trial.",), claim=claim,
                             statement="Trial restriction.", limitations=("One edition only.",),
                             applicability={"activity": "use"})
        candidate = LicenseCandidate("a", "A", "1", (), {key: (fact,)})
        snapshot = KnowledgeSnapshot(REVISION, tuple(load_definitions(ROOT / "licensing/attributes/v1.json")),
                                     (candidate,), "synthetic")
        with (TemporaryDirectory() as directory, patch("tools.licensing_cli.load_knowledge",
                                                      return_value=(snapshot, TEST_GENERATION_PROVENANCE))):
            path = Path(directory) / "selection.json"
            catalog = SimpleNamespace(root=ROOT)
            plain, _ = generate_command(catalog, parser().parse_args(["generate", "--json"]))
            for condition, matched in [("During trial.", True), ("Different situation.", False)]:
                session = SelectionSession(snapshot)
                decision = dict(claim=claim, context={"activity": "use"}, conditions=[condition], confirmed=True,
                                overlap={"state": "permit", "conditions": ["During evaluation."]})
                session.answer(key, "conditional", strength="mandatory", conditions=["During evaluation."],
                               applicability_confirmation=decision)
                path.write_bytes(encode(session.checkpoint()))
                args = parser().parse_args(["generate", "--json", "--from-choose", str(path)])
                result, text = generate_command(catalog, args)
                row, = result.pop("selection_review")["decisions"]
                self.assertEqual(result, plain)
                self.assertEqual(row["applicability_confirmations"], [decision])
                args.compare_profile = "a"
                compared, _ = generate_command(catalog, args)
                report = compared["profile_comparison"]
                evaluation, = report["choose_evaluations"]
                self.assertEqual(evaluation["answer"]["applicability_confirmation"], decision)
                self.assertEqual(evaluation["outcome"], "conflict" if matched else "conditional")
                self.assertEqual(evaluation["evidence"][0]["claim"], claim)
                self.assertEqual(report["decisions"], [])
                from tools.licensing_cli import _format_generation_profile
                self.assertIn("Existing edition under your Choose answers", _format_generation_profile(report))
                self.assertNotIn("rejected_grants", row)
                evidence, = row["opposing_term_evidence"]
                self.assertEqual(evidence["facts"][0]["matches_confirmation"], matched)
                self.assertEqual(evidence["outcome"], "conflict" if matched else "conditional")
                self.assertEqual("does not match the recorded" in text, not matched)
                for part in ("limit@2", condition, "During evaluation.", "Trial restriction.", "One edition only."):
                    self.assertIn(part, text)

    def test_choose_can_start_generate_without_copying_decisions_or_reloading(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), [
                {"id": "a", "name": "A", "facts": {"use_software": "permit"}},
                {"id": "b", "name": "B", "facts": {"use_software": "prohibit"}},
            ], revision=REVISION)
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)) as loader,
              patch("tools.licensing_cli._read_line",
                    side_effect=["mandatory permit", "generate", "review choose", "review choose missing",
                                 "specify", "prohibit", "review choose use_software", "done"]),
              patch("tools.licensing_cli._print_line") as output,
              patch.object(GenerationSession, "install_archive") as install):
            result, human = choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose"]))
        loader.assert_called_once()
        install.assert_not_called()
        row, = result["selection_review"]["decisions"]
        self.assertEqual((row["attribute_id"], row["requested"], row["draft_decision"], row["status"]),
                         ("use_software", "permit", "prohibit", "different_label"))
        self.assertIn("Choose mandatory", human)
        lines = [call.args[0] for call in output.call_args_list if call.args]
        self.assertIn("Active Choose requests — use_software", lines)
        self.assertTrue(any("No active Choose request" in line for line in lines))
        self.assertTrue(any("Intent only" in line and "Choose mandatory" in line
                            and "draft prohibit" in line for line in lines))

    def test_saved_choose_review_preserves_conditions_and_never_answers_for_the_user(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), (), revision=REVISION)
        session = SelectionSession(snapshot)
        session.answer("use_software", "conditional", conditions=["Only for testing"], strength="mandatory")
        session.answer("commercial_use", "no_preference")
        with (TemporaryDirectory() as directory,
              patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE))):
            path = Path(directory) / "choose.json"
            saved = session.result()
            path.write_bytes(encode(saved))
            args = parser().parse_args(["generate", "--json", "--from-choose", str(path)])
            result, _ = generate_command(SimpleNamespace(root=ROOT), args)
            row, = result.pop("selection_review")["decisions"]
            self.assertEqual(row["conditions"], ["Only for testing"])
            self.assertEqual(row["status"], "open")
            self.assertIsNone(row["draft_decision"])
            self.assertEqual(result, generate_command(SimpleNamespace(root=ROOT),
                                                       parser().parse_args(["generate", "--json"]))[0])
            path.write_bytes(encode({**saved, "knowledge_revision": "different"}))
            with self.assertRaisesRegex(DataError, "knowledge revision"):
                generate_command(SimpleNamespace(root=ROOT), args)

    def test_generate_compares_editions_mid_session_without_mutating_draft(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": f"id-{i}", "name": f"Edition {i}", "facts": {"use_software": "permit"}}
            for i in range(7)
        ], revision=REVISION)

        def run(*commands):
            with (patch("tools.licensing_cli.load_knowledge",
                        return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
                  patch("tools.licensing_cli._read_line", side_effect=commands),
                  patch("tools.licensing_cli._print_line") as display,
                  patch.object(GenerationSession, "install_archive") as install):
                result, _ = generate_command(SimpleNamespace(root=ROOT), parser().parse_args(["generate"]))
            install.assert_not_called()
            return result, [call.args[0] for call in display.call_args_list if call.args]

        result, lines = run("profiles", "specify", "permit", "profiles 2", "profiles 3",
                            "profiles -1", "compare unknown", "compare id-6", "done")
        self.assertEqual(result, run("specify", "permit", "done")[0])
        self.assertTrue(any(line.startswith("No suggestions") for line in lines))
        self.assertTrue(any(line.startswith("Page 2 of 2") for line in lines))
        self.assertTrue(any(line.startswith("No such page") for line in lines))
        self.assertTrue(any("positive page number" in line for line in lines))
        self.assertTrue(any("Cannot compare" in line for line in lines))
        self.assertIn("Draft comparison with Edition 6 [id-6]", lines)
        self.assertIn("  Draft: permit", lines)
        self.assertNotIn("  Edition 0 [id-0]", lines)

    def test_interactive_declaration_only_accepts_the_displayed_basis(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        question = dict(id="attestation:title", kind="attestation", text="Confirm?",
                        basis_sha256="a" * 64, options=["confirm", "cannot_confirm"])
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._read_line",
                    side_effect=["revise attestation:other confirm", "1",
                                 "revise attestation:title cannot_confirm", "done"]),
              patch("tools.licensing_cli._print_line") as output,
              patch.object(GenerationSession, "next_question", return_value=question),
              patch.object(GenerationSession, "answer",
                           return_value={"new_notifications": []}) as answer):
            generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        self.assertTrue(any("Answer the declaration when shown" in str(c) for c in output.call_args_list))
        self.assertEqual([(c.args, c.kwargs) for c in answer.call_args_list], [
            (("attestation:title", "confirm"), {"basis_sha256": "a" * 64}),
            (("attestation:title", "cannot_confirm"), {"parameters": None, "basis_sha256": "a" * 64}),
        ])

    def test_interactive_generate_can_enter_command_words_literally(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        question = {"id": "variable:NAME", "text": "Enter name", "kind": "variable"}
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._read_line",
                    side_effect=["value package", "value value package", "value profiles",
                                 "value compare id-1", "value done", "done"]),
              patch("tools.licensing_cli._print_line"),
              patch.object(GenerationSession, "next_question", return_value=question),
              patch.object(GenerationSession, "answer",
                           return_value={"new_notifications": []}) as answer):
            generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        self.assertEqual([call.args[1] for call in answer.call_args_list],
                         ["package", "value package", "profiles", "compare id-1", "done"])

    def test_generate_requires_valid_digest_and_write_before_loading(self):
        for suffix, message in (([], "requires --write"), (["--write"], "64 lowercase")):
            args = parser().parse_args(["generate", "--expect-sha256", "abcd", *suffix])
            with patch("tools.licensing_cli.load_knowledge") as loader:
                with self.assertRaisesRegex(DataError, message):
                    generate_command(SimpleNamespace(root=ROOT), args)
                loader.assert_not_called()

    def test_generate_batch_isolated_read_only_with_one_current_selection(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"),
            [{"id": "one", "name": "One", "facts": {"use_software": "permit"}}], revision=REVISION)

        def run(*options):
            args = parser().parse_args(["generate", *options])
            return generate_command(SimpleNamespace(root=ROOT), args)

        with (TemporaryDirectory() as directory, patch("tools.licensing_cli.load_knowledge",
                                                      return_value=(snapshot, TEST_GENERATION_PROVENANCE)) as load):
            first, second, saved = (str(Path(directory) / name) for name in ("first", "second", "saved"))
            Path(first).write_bytes(encode([{"question_id": "category:usage", "decision": "no_preference"}]))
            Path(second).write_bytes(encode([]))
            choose = SelectionSession(snapshot)
            choose.answer("use_software", "permit", strength="mandatory")
            Path(saved).write_bytes(encode(choose.checkpoint()))
            extra = ["--also-answers", second]
            for flags in (["--json"], ["--answers", first], ["--answers", "-", "--json", "--from-choose", "-"],
                          *[["--answers", first, "--json", *option] for option in (
                              ["--write"], ["--force"], ["--archive", first], ["--save-session", saved],
                              ["--resume", first])]):
                with self.assertRaises(DataError):
                    run(*flags, *extra)
            load.assert_not_called()
            flags = ["--json", "--from-choose", saved, "--compare-profile", "one"]
            singles = [run(*flags, "--answers", path)[0] for path in (first, second, first)]
            self.assertNotEqual(singles[0], singles[1])
            load.reset_mock()
            batch = [*flags, "--answers", first, *extra, "--also-answers", first]
            result, text = run(*batch)
            load.assert_called_once()
            self.assertIsNone(text)
            self.assertEqual(result["drafts"], singles)
            with (patch.object(KnowledgeSnapshot, "require_current_selection", side_effect=DataError("expired")),
                  self.assertRaisesRegex(DataError, "expired")):
                run(*batch)
            Path(second).write_bytes(b"[")
            with self.assertRaisesRegex(DataError, "Generate draft 2"):
                run(*batch)

    def test_generate_batch_rechecks_earlier_wording_after_last_draft(self):
        from tools.clause_library import ClauseLibrary
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"),
            [{"id": "one", "name": "One", "facts": {}}], revision=REVISION)
        args = parser().parse_args(["generate", "--answers", "first", "--also-answers", "last", "--json"])
        self.enterContext(patch("tools.licensing_cli._answer_actions", return_value=[]))
        def draft(identifier):
            return {"package": {"LICENSE": "Example", "provenance.json": {
                "clauses": [{"id": identifier}]}}}, None

        for expired, rejected in (("earlier", True), ("later", True), ("unrelated", False)):
            with (self.subTest(expired=expired),
                  patch("tools.licensing_cli.load_knowledge",
                        return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
                  patch("tools.licensing_cli._generate_with_knowledge",
                        side_effect=[draft("earlier"), draft("later")]) as render,
                  patch.object(ClauseLibrary, "_unavailable_reuse", side_effect=[set(), {expired}])):
                if rejected:
                    with self.assertRaisesRegex(DataError, "expired or withdrawn"):
                        generate_command(SimpleNamespace(root=ROOT), args)
                else:
                    result, _ = generate_command(SimpleNamespace(root=ROOT), args)
                    self.assertEqual(len(result["drafts"]), 2)
                self.assertEqual(render.call_count, 2)
                self.assertIs(render.call_args_list[0].kwargs["library"], render.call_args_list[1].kwargs["library"])

        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._generate_with_knowledge",
                    return_value=({"hypothetical": True, "packages": []}, None)),
              patch.object(ClauseLibrary, "_unavailable_reuse", side_effect=[set(), {"changed"}]),
              self.assertRaisesRegex(DataError, "expired or withdrawn")):
            generate_command(SimpleNamespace(root=ROOT), args)

    def test_generate_replay_never_discards_supplied_attestation_binding(self):
        args = parser().parse_args(["generate", "--answers", "example.json", "--json"])
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), (), revision=REVISION)
        action = {"question_id": "attestation:title", "decision": "confirm", "basis_sha256": "a" * 64}
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._answer_actions", return_value=[action]),
              patch.object(GenerationSession, "answer") as answer):
            generate_command(SimpleNamespace(root=ROOT), args)
            answer.assert_called_once_with("attestation:title", "confirm", parameters=None,
                                           basis_sha256="a" * 64)
            for changes in ({"basis_sha256": None}, {"basis_sha256": "A" * 64},
                            {"question_id": "category:usage"}, {"action": "remove"}):
                with (patch("tools.licensing_cli._answer_actions", return_value=[{**action, **changes}]),
                      self.assertRaisesRegex(DataError, "basis_sha256")):
                    generate_command(SimpleNamespace(root=ROOT), args)

    def test_generate_propagates_reviewed_digest(self):
        digest = "a" * 64
        args = parser().parse_args(["generate", "--expect-sha256", digest, "--write",
                                    "--answers", "example.json"])
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), (), revision=REVISION)
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._answer_actions", return_value=[]),
              patch.object(GenerationSession, "install_archive",
                           return_value={"sha256": digest}) as installer):
            result, _ = generate_command(SimpleNamespace(root=ROOT), args)
        installer.assert_called_once_with(args.output, force=False, source_root=ROOT,
                                          expected_package=result["package"], expected_sha256=digest)
        self.assertEqual(result["archive_sha256"], digest)

    def test_draft_profile_review_questions_only_with_actual_terms(self):
        from tools.licensing_cli import _generation_sections, _preview_generation
        package = {"status": "ready", "LICENSE": "Exact example", "license.json": {},
                   "summary.txt": "Example summary", "provenance.json": {},
                   "review.json": {"issues": [], "risks": [], "unsupported_provisions": [],
                                   "clause_conflicts": []}}
        for ready in (True, False):
            if not ready:
                package.update(status="incomplete", LICENSE=None)
            with patch("tools.licensing_cli._print_line") as display:
                _preview_generation(package)
            for shown in ("\n".join(c.args[0] for c in display.call_args_list),
                          "\n".join(_generation_sections(package))):
                for fragment in ("compiled copies", "coverage details", "patent and trademark",
                                 "offeror's authority", "who holds them today", "first copy onward",
                                 "every separately transferable copy",
                                 "read the coverage statement", "Exact example"):
                    self.assertEqual(fragment in shown, ready)
        self.assertIsNone(package["LICENSE"])

    def test_generate_resume_separates_active_details_from_suspended_terms(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), (), revision=REVISION)
        with TemporaryDirectory() as tmp, patch("tools.licensing_cli.load_knowledge",
                return_value=(snapshot, TEST_GENERATION_PROVENANCE)):
            path = Path(tmp).resolve() / "session.json"
            actions = Path(tmp) / "actions.json"
            actions.write_bytes(encode([
                {"question_id": "category:commercial", "decision": "specify"},
                {"question_id": "commercial_use", "decision": "conditional",
                 "parameters": {"condition": "Under 50 staff"}},
                {"question_id": "commercial_revenue_threshold", "decision": "conditional",
                 "parameters": {"annual_revenue_usd": 0, "measurement_period": "Previous fiscal year"}},
                {"question_id": "category:commercial", "action": "revise", "decision": "no_preference"}]))
            def run(*args):
                return generate_command(SimpleNamespace(root=ROOT), parser().parse_args(["generate", *args]))
            run("--json", "--answers", str(actions), "--save-session", str(path))
            before = path.read_bytes()
            with patch("tools.licensing_cli._print_line") as display, patch(
                    "tools.licensing_cli._read_line", side_effect=["revise category:commercial specify", "done"]):
                run("--resume", str(path))
            lines = [call.args[0] for call in display.call_args_list]
            split = next(i for i, line in enumerate(lines) if line.startswith("Restored commercial_"))
            prior = "\n".join(lines[:split])
            self.assertIn("Saved answers still set aside: commercial_revenue_threshold, commercial_use", prior)
            self.assertNotIn("Previous fiscal year", prior)
            self.assertNotIn("Under 50 staff", prior)
            active = "\n".join(lines[split:])
            self.assertIn('"annual_revenue_usd": 0', active)
            self.assertIn('"measurement_period": "Previous fiscal year"', active)
            self.assertIn('"condition": "Under 50 staff"', active)
            self.assertEqual(path.read_bytes(), before)
            resumed = path.with_name("active.json")
            actions.write_bytes(encode([{"question_id": "category:commercial", "action": "revise",
                                         "decision": "specify"}]))
            run("--json", "--resume", str(path), "--answers", str(actions), "--save-session", str(resumed))
            with patch("tools.licensing_cli._print_line") as display, patch(
                    "tools.licensing_cli._read_line", return_value="done"):
                run("--resume", str(resumed))
            restored = [call.args[0] for call in display.call_args_list]
            self.assertEqual([line for line in lines if "Active details for" in line],
                             [line for line in restored if "Active details for" in line])
            self.assertFalse(any("still set aside" in line for line in restored))

    def test_generation_revision_reports_retained_and_restored_choices(self):
        from tools.licensing_cli import _show_generation_update

        session = SimpleNamespace(answers={"share": {"decision": "require"}},
                                  by_id={"share": SimpleNamespace(question="Require sharing?")})
        with patch("tools.licensing_cli._print_line") as display:
            _show_generation_update(session, {"suspended_answers": ["other"],
                                              "restored_answers": ["share"], "new_notifications": []})
        lines = [call.args[0] for call in display.call_args_list]
        self.assertIn("earlier answer to other", lines[0])
        self.assertIn("share [require]  Require sharing?", lines[1])
        self.assertIn("remove share", lines[2])

    def test_generation_notices_distinguish_uncertainty_from_selected_rules(self):
        from tools.licensing_cli import _generation_notice

        item = {"message": "Review the scope.", "claim": {"id": "rule-1", "revision": 2}}
        for qualification, label in (("selected-sces", "Selected SCES rule"),
                                     ("archive-observation", "Unverified archive observation"),
                                     ("synthetic", "Test fixture")):
            self.assertEqual(_generation_notice(dict(item, qualification=qualification)),
                             label + " [rule-1@2]: Review the scope.")
        warning = _generation_notice({"qualification": "procedural-uncertainty",
                                      "message": "Check the jurisdiction."})
        self.assertIn("consider legal review", warning)
        self.assertNotIn("SCES", warning)

    def test_ready_preview_discloses_actual_terms_and_risks(self):
        from tools.licensing_cli import _preview_generation
        draft = {"status": "ready", "LICENSE": "Grant\nAdditional condition",
                 "review.json": {"issues": [], "risks": [{"message": "Check scope"}],
                                 "unsupported_provisions": [], "clause_conflicts": []}}
        with patch("tools.licensing_cli._print_line") as display:
            _preview_generation(draft)
        self.assertEqual([c.args[0] for c in display.call_args_list][-3:],
                         ["Grant", "Additional condition", "Review: Check scope"])

    def test_preview_groups_only_shared_wording_decisions_and_keeps_claims(self):
        from copy import deepcopy
        from tools.licensing_cli import _preview_generation

        def notice(clause, digest="a", qualification="selected-sces", message="Rights uncertain."):
            return {"id": "wording-risk:" + clause, "kind": "risk",
                    "qualification": qualification, "message": message,
                    "decision_sha256": digest * 64, "text_sha256": clause[0] * 64,
                    "claim": {"id": "claim-" + clause, "revision": 2}}

        risks = [notice("copy"), notice("edit"), notice("files", digest="b"),
                 notice("demo", qualification="synthetic"),
                 notice("author", message="Separate limitation."),
                 {"qualification": "procedural-uncertainty", "message": "Check scope."}]
        draft = {"status": "ready", "LICENSE": "Terms",
                 "review.json": {"issues": [], "risks": risks,
                                 "unsupported_provisions": [], "clause_conflicts": []}}
        original = deepcopy(draft)
        with patch("tools.licensing_cli._print_line") as display:
            _preview_generation(draft)
        lines = [c.args[0] for c in display.call_args_list]
        self.assertEqual(draft, original)
        self.assertEqual(sum("Rights uncertain." in line for line in lines), 3)
        self.assertEqual(lines[-10:], [
            "Uncertain effect, consider legal review: Check scope.",
            "Selected SCES wording risk decision [" + "a" * 64 + "]: Rights uncertain.",
            "  copy [claim-copy@2]", "  edit [claim-edit@2]",
            "Selected SCES wording risk decision [" + "b" * 64 + "]: Rights uncertain.",
            "  files [claim-files@2]",
            "Test fixture wording risk decision [" + "a" * 64 + "]: Rights uncertain.",
            "  demo [claim-demo@2]",
            "Selected SCES wording risk decision [" + "a" * 64 + "]: Separate limitation.",
            "  author [claim-author@2]"])

    def test_generate_rejects_competing_zip_destinations(self):
        import contextlib
        from io import StringIO

        for first, second in (("--output", "--archive"), ("--archive", "--output")):
            with self.subTest(first=first), contextlib.redirect_stderr(StringIO()) as error:
                with self.assertRaises(SystemExit) as status:
                    parser().parse_args(["generate", "--write", "--force", first,
                                         "license-index-package.zip", second, "other.zip"])
                self.assertEqual(status.exception.code, 2)
                self.assertIn("not allowed with argument", error.getvalue())

    def test_generate_force_preserves_files_used_as_inputs(self):
        with TemporaryDirectory() as directory:
            original = Path(directory) / "input.zip"
            original.write_bytes(b"[]")
            for option in ("--answers", "--resume", "--from-choose"):
                for destination in ("--archive", "--output"):
                    with self.subTest(option=option, destination=destination):
                        args = parser().parse_args(["generate", "--write", "--force", option,
                                                    str(original), destination, str(original)])
                        with patch("tools.licensing_cli.load_knowledge") as load:
                            with self.assertRaisesRegex(DataError, "separate from the " + option):
                                generate_command(SimpleNamespace(root=ROOT), args)
                            load.assert_not_called()
                        self.assertEqual(original.read_bytes(), b"[]")

    def test_generate_force_distinguishes_file_identity_from_equal_contents(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "answers.json"
            target = Path(directory) / "draft.zip"
            source.write_bytes(b"[]")
            target.write_bytes(source.read_bytes())
            args = parser().parse_args(["generate", "--write", "--force", "--answers",
                                        str(source), "--archive", str(target)])
            catalog = SimpleNamespace(root=ROOT)
            with patch("tools.licensing_cli.load_knowledge", return_value=(object(), {})), \
                    patch("tools.licensing_cli._generate_with_knowledge") as generate:
                generate_command(catalog, args)
                generate.assert_called_once()
                target.unlink()
                try:
                    target.hardlink_to(source)
                except OSError as error:
                    self.skipTest(f"hard links unavailable: {error}")
                with self.assertRaisesRegex(DataError, "separate from the --answers"):
                    generate_command(catalog, args)
                generate.assert_called_once()
                self.assertEqual(source.read_bytes(), b"[]")

    def test_generate_default_output_is_a_complete_package_archive(self):
        parsed = parser().parse_args(["generate"])
        self.assertEqual(parsed.output, Path("license-index-package.zip"))
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=[]), \
                patch("tools.generation_engine.GenerationSession.install_archive",
                      return_value={"output": str(parsed.output)}) as installer:
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=True, archive=None, output=parsed.output, force=False))
        installer.assert_called_once_with(parsed.output, force=False,
                                          source_root=ROOT, expected_package=result["package"])
        self.assertEqual(result["installation"]["output"], str(parsed.output))

    def test_qualified_cli_rejects_catalog_drift_after_validation(self):
        names = ("licensing/attributes/v1.json",
                 "licensing/attribute-bindings/v1.json", "licensing/clauses/v1.json")
        blobs = {name: character * 40 for name, character in zip(names, "abc")}
        frozen = {name: (ROOT / name).read_bytes() for name in names}
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name, payload in frozen.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            vocabulary = root / names[0]
            changed = json.loads(frozen[names[0]])
            changed["attributes"][0]["question"] = "Question from an unvalidated checkout"
            vocabulary.write_bytes(encode(changed))
            report = {"repository": "software-commons/license-index",
                      "synthetic": False, "outcome": "structure-and-recorded-review-qualified",
                      "release": REVISION, "source_commit": "d" * 40}
            with patch("tools.distribution._validate_registry", return_value=(report, [], datetime(2099, 1, 1, tzinfo=timezone.utc))), \
                    patch("tools.distribution._git_blobs", return_value=blobs), \
                    patch("tools.distribution._git",
                          side_effect=lambda _root, *_args: frozen[next(
                              name for name, oid in blobs.items() if oid == _args[-1])]):
                with self.assertRaisesRegex(DataError, "question vocabulary differs"):
                    load_knowledge(SimpleNamespace(root=root), policy=object())

    def test_qualified_question_vocabulary_must_match_frozen_source(self):
        names = ("licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
                 "licensing/clauses/v1.json")
        blobs = {name: character * 40 for name, character in zip(names, "abc")}
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in ("attributes/v1.json", "attribute-bindings/v1.json", "clauses/v1.json"):
                target = root / "licensing" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / "licensing" / name).read_bytes())
            vocabulary = root / "licensing/attributes/v1.json"
            frozen = {name: (root / name).read_bytes() for name in names}
            changed = json.loads(frozen[names[0]])
            changed["attributes"][0]["question"] = "A different practical question?"
            vocabulary.write_bytes(encode(changed))
            with patch("tools.distribution._git_blobs", return_value=blobs), \
                    patch("tools.distribution._git",
                          side_effect=lambda _root, *_args: frozen[next(
                              name for name, oid in blobs.items() if oid == _args[-1])]):
                with self.assertRaisesRegex(DataError, "question vocabulary differs"):
                    validate_licensing_inputs(SimpleNamespace(root=root),
                                              {"source_commit": "b" * 40}, [])

    def test_qualified_catalogs_cannot_drop_frozen_records(self):
        names = ("licensing/attributes/v1.json", "licensing/clauses/v1.json",
                 "licensing/attribute-bindings/v1.json")
        blobs = {name: character * 40 for name, character in zip(names, "abc")}
        for changed_name, label in ((names[1], "clause catalog"),
                                    (names[2], "attribute binding manifest")):
            with self.subTest(changed_name=changed_name), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                frozen = {}
                for name in names:
                    target = root / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((ROOT / name).read_bytes())
                    frozen[blobs[name]] = target.read_bytes()
                frozen[blobs[changed_name]] = b'{"previously-qualified-record":"removed"}\n'
                with patch("tools.distribution._git_blobs",
                           return_value=blobs), \
                        patch("tools.distribution._git",
                              side_effect=lambda _root, *_args: frozen[_args[-1]]):
                    with self.assertRaisesRegex(DataError, label + " differs"):
                        validate_licensing_inputs(SimpleNamespace(root=root),
                                                  {"source_commit": "d" * 40}, [])

    def test_archived_snapshot_rejects_invalid_candidate_and_wrong_subject(self):
        definition = AttributeDefinition(id="use_software", category="usage",
                                         question="May recipients use it?", complexity=1,
                                         options=("permit", "prohibit", "no_preference"))
        first = "00000000000040008000000000000000"
        second = "00000000000040008000000000000001"
        fact = AttributeFact(
            state="permit", claim={"kind": "claim", "id": "term", "revision": 1},
            statement="Synthetic archive observation", qualification="selected-sces",
            projection={"kind": "direct-tagged-claim",
                        "source_predicate": "permission"})
        snapshot = KnowledgeSnapshot("synthetic-archive-test", (definition,), (
            LicenseCandidate(first, "First", "1", ("Synthetic-1.0",),
                             {"use_software": (fact,)}),
            LicenseCandidate(second, "Second", "1", (), {}),
        ), "selected-sces", "a" * 40)
        raw = snapshot.to_dict()
        from tools.qualification import _binding_specs
        entities = [{"id": first, "name": "First", "kind": "license", "state": "active",
                     "candidate_ids": [first], "identity_scope": {"edition": "1"},
                     "aliases": [{"name": "First Alias", "scope": {"edition": "1"},
                                 "claim": {"kind": "claim", "id": "first-alias", "revision": 1}}],
                     "relations": [{"type": "related-to", "target": {"id": second},
                                    "scope": {"edition": "1"},
                                    "claim": {"kind": "claim", "id": "first-related",
                                              "revision": 1}}],
                     "identity_claim": {"kind": "claim", "id": "first-identity", "revision": 1},
                     "crosswalks": [{"claim": {"kind": "claim", "id": "first-spdx", "revision": 1},
                                     "origin": "spdx", "revision": "b" * 40,
                                     "key": "Synthetic-1.0"}]},
                    {"id": second, "name": "Second", "kind": "license", "state": "active",
                     "candidate_ids": [second], "identity_scope": {"edition": "1"},
                     "aliases": [], "crosswalks": [],
                     "relations": [], "identity_claim": {
                         "kind": "claim", "id": "second-identity", "revision": 1}}]
        bound = [{"claim": {**ref, "subject": "e-" + entity["id"],
                             "predicate": predicate, "value": value, "scope": scope,
                             "polarity": "affirmative"}}
                 for entity in entities for ref, predicate, value, scope in _binding_specs(entity)]
        selected = [*bound, {"claim": {"kind": "claim", "id": "term", "revision": 1,
                                       "subject": "e-" + first}}]

        def complete_claim(row):
            row.setdefault("dependencies", [])
            claim = row["claim"]
            claim.setdefault("predicate", "permission")
            claim.setdefault("statement", "Synthetic selected claim.")
            claim.setdefault("value", "synthetic")
            claim.setdefault("category", "normative")
            claim.setdefault("modality", "permitted")
            claim.setdefault("polarity", "affirmative")
            claim.setdefault("scope", {"edition": "1"})
            claim.setdefault("conditions", [])
            claim.setdefault("limitations", [])
            claim.setdefault("risks", [])
            claim.setdefault("corroboration_required", False)
            claim.setdefault("revalidation", {
                "due": "2027-12-13T00:00:00Z", "triggers": ["Source change"]})

        for row in selected:
            complete_claim(row)
        original = json.dumps(raw)
        self.assertEqual(_checked_archived_projection(raw, selected, entities).qualification,
                         "archive-observation")
        self.assertEqual(json.dumps(raw), original, "archive loading must preserve the supplied evidence")
        for ident in ("first-identity", "first-spdx"):
            changed = json.loads(json.dumps(selected))
            next(row for row in changed if row["claim"]["id"] == ident)["claim"][
                "polarity"] = "documented-absence"
            with self.subTest(ident=ident), self.assertRaisesRegex(
                    DataError, "entity binding differs"):
                _checked_archived_projection(raw, changed, entities)
        malformed_owner = json.loads(json.dumps(selected))
        owner_edge = {
            "kind": "dependency", "id": "alias-owner", "revision": 1,
            "claim": {"kind": "claim", "id": "first-alias", "revision": True},
            "basis": {"kind": "source", "id": "synthetic-source", "revision": 1},
            "relation": "support",
            "citation": {"locator": "source text", "modality": "permitted"}}
        next(row for row in malformed_owner if row["claim"]["id"] == "first-alias")[
            "dependencies"].append(owner_edge)
        with self.assertRaisesRegex(DataError, "exact owner"):
            _checked_archived_projection(raw, malformed_owner, entities)
        duplicate_edges = json.loads(json.dumps(selected))
        for claim_id in ("first-alias", "first-related"):
            edge = {
                "kind": "dependency", "id": "same-identity", "revision": 1,
                "claim": {"kind": "claim", "id": claim_id, "revision": 1},
                "basis": {"kind": "source", "id": "synthetic-source", "revision": 1},
                "relation": "support",
                "citation": {"locator": "source text", "modality": "permitted"}}
            next(row for row in duplicate_edges if row["claim"]["id"] == claim_id)[
                "dependencies"].append(edge)
        with self.assertRaisesRegex(DataError, "duplicate-id"):
            _checked_archived_projection(raw, duplicate_edges, entities)
        two_revisions = json.loads(json.dumps(selected))
        second_revision = json.loads(json.dumps(next(
            row for row in two_revisions if row["claim"]["id"] == "first-alias")))
        second_revision["claim"]["revision"] = 2
        second_revision["dependencies"] = []
        two_revisions.append(second_revision)
        with self.assertRaisesRegex(DataError, "release-duplicate-claim"):
            _checked_archived_projection(raw, two_revisions, entities)
        missing_dependencies = json.loads(json.dumps(selected))
        next(row for row in missing_dependencies if row["claim"]["id"] == "first-alias")[
            "dependencies"] = []
        # An omitted field differs from an explicitly selected empty graph.
        next(row for row in missing_dependencies if row["claim"]["id"] == "first-alias").pop(
            "dependencies")
        with self.assertRaisesRegex(DataError, "exact claim and dependencies"):
            _checked_archived_projection(raw, missing_dependencies, entities)
        missing_statement = json.loads(json.dumps(selected))
        next(row for row in missing_statement if row["claim"]["id"] == "first-alias")[
            "claim"].pop("statement")
        with self.assertRaisesRegex(DataError, "pinned SCES claim contract"):
            _checked_archived_projection(raw, missing_statement, entities)
        cyclic = json.loads(json.dumps(selected))
        next(row for row in cyclic if row["claim"]["id"] == "first-alias")[
            "dependencies"] = [{"kind": "dependency", "id": "alias-cycle",
                              "revision": 1,
                              "claim": {"kind": "claim", "id": "first-alias",
                                           "revision": 1},
                              "basis": {"kind": "claim", "id": "first-alias",
                                        "revision": 1}, "relation": "premise"}]
        with self.assertRaisesRegex(DataError, "provenance-cycle"):
            _checked_archived_projection(raw, cyclic, entities)
        missing_citation = json.loads(json.dumps(selected))
        term = next(row for row in missing_citation if row["claim"]["id"] == "term")
        term["dependencies"] = [{
            "kind": "dependency", "id": "term-source", "revision": 1,
            "claim": {"kind": "claim", "id": "term", "revision": 1},
            "basis": {"kind": "source", "id": "synthetic-source", "revision": 1},
            "relation": "support"}]
        with self.assertRaisesRegex(DataError, "requires a structured citation"):
            _checked_archived_projection(raw, missing_citation, entities)
        term["dependencies"][0]["citation"] = {
            "locator": "source text", "modality": "permitted"}
        with self.assertRaisesRegex(DataError, "sources differ"):
            _checked_archived_projection(raw, missing_citation, entities)
        source_copy = json.loads(json.dumps(raw))
        source_copy["candidates"][0]["facts"]["use_software"][0]["sources"] = [
            {**term["dependencies"][0], "owner_claim": term["dependencies"][0]["claim"]}]
        self.assertEqual(_checked_archived_projection(source_copy, missing_citation, entities)
                         .qualification, "archive-observation")
        for field, value in (("id", "invalid id"), ("revision", 2147483648)):
            malformed_basis = json.loads(json.dumps(missing_citation))
            next(row for row in malformed_basis if row["claim"]["id"] == "term")[
                "dependencies"][0]["basis"][field] = value
            matched_snapshot = json.loads(json.dumps(source_copy))
            matched_snapshot["candidates"][0]["facts"]["use_software"][0][
                "sources"][0]["basis"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(
                    DataError, "invalid basis reference"):
                _checked_archived_projection(matched_snapshot, malformed_basis, entities)
        missing_premise = json.loads(json.dumps(missing_citation))
        premise_edge = {
            "kind": "dependency", "id": "term-premise", "revision": 1,
            "claim": {"kind": "claim", "id": "term", "revision": 1},
            "basis": {"kind": "claim", "id": "absent-premise", "revision": 1},
            "relation": "premise"}
        next(row for row in missing_premise if row["claim"]["id"] == "term")[
            "dependencies"].append(premise_edge)
        missing_premise_snapshot = json.loads(json.dumps(source_copy))
        missing_premise_snapshot["candidates"][0]["facts"]["use_software"][0][
            "sources"].append({**premise_edge, "owner_claim": premise_edge["claim"]})
        self.assertEqual(
            _checked_archived_projection(missing_premise_snapshot, missing_premise,
                                         entities).qualification,
            "archive-observation")
        malformed = json.loads(json.dumps(missing_citation))
        next(row for row in malformed if row["claim"]["id"] == "term")[
            "dependencies"][0]["citation"].pop("modality")
        with self.assertRaisesRegex(DataError, "requires a structured citation"):
            _checked_archived_projection(source_copy, malformed, entities)
        malformed = json.loads(json.dumps(missing_citation))
        next(row for row in malformed if row["claim"]["id"] == "term")[
            "dependencies"][0]["citation"] = {"locator": "source text", "modality": []}
        with self.assertRaisesRegex(DataError, "requires a structured citation"):
            _checked_archived_projection(source_copy, malformed, entities)
        skipped = json.loads(json.dumps(selected))
        skipped.append({"claim": {
            "kind": "claim", "id": "wrong-owner-skipped-term", "revision": 1,
            "subject": "e-" + first, "predicate": "permission",
            "category": "normative", "polarity": "affirmative",
            "modality": "permitted", "scope": {"edition": "another-edition"},
            "value": "legacy wording", "statement": "Synthetic unmatched term.",
            "conditions": [], "limitations": []}, "dependencies": [{
                "kind": "dependency", "id": "wrong-owner-source", "revision": 1,
                "claim": {"kind": "claim", "id": "first-identity", "revision": 1},
                "relation": "support",
                "basis": {"kind": "source", "id": "synthetic-source", "revision": 1}}]})
        complete_claim(skipped[-1])
        with self.assertRaisesRegex(DataError, "archived selected dependency lacks its exact owner"):
            _checked_archived_projection(raw, skipped, entities)
        # The second license has no facts or outgoing relations. It must still
        # survive the offline archive because its identity claim is selected.
        truncated = json.loads(json.dumps(raw))
        truncated["candidates"] = truncated["candidates"][:1]
        truncated_entities = json.loads(json.dumps(entities))[:1]
        truncated_entities[0]["relations"] = []
        truncated_selected = [row for row in selected
                              if row["claim"]["id"] != "first-related"]
        with self.assertRaisesRegex(DataError, "selected entity binding missing"):
            _checked_archived_projection(truncated, truncated_selected,
                                         truncated_entities)
        missing_provenance = json.loads(json.dumps(entities))
        missing_provenance[0]["candidate_ids"] = []
        with self.assertRaisesRegex(DataError, "canonical provenance requires"):
            _checked_archived_projection(raw, selected, missing_provenance)
        invalid = json.loads(json.dumps(raw))
        invalid["candidates"][0]["name"] = None
        with self.assertRaisesRegex(DataError, "name must be string"):
            _checked_archived_projection(invalid, selected, entities)
        misattributed = [*bound, {"claim": {"kind": "claim", "id": "term", "revision": 1,
                                           "subject": "e-" + second}}]
        complete_claim(misattributed[-1])
        with self.assertRaisesRegex(DataError, "subject differs from candidate"):
            _checked_archived_projection(raw, misattributed, entities)
        forged_name = json.loads(json.dumps(raw))
        forged_entities = json.loads(json.dumps(entities))
        forged_name["candidates"][0]["name"] = "Forged"
        forged_entities[0]["name"] = "Forged"
        with self.assertRaisesRegex(DataError, "entity binding differs"):
            _checked_archived_projection(forged_name, selected, forged_entities)
        omitted_spdx = json.loads(json.dumps(raw))
        omitted_entities = json.loads(json.dumps(entities))
        omitted_spdx["candidates"][0]["identifiers"] = []
        omitted_entities[0]["crosswalks"] = []
        with self.assertRaisesRegex(DataError, "selected entity binding missing"):
            _checked_archived_projection(omitted_spdx, selected, omitted_entities)
        omitted_relation = json.loads(json.dumps(entities))
        omitted_relation[0]["relations"] = []
        with self.assertRaisesRegex(DataError, "selected relationship missing"):
            _checked_archived_projection(raw, selected, omitted_relation)
        forged_spdx = json.loads(json.dumps(raw))
        forged_entities = json.loads(json.dumps(entities))
        forged_spdx["candidates"][0]["identifiers"] = ["Forged-1.0"]
        forged_entities[0]["crosswalks"][0]["key"] = "Forged-1.0"
        with self.assertRaisesRegex(DataError, "entity binding differs"):
            _checked_archived_projection(forged_spdx, selected, forged_entities)
        forged_entities = json.loads(json.dumps(entities))
        forged_entities[0]["aliases"][0]["name"] = "Forged Alias"
        with self.assertRaisesRegex(DataError, "entity binding differs"):
            _checked_archived_projection(raw, selected, forged_entities)
        forged_entities = json.loads(json.dumps(entities))
        forged_entities[0]["relations"][0]["target"] = {"id": "9" * 32}
        with self.assertRaisesRegex(DataError, "unresolved or self-referential"):
            _checked_archived_projection(raw, selected, forged_entities)
        # Even a matching forged relation claim cannot point outside the
        # archived qualified entity population.
        forged_claims = json.loads(json.dumps(selected))
        relation = next(spec for spec in _binding_specs(forged_entities[0])
                        if spec[0]["id"] == "first-related")
        for item in forged_claims:
            if item["claim"]["id"] == "first-related":
                item["claim"]["value"] = relation[2]
        with self.assertRaisesRegex(DataError, "unresolved or self-referential"):
            _checked_archived_projection(raw, forged_claims, forged_entities)

    def test_rehashed_offline_projection_cannot_claim_selected_sces(self):
        # A modified projected permission can have a self-consistent sibling manifest.
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        fact = AttributeFact(
            state="prohibit", claim={"kind": "claim", "id": "archived-source", "revision": 1},
            statement="Altered archive observation", qualification="selected-sces",
            scope={"licensing-attribute": "use_software"},
            projection={"kind": "direct-tagged-claim",
                        "schema": "software-commons/license-attribute-v1",
                        "source_predicate": "restriction"})
        snapshot = KnowledgeSnapshot(
            REVISION, definitions, (LicenseCandidate(
                id="00000000000040008000000000000000", name="Archive candidate",
                edition="1", identifiers=(), facts={"use_software": (fact,)}),),
            "selected-sces", "a" * 40)
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            licensing = root / "licensing"
            licensing.mkdir()
            for name in ("attributes/v1.json", "attribute-bindings/v1.json", "clauses/v1.json"):
                target = licensing / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / "licensing" / name).read_bytes())
            payload = encode(snapshot.to_dict())
            claims = encode([{"claim": {
                "kind": "claim", "id": "archived-source", "revision": 1,
                "subject": "e-00000000000040008000000000000000",
                "predicate": "restriction", "category": "normative",
                "polarity": "affirmative", "modality": "prohibited",
                "scope": {"licensing-attribute": "use_software"},
                "conditions": [], "limitations": [], "risks": [],
                "corroboration_required": False,
                "revalidation": {"due": "2027-12-13T00:00:00Z",
                                 "triggers": ["Source change"]},
                "statement": "Altered archive observation",
                "value": '{"schema":"software-commons/license-attribute-v1","state":"prohibit"}'},
                "dependencies": []}])
            from tools.qualification import _binding_specs
            entity = {
                "id": "00000000000040008000000000000000",
                "name": "Archive candidate", "kind": "license", "state": "active",
                "candidate_ids": ["00000000000040008000000000000000"],
                "identity_scope": {"edition": "1"}, "aliases": [], "crosswalks": [],
                "relations": [], "identity_claim": {
                    "kind": "claim", "id": "archive-identity", "revision": 1}}
            ref, predicate, value, scope = next(_binding_specs(entity))
            claims = encode([*json.loads(claims), {"claim": {
                **ref, "subject": "e-" + entity["id"],
                "predicate": predicate, "value": value, "scope": scope,
                "polarity": "affirmative", "category": "documented",
                "modality": "descriptive", "statement": "Synthetic identity.",
                "conditions": [], "limitations": [], "risks": [],
                "corroboration_required": False,
                "revalidation": {"due": "2027-12-13T00:00:00Z",
                                 "triggers": ["Source change"]}}, "dependencies": []}])
            entities = encode([entity])
            (licensing / "qualified-snapshot-v1.json").write_bytes(payload)
            (licensing / "selected-claims-v1.json").write_bytes(claims)
            (licensing / "qualified-entities-v1.json").write_bytes(entities)
            manifest = {
                "schema_version": "1.0.0", "status": "checked-development-projection",
                "release": REVISION, "source_commit": "a" * 40,
                "sha256": sha256(payload).hexdigest(),
                "selected_claims_sha256": sha256(claims).hexdigest(),
                "definitions_sha256": sha256((licensing / "attributes/v1.json").read_bytes()).hexdigest(),
                "bindings_sha256": sha256((licensing / "attribute-bindings/v1.json").read_bytes()).hexdigest(),
                "qualified_entities_sha256": sha256(entities).hexdigest(),
                "clauses_sha256": sha256((licensing / "clauses/v1.json").read_bytes()).hexdigest(),
            }
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(encode(manifest))
            loaded, provenance = load_knowledge(SimpleNamespace(root=root), policy=None)
            # A recomputed manifest cannot qualify a new catalog member whose
            # exact claim is missing from the archived selected inventory.
            from tools.clause_records import clause_records_digest
            clause_path = licensing / "clauses/v1.json"
            record_name = ("licensing/clauses/equivalences/"
                           + "00000000000040008000000000000000--" + "a" * 64 + ".json")
            record_path = root / record_name
            record_path.parent.mkdir(parents=True)
            record_bytes = encode({
                "spec_sha256": "a" * 64,
                "entity_id": "00000000000040008000000000000000",
                "identifier": "Synthetic-1.0",
                "text_route": {"identifier": "Synthetic-1.0", "sha256": "b" * 64},
                "qualification": {"kind": "claim", "id": "missing-equivalence",
                                  "revision": 1},
            })
            record_path.write_bytes(record_bytes)
            forged_digest = clause_records_digest(
                clause_path.read_bytes(), {record_name: record_bytes})
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode({**manifest, "clauses_sha256": forged_digest}))
            with self.assertRaisesRegex(DataError, "not in the validated selection"):
                load_knowledge(SimpleNamespace(root=root), policy=None)
            record_path.unlink()
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(encode(manifest))
            # Even a rehashed sibling manifest cannot turn an offline
            # observation into an explicitly synthetic test session.
            mixed = json.loads(payload)
            mixed["question_vocabulary_qualification"] = "synthetic"
            mixed_payload = encode(mixed)
            (licensing / "qualified-snapshot-v1.json").write_bytes(mixed_payload)
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode({**manifest, "sha256": sha256(mixed_payload).hexdigest()}))
            with self.assertRaisesRegex(DataError, "cannot claim synthetic"):
                load_knowledge(SimpleNamespace(root=root), policy=None)
            self.assertEqual(KnowledgeSnapshot.from_dict(
                mixed, verified_manifest=True
            ).question_vocabulary_qualification, "unverified")
            (licensing / "qualified-snapshot-v1.json").write_bytes(payload)
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode(manifest))
            source_name = "research/sources/offline.json"
            coverage_name = "registry/coverage/snapshots/offline.json"
            for name in (source_name, coverage_name):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"{}")
            offline_catalog = SimpleNamespace(root=root, candidates={}, packaged={}, profiles={})
            coverage = {"schema_version": "3.0.0", "source_manifest": source_name,
                        "snapshot": coverage_name}
            with patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                    patch("tools.distribution.discovery_export", return_value={}), \
                    patch("tools.distribution.BUNDLE_SUPPORT", {
                        "licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
                        "licensing/clauses/v1.json"}):
                rebuilt = root / "rebuilt.zip"
                bundle(offline_catalog, rebuilt)
            # A recomputed sibling manifest cannot hide a schema-invalid fact
            # or a snapshot whose cited claim is absent from the claim file.
            original_manifest = (licensing / "qualified-snapshot-manifest-v1.json").read_bytes()
            for missing_field in ("qualification",):
                malformed = json.loads(payload)
                del malformed["candidates"][0]["facts"]["use_software"][0][missing_field]
                altered_payload = encode(malformed)
                (licensing / "qualified-snapshot-v1.json").write_bytes(altered_payload)
                (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                    encode({**manifest, "sha256": sha256(altered_payload).hexdigest()}))
                with patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                     patch("tools.distribution.discovery_export", return_value={}), \
                     patch("tools.distribution.BUNDLE_SUPPORT", {
                         "licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
                         "licensing/clauses/v1.json"}):
                    with patch("tools.licensing_cli._declared_attribute_bindings") as bind, \
                            self.assertRaisesRegex(DataError, "lacks qualification"):
                        bundle(offline_catalog, root / "invalid-schema.zip")
                    bind.assert_not_called()
            # Rehashing an altered state cannot hide disagreement with the
            # archived selected term claim, even in observation-only mode.
            changed_state = json.loads(payload)
            changed_state["candidates"][0]["facts"]["use_software"][0]["state"] = "permit"
            changed_payload = encode(changed_state)
            (licensing / "qualified-snapshot-v1.json").write_bytes(changed_payload)
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode({**manifest, "sha256": sha256(changed_payload).hexdigest()}))
            with self.assertRaisesRegex(DataError, "projected facts differ"):
                load_knowledge(SimpleNamespace(root=root), policy=None)
            # Valid labels and claim references cannot conceal changed evidence text.
            changed_limits = json.loads(payload)
            changed_limits["candidates"][0]["facts"]["use_software"][0]["limitations"] = [
                "Substituted scope restriction."]
            changed_payload = encode(changed_limits)
            (licensing / "qualified-snapshot-v1.json").write_bytes(changed_payload)
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode({**manifest, "sha256": sha256(changed_payload).hexdigest()}))
            with self.assertRaisesRegex(DataError, "projected facts differ"):
                load_knowledge(SimpleNamespace(root=root), policy=None)
            (licensing / "qualified-snapshot-v1.json").write_bytes(payload)
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(original_manifest)
            (licensing / "qualified-snapshot-v1.json").write_bytes(payload)
            (licensing / "selected-claims-v1.json").write_bytes(b"[]")
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode({**manifest, "selected_claims_sha256": sha256(b"[]").hexdigest()}))
            with patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                 patch("tools.distribution.discovery_export", return_value={}), \
                 patch("tools.distribution.BUNDLE_SUPPORT", {
                     "licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
                     "licensing/clauses/v1.json"}):
                with self.assertRaisesRegex(DataError, "selected claim"):
                    bundle(offline_catalog, root / "missing-claim.zip")
            (licensing / "selected-claims-v1.json").write_bytes(claims)
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(original_manifest)
            duplicate_snapshot = payload.replace(
                b'  "source_commit":',
                b'  "source_commit": "wrong",\n  "source_commit":', 1)
            duplicate_claims = claims.replace(
                b'      "id":',
                b'      "id": "wrong",\n      "id":', 1)
            duplicate_entities = b'[{"id":"wrong","id":"also-wrong"}]'
            duplicate_manifest = original_manifest.replace(
                b'"release":', b'"release":"wrong","release":', 1)
            for filename, poisoned, digest_key in (
                    ("qualified-snapshot-v1.json", duplicate_snapshot, "sha256"),
                    ("selected-claims-v1.json", duplicate_claims, "selected_claims_sha256"),
                    ("qualified-entities-v1.json", duplicate_entities, "qualified_entities_sha256"),
                    ("qualified-snapshot-manifest-v1.json", duplicate_manifest, None)):
                with self.subTest(filename=filename):
                    target = licensing / filename
                    original = target.read_bytes()
                    self.assertNotEqual(poisoned, original)
                    target.write_bytes(poisoned)
                    if digest_key:
                        (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                            encode({**manifest, digest_key: sha256(poisoned).hexdigest()}))
                    with self.assertRaisesRegex(DataError, "duplicate JSON field"):
                        load_knowledge(SimpleNamespace(root=root), None)
                    target.write_bytes(original)
                    (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(original_manifest)
            with TemporaryDirectory() as rebuilt_directory, ZipFile(rebuilt) as archive:
                for name in ("licensing/qualified-snapshot-v1.json",
                             "licensing/selected-claims-v1.json",
                             "licensing/qualified-entities-v1.json",
                             "licensing/qualified-snapshot-manifest-v1.json"):
                    self.assertEqual(archive.read(name), (root / name).read_bytes())
                archive.extractall(rebuilt_directory)
                extracted = SimpleNamespace(root=Path(rebuilt_directory).resolve())
                # This reduced BUNDLE_SUPPORT fixture omits current coverage.
                with self.assertRaisesRegex(DataError, "missing or linked file"):
                    load_knowledge(extracted, policy=None)
                count = len(json.loads(claims))
                selection = {"selected_claims": count, "recorded_claim_revisions": count,
                             "status": "qualified-selection"}
                saved = {"assessment": {"catalog": {"accepted_entities": 1},
                                        "qualification": selection}}
                with patch("tools.distribution._current_snapshot", return_value=saved):
                    restored, _ = load_knowledge(extracted, policy=None)
                    selection["selected_claims"] -= 1
                    with self.assertRaisesRegex(DataError, "claim count"):
                        load_knowledge(extracted, policy=None)
                self.assertEqual(restored.qualification, "archive-observation")
            with patch("tools.licensing_cli._answer_actions", return_value=[]):
                generated, _ = generate_command(SimpleNamespace(root=root), Namespace(
                    policy=None, answers=Path("synthetic.json"), json=True,
                    write=False, archive=None))
            original_clauses = (licensing / "clauses/v1.json").read_bytes()
            altered_clauses = json.loads(original_clauses)
            altered_clauses["knowledge_revision"] = "different-release"
            (licensing / "clauses/v1.json").write_bytes(encode(altered_clauses))
            altered_manifest = {**manifest, "clauses_sha256": sha256(
                (licensing / "clauses/v1.json").read_bytes()).hexdigest()}
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode(altered_manifest))
            with self.assertRaisesRegex(DataError, "offline frozen catalog revision mismatch"):
                load_knowledge(SimpleNamespace(root=root), policy=None)
            (licensing / "clauses/v1.json").write_bytes(original_clauses)

            original_definitions = (licensing / "attributes/v1.json").read_bytes()
            altered_definitions = json.loads(original_definitions)
            altered_definitions["categories"].pop("commercial")
            (licensing / "attributes/v1.json").write_bytes(encode(altered_definitions))
            altered_manifest = {**manifest, "definitions_sha256": sha256(
                (licensing / "attributes/v1.json").read_bytes()).hexdigest()}
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode(altered_manifest))
            with self.assertRaisesRegex(DataError, "category questions must cover"):
                load_knowledge(SimpleNamespace(root=root), policy=None)
            (licensing / "attributes/v1.json").write_bytes(original_definitions)
            (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                encode(manifest))
            for omitted in ("qualified_entities_sha256", "clauses_sha256"):
                incomplete = {key: value for key, value in manifest.items() if key != omitted}
                (licensing / "qualified-snapshot-manifest-v1.json").write_bytes(
                    encode(incomplete))
                with self.assertRaisesRegex(DataError, "offline .* integrity"):
                    load_knowledge(SimpleNamespace(root=root), policy=None)
        self.assertEqual(loaded.qualification, "archive-observation")
        self.assertEqual(loaded.candidates[0].facts["use_software"][0].qualification,
                         "archive-observation")
        self.assertEqual(provenance["claims"], [])
        session = SelectionSession(loaded)
        session.answer("use_software", "prohibit", strength="mandatory")
        result = session.result()
        self.assertEqual(result["status"], "unverified_archive")
        self.assertIsNone(result["recommended"])
        self.assertEqual(generated["package"]["provenance.json"]["qualification"],
                         "archive-observation")

    def test_legacy_selected_release_marks_unfrozen_question_vocabulary_in_json(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": REVISION, "source_commit": "a" * 40},
            "entities": [], "claims": []}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, definitions,
            question_vocabulary_qualification="unqualified-working-tree")
        provenance = {**TEST_GENERATION_PROVENANCE, "entities": [],
                      "legacy_question_vocabulary": True}
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, provenance)), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    {"question_id": "category:usage", "decision": "specify"},
                    {"question_id": "use_software", "decision": "permit"}]):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=Path("pinned-policy"), answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertEqual(result["knowledge_qualification"], "selected-sces")
        self.assertIn("unqualified-question-vocabulary", result["catalog_status"])
        self.assertEqual(result["package"]["provenance.json"]["qualification"],
                         "selected-sces")
        self.assertEqual(result["package"]["provenance.json"]
                         ["question_vocabulary_qualification"],
                         "unqualified-working-tree")
        self.assertIsNone(result["package"]["LICENSE"])

    def test_successor_generation_binds_catalog_and_selection_separately(self):
        from tools.generation_engine import GenerationError
        from tools.distribution import _generation_package_from_frozen_catalog

        header = {"schema_version": "1.0.0", "knowledge_revision": "prior",
                  "clauses": [], "rules": [], "equivalences": []}
        frozen = {"licensing/attributes/v1.json": TEST_GENERATION_PROVENANCE["definitions_bytes"],
                  "licensing/clauses/v1.json": encode(header),
                  "licensing/attribute-bindings/v1.json": encode({
                      "schema_version": "1.0.0", "knowledge_revision": "prior", "bindings": []})}
        report = {"repository": "software-commons/license-index", "synthetic": False,
                  "outcome": "structure-and-recorded-review-qualified",
                  "release": "successor", "source_commit": "a" * 40}
        export = {"release": report, "entities": [], "claims": []}
        with (patch("tools.distribution._validate_registry", return_value=(report, [], datetime(2099, 1, 1, tzinfo=timezone.utc))),
              patch("tools.distribution.qualified_export", return_value=export),
              patch("tools.distribution.licensing_catalog_bytes", return_value=frozen)):
            snapshot, source = load_knowledge(SimpleNamespace(root=ROOT), Path("policy"))
        library = ClauseLibrary(json.loads(source["clauses_bytes"]),
                                selected_claims=[], eligible_entities=[])
        for package in (GenerationSession(snapshot, library).package(),
                        _generation_package_from_frozen_catalog(export, report, [], frozen)):
            self.assertEqual(package["provenance.json"]["knowledge_revision"], "successor")
            self.assertEqual(package["provenance.json"]["catalog_revision"], "prior")
            self.assertIsNone(package["LICENSE"])
        for changed in ({"release": "prior"}, {"source_commit": "b" * 40}):
            with self.subTest(changed=changed), self.assertRaisesRegex(DataError, "frozen release"):
                _generation_package_from_frozen_catalog(export, {**report, **changed}, [], frozen)
        for wrong in ("successor", "unrelated"):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(GenerationError, "revisions differ"):
                GenerationSession(snapshot, ClauseLibrary(
                    dict(header, knowledge_revision=wrong), selected_claims=[], eligible_entities=[]))

    def test_frozen_catalogs_validate_across_two_active_release_ids(self):
        catalog_bytes = {
            name: (ROOT / name).read_bytes()
            for name in ("licensing/attributes/v1.json",
                         "licensing/attribute-bindings/v1.json",
                         "licensing/clauses/v1.json")}
        catalog = SimpleNamespace(root=ROOT)
        for release in ("0.2.73", "0.2.74"):
            with self.subTest(release=release):
                report = {
                    "repository": "software-commons/license-index",
                    "synthetic": False,
                    "outcome": "structure-and-recorded-review-qualified",
                    "release": release, "source_commit": "a" * 40}
                export = {"release": report, "entities": [], "claims": []}
                with patch("tools.distribution.qualified_export",
                           return_value=export), \
                     patch("tools.distribution._validate_registry",
                           return_value=(report, [], datetime(2099, 1, 1, tzinfo=timezone.utc))), \
                     patch("tools.distribution.licensing_catalog_bytes",
                           return_value=catalog_bytes):
                    counts = validate_licensing_inputs(
                        catalog, report, [], catalog_bytes=catalog_bytes)
                    projected = licensing_projection_artifacts(
                        catalog, report, [], catalog_bytes=catalog_bytes)
                    snapshot, _ = load_knowledge(catalog, Path("pinned-policy"))
                self.assertEqual(
                    counts["attributes"],
                    len(load_definitions(catalog_bytes["licensing/attributes/v1.json"])))
                self.assertEqual(snapshot.revision, release)
                self.assertEqual(
                    json.loads(projected["licensing/qualified-snapshot-v1.json"])
                    ["revision"], release)
                self.assertEqual(
                    json.loads(projected["licensing/qualified-snapshot-manifest-v1.json"])
                    ["release"], release)
                self.assertEqual(
                    catalog_bytes["licensing/clauses/v1.json"],
                    (ROOT / "licensing/clauses/v1.json").read_bytes())

    def test_pre_catalog_release_python_api_preserves_legacy_question_provenance(self):
        release = "0.2.71"
        report = {"repository": "software-commons/license-index",
                  "synthetic": False,
                  "outcome": "structure-and-recorded-review-qualified",
                  "release": release, "source_commit": "a" * 40}
        header = {"schema_version": "1.0.0", "knowledge_revision": release,
                  "clauses": [], "rules": [], "equivalences": []}
        source_bytes = {
            "licensing/attributes/v1.json": (ROOT / "licensing/attributes/v1.json").read_bytes(),
            "licensing/attribute-bindings/v1.json": encode({
                "schema_version": "1.0.0", "knowledge_revision": release,
                "bindings": []}),
            "licensing/clauses/v1.json": encode(header),
        }
        export = {"release": report, "entities": [], "claims": []}
        with patch("tools.distribution._validate_registry", return_value=(report, [], datetime(2099, 1, 1, tzinfo=timezone.utc))), \
             patch("tools.distribution.licensing_catalog_bytes", return_value=None), \
             patch("tools.distribution.legacy_licensing_inputs", return_value=source_bytes), \
             patch("tools.distribution.qualified_export", return_value=export):
            snapshot, _ = load_knowledge(SimpleNamespace(root=ROOT),
                                         policy=Path("pinned-policy"))
        self.assertEqual(snapshot.qualification, "selected-sces")
        self.assertEqual(snapshot.question_vocabulary_qualification,
                         "unqualified-working-tree")
        library = ClauseLibrary(header, selected_claims=[], eligible_entities=[])
        api = GenerationSession.from_snapshot(snapshot, library)
        with self.assertRaisesRegex(DataError, "qualification differs from snapshot"):
            GenerationSession(snapshot, library,
                              question_vocabulary_qualification="selected-sces")
        self.assertEqual(api.package()["provenance.json"]
                         ["question_vocabulary_qualification"],
                         "unqualified-working-tree")

    def test_question_menu_rejects_oversize_numeric_input(self):
        question = {"options": ["permit", "prohibit"]}
        self.assertEqual(_option_choice(question, "01"), "permit")
        for invalid in ("9" * 5000, "²", "٣"):
            with self.subTest(invalid=invalid[:8]):
                with self.assertRaisesRegex(DataError, "choose one of"):
                    _option_choice(question, invalid)

    def test_scope_menu_rejects_unicode_and_oversize_digits(self):
        self.assertEqual(_scope_choice("1", 2), 1)
        self.assertEqual(_scope_choice("0", 2, allow_zero=True), 0)
        self.assertEqual(_scope_choice("00", 2, allow_zero=True), 0)
        for invalid in ("¹", "²", "١", "１２", "9" * 5000, "3"):
            with self.subTest(invalid=invalid[:8]):
                with self.assertRaisesRegex(DataError, "choose .* scope"):
                    _scope_choice(invalid, 2, allow_zero=True)

    def test_frozen_catalog_is_not_selected_question_evidence(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        export = {"release": {
            "repository": "software-commons/license-index", "synthetic": False,
            "outcome": "structure-and-recorded-review-qualified",
            "release": REVISION, "source_commit": "a" * 40},
            "entities": [], "claims": []}
        snapshot = KnowledgeSnapshot._from_pinned_export(
            export, definitions,
            question_vocabulary_qualification="frozen-source-unselected")
        self.assertEqual(snapshot.question_vocabulary_qualification,
                         "frozen-source-unselected")
        self.assertEqual(KnowledgeSnapshot.from_dict(
            snapshot.to_dict(), verified_manifest=True
        ).question_vocabulary_qualification, "unverified")
        self.assertEqual(KnowledgeSnapshot(REVISION, definitions, (),
                                           "selected-sces", "a" * 40
                                           ).question_vocabulary_qualification, "unverified")

    def test_policy_cli_marks_frozen_but_unselected_question_vocabulary(self):
        report = {"repository": "software-commons/license-index",
                  "synthetic": False,
                  "outcome": "structure-and-recorded-review-qualified",
                  "release": REVISION, "source_commit": "a" * 40}
        source_bytes = {
            "licensing/attributes/v1.json": (ROOT / "licensing/attributes/v1.json").read_bytes(),
            "licensing/attribute-bindings/v1.json": encode({
                "schema_version": "1.0.0", "knowledge_revision": REVISION,
                "bindings": []}),
            "licensing/clauses/v1.json": encode({
                "schema_version": "1.0.0", "knowledge_revision": REVISION,
                "clauses": [], "rules": [], "equivalences": []}),
        }
        catalog = SimpleNamespace(root=ROOT)
        policy = Path("pinned-policy")
        with (patch("tools.distribution.qualified_session", return_value=(report, [], datetime(2099, 1, 1, tzinfo=timezone.utc))) as check,
              patch("tools.distribution._validate_discovery", return_value=({}, {})) as discovery,
              patch("tools.distribution.licensing_catalog_bytes", return_value=source_bytes) as inputs,
              patch("tools.distribution.qualified_export", return_value={
                  "release": report, "entities": [], "claims": []}) as export,
              patch.object(KnowledgeSnapshot, "_from_pinned_export",
                           wraps=KnowledgeSnapshot._from_pinned_export) as project):
            snapshot, provenance = load_knowledge(catalog, policy=policy)
            check.assert_called_once_with(catalog, policy, base=None)
            discovery.assert_called_once_with(catalog, [], base=None, policy=policy, rights_reader=None)
            inputs.assert_called_once_with(catalog, report)
            export.assert_called_once_with(catalog, report, [])
            project.assert_called_once()
            self.assertIs(snapshot.definitions[0], project.call_args.args[1][0])
            inputs.side_effect = DataError("changed frozen input")
            with self.assertRaisesRegex(DataError, "changed frozen input"):
                load_knowledge(catalog, policy=policy)
            self.assertEqual(check.call_count, 2)
            self.assertEqual(discovery.call_count, 2)
            project.assert_called_once()
        self.assertEqual(snapshot._selected_deadline, datetime(2099, 1, 1, tzinfo=timezone.utc))
        snapshot._restrict_live_deadline(datetime(2100, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(snapshot._selected_deadline.year, 2099)
        self.assertFalse(provenance["legacy_question_vocabulary"])
        self.assertEqual(snapshot.qualification, "selected-sces")
        self.assertEqual(snapshot.question_vocabulary_qualification,
                         "frozen-source-unselected")
        self.assertEqual(SelectionSession(snapshot).result()
                         ["question_vocabulary_qualification"],
                         "frozen-source-unselected")
        with self.assertRaisesRegex(DataError, "revalidation deadline"):
            snapshot._restrict_live_deadline(datetime(2000, 1, 1, tzinfo=timezone.utc))

    def test_offline_populated_catalog_allows_unqualified_specification_preview(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot(REVISION, definitions, (), "archive-observation", "a" * 40)
        populated = {"schema_version": "1.0.0", "knowledge_revision": REVISION,
                     "clauses": [{"unusable_without_policy": True}],
                     "rules": [], "equivalences": []}
        provenance = {**TEST_GENERATION_PROVENANCE, "clauses_bytes": encode(populated)}
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, provenance)), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    {"question_id": "category:usage", "decision": "specify"},
                    {"question_id": "use_software", "decision": "permit"}]):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertIsNone(result["package"]["LICENSE"])
        self.assertEqual(result["package"]["license.json"]["decisions"][0]
                         ["decision"], "permit")
        self.assertEqual(result["package"]["provenance.json"]["qualification"],
                         "archive-observation")

    def test_offline_clause_and_entity_bytes_are_bound_to_manifest(self):
        catalog = json.dumps({"schema_version": "1.0.0", "knowledge_revision": REVISION,
                              "clauses": [], "rules": [], "equivalences": []}).encode()
        entities = json.dumps([{"id": "accepted-clause", "kind": "clause"}]).encode()
        manifest = {"clauses_sha256": sha256(catalog).hexdigest(),
                    "qualified_entities_sha256": sha256(entities).hexdigest()}
        self.assertEqual(_checked_offline_clause_provenance(manifest, catalog, entities),
                         json.loads(entities))
        with self.assertRaisesRegex(DataError, "catalog integrity"):
            _checked_offline_clause_provenance(manifest, catalog + b" ", entities)
        with self.assertRaisesRegex(DataError, "entity integrity"):
            _checked_offline_clause_provenance(manifest, catalog, entities + b" ")
        with self.assertRaisesRegex(DataError, "catalog integrity"):
            _checked_offline_clause_provenance({}, catalog)
        with self.assertRaisesRegex(DataError, "entity integrity"):
            _checked_offline_clause_provenance(
                {"clauses_sha256": sha256(catalog).hexdigest()}, catalog)
        with self.assertRaisesRegex(DataError, "catalog integrity"):
            _checked_offline_clause_provenance({}, b'{"clauses":[{}]}')

    def test_offline_clause_digest_binds_record_inventory_and_bytes(self):
        from tools.clause_records import clause_records_digest

        def clause(identifier):
            text = f"{identifier} text."
            return {"id": identifier, "version": "1.0.0", "order": 10,
                    "text": text, "text_sha256": sha256(text.encode()).hexdigest(),
                    "expresses": [], "requires": [], "excludes": [], "variables": [],
                    "qualifications": {}, "reuse_scope": "compose",
                    "source": {"kind": "test"},
                    "entity_id": "123456789abc4def8abc123456789abc",
                    "applicability": {}}

        header = (ROOT / "licensing/clauses/v1.json").read_bytes()
        path = "licensing/clauses/records/alpha.json"
        records = {path: encode(clause("alpha"))}
        entities = b"[]\n"
        manifest = {"clauses_sha256": clause_records_digest(header, records),
                    "qualified_entities_sha256": sha256(entities).hexdigest()}
        self.assertEqual(_checked_offline_clause_provenance(
            manifest, header, entities, records), [])
        changed = {path: encode({**clause("alpha"), "order": 11})}
        with self.assertRaisesRegex(DataError, "catalog integrity"):
            _checked_offline_clause_provenance(manifest, header, entities, changed)
        with self.assertRaisesRegex(DataError, "catalog integrity"):
            _checked_offline_clause_provenance(manifest, header, entities, {})

    def test_parser_exposes_both_engine_commands(self):
        self.assertEqual(parser().parse_args(["choose", "--json"]).command, "choose")
        self.assertEqual(parser().parse_args(["generate", "--json"]).command, "generate")

    def test_offline_clause_and_profile_identity_need_affirmative_claims(self):
        from tools.licensing_cli import _checked_archived_entities
        from tools.qualification import _binding_specs

        for kind, key_name in (("clause", "clause_key"),
                               ("composition-profile", "profile_key")):
            with self.subTest(kind=kind):
                identifier = "00000000000040008000000000000124"
                reference = {"kind": "claim", "id": f"{kind}-identity", "revision": 1}
                entity = {"id": identifier, "name": "Synthetic entry", "kind": kind,
                          "state": "active", key_name: "synthetic-entry", "candidate_ids": [],
                          "aliases": [], "crosswalks": [], "relations": [],
                          "identity_claim": reference}
                bound, predicate, value, scope = next(_binding_specs(entity))
                selected = {(bound["id"], bound["revision"]): {
                    **bound, "subject": "e-" + identifier, "predicate": predicate,
                    "value": value, "scope": scope, "polarity": "documented-absence"}}
                with self.assertRaisesRegex(DataError, "entity binding differs"):
                    _checked_archived_entities({"candidates": []}, [entity], selected)
                selected[(bound["id"], bound["revision"])]["polarity"] = "affirmative"
                _checked_archived_entities({"candidates": []}, [entity], selected)

    def test_archived_entity_without_optional_identity_scope_round_trips(self):
        from tools.licensing_cli import _checked_archived_entities
        from tools.qualification import _binding_specs

        identifier = "00000000000040008000000000000123"
        reference = {"kind": "claim", "id": "optional-scope-identity", "revision": 1}
        entity = {
            "id": identifier, "name": "Synthetic license", "kind": "license",
            "state": "active", "candidate_ids": [identifier], "aliases": [],
            "crosswalks": [], "relations": [], "identity_claim": reference,
        }
        bound, predicate, value, scope = next(_binding_specs(entity))
        selected = {(bound["id"], bound["revision"]): {
            **bound, "subject": "e-" + identifier, "predicate": predicate,
            "value": value, "scope": scope, "polarity": "affirmative",
        }}
        snapshot = {"candidates": [{
            "id": identifier, "name": "Synthetic license", "edition": "",
            "identifiers": [],
        }]}
        _checked_archived_entities(snapshot, [entity], selected)

    def test_pinned_condition_search_is_local_to_the_cli_and_never_selects_an_answer(self):
        definitions = tuple(AttributeDefinition(
            id=key, category="synthetic", question="Allow this?", complexity=1,
            options=("permit", "conditional", "no_preference")) for key in ("a", "b"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {
                attr: {"state": "conditional", "conditions": [key + attr]}
                for attr in ("a", "b")}} for key in ("first", "second")
        ])

        def run(*responses):
            with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
                  patch("tools.licensing_cli._read_line", side_effect=responses),
                  patch("tools.licensing_cli._print_line") as display):
                result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                    policy=None, answers=None, json=False))
                return result, [call.args[0] for call in display.call_args_list if call.args]

        answer = "preference conditional"
        pinned, lines = run(answer, "/pin second", "2", answer, "2", "done")
        manual, second_run = run(answer, "2", answer, "2", "done")
        self.assertEqual(pinned, manual)
        self.assertEqual(pinned["candidate_count"], 2)
        self.assertEqual(sum("Pinned menu search: second" in line for line in lines), 2)
        self.assertFalse(any("Pinned menu search:" in line for line in second_run))
        changed, _ = run(answer, "/pin second", "2", answer, "/all", "1", "done")
        self.assertEqual(changed, run(answer, "2", answer, "1", "done")[0])

    def test_large_scope_menu_uses_edition_search_and_stable_numbers(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": f"c{i}", "name": f"Edition {i}", "facts": {"use_software": {
                "state": "permit", "applicability": {"activity": f"run-{i:02}", "material": "code"}}}}
            for i in range(1, 14)])

        def choose(*responses):
            with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
                  patch("tools.licensing_cli._read_line", side_effect=("mandatory 1", *responses, "done")),
                  patch("tools.licensing_cli._print_line") as output):
                result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                    policy=None, answers=None, json=False))
                return result, [call.args[0] for call in output.call_args_list if call.args]

        pending, first = choose()
        self.assertEqual(pending["answers"][0]["context"], {})
        self.assertFalse(any("scope 13 " in line for line in first))
        matched, lines = choose("scope 13", "scope 13.1", "/find edition 13", "1", "scope 13")
        self.assertEqual(sum("Choose a displayed number" in line for line in lines), 3)
        self.assertTrue(any("Edition 13" in line for line in lines))
        self.assertEqual(matched["answers"][0]["context"], {"activity": "run-13", "material": "code"})
        paged, _ = choose("/find no-match", "/all", "/next", "/prev", "/next", "scope 13")
        self.assertEqual(paged, matched)
        unsure, _ = choose("/find no-match", "15", "code")
        self.assertEqual(unsure["answers"][0]["context"], {"material": "code"})

    def test_shared_scope_matches_individual_answers_and_rejects_stale_choices(self):
        from tools.selection_engine import SelectionSession
        definitions = tuple(AttributeDefinition(k, "sample", k, 1,
                            ("permit", "prohibit", "no_preference")) for k in ("use", "share", "copy"))
        scope = {"material": "source", "activity": "distribute"}
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": state, "name": state, "facts": {
                k: {"state": state, "applicability": scope if k != "copy" else dict(scope, activity="run")}
                for k in ("use", "share", "copy")}} for state in ("permit", "prohibit")])
        actions = [dict(attribute_id=k, state="permit", strength="mandatory" if k == "use" else "preference")
                   for k in ("use", "share", "copy")]
        with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
              patch("tools.licensing_cli._answer_actions", return_value=actions)):
            def choose(*flags):
                args = parser().parse_args(["choose", "--topics-first", *flags])
                return choose_command(SimpleNamespace(root=ROOT), args)[0]

            group, = choose("--json")["shared_scopes"]
            self.assertEqual(group["context"], scope)
            self.assertEqual([a["attribute_id"] for a in group["answers"]], ["use", "share"])
            with (patch("tools.licensing_cli._read_line", side_effect=["apply scope 0", "apply scope 1", "done"]),
                  patch("tools.licensing_cli._print_line") as printed):
                interactive = choose()
            self.assertTrue(any("No answers changed" in c.args[0] for c in printed.call_args_list if c.args))
            actions.append({"action": "apply_shared_scope", "group": group})
            applied = choose("--json")
            self.assertEqual(applied["answers"], interactive["answers"])
            actions.pop()
            actions.extend(dict(action="revise", attribute_id=k, state="permit", context=scope)
                           for k in ("use", "share"))
            self.assertEqual(choose("--json"), applied)
        session = SelectionSession(snapshot)
        for item in actions[:3]:
            session.answer(**item)
        for stale in (dict(group, context={"material": "source"}), dict(group, answers=group["answers"][:1])):
            before = session.checkpoint()
            with self.assertRaises(DataError):
                session.apply_shared_scope(stale)
            self.assertEqual(session.checkpoint(), before)
        session.revise("use", "permit", strength="preference")
        with self.assertRaises(DataError):
            session.apply_shared_scope(group)
        session.context_skips.add(("use", "activity"))
        self.assertFalse(session.shared_scopes())
        session.context_skips.clear()
        session.revise("use", "permit", context_actions={"material": ["binary"]})
        self.assertFalse(session.shared_scopes())

    def test_topics_first_json_offers_next_topic_without_skipping_pending_scope(self):
        definitions = tuple(AttributeDefinition(k, "sample", k, 1,
                            ("permit", "prohibit", "no_preference")) for k in ("use", "share"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": state, "name": state, "facts": {
                "use": {"state": state, "applicability": {"activity": "run"}}, "share": state}}
            for state in ("permit", "prohibit")])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[{"attribute_id": "use", "state": "permit"}]):
            def choose(*flags):
                args = parser().parse_args(["choose", "--json", *flags])
                return choose_command(SimpleNamespace(root=ROOT), args)[0]

            immediate = choose()
            deferred = choose("--topics-first")
            self.assertEqual(immediate.pop("next_question")["kind"], "applicability")
            self.assertEqual(deferred.pop("next_question")["id"], "share")
            self.assertEqual(immediate, deferred)

    def test_choose_scope_number_needs_an_explicit_unambiguous_choice(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"use_software": {
                "state": "permit", "applicability": {"activity": activity, "material": material}}}}
            for key, activity, material in (("a", "copy", "source"), ("b", "copy", "binary"),
                                             ("c", "run", "binary"))
        ])

        def choose(*responses):
            with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
                  patch("tools.licensing_cli._read_line", side_effect=responses),
                  patch("tools.licensing_cli._print_line") as output):
                result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                    policy=None, answers=None, json=False))
                return result, [call.args[0] for call in output.call_args_list if call.args]

        pending, lines = choose("permit", "y", "done")
        deferred, messages = choose("permit", "y", "defer scope", "done")
        self.assertEqual(deferred, pending)
        self.assertFalse(deferred["complete"])
        self.assertTrue(any("Scope details remain unresolved" in line for line in messages))
        resumed, _ = choose("permit", "y", "defer scope", "review scope", "copy", "source", "done")
        direct, _ = choose("permit", "y", "copy", "source", "done")
        self.assertEqual(resumed, direct)
        immediate, _ = choose("permit", "y", "defer scope", "copy", "source", "done")
        shortcut, _ = choose("permit", "y", "defer scope", "scope 1.2", "done")
        self.assertEqual(immediate, direct)
        self.assertEqual(shortcut, direct)
        self.assertTrue(any("skip scope" in line and "activity, material" in line for line in lines))
        grouped, _ = choose("mandatory permit", "skip scope", "done")
        checklist, shown = choose("mandatory permit", "defer scope", "unsure listed", "done")
        self.assertTrue(any("mandatory permit" in line and "activity, material" in line for line in shown))
        self.assertEqual(checklist, grouped)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})):
            args = parser().parse_args(["choose", "--topics-first", "--json"])
            actions = [{"attribute_id": "use_software", "strength": "mandatory", "state": "permit"}]
            with patch("tools.licensing_cli._answer_actions", return_value=actions):
                preview, _ = choose_command(SimpleNamespace(root=ROOT), args)
                self.assertFalse(preview["complete"])
                actions.append({"action": "leave_scope_uncertain", "groups": preview["scope_checklist"]})
                actual, _ = choose_command(SimpleNamespace(root=ROOT), args)
                self.assertEqual(actual, grouped)
                actions[-1]["groups"] = []
                with self.assertRaisesRegex(DataError, "checklist"):
                    choose_command(SimpleNamespace(root=ROOT), args)
        individual, _ = choose("mandatory permit", ":unsure", ":unsure", "done")
        self.assertEqual(grouped, individual)
        self.assertEqual(len(grouped["applicability_skips"]), 2)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    {"attribute_id": "use_software", "state": "permit", "strength": "mandatory"},
                    {"action": "skip_scope", "attribute_id": "use_software",
                     "dimensions": pending["next_question"]["skippable_dimensions"]}]):
            replay, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
            self.assertEqual(replay, grouped)
        self.assertEqual(pending["answers"][0]["context"], {})
        self.assertEqual(pending["next_question"]["scope_choices"],
                         {"run": {"activity": "run", "material": "binary"}})
        self.assertEqual(pending["next_question"]["scope_alternatives"],
                         {"copy": [{"activity": "copy", "material": "binary"},
                                   {"activity": "copy", "material": "source"}]})
        for number, material in enumerate(("binary", "source"), 1):
            label = f"scope 1.{number}"
            self.assertTrue(any(label in line and material in line for line in lines))
            exact, _ = choose("mandatory permit", label, "done")
            by_detail, _ = choose("mandatory permit", "copy", material, "done")
            self.assertEqual(exact, by_detail)
            self.assertEqual(exact["answers"][0]["context"], {"activity": "copy", "material": material})
        self.assertTrue(any('scope 2  {"activity": "run", "material": "binary"}' in line for line in lines))
        combined, _ = choose("permit", "y", "scope 2", "done")
        with patch("tools.licensing_cli._confirm_scoped_conflict", return_value=None) as confirm:
            inline, _ = choose("mandatory 1", "scope 2", "done")
            confirm.assert_called_once_with(snapshot, "use_software", "permit", context={}, defer=ANY)
        self.assertEqual(inline, combined)
        with self.assertRaisesRegex(DataError, "omit the strength"):
            choose("mandatory no_preference")
        with self.assertRaises(DataError):
            choose("mandatory permit", "mandatory run")
        separate, _ = choose("permit", "y", "run", "binary", "done")
        self.assertEqual(combined, separate)
        self.assertEqual(combined["answers"][0]["strength"], "mandatory")
        for invalid in ("scope 1", "scope 42", "scope run", "scope 1.0", "scope 1.3", "scope 2.1"):
            with self.assertRaisesRegex(DataError, "displayed scope"):
                choose("permit", "y", invalid)

    def test_scoped_condition_shortcut_matches_separate_answers(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"use_software": {
                "state": "conditional", "conditions": ["retain notice"],
                "applicability": {"activity": activity, "material": material}}}}
            for key, activity, material in (("a", "copy", "source"), ("b", "run", "binary"))
        ])

        def choose(*responses):
            with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
                  patch("tools.licensing_cli._read_line", side_effect=responses),
                  patch("tools.licensing_cli._print_line")):
                result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                    policy=None, answers=None, json=False))
                return result

        combined = choose("conditional", "scope 1.2", "n", "done")
        revised = choose("permit", "n", "revise use_software conditional", "scope 1.2", "done")
        self.assertEqual(revised["answers"], combined["answers"])
        self.assertEqual(revised["recommended"], combined["recommended"])
        keep = choose("conditional", "scope 1.2", "n", "revise use_software conditional", "", "done")
        self.assertEqual(keep["answers"], combined["answers"])
        self.assertEqual(choose("preference conditional", "scope 1.2", "done"), combined)
        separate = choose("conditional", "1", "n", "run", "binary", "done")
        self.assertEqual(combined["answers"], separate["answers"])
        self.assertEqual(combined["answers"][0]["context"], {"activity": "run", "material": "binary"})
        self.assertEqual(combined["recommended"], separate["recommended"])
        self.assertIsNone(combined["next_question"])
        pending = choose("conditional", "1", "n", "done")
        self.assertEqual(pending["answers"][0]["context"], {})
        self.assertEqual(pending["next_question"]["kind"], "applicability")
        with self.assertRaisesRegex(DataError, "displayed scope"):
            choose("conditional", "scope 1.3")

        from tools.licensing_cli import _read_condition_decision
        current = SelectionSession(snapshot)
        current.answer("use_software", "permit", context_actions={"activity": ["copy"]})
        before = current.to_dict()
        lines = []
        with patch("tools.licensing_cli._print_line", side_effect=lines.append), \
                patch("tools.licensing_cli._read_line", return_value="1"):
            terms, scope = _read_condition_decision(current, "use_software")
        self.assertEqual(terms, ("retain notice",))
        self.assertEqual(scope, {})
        self.assertIn("Revise the context separately", "\n".join(lines))
        self.assertNotIn("scope 1.1", "\n".join(lines))
        self.assertEqual(current.to_dict(), before)

    def test_choose_replays_answers_and_reports_evidence_tiers(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},
            {"id": "b", "name": "Synthetic B", "facts": {"use_software": "prohibit"}},
        ))
        action = {"attribute_id": "use_software", "state": "permit", "strength": "mandatory"}
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    action, {"action": "revise", "attribute_id": "use_software",
                             "state": "permit"}]):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["recommended"]["id"], "a")
        self.assertEqual(result["answers"][0]["strength"], "mandatory")
        self.assertIn("1 excluded", human)
        self.assertNotIn("No further question can distinguish", human)

    def test_compare_exact_profiles_preserves_distinct_routes_and_missing_evidence(self):
        def scoped(state, activity):
            return {"state": state, "applicability": {"activity": activity},
                    "statement": "Terms\x1b[H for " + activity}
        definitions = tuple(AttributeDefinition(
            id=k, category="synthetic", question=f"Allow {k}?", complexity=1,
            options=("permit", "prohibit", "conditional", "no_preference"))
            for k in ("routes", "ordinary", "conditions", "unknown", "empty", "same", "name", "terms"))
        source = scoped("permit", "source")
        binary = scoped("prohibit", "binary")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (
            {"id": "a", "name": "First", "edition": "1", "facts": {
                "routes": [source, binary], "ordinary": "unresolved",
                "conditions": {"state": "conditional", "conditions": ["credit"]},
                "unknown": "not_addressed", "same": [source, binary],
                "name": {"state": "permit", "conditions": ["Only First applies"]},
                "terms": {"state": "permit", "statement": "Limited use"}}},
            {"id": "b", "name": "Second", "edition": "2", "facts": {
                "routes": [scoped("permit", "binary"), scoped("prohibit", "source")],
                "ordinary": "permit",
                "conditions": {"state": "conditional", "conditions": ["notice"]},
                "same": [binary, source],
                "name": {"state": "permit", "conditions": ["Only Second applies"]},
                "terms": {"state": "permit", "statement": "Use is allowed"}}},
        ))
        def run(*options):
            args = parser().parse_args(["choose", *options])
            with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})):
                return choose_command(SimpleNamespace(root=ROOT), args)
        pair = ("--profile", "a", "--against", "b")
        data, overview = run(*pair)
        self.assertEqual([row["comparison"] for row in data["rows"]], [
            "different_scopes", "different_states", "different_conditions",
            "evidence_gap", "both_missing", "same_recorded_pattern",
            "candidate_name_only_in_wording", "different_statements_or_limits"])
        self.assertIn("no fact", overview)
        self.assertIn("--attribute", overview)
        self.assertEqual(data["right"]["edition"], "2")
        self.assertEqual(data["rows"][3]["left"]["facts"][0]["state"], "not_addressed")
        self.assertEqual(data["rows"][3]["right"]["facts"], [])
        selected, details = run(*pair, "--attribute", "routes")
        self.assertEqual(selected["rows"], data["rows"][:1])
        self.assertIn("Terms\\u001b[H for binary", details)
        self.assertNotIn("\x1b", details)
        self.assertIn("source", details)
        self.assertIn("Condition: credit", run(*pair, "--attribute", "conditions")[1])
        self.assertEqual(run(*pair, "--json"), (data, None))
        single = ("--profile", "a", "--attribute")
        detail, human = run(*single, "routes")
        self.assertEqual(detail["cell"], run("--profile", "a")[0]["cells"][0])
        self.assertEqual(run(*single, "routes", "--json"), (detail, None))
        self.assertIn("Terms\\u001b[H for binary", human)
        self.assertNotIn("\x1b", human)
        self.assertIn("Condition: credit", run(*single, "conditions")[1])
        self.assertIn("No recorded finding", run("--profile", "b", "--attribute", "unknown")[1])
        self.assertIn("not_addressed", run(*single, "unknown")[1])
        for options in (("--against", "b"), ("--profile", "a", "--attribute", "absent"),
                        (*pair, "--answers", "unused.json"), (*pair, "--attribute", "absent"),
                        ("--profile", "a", "--against", "a"), ("--profile", "a", "--against", "z")):
            with self.subTest(options=options), self.assertRaises(DataError):
                run(*options)

        archive_ids = ("00000000000040008000000000000000", "00000000000040008000000000000001")
        snapshot = KnowledgeSnapshot(
            REVISION, definitions, tuple(LicenseCandidate(key, name, "1", (), {})
                                         for key, name in zip(archive_ids, ("First", "Second"))),
            "archive-observation", "a" * 40)
        archived, human = run("--profile", archive_ids[0], "--against", archive_ids[1])
        self.assertIn("Unverified archive observations", human)
        self.assertEqual(archived["knowledge_qualification"], "archive-observation")

    def test_assess_and_ask_use_normal_activation_and_mandatory_confirmation(self):
        parent = AttributeDefinition("binary", "sample", "Allow binaries?", 1,
                                     ("permit", "prohibit", "no_preference"))
        child = AttributeDefinition("source", "sample", "Require source?", 2,
                                    ("require", "explicit_absence", "no_preference"),
                                    activate_when={"binary": ("permit",)})
        snapshot = KnowledgeSnapshot.from_fixture((parent, child), [
            {"id": key, "name": key, "facts": {"binary": state, "source": "require"}}
            for key, state in (("one", "permit"), ("two", "prohibit"))
        ])
        args = parser().parse_args(["choose"])
        with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
              patch("tools.licensing_cli._read_line", side_effect=[
                  "ask source", "preference permit", "assess one", "ask binary",
                  "ask source", "candidates", "", "mandatory require", "done"]),
              patch("tools.licensing_cli._confirm_scoped_conflict", return_value=None) as confirm,
              patch("tools.licensing_cli._print_line") as display):
            result, _ = choose_command(SimpleNamespace(root=ROOT), args)
        confirm.assert_called_once_with(snapshot, "source", "require", context={}, defer=ANY)
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual([r["attribute_id"] for r in result["answers"]], ["binary", "source"])
        shown = "\n".join(call.args[0] for call in display.call_args_list if call.args)
        self.assertIn("question is not active: source", shown)
        self.assertIn("use revise for an existing answer: binary", shown)
        self.assertIn("Open question after binary", shown)

    def test_tie_previews_use_actual_menu_numbers_and_predict_each_answer(self):
        definitions = tuple(AttributeDefinition(k, "sample", "Allow " + k + "?", 1,
                            ("permit", "conditional", "prohibit", "no_preference"))
                            for k in ("skip", "use", "copy"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": key, "name": key, "facts": {
                "use": {"state": "permit", "conditions": ["Keep notice"]},
                "copy": {"state": "permit", "conditions": [term], "applicability": {"activity": "copy"}}}}
            for key, term in (("a", "Include notice"), ("b", "Credit author"))])
        session = SelectionSession(snapshot)
        session.answer("skip", "no_preference")
        session.answer("use", "permit")
        session.answer("copy", "permit", strength="mandatory")
        result = session.result()
        diagnosis = result["tie_diagnosis"]
        previews = diagnosis["conditional_previews"]
        self.assertEqual([p["side"] for p in previews], ["left", "right"])
        for preview in previews:
            identifier = diagnosis[preview["side"]]
            self.assertEqual(preview["number"], 2)
            self.assertIn(f"consider {identifier} 2", _format_selection(result))
            proposal = session.assess_candidate(identifier)["conditional_revisions"][1]
            self.assertEqual(proposal["action"], preview["action"])
            trial = SelectionSession.from_saved(snapshot, result)
            action = proposal["action"]
            trial.revise("copy", "conditional", context=action["context"], conditions=action["conditions"])
            for side in ("left", "right"):
                actual = trial.assess_candidate(diagnosis[side])["candidate"]["evaluations"]["copy"]
                self.assertEqual(preview["evaluations"][side]["outcome"], actual["outcome"])
        self.assertEqual(session.result(), result)

    def test_remaining_terms_keep_user_conditions_and_do_not_assume_joint_support(self):
        definition = AttributeDefinition("use", "sample", "Use?", 1, ("permit", "conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"use": {"state": "permit", "conditions": terms}}}
            for key, terms in (("a", ["Study only", "Notice"]), ("b", ["Notice"]))])
        session = SelectionSession(snapshot)
        session.answer("use", "conditional", strength="mandatory", conditions=["Study only"])
        before = session.checkpoint()
        args = parser().parse_args(["choose", "--resume", "saved.json", "--consider", "remaining", "terms", "--json"])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._licensing_json", return_value=before):
            report, human = choose_command(SimpleNamespace(root=ROOT), args)
        self.assertIsNone(human)
        self.assertFalse(report["combined_effect_checked"])
        self.assertEqual(report["remaining_count"], 2)
        item, = report["individual_options"]
        self.assertEqual(item["candidate_id"], "a")
        self.assertEqual(item["would_clear"], {})
        self.assertEqual(session.checkpoint(), before)

    def test_leader_terms_find_only_complete_unambiguous_revision_menus(self):
        from tools.licensing_cli import _consider_revision
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("permit", "conditional", "no_preference")) for k in ("use", "copy"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "a", "name": "A", "facts": {
                key: {"state": "permit", "conditions": ["Notice for " + key]} for key in ("use", "copy")}},
            {"id": "b", "name": "B", "facts": {}}])
        session = SelectionSession(snapshot)
        self.assertFalse(session.leading_term_options()["individual_options"])
        session.answer("use", "permit", strength="mandatory")
        session.answer("copy", "permit", strength="preference")
        before = session.checkpoint()
        with patch("tools.licensing_cli._read_line", side_effect=AssertionError("unexpected confirmation")), \
                patch("tools.licensing_cli._print_line") as output:
            self.assertIsNone(_consider_revision(session, "consider leaders terms"))
            self.assertIn("consider a 1,2", str(output.call_args_list))
        args = parser().parse_args(["choose", "--resume", "saved.json", "--consider", "leaders", "terms", "--json"])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._licensing_json", return_value=before):
            report, human = choose_command(SimpleNamespace(root=ROOT), args)
        self.assertIsNone(human)
        self.assertEqual(report, session.leading_term_options())
        self.assertFalse(report["combined_effect_checked"])
        item, = report["individual_options"]
        self.assertEqual(item["numbers"], [1, 2])
        self.assertEqual(item["candidate_id"], "a")
        menu = session.assess_candidate("a")["conditional_revisions"]
        for invalid in (menu[:1], menu + menu[:1], menu[:1] * 2):
            with patch.object(session, "_revision_menu", return_value=invalid):
                self.assertFalse(session.leading_term_options()["individual_options"])
        self.assertEqual(before, session.checkpoint())

    def test_combined_preview_explains_remaining_gaps_for_this_edition_only(self):
        from tools.licensing_cli import _combined_preview
        keys = ("use", "copy", "modify", "sell", "host")
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("permit", "conditional", "no_preference")) for k in keys)
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "a", "name": "A", "facts": {
                "use": {"state": "permit", "conditions": ["Use notice"]},
                "copy": {"state": "permit", "conditions": ["Copy notice"]},
                "modify": {"state": "unresolved", "statement": "Only partial coverage."}}},
            {"id": "b", "name": "B", "facts": {"modify": "permit"}}])
        session = SelectionSession(snapshot)
        for key in keys:
            session.answer(key, "no_preference" if key == "host" else "permit",
                           strength="preference" if key == "sell" else "mandatory")
        before = session.checkpoint()
        report, lines = _combined_preview(session, "a", "1,2")
        single = session.preview_conditional_action(report["proposals"][0]["action"], candidate_id="a")
        self.assertIn("modify", single["projected_gaps"])
        self.assertEqual(single["projected_gaps"]["sell"], report["projected_gaps"]["sell"])
        gaps = report["projected_gaps"]
        self.assertEqual(set(gaps), {"modify", "sell"})
        self.assertEqual(gaps["sell"]["strength"], "preference")
        self.assertEqual(gaps["sell"]["evidence"], [])
        self.assertEqual(gaps["modify"]["evidence"][0]["state"], "unresolved")
        self.assertIn("No evidence for this attribute.", " ".join(lines))
        self.assertIn("Only partial coverage.", " ".join(lines))
        self.assertEqual(session.checkpoint(), before)

    def test_combined_consider_is_read_only_and_preserves_individual_strengths(self):
        from tools.licensing_cli import _consider_revision
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("permit", "conditional", "no_preference")) for k in ("use", "copy"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "a", "name": "A", "facts": {
                key: {"state": "permit", "conditions": ["Notice for " + key]} for key in ("use", "copy")}},
            {"id": "b", "name": "B", "facts": {}}])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        session.answer("copy", "permit", strength="preference")
        before = session.checkpoint()
        with patch("tools.licensing_cli._read_line", side_effect=AssertionError("unexpected confirmation")), \
                patch("tools.licensing_cli._print_line") as output:
            self.assertIsNone(_consider_revision(session, "consider a 2,1"))
            self.assertIn("Current answer: permit", str(output.call_args_list))
            self.assertIn("Proposed: Notice for copy", str(output.call_args_list))
            self.assertIn("original requirements", str(output.call_args_list))
            self.assertIn("Your answers are unchanged", str(output.call_args_list))
            self.assertIn("support for every revised answer: 1", str(output.call_args_list))
            for bad in ("1,1", "add-1,2", "1,", "1,3", "0,1"):
                with self.assertRaises(DataError):
                    _consider_revision(session, "consider a " + bad)
        args = parser().parse_args(["choose", "--resume", "saved.json", "--consider", "a", "1,2", "--json"])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._licensing_json", return_value=before):
            report, human = choose_command(SimpleNamespace(root=ROOT), args)
        self.assertIsNone(human)
        self.assertEqual(report, session.preview_conditional_revisions("a", [2, 1]))
        self.assertEqual(report["joint_outcomes"], {"supported": 1, "conflict": 0, "open": 1})
        self.assertEqual(report["projected_tier"], "demonstrated")
        self.assertEqual(report["projected_result"]["status"], "supported_with_uncertainty")
        self.assertEqual(report["projected_result"]["demonstrated_leaders"], [{"candidate_id": "a", "name": "A"}])
        self.assertIn("A [a] would lead on supported matches", str(output.call_args_list))
        self.assertIsNone(report["projected_result"]["recommended_id"])
        self.assertEqual([p["action"]["strength"] for p in report["proposals"]], ["mandatory", "preference"])
        self.assertEqual(before, session.checkpoint())
        for choices in (["", ""], ["y", ""], ["", "y"], ["y", "y"]):
            branch = SelectionSession.from_checkpoint(snapshot, before)
            with patch("tools.licensing_cli._read_line", side_effect=choices) as prompts, \
                    patch("tools.licensing_cli._print_line"):
                _consider_revision(branch, "consider a 2,1 individually")
            self.assertEqual(prompts.call_count, 2)
            restored = SelectionSession.from_checkpoint(snapshot, branch.checkpoint())
            for choice, key in zip(choices, ("use", "copy"), strict=True):
                self.assertEqual(restored.answers[key].strength, session.answers[key].strength)
                if choice:
                    self.assertEqual(restored.answers[key].conditions, ("Notice for " + key,))
                else:
                    self.assertEqual(restored.answers[key], session.answers[key])
        # A changed claim at the same menu position must never be substituted.
        original_assess = session.assess_candidate
        def changed_assessment(identifier):
            view = original_assess(identifier)
            if session.answers["use"].state == "conditional":
                view["conditional_revisions"][0]["claim"] = {"id": "changed", "revision": 2}
            return view
        branch = SelectionSession.from_checkpoint(snapshot, before)
        with patch.object(session, "assess_candidate", side_effect=changed_assessment), \
                patch("tools.licensing_cli._read_line", side_effect=["y"]), \
                patch("tools.licensing_cli._print_line") as output:
            _consider_revision(session, "consider a 1,2 individually")
            self.assertIn("no longer unique or available", str(output.call_args_list))
            self.assertEqual(session.answers["copy"].state, "permit")
        session = branch
        with patch("tools.licensing_cli._read_line", side_effect=["y", EOFError]), \
                patch("tools.licensing_cli._print_line"):
            with self.assertRaises(EOFError):
                _consider_revision(session, "consider a 1,2 individually")
        self.assertEqual(session.answers["use"].state, "conditional")
        self.assertEqual(session.answers["copy"].state, "permit")

    def test_tied_pair_links_complete_revision_menus_only_in_unfocused_view(self):
        from tools.licensing_cli import _compare_remaining, _pair_summary
        definitions = tuple(AttributeDefinition(k, "sample", k + "?", 1,
                            ("permit", "conditional", "no_preference")) for k in ("use", "copy", "other"))
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": name, "name": name, "facts": {
                key: {"state": "permit", "conditions": [name + " terms for " + key]}
                for key in ("use", "copy")}} for name in ("a", "b")])
        session = SelectionSession(snapshot)
        for key in ("use", "copy", "other"):
            session.answer(key, "permit")
        before = session.checkpoint()
        pair = _compare_remaining(session, ["tied"])
        diagnosis = pair["tie_diagnosis"]
        self.assertEqual(diagnosis, session.result()["tie_diagnosis"])
        self.assertEqual(len(diagnosis["combined_previews"]), 2)
        for group in diagnosis["combined_previews"]:
            identifier = diagnosis[group["side"]]
            self.assertIn(f"consider {identifier} 1,2", _pair_summary(pair))
            self.assertEqual(group["other_open_answers"], ["other"])
            report = session.preview_conditional_revisions(identifier, group["numbers"])
            self.assertEqual(report["joint_outcomes"], {"supported": 1, "open": 1, "conflict": 0})
            self.assertIsNone(report["projected_result"]["recommended_id"])
        focused = _compare_remaining(session, ["a", "b"], attribute="use")
        self.assertNotIn("combined_previews", focused["tie_diagnosis"])
        self.assertEqual(before, session.checkpoint())

    def test_preview_identifies_new_exclusions_when_scope_becomes_known(self):
        definition = AttributeDefinition("use", "sample", "Allow use?", 1,
                                         ("permit", "conditional", "prohibit", "no_preference"))
        scope = {"activity": "copy"}
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": "a", "name": "A", "facts": {"use": {
                "state": "permit", "conditions": ["with notice"], "applicability": scope}}},
            {"id": "b", "name": "B", "facts": {"use": {
                "state": "prohibit", "applicability": scope}}}])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        option, = session.assess_candidate("a")["conditional_revisions"]
        projection = session.preview_conditional_action(option["action"])["projected_result"]
        change, = projection["eligibility_changes"]
        self.assertEqual(change["candidate_id"], "b")
        self.assertEqual(change["change"], "newly_excluded")
        self.assertEqual(change["mandatory_conflicts"], [
            {"attribute_id": "use", "before": "conditional", "after": "conflict"}])
        self.assertEqual(session.remaining_ids(), {"a", "b"})

    def test_consider_requires_explicit_revision_and_preserves_strength(self):
        definition = AttributeDefinition("use", "sample", "Allow use?", 1,
                                         ("permit", "conditional", "prohibit", "no_preference"))
        grant = {"state": "permit", "conditions": ["with notice"], "applicability": {"activity": "copy"}}
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": "a", "name": "A", "facts": {"use": grant}},
            {"id": "b", "name": "B", "facts": {"use": [grant, dict(grant, state="prohibit")]}},
            {"id": "c", "name": "C", "facts": {"use": dict(grant, state="require")}},
            {"id": "d", "name": "D", "facts": {"use": dict(grant, state="prohibit")}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory")
        for key in ("b", "c", "d"):
            self.assertFalse(session.assess_candidate(key)["conditional_revisions"])
        proposal, = session.assess_candidate("a")["conditional_revisions"]
        session.revise("use", "prohibit")
        self.assertFalse(session.assess_candidate("a")["conditional_revisions"])
        session.revise("use", "permit", context={"activity": "run"})
        self.assertFalse(session.assess_candidate("a")["conditional_revisions"])

        def choose(*responses):
            with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                    patch("tools.licensing_cli._print_line") as output, \
                    patch("tools.licensing_cli._read_line", side_effect=responses):
                result, _ = choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose"]))
                return result, str(output.call_args_list)

        original, _ = choose("mandatory permit", "done")
        declined, text = choose("mandatory permit", "assess a", "consider a 1", "", "done")
        self.assertEqual(original, declined)
        self.assertIn("consider a 1", text)
        self.assertIn("across 4 remaining editions. Exact support 1", text)
        self.assertIn("4 editions would remain", text)
        self.assertIn("would not support a unique recommendation", text)
        self.assertIn("The others remain open", text)
        self.assertIn("with notice", text)
        self.assertIn("all editions", text)
        accepted, _ = choose("mandatory permit", "consider a 1", "yes", "done")
        saved = SelectionSession.from_saved(snapshot, original).checkpoint()
        def inspect(*options):
            args = parser().parse_args(["choose", "--resume", "saved.json", "--consider", "a", *options])
            with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                    patch("tools.licensing_cli._licensing_json", return_value=saved), \
                    patch("tools.licensing_cli._read_line", side_effect=AssertionError("unexpected prompt")):
                return choose_command(SimpleNamespace(root=ROOT), args)

        report, human = inspect("1")
        self.assertIn("4 editions would remain", human)
        self.assertEqual(inspect("1", "--json"), (report, None))
        self.assertEqual(report["proposal"], proposal)
        for key in ("status", "top_evidence_tie_count"):
            self.assertEqual(report["projected_result"][key], accepted[key])
        self.assertEqual(saved, SelectionSession.from_saved(snapshot, original).checkpoint())
        for options in (("0",), ("add-0",), ("1", "--save-session", "new.json"), ("1", "--compare", "a", "b")):
            with self.assertRaises(DataError):
                inspect(*options)
        restored = SelectionSession.from_saved(snapshot, accepted)
        self.assertEqual(restored.assess_candidate("a")["candidate"]["tier"], "demonstrated")
        for key in ("strength", "state", "conditions", "context"):
            self.assertEqual(accepted["answers"][0][key], proposal["action"][key])

    def test_assess_previews_only_missing_compatible_details_against_all_facts(self):
        definition = AttributeDefinition("use", "sample", "Allow use?", 1,
                                         ("permit", "prohibit", "no_preference"))
        grant = {"state": "permit", "applicability": {"material": "library", "activity": "copy"}}
        other = {"state": "prohibit", "applicability": {"material": "tool", "activity": "run"}}
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": "a", "name": "A", "facts": {"use": [grant, other]}},
            {"id": "b", "name": "B", "facts": {"use": [grant, dict(grant, state="prohibit")]}},
            {"id": "c", "name": "C", "facts": {"use": dict(grant, conditions=["with notice"])}},
            {"id": "d", "name": "D", "facts": {"use": dict(grant, state="prohibit")}},
            {"id": "e", "name": "E", "facts": {"use": dict(grant, state="unresolved")}},
        ])
        session = SelectionSession(snapshot)
        session.answer("use", "permit", strength="mandatory", context={"material": "library"})
        before = session.result()
        for identifier, outcome in (("a", "supported"), ("b", "unknown"),
                                    ("c", "conditional"), ("d", "conflict")):
            preview, = session.assess_candidate(identifier)["scope_previews"]
            option, = preview["options"]
            self.assertEqual(option["details"], {"activity": "copy"})
            self.assertEqual(option["outcome"], outcome)
            self.assertEqual(option["remaining_terms"],
                             [{"claim": None, "conditions": ["with notice"]}] if identifier == "c" else [])
        self.assertFalse(session.assess_candidate("e")["scope_previews"])
        self.assertEqual(session.result(), before)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=before["answers"]):
            _, human = choose_command(SimpleNamespace(root=ROOT), parser().parse_args(
                ["choose", "--answers", "choices.json", "--assess", "a"]))
        self.assertIn('{"activity": "copy"} -> supported', human)
        self.assertIn("context use DIMENSION VALUE", human)
        session.answer_applicability("use", "activity", "copy")
        self.assertFalse(session.assess_candidate("a")["scope_previews"])
        self.assertEqual(session.assess_candidate("d")["candidate"]["tier"], "excluded")

    def test_batch_reads_all_answer_files_once_before_validation(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"),
            [{"id": "one", "name": "One", "facts": {}}], revision=REVISION)
        for name, handler, label in (("choose", choose_command, "Choose interview"),
                                     ("generate", generate_command, "Generate draft")):
            with self.subTest(command=name), TemporaryDirectory() as directory:
                first, last = (Path(directory) / n for n in ("first", "last"))
                args = parser().parse_args([name, "--answers", str(first),
                                            "--also-answers", str(last), "--json"])
                first.write_bytes(b"[]")
                last.write_bytes(b"[")
                catalog = SimpleNamespace(root=ROOT)

                def validate(*args):
                    first.unlink()
                    last.unlink()
                    return snapshot, TEST_GENERATION_PROVENANCE

                with patch("tools.licensing_cli.load_knowledge", side_effect=validate) as load:
                    with self.assertRaisesRegex(DataError, label + " 2"):
                        handler(catalog, args)
                    load.assert_not_called()
                    last.write_bytes(b'{"answers":[]}')
                    result, _ = handler(catalog, args)
                    self.assertEqual(len(result["interviews" if name == "choose" else "drafts"]), 2)
                    load.assert_called_once()

    def test_choose_batch_shares_validation_but_not_decisions(self):
        definition = AttributeDefinition("copy", "sample", "Copies?", 1,
                                         ("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": "one", "name": "Example", "facts": {"copy": "permit"}},
            {"id": "two", "name": "Other", "facts": {"copy": "prohibit"}}])
        catalog = SimpleNamespace(root=ROOT)
        with TemporaryDirectory() as directory, patch("tools.licensing_cli.load_knowledge",
                                                        return_value=(snapshot, {})) as load:
            paths = [str(Path(directory) / str(i)) for i in range(3)]
            for path, state in zip(paths, ("permit", "prohibit", "no_preference"), strict=True):
                Path(path).write_bytes(encode([{"attribute_id": "copy", "state": state, "strength": "mandatory"}]))

            def run(*options):
                return choose_command(catalog, parser().parse_args(["choose", *options]))

            extra = ["--also-answers", paths[1], "--also-answers", paths[2]]
            for args in (["--json"], ["--answers", paths[0]], ["--answers", "-", "--json", "--also-answers", "-"],
                         ["--answers", paths[0], "--json", "--save-session", "out.json"],
                         ["--answers", paths[0], "--json", "--resume", paths[0]]):
                with self.assertRaises(DataError):
                    run(*args, *extra)
            load.assert_not_called()
            for flags in ([], ["--assess", "one", "--assess", "two"]):
                singles = [run("--json", "--answers", path, *flags)[0] for path in paths]
                load.reset_mock()
                result, human = run("--json", "--answers", paths[0], *extra, *flags)
                load.assert_called_once()
                self.assertIsNone(human)
                self.assertEqual(result["interviews"], singles)
                self.assertEqual([r["candidate_count"] for r in singles], [1, 1, 2])
            Path(paths[1]).write_bytes(b"[")
            with self.assertRaisesRegex(DataError, "Choose interview 2"):
                run("--json", "--answers", paths[0], *extra)

            from io import BytesIO
            from tools.index import main
            stdout, stderr = BytesIO(), BytesIO()
            with patch("tools.index.sys.stdout", SimpleNamespace(buffer=stdout)), \
                    patch("tools.index.sys.stderr", SimpleNamespace(buffer=stderr)):
                code = main(["choose", "--json", "--answers", paths[0], *extra])
            self.assertEqual(code, 1)
            self.assertEqual(stdout.getvalue(), b"")
            self.assertIn("Choose interview 2", json.loads(stderr.getvalue())["error"])

    def test_partial_assessment_links_separate_questions_only_for_same_source_and_edition(self):
        from tools.licensing_cli import _format_assessment
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        scope = {"edition": "example", "provenance": "sha256:" + "a" * 64}
        for other, linked in ((scope, True), (dict(scope, edition="other"), False),
                              (dict(scope, provenance="sha256:" + "b" * 64), False), ({}, False)):
            partial = AttributeFact("unresolved", scope=scope, projection={"source_predicate": "partial-coverage"})
            distribution = AttributeFact("conditional", conditions=("Supply the source.",), scope=other,
                                         claim={"kind": "claim", "id": "distribution", "revision": 2})
            candidate = LicenseCandidate("one", "Example", "1", (), {
                "commercial_use": (partial,), "commercial_redistribution": (distribution,)})
            session = SelectionSession(KnowledgeSnapshot(REVISION, definitions, (candidate,), "synthetic"))
            session.answer("commercial_use", "permit", strength="mandatory")
            before = session.checkpoint()
            report = session.assess_candidate("one")
            self.assertEqual(session.checkpoint(), before)
            self.assertEqual(report["candidate"]["evaluations"]["commercial_use"]["outcome"], "unknown")
            links = report.get("related_questions", {}).get("commercial_use", [])
            self.assertEqual(bool(links), linked)
            if linked:
                self.assertEqual(links[0]["attribute_id"], "commercial_redistribution")
                self.assertEqual(links[0]["claims"][0]["revision"], 2)
                self.assertIn("--attribute commercial_redistribution", _format_assessment(report))

    def test_assess_gap_preserves_silence_and_distinct_source_roles(self):
        from tools.licensing_cli import _format_assessment
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        for state, expected in (("not_addressed", "Silence establishes neither permission nor prohibition"),
                                ("unresolved", "The evidence does not settle this question")):
            snapshot = KnowledgeSnapshot.from_fixture(definitions, [
                {"id": "one", "name": "Example", "facts": {"redistribute_binary": state}}])
            session = SelectionSession(snapshot)
            session.answer(attribute_id="redistribute_binary", state="permit", strength="mandatory")
            report = session.assess_candidate("one")
            fact = report["candidate"]["evaluations"]["redistribute_binary"]["evidence"][0]
            edge = {"basis": {"kind": "source", "id": "edition", "revision": 2},
                    "citation": {"locator": "section 3"}, "relation": "premise"}
            fact["sources"] = [edge, edge, dict(edge, relation="counterevidence")]
            fact["projection"] = {"mapping_statement": "Limited to a narrower question."}
            text = _format_assessment(report)
            self.assertIn(expected, text)
            self.assertIn("Mapping: Limited to a narrower question.", text)
            self.assertEqual(text.count("Source (premise): edition@2 · section 3"), 1)
            self.assertIn("Source (counterevidence): edition@2 · section 3", text)

    def test_duplicate_choose_identifiers_fail_before_loading_evidence_or_sessions(self):
        for options, message in (
            (["--resume", "unused.json", "--assess", "one", "--assess", "two",
              "--assess", "one"], "distinct editions to assess"),
            (["--profile", "one", "--against", "one"], "distinct canonical licenses"),
        ):
            args = parser().parse_args(["choose", *options])
            with self.subTest(options=options), patch("tools.licensing_cli.load_knowledge") as load, \
                    patch("tools.licensing_cli._licensing_json") as read:
                with self.assertRaisesRegex(DataError, message):
                    choose_command(SimpleNamespace(root=ROOT), args)
                load.assert_not_called()
                read.assert_not_called()

    def test_assess_one_edition_preserves_answers_and_exposes_open_source_question(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, [
            {"id": "one", "name": "Example", "facts": {
                "redistribute_binary": "permit", "source_disclosure": {
                    "state": "require", "conditions": ["when conveying binaries"]}}},
            {"id": "two", "name": "Other", "facts": {"redistribute_binary": "prohibit"}},
        ])
        actions = [{"attribute_id": "redistribute_binary", "state": "permit", "strength": "mandatory"}]

        def assess(key, *options):
            args = parser().parse_args(["choose", "--answers", "choices.json", "--assess", key, *options])
            with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                    patch("tools.licensing_cli._answer_actions", return_value=actions):
                return choose_command(SimpleNamespace(root=ROOT), args)

        report, text = assess("one")
        self.assertIn("when conveying binaries", text)
        self.assertIn("Open question after redistribute_binary", text)
        self.assertEqual(report["candidate"]["tier"], "demonstrated")
        self.assertEqual((report["candidate_count"], report["population_count"]), (1, 2))
        self.assertNotIn("source_disclosure", report["candidate"]["evaluations"])
        self.assertEqual(assess("one", "--json"), (report, None))
        self.assertEqual(assess("two")[0]["candidate"]["tier"], "excluded")
        self.assertIn("No recorded finding", assess("two")[1])
        batch, summary = assess("one", "--assess", "two")
        self.assertEqual(assess("one", "--assess", "two", "--json"), (batch, None))
        self.assertIn("1. supported | 2. conflict", summary)
        self.assertIn(text, summary)
        shared = {k: v for k, v in batch.items() if k not in ("assessments", "assessment_rows")}
        self.assertEqual({**shared, **batch["assessments"][0]}, report)
        self.assertEqual({**shared, **batch["assessments"][1]}, assess("two")[0])
        with self.assertRaisesRegex(DataError, "distinct editions"):
            assess("one", "--assess", "one")
        with self.assertRaisesRegex(DataError, "unknown active"):
            assess("one", "--assess", "missing")
        with self.assertRaisesRegex(DataError, "unknown active"):
            assess("missing")
        with self.assertRaisesRegex(DataError, "cannot be combined"):
            assess("one", "--profile", "two")
        actions.append({"attribute_id": "source_disclosure", "state": "no_preference"})
        skipped, _ = assess("one")
        self.assertNotIn("source_disclosure", [r["attribute_id"] for r in skipped["unanswered_followups"]])
        actions.append({"action": "revise", "attribute_id": "redistribute_binary", "state": "prohibit"})
        revised, _ = assess("one")
        self.assertFalse(revised["unanswered_followups"])
        self.assertEqual(revised["candidate"]["tier"], "excluded")

    def test_profile_coverage_separates_scoped_evidence_and_gaps_without_filtering(self):
        definition = AttributeDefinition("use", "example", "Use?", 1, ("permit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"use": facts}} for key, facts in (
                ("a", ["permit", "permit"]), ("b", ["conditional", "unresolved"]),
                ("c", "not_addressed"), ("d", "unresolved"), ("e", []),
                ("f", ["not_addressed", "unresolved"]), ("g", "inapplicable"),
                ("h", "explicit_absence"), ("i", {"state": "permit", "conditions": ["Only here"]}))])

        def run(*extra):
            args = parser().parse_args(["choose", "--profile-coverage", *extra])
            return choose_command(SimpleNamespace(root=ROOT), args)

        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})) as load:
            for options in (["--profile", "a"], ["--candidates"], ["--answers", "-"],
                            ["--compare-requirement"], ["--topics-first"], ["--attribute", "use"]):
                with self.assertRaisesRegex(DataError, "whole inventory"):
                    run(*options)
            load.assert_not_called()
            result, human = run()
            self.assertEqual(run("--json"), (result, None))
            self.assertEqual(load.call_count, 2)
        self.assertEqual(result["knowledge_qualification"], "synthetic")
        self.assertEqual(result["by_attribute"]["use"], {
            "substantive": 4, "with_conditions": 2, "with_other_states": 1,
            "unresolved_only": 1, "not_addressed_only": 1, "inapplicable_only": 1,
            "mixed_gaps": 1, "missing": 1})
        self.assertEqual(result["licenses_by_substantive_topics"], {"0": 5, "1": 4})
        self.assertEqual(result["licenses_with_gaps"], {
            "unresolved": 3, "not_addressed": 2, "inapplicable": 1, "missing": 1})
        self.assertIn("8 licenses have every cell populated", human)
        self.assertIn("4 have a substantive finding on every topic", human)
        self.assertIn("4 of 9 cells have substantive findings", human)
        self.assertIn("0 to 1 topics", human)
        self.assertIn("9 active licenses", human)
        self.assertEqual(human.splitlines()[-1].split(), ["use", "4", "2", "1", "1", "1", "1", "1", "1"])

    def test_choose_profile_mode_reports_exact_candidate_coverage(self):
        parsed = parser().parse_args(["choose", "--profile", "one", "--json"])
        self.assertEqual(parsed.profile, "one")
        snapshot = KnowledgeSnapshot.from_fixture((
            AttributeDefinition(id="use", category="synthetic", question="May people use it?",
                                complexity=1, options=("permit", "no_preference")),
            AttributeDefinition(id="notice", category="synthetic", question="Retain notice?",
                                complexity=1, options=("require", "no_preference")),
        ), ({"id": "one", "name": "One", "facts": {"use": "permit"}},))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=True, profile="one"))
        self.assertIsNone(human)
        self.assertEqual(result["attribute_count"], 2)
        self.assertEqual(result["missing_fact_count"], 1)
        self.assertEqual(result["cells"][1]["fact_status"], "no_fact")

    def test_choose_rejects_unevaluated_condition_on_unconditional_answer(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "conditional", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},))
        action = {"attribute_id": "use_software", "state": "permit",
                  "strength": "mandatory", "conditions": ["Only for charities"]}
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[action]):
            with self.assertRaisesRegex(DataError, "conditions require a conditional decision"):
                choose_command(SimpleNamespace(root=ROOT), Namespace(
                    policy=None, answers=Path("synthetic.json"), json=True))

    def test_choose_replays_plain_scope_followup_actions(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": {
                "state": "permit", "applicability": {"activity": "covered-use"}}}},
            {"id": "b", "name": "Synthetic B"},
        ))
        actions = [
            {"attribute_id": "use_software", "state": "permit", "strength": "mandatory"},
            {"action": "applicability", "attribute_id": "use_software",
             "dimension": "activity", "value": "covered-use"},
        ]
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["answers"][0]["context"], {"activity": "covered-use"})
        self.assertEqual(result["status"], "supported_with_uncertainty")
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["leading_match"]["id"], "a")
        self.assertEqual(result["uncertainty_review"][0]["example_id"], "b")
        self.assertIsNone(result["recommended"])
        self.assertIn("material uncertainty", human)

    def test_choose_replays_saved_applicability_skip(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": {
                "state": "permit", "applicability": {"activity": "covered-use"}}}},
            {"id": "b", "name": "Synthetic B"},
        ))
        actions = [{"attribute_id": "use_software", "state": "permit",
                    "strength": "mandatory"},
                   {"action": "applicability", "attribute_id": "use_software",
                    "dimension": "activity", "value": None}]
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertTrue(result["complete"])
        self.assertEqual(result["applicability_skips"], [
            {"attribute_id": "use_software", "dimension": "activity"}])
        with TemporaryDirectory() as directory:
            saved = Path(directory) / "result.json"
            saved.write_text(json.dumps(result), encoding="utf-8")
            restored_actions = _answer_actions(saved)
        self.assertEqual(restored_actions[0]["action"], "restore_selection")
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=restored_actions):
            replayed, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("saved.json"), json=True))
        self.assertEqual(replayed["applicability_skips"], result["applicability_skips"])
        self.assertEqual(replayed["next_question"], result["next_question"])
        self.assertEqual(replayed["complete"], result["complete"])
        self.assertEqual(replayed["candidate_count"], result["candidate_count"])

    def test_saved_result_restores_inactive_answer_and_its_scope_skip(self):
        parent = AttributeDefinition(
            id="redistribute_binary", category="synthetic",
            question="May people share compiled software?", complexity=1,
            options=("permit", "prohibit", "no_preference"))
        child = AttributeDefinition(
            id="source_disclosure", category="synthetic",
            question="Must distributors provide source?", complexity=2,
            options=("require", "explicit_absence", "no_preference"),
            activate_when={"redistribute_binary": ("permit",)})
        snapshot = KnowledgeSnapshot.from_fixture((parent, child), (
            {"id": "a", "name": "A", "facts": {"source_disclosure": {
                "state": "require", "applicability": {"activity": "distribution"}}}},
            {"id": "b", "name": "B", "facts": {"source_disclosure": {
                "state": "explicit_absence",
                "applicability": {"activity": "distribution"}}}},
        ))
        session = SelectionSession(snapshot)
        session.answer("redistribute_binary", "permit")
        session.answer("source_disclosure", "require", strength="mandatory")
        session.answer_applicability("source_disclosure", "activity", None)
        session.revise("redistribute_binary", "prohibit")
        saved = session.result()
        resumed = SelectionSession.from_checkpoint(snapshot, session.checkpoint())
        self.assertEqual(resumed.checkpoint(), session.checkpoint())
        resumed.revise("redistribute_binary", "permit")
        self.assertEqual(resumed.progress()["answers"][1]["state"], "require")
        self.assertEqual(resumed.progress()["applicability_skips"], saved["applicability_skips"])
        serialized = session.to_dict()
        self.assertEqual(serialized["answers"], saved["answers"])
        self.assertEqual(serialized["inactive_answers"], saved["inactive_answers"])
        restored_serialized = SelectionSession.from_saved(snapshot, serialized)
        self.assertEqual(restored_serialized.result()["inactive_answers"],
                         saved["inactive_answers"])
        self.assertEqual(saved["inactive_answers"][0]["attribute_id"],
                         "source_disclosure")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "saved.json"
            path.write_text(json.dumps(saved), encoding="utf-8")
            actions = _answer_actions(path)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            replayed, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("saved.json"), json=True))
        self.assertEqual(replayed["inactive_answers"], saved["inactive_answers"])
        self.assertEqual(replayed["applicability_skips"], saved["applicability_skips"])
        self.assertEqual(replayed["next_question"], saved["next_question"])
        restored = SelectionSession.from_saved(snapshot, replayed)
        restored.revise("redistribute_binary", "permit")
        self.assertEqual(restored.progress()["answers"][1]["attribute_id"],
                         "source_disclosure")
        self.assertEqual(restored.progress()["applicability_skips"],
                         saved["applicability_skips"])
        restored.answer_applicability("source_disclosure", "activity", "distribution")
        self.assertEqual(restored.progress()["candidate_count"], 1)

    def test_choose_asks_parent_to_unlock_informative_source_duty(self):
        binary = AttributeDefinition(
            id="redistribute_binary", category="distribution", complexity=1,
            question="May people share compiled software?",
            options=("permit", "prohibit", "no_preference"))
        disclosure = AttributeDefinition(
            id="source_disclosure", category="distribution", complexity=2,
            question="Must distributors provide source code?",
            options=("require", "explicit_absence", "no_preference"),
            activate_when={"redistribute_binary": ("permit",)})
        snapshot = KnowledgeSnapshot.from_fixture((binary, disclosure), (
            {"id": "a", "name": "A", "facts": {"source_disclosure": "require"}},
            {"id": "b", "name": "B", "facts": {"source_disclosure": "explicit_absence"}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[]):
            initial, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(initial["next_question"]["id"], "redistribute_binary")
        self.assertFalse(initial["complete"])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    {"attribute_id": "redistribute_binary", "state": "permit"}]):
            after, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(after["next_question"]["id"], "source_disclosure")

    def test_choose_context_action_can_restore_a_mandatory_exclusion(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("require", "explicit_absence", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "scoped", "name": "Scoped", "facts": {"use_software": {
                "state": "require", "applicability": {"activity": "covered-use"}}}},
            {"id": "unknown", "name": "Unknown"},
        ))
        actions = [
            {"attribute_id": "use_software", "state": "explicit_absence",
             "strength": "mandatory", "context": {"activity": "covered-use"}},
            {"action": "applicability", "attribute_id": "use_software",
             "dimension": "activity", "value": "other"},
        ]
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["answers"][0]["context"], {})
        self.assertEqual(result["answers"][0]["context_actions"],
                         {"activity": ["covered-use"]})
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=result["answers"]):
            replayed, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("saved.json"), json=True))
        self.assertEqual(replayed["answers"], result["answers"])
        self.assertEqual(replayed["candidate_count"], result["candidate_count"])
        self.assertEqual(replayed["status"], result["status"])
        self.assertEqual(replayed["alternatives"], result["alternatives"])

    def test_choose_offers_uniform_requirement_before_any_answer(self):
        definition = AttributeDefinition("share", "sample", "Allow sharing?", 1,
                                         ("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": key, "name": key, "facts": {"share": "permit"}} for key in ("a", "b")])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._print_line") as output, \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "done", "ask share", "mandatory prohibit", "done"]):
            args = parser().parse_args(["choose"])
            skipped, _ = choose_command(SimpleNamespace(root=ROOT), args)
            self.assertEqual(skipped["status"], "no_substantive_answers")
            self.assertEqual(skipped["optional_requirements"], [{"id": "share", "question": "Allow sharing?"}])
            self.assertIn("ask share", str(output.call_args_list))
            result, _ = choose_command(SimpleNamespace(root=ROOT), args)
            self.assertEqual(result["status"], "no_candidate")
            self.assertEqual(result["optional_requirements"], [])

    def test_choose_explains_when_selected_evidence_cannot_ask_more(self):
        snapshot = KnowledgeSnapshot.from_fixture((AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference")),), (
            {"id": "a", "name": "Synthetic A", "facts": {}},
            {"id": "b", "name": "Synthetic B", "facts": {}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._answer_actions", return_value=[]):
            result, human = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True))
        self.assertEqual(result["candidate_count"], 2)
        self.assertIsNone(result["next_question"])
        self.assertIn("No further question can distinguish", human)

    def test_search_evidence_preserves_claims_ranks_and_exclusions(self):
        definition = AttributeDefinition("use", "sample", "Allow use?", 1,
                                         ("permit", "prohibit", "no_preference"))
        def candidate(name, state):
            fact = AttributeFact(state, statement="Evaluation period.", limitations=("No longer\nthan 32 days.",),
                                 claim={"kind": "claim", "id": name, "revision": 1})
            return LicenseCandidate(name, name, "1", (), {"use": (fact,)})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            candidate("first", "permit"), candidate("second", "unresolved"), candidate("out", "prohibit")),
            "synthetic")
        s = SelectionSession(snapshot)
        s.answer("use", "permit", strength="mandatory")
        before = s.checkpoint()
        row, = s.browse_candidates("second", evidence="longer THAN")["candidates"]
        self.assertEqual(row["rank"], 2)
        self.assertEqual(row["outcomes"]["use"], "unknown")
        hit, = row["evidence_matches"]
        self.assertEqual(hit["matched_fields"], {"limitations": [0]})
        self.assertEqual(hit["fact"]["claim"]["id"], "second")
        self.assertEqual(s.browse_candidates(evidence="32 days")["match_count"], 2)
        self.assertEqual(s.browse_candidates(evidence="absent")["candidate_count"], 2)
        self.assertEqual(s.checkpoint(), before)
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})):
            def run(*args):
                return choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose", *args]))
            report, text = run("--find-evidence", "evaluation", "--attribute", "use", "--candidates", "first")
            self.assertIn("Wording matches only", text)
            self.assertIn("first@1", text)
            self.assertEqual(report["match_count"], 1)
            with self.assertRaises(DataError):
                run("--find-evidence", "test", "--attribute", "missing")
            with patch("tools.licensing_cli._print_line") as lines, patch(
                    "tools.licensing_cli._read_line", side_effect=["mandatory permit", "evidence on wrong x",
                                                                  "evidence on use 32 days", "", "done"]):
                result, _ = run()
            self.assertIn("known attribute", str(lines.call_args_list))
            self.assertIn("Showing 2 of 2", str(lines.call_args_list))
            self.assertEqual(result["candidate_count"], 2)

    def test_candidates_search_and_paging_do_not_apply_a_filter_to_the_quiz(self):
        definition = AttributeDefinition("use", "sample", "Allow use?", 1,
                                         ("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), [
            {"id": f"id-{n}", "name": f"License {n}", "facts": {
                "use": "permit" if n < 6 else "prohibit"}} for n in range(7)])
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})):
            def run(*args):
                return choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose", *args]))
            report, human = run("--candidates")
            self.assertEqual(report["match_count"], 7)
            self.assertIn("unranked", human)
            report, human = run("--candidates", "LICENSE 5", "--json")
            self.assertIsNone(human)
            self.assertEqual(report["candidates"][0]["id"], "id-5")
            with self.assertRaises(DataError):
                run("--candidates", "--assess", "id-5")
            lines = []
            with patch("tools.licensing_cli._print_line", side_effect=lines.append), \
                    patch("tools.licensing_cli._read_line", side_effect=[
                        "mandatory permit", "candidates", "6", "/next", "6", "/find License 6",
                        "", "done"]):
                result, _ = run()
            output = "\n".join(lines)
            self.assertIn("Choose a displayed number", output)
            self.assertIn("Assessment: demonstrated", output)
            self.assertIn("Showing 0 of 0", output)
            self.assertEqual(result["candidate_count"], 6)
            self.assertEqual(result["top_evidence_tie_count"], 6)

    def test_choose_shows_recovery_before_waiting_for_revision(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "require", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},
            {"id": "b", "name": "Synthetic B", "facts": {"use_software": "prohibit"}},
        ))
        lines = []
        def responses():
            yield "require"
            yield "y"
            self.assertIn("revise use_software no_preference", "\n".join(lines))
            yield "revise use_software no_preference"
            yield "done"
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._read_line", side_effect=responses()), \
                patch("tools.licensing_cli._print_line", side_effect=lines.append):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        self.assertEqual(result["candidate_count"], 2)
        self.assertIsNone(result["recommended"])

    def test_choose_can_revise_strength_after_last_question(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},
            {"id": "b", "name": "Synthetic B", "facts": {"use_software": "prohibit"}},
        ))
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "permit", "y", "revise use_software permit preference", "done"]), \
                patch("tools.licensing_cli._print_line"):
            result, _ = choose_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False))
        self.assertEqual(result["answers"][0]["strength"], "preference")
        self.assertEqual(result["candidate_count"], 2)

    def test_checked_templates_preserve_scope_order_and_skip_displayed_replacements(self):
        from tools.licensing_cli import _show_checked_templates

        preview = {"member_clauses": ["grant", "extra", "risk"],
                   "core_templates": {"risk": "Only where allowed.", "grant": "For {{NAME}}.\nTeaching only."},
                   "extension_templates": {"extra": "Pass on notices."}}
        with patch("tools.licensing_cli._print_line") as display:
            _show_checked_templates(preview)
        lines = [call.args[0] for call in display.call_args_list]
        self.assertIn("unfilled", lines[0])
        self.assertEqual(lines[1:], ["Core wording template [grant]", "For {{NAME}}.\nTeaching only.",
                                     "Optional wording template [extra]", "Pass on notices.",
                                     "Core wording template [risk]", "Only where allowed."])
        with patch("tools.licensing_cli._print_line") as display:
            _show_checked_templates({"member_clauses": ["extra"], "extension_templates": {"extra": "Old"},
                                     "replacement_templates": {"extra": "New"}})
        display.assert_not_called()

    def test_compare_checked_requires_current_preview_and_does_not_consume_it(self):
        definition = AttributeDefinition("use_software", "synthetic", "Use?", 1,
                                         ("permit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A", "facts": {"use_software": "permit"}},
        ), revision=REVISION)
        commands = ["compare-checked a", "check category:synthetic specify use_software permit",
                    "compare-checked a", "compare-checked a use_software",
                    "revise category:synthetic specify", "compare-checked a",
                    "check use_software permit", "compare-checked a", "apply checked", "done"]
        with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli.load_category_prompts", return_value={"synthetic": "Set terms?"}), \
                patch("tools.licensing_cli._read_line", side_effect=commands), \
                patch("tools.licensing_cli._print_line") as output:
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        shown = str(output.call_args_list)
        self.assertEqual(shown.count("Hypothetical comparison."), 3)
        self.assertEqual(shown.count("Run check again"), 2)
        self.assertIn("Intent only", shown)
        self.assertIn("Applied the checked choices", shown)
        self.assertEqual(result["package"]["license.json"]["decisions"][0]["decision"], "permit")

    def test_extension_queries_require_scope_and_keep_prerequisite_order_without_writes(self):
        snapshot = KnowledgeSnapshot.from_fixture((
            AttributeDefinition("use", "synthetic", "Allow use?", 1, ("permit", "no_preference")),),
            [{"id": "a", "name": "A"}], revision=REVISION)
        catalog = SimpleNamespace(root=ROOT)
        def query(*flags):
            args = parser().parse_args(["generate", "--policy", "fixture", "--json", *flags])
            return generate_command(catalog, args)[0]
        scope = ["--context", '{"material":"software"}']
        check = ["--check-extension", "profile", "extra"]
        with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli.load_category_prompts", return_value={"synthetic": "Set terms?"}),
              patch.object(GenerationSession, "preview_package_decisions", return_value={
                  "changes": {"category:synthetic": "specify", "attribute": "permit"}}) as preview,
              patch.object(GenerationSession, "install_archive") as install):
            for flags in (["--extensions"], [*scope, "--revisit-skips"],
                          [*scope, "--check-extension", "profile"], [*scope, *check, "--write"],
                          [*scope, "--extensions", "--save-session", "unused.json"]):
                with self.assertRaises(DataError):
                    query(*flags)
            self.assertEqual(query(*scope, "--extensions")["extensions"], [])
            self.assertEqual(query(*scope, "--packages")["packages"], [])
            self.assertEqual(query()["offered_contexts"], [])
            choices = [(("activity", "evaluation"), ("material", "software")),
                       (("activity", "internal"), ("material", "software"))]
            with patch("tools.licensing_cli._offered_generation_scopes", return_value=choices):
                unscoped = query()
                self.assertEqual(unscoped["offered_contexts"], [dict(c) for c in choices])
                self.assertEqual(unscoped["package"]["license.json"]["context"], {"material": "software"})
                for option in unscoped["offered_contexts"]:
                    scoped = query("--context", json.dumps(option), "--packages")
                    self.assertEqual(scoped["context"], option)
            with TemporaryDirectory() as directory:
                path = Path(directory) / "choose.json"
                path.write_bytes(encode(SelectionSession(snapshot).checkpoint()))
                flags = [*scope, "--from-choose", str(path)]
                self.assertEqual(query(*flags, "--packages")["packages"], [])
                self.assertEqual(query(*flags, "--extensions")["extensions"], [])
                with patch.object(GenerationSession, "preview_package_decisions", return_value={
                        "changes": {"category:synthetic": "specify"}, "member_clauses": []}):
                    with self.assertRaisesRegex(DataError, "package preview"):
                        query(*flags, "--check-package", "profile")
                with (patch.object(GenerationSession, "preview_package_decisions", return_value={
                        "changes": {"category:synthetic": "specify"}, "member_clauses": ["grant"]}),
                      patch.object(GenerationSession, "review_package_selection",
                                   return_value={"mandatory": []}) as review):
                    checked = query(*flags, "--check-package", "profile")
                    review.assert_called_once()
                    self.assertEqual(review.call_args.args[1], {"member_clauses": ["grant"]})
                    self.assertEqual(checked["package_selection_review"]["mandatory"], [])
            for flags in (["--packages"], [*scope, "--packages", "--write"],
                          [*scope, "--check-package", "profile", "--save-session", "unused.json"],
                          [*scope, "--check-package", "profile", "--revisit-skips"]):
                with self.assertRaises(DataError):
                    query(*flags)
            with patch.object(GenerationSession, "preview_package_decisions", return_value={
                    "changes": {"category:synthetic": "specify", "use": "permit"}}) as core:
                result = query(*scope, "--check-package", "profile")
                core.assert_called_once_with("profile")
                self.assertEqual([a["question_id"] for a in result["actions"]], ["category:synthetic", "use"])
                self.assertTrue(result["hypothetical"])
            with patch.object(GenerationSession, "preview_package_switch", return_value={
                    "changes": {"old": "no_preference", "new": "permit"},
                    "withdrawn_decisions": {"old": "require"}}) as switch:
                with self.assertRaises(DataError):
                    query(*scope, "--check-switch", "profile", "--write")
                with self.assertRaises(DataError):
                    query(*scope, "--check-switch", "profile", "--revisit-skips")
                plan = query(*scope, "--check-switch", "profile", "extra")
                switch.assert_called_once_with("profile", extensions=["extra"])
                self.assertEqual(plan["preview"]["withdrawn_decisions"], {"old": "require"})
                self.assertEqual([a["question_id"] for a in plan["actions"]], ["old", "new"])
            result = json.loads(encode(query(*scope, *check, "--revisit-skips")))
            preview.assert_called_once_with("profile", extensions=["extra"], revisit_skips=True)
            self.assertTrue(result["hypothetical"])
            self.assertEqual([a["question_id"] for a in result["actions"]], ["category:synthetic", "attribute"])
            self.assertNotIn("package", result)
            install.assert_not_called()

    def test_core_listing_explains_future_confirmations_without_applying_choices(self):
        snapshot = KnowledgeSnapshot.from_fixture((
            AttributeDefinition("use", "synthetic", "Allow use?", 1, ("permit", "no_preference")),),
            [{"id": "a", "name": "A"}], revision=REVISION)
        option = {"package_rule": "sample", "extensions": [], "decisions": [],
                  "next_step": {"status": "preview", "cleared_declarations": []},
                  "required_confirmations": [{"message": "Confirm the scope of the grant.",
                                              "qualification": "synthetic",
                                              "claim": {"id": "scope-check", "revision": 2}}]}
        replacement = {"package_rule": "alternate", "extensions": [], "decisions": [],
                       "next_step": {"status": "review", "reason": "Review existing terms.",
                                     "switch_preview": {"previous_package_rule": "original",
                                                        "changes": {"use": "permit"},
                                                        "cleared_parameters": ["use"],
                                                        "cleared_declarations": ["prior"]}}}
        blocked = {"package_rule": "limited", "extensions": [], "decisions": [],
                   "next_step": {"status": "review", "reason": "No matching plan.",
                                 "answer_review": {"attribute": "use", "question": "Allow use?",
                                                   "current": "permit", "proposed": "no_preference",
                                                   "cleared_declarations": []}}}
        with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli.load_category_prompts", return_value={"synthetic": "Set terms?"}),
              patch.object(GenerationSession, "package_choices", return_value=[option, replacement, blocked,
                  {**blocked, "package_rule": "joint", "next_step": {
                      "status": "review", "reason": "Two mismatches.", "joint_answer_review": {
                          "suspended": ["use"], "inactive_changes": ["copy"],
                          "answers": [blocked["next_step"]["answer_review"],
                                      {"attribute": "copy", "question": "Allow copying?",
                                       "current": "prohibit", "proposed": "permit"}],
                          "cleared_declarations": ["prior"]}}}]),
              patch("tools.licensing_cli._read_line", side_effect=["packages", "done"]),
              patch("tools.licensing_cli._print_line") as output):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        shown = str(output.call_args_list)
        self.assertIn("check package sample", shown)
        self.assertIn("check switch alternate", shown)
        self.assertIn("check use no_preference", shown)
        self.assertIn("check use no_preference copy permit", shown)
        self.assertIn("Answers set aside: use", shown)
        self.assertIn("Proposed answers that would be inactive: copy", shown)
        self.assertIn("withdraw your instruction", shown)
        self.assertIn("replaces the core original", shown)
        self.assertIn("use → permit", shown)
        self.assertIn("clear details for use", shown)
        self.assertIn("clear your confirmations", shown)
        self.assertIn("Nothing has been confirmed", shown)
        self.assertIn("scope-check@2", shown)
        self.assertIn("Confirm the scope of the grant.", shown)
        self.assertFalse(result["package"]["license.json"]["decisions"])

    def test_generate_can_revise_after_skipping_last_category(self):
        definition = AttributeDefinition(
            id="use_software", category="synthetic", question="May people use it?",
            complexity=1, options=("permit", "no_preference"))
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (
            {"id": "a", "name": "Synthetic A"},
        ), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli.load_category_prompts",
                      return_value={"synthetic": "Set use terms?"}), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "2", "check category:synthetic specify", "revise category:synthetic specify",
                    "apply checked", "check use_software permit", "check bad invalid", "apply checked",
                    "check use_software permit", "check linked", "apply checked",
                    "packages", "extensions", "check use_software permit", "check extension profile extra", "apply checked",
                    "check extension profile extra --revisit-skips", "check extension profile --revisit-skips",
                    "check switch", "check switch profile", "check switch profile extra",
                    "check use_software permit", "check package", "apply checked",
                    "check category:synthetic specify use_software permit", "apply checked", "done"]), \
                patch.object(GenerationSession, "preview_package_decisions", autospec=True,
                             side_effect=GenerationSession.preview_package_decisions) as preview, \
                patch("tools.licensing_cli._print_line") as output:
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        self.assertIn("Your draft is unchanged", str(output.call_args_list))
        self.assertIn("no linked wording choices", str(output.call_args_list))
        self.assertIn("No complete package profile", str(output.call_args_list))
        self.assertIn("No package extensions", str(output.call_args_list))
        self.assertIn("No core packages", str(output.call_args_list))
        self.assertIn("use: check extension", str(output.call_args_list))
        self.assertIn("use: check switch", str(output.call_args_list))
        self.assertIn("Choose an exact in-scope package sequence", str(output.call_args_list))
        self.assertEqual([call.kwargs for call in preview.call_args_list],
                         [{"extensions": ["extra"], "revisit_skips": False},
                          {"extensions": ["extra"], "revisit_skips": True}, {}])
        self.assertEqual(str(output.call_args_list).count("Run check again"), 5)
        self.assertEqual(str(output.call_args_list).count("Applied the checked choices"), 1)
        self.assertIn("Next [use_software]", str(output.call_args_list))
        self.assertIn('"permit"', json.dumps(result["package"]["license.json"]))

    def test_conditional_replacement_requires_fresh_consent_for_confirmed_answers(self):
        from tools.licensing_cli import _consider_revision
        definition = AttributeDefinition("copy", "sample", "Allow copies?", 1,
                                         ("permit", "conditional", "no_preference"))
        claim = {"kind": "claim", "id": "limit", "revision": 1}
        grant = AttributeFact("permit", conditions=("Keep credit",))
        limit = AttributeFact("prohibit", conditions=("During trial",), claim=claim)
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            LicenseCandidate("a", "Grant", "1", ("A",), {"copy": (grant,)}),
            LicenseCandidate("b", "Limit", "1", ("B",), {"copy": (limit,)})), "synthetic")
        prior = {"claim": claim, "conditions": ["During trial"], "context": {}, "confirmed": True}
        for confirmation in (prior, [prior]):
            session = SelectionSession(snapshot)
            session.answer("copy", "permit", strength="mandatory", applicability_confirmation=confirmation)
            before = session.checkpoint()
            self.assertEqual(session.remaining_ids(), {"a"})
            option, = session.assess_candidate("a")["conditional_revisions"]
            self.assertEqual(option["clears_confirmations"], [claim])
            self.assertFalse(session.leading_term_options()["individual_options"])
            search = session.remaining_term_options()
            self.assertEqual(search["remaining_count"], 1)
            alternative, = search["individual_options"]
            self.assertEqual(alternative["would_clear"], {"copy": [claim]})
            with patch("tools.licensing_cli._print_line") as output:
                _consider_revision(session, "consider remaining terms")
            self.assertIn("Would clear prior confirmations for copy", output.call_args.args[0])
            self.assertEqual(before, session.checkpoint())
            report = session.preview_conditional_action(option["action"])
            self.assertEqual(report["projected_result"]["restored"], 1)
            change, = report["projected_result"]["eligibility_changes"]
            self.assertEqual(change["candidate_id"], "b")
            self.assertEqual(change["change"], "restored")
            self.assertEqual(change["mandatory_conflicts"], [
                {"attribute_id": "copy", "before": "conflict", "after": "conditional"}])
            args = parser().parse_args(["choose", "--resume", "saved.json", "--consider", "a", "1"])
            with patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})), \
                    patch("tools.licensing_cli._licensing_json", return_value=before), \
                    patch("tools.licensing_cli._read_line", side_effect=AssertionError("unexpected prompt")):
                inspection, text = choose_command(SimpleNamespace(root=ROOT), args)
            self.assertIn("clear prior confirmations for limit@1", text)
            self.assertIn("Restored Limit [b] (conditional) — copy conflict to conditional", text)
            self.assertEqual(inspection["proposal"], option)
            fresh = SelectionSession.from_saved(snapshot, before)
            with patch("tools.licensing_cli._print_line"), patch(
                    "tools.licensing_cli._read_line", side_effect=["replace", "1", "yes"]):
                _consider_revision(fresh, "consider a 1")
            self.assertEqual(fresh.remaining_ids(), {"a"})
            self.assertEqual(fresh.answers["copy"].applicability_confirmation["overlap"],
                             {"state": "permit", "conditions": ["Keep credit"]})
            with patch("tools.licensing_cli._print_line") as output, patch(
                    "tools.licensing_cli._read_line", side_effect=["yes", "replace", "0"]):
                self.assertIsNone(_consider_revision(session, "consider a 1"))
                self.assertIn("clear prior confirmations for limit@1", str(output.call_args_list))
                self.assertEqual(session.checkpoint(), before)
                _consider_revision(session, "consider a 1")
            self.assertEqual(session.remaining_ids(), {"a", "b"})
            self.assertIsNone(session.answers["copy"].applicability_confirmation)
            self.assertEqual(session.answers["copy"].conditions, ("Keep credit",))
            self.assertEqual(session.answers["copy"].strength, "mandatory")

    def test_defer_terms_keeps_opposing_findings_open_and_resumes_on_request(self):
        keys = ("run", "copy", "share")
        definitions = tuple(AttributeDefinition(k, "sample", "Allow " + k + "?", 1,
                            ("permit", "prohibit", "no_preference")) for k in keys)
        for count in (1, 6):
            candidates = [LicenseCandidate("open", "Open", "1", (),
                          {key: (AttributeFact("permit"),) for key in keys})]
            for i in range(count):
                facts = {key: (AttributeFact("prohibit", conditions=("When distributing.",),
                         claim={"kind": "claim", "id": f"term-{key}-{i}", "revision": 1}),) for key in keys}
                candidates.append(LicenseCandidate(f"id-{i}", f"Example {i}", "1", (), facts))
            snapshot = KnowledgeSnapshot(REVISION, definitions, tuple(candidates), "synthetic")
            inputs = ["ask run", "mandatory permit", "defer terms", "ask copy", "mandatory permit",
                      "check conflict topics", "ask share", "resume terms", "mandatory permit",
                      "1" if count == 1 else "review id-0", "yes", "done"]
            with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
                  patch("tools.licensing_cli._read_line", side_effect=inputs) as prompts,
                  patch("tools.licensing_cli._print_line") as display):
                result, _ = choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose"]))
            self.assertEqual(prompts.call_count, len(inputs))
            self.assertIn("Existing decisions are unchanged", str(display.call_args_list))
            restored = SelectionSession.from_saved(snapshot, result)
            for key in keys[:2]:
                self.assertIsNone(restored.answers[key].applicability_confirmation)
            self.assertEqual(restored.answers["share"].applicability_confirmation["claim"]["id"], "term-share-0")
            self.assertEqual(restored.remaining_ids(), {c.id for c in candidates} - {"id-0"})

    def test_review_menu_repeats_on_request_and_refreshes_after_revision(self):
        definition = AttributeDefinition("run", "sample", "Run?", 1, ("permit", "prohibit", "no_preference"))
        snapshot = KnowledgeSnapshot(REVISION, (definition,), tuple(
            LicenseCandidate(k, k, "1", (), {"run": (AttributeFact(k),)})
            for k in ("permit", "prohibit")), "synthetic")
        inputs = ["mandatory permit", "candidates", "", "menu", "revise run prohibit mandatory", "done"]
        with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
              patch("tools.licensing_cli._read_line", side_effect=inputs),
              patch("tools.licensing_cli._print_line") as display):
            result, _ = choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose"]))
        output = str(display.call_args_list)
        self.assertEqual(output.count("No further selected question"), 3)
        self.assertEqual(output.count("repeat the review options"), 1)
        self.assertEqual(SelectionSession.from_saved(snapshot, result).remaining_ids(), {"prohibit"})

    def test_new_questions_skip_excluded_editions_without_confirming_on_return(self):
        definitions = tuple(AttributeDefinition(k, "sample", "Allow " + k + "?", 1,
                            ("permit", "prohibit", "no_preference")) for k in ("run", "share"))
        limit = AttributeFact("prohibit", conditions=("When distributing.",),
                              claim={"kind": "claim", "id": "term", "revision": 1})
        snapshot = KnowledgeSnapshot(REVISION, definitions, (
            LicenseCandidate("a", "Alpha", "1", (), {"run": (AttributeFact("prohibit"),), "share": (limit,)}),
            LicenseCandidate("b", "Beta", "1", (), {"run": (AttributeFact("permit"),),
                                                    "share": (AttributeFact("permit"),)})), "synthetic")
        with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
              patch("tools.licensing_cli._read_line", side_effect=[
                  "ask run", "mandatory permit", "ask share", "mandatory permit", "remove run", "done"]) as prompts,
              patch("tools.licensing_cli._print_line") as display):
            result, _ = choose_command(SimpleNamespace(root=ROOT), parser().parse_args(["choose"]))
        self.assertFalse(any("Exact term number" in call.args[0] for call in prompts.call_args_list))
        self.assertIn("review only remaining editions", str(display.call_args_list))
        restored = SelectionSession.from_saved(snapshot, result)
        self.assertEqual(restored.remaining_ids(), {"a", "b"})
        self.assertIsNone(restored.answers["share"].applicability_confirmation)
        self.assertEqual(next(restored.conflict_checks())["terms"][0]["candidate_id"], "a")

    def test_confirmation_filter_shows_exact_edition_finding_and_limits(self):
        from tools.licensing_cli import _confirm_scoped_conflict

        key = "share"
        definition = AttributeDefinition(key, "synthetic", "Share copies?", 1,
                                         ("permit", "prohibit", "no_preference"))
        candidates = []
        for n in range(6):
            fact = AttributeFact("prohibit", conditions=("Only for this route.",),
                                 applicability={"activity": "share-copies"},
                                 statement=f"Finding for edition {n}.",
                                 limitations=("No other routes examined.",),
                                 claim={"kind": "claim", "id": f"term-{n}", "revision": 1})
            candidates.append(LicenseCandidate(f"id-{n}", "Example", str(n), (f"EX-{n}",),
                                               {key: (fact,)}))
        snapshot = KnowledgeSnapshot(REVISION, (definition,), tuple(candidates), "synthetic")
        with (patch("tools.licensing_cli._read_line", side_effect=["ex-4", "1", "yes"]),
              patch("tools.licensing_cli._print_line") as display):
            confirmed = _confirm_scoped_conflict(snapshot, key)
        output = str(display.call_args_list)
        for expected in ("edition 4", "EX-4", "Finding for edition 4.", "No other routes examined.",
                         "share-copies", "Only for this route."):
            self.assertIn(expected, output)
        self.assertNotIn("term-3", output)
        self.assertEqual(confirmed["claim"]["id"], "term-4")
        for query in ("review id-4 id-4", "review id-4 absent"):
            with (patch("tools.licensing_cli._read_line", side_effect=[query]),
                  patch("tools.licensing_cli._print_line")):
                self.assertIsNone(_confirm_scoped_conflict(snapshot, key))
        with (patch("tools.licensing_cli._read_line", side_effect=["review id-5 id-1", "", "yes"]),
              patch("tools.licensing_cli._print_line") as display):
            single = _confirm_scoped_conflict(snapshot, key)
        self.assertEqual(single["claim"]["id"], "term-1")
        shown = str(display.call_args_list)
        self.assertLess(shown.index("term-5"), shown.index("term-1"))
        self.assertEqual(shown.count("Only for this route."), 2)
        self.assertNotIn("term-2", shown)
        self.assertEqual(set(confirmed), {"claim", "conditions", "context", "confirmed"})

        with (patch("tools.licensing_cli._read_line", side_effect=["Example", "2, 4, 6", "y", "", "yes"]),
              patch("tools.licensing_cli._print_line")):
            selected = _confirm_scoped_conflict(snapshot, key)
        self.assertEqual([item["claim"]["id"] for item in selected], ["term-1", "term-5"])
        session = SelectionSession(snapshot)
        session.answer(key, "permit", strength="mandatory", applicability_confirmation=selected)
        def excluded(current):
            return {row["id"] for row in current.inspect_candidates() if row["tier"] == "excluded"}
        self.assertEqual(excluded(session), {"id-1", "id-5"})
        replay = SelectionSession.from_saved(snapshot, session.result())
        self.assertEqual(excluded(replay), excluded(session))
        for invalid in ([], [selected[0]] * 2, [selected[0], dict(selected[1], confirmed=False)]):
            with self.assertRaises(DataError):
                session.revise(key, "permit", applicability_confirmation=invalid)
            self.assertEqual(excluded(session), {"id-1", "id-5"})
        selected[1]["conditions"].append("unverified extra")
        self.assertEqual(excluded(session), {"id-1", "id-5"})
        session.revise(key, "permit", applicability_confirmation=selected)
        self.assertEqual(excluded(session), {"id-1"})
        session.revise(key, "permit")
        self.assertFalse(excluded(session))

    def test_conditional_conflict_needs_the_requested_situation_to_overlap(self):
        from tools.licensing_cli import _confirm_scoped_conflict
        for request, opposing, predicate in (("permit", "prohibit", "prohibition"),
                                              ("require", "explicit_absence", "explicit-absence")):
            with self.subTest(request=request):
                definition = AttributeDefinition("term", "synthetic", "Test?", 1,
                                                 (request, "conditional", "no_preference"))
                fact = AttributeFact(opposing, conditions=("During evaluation",),
                                     applicability={"material": "software"},
                                     claim={"kind": "claim", "id": "example", "revision": 1},
                                     projection={"source_predicate": predicate})
                snapshot = KnowledgeSnapshot(REVISION, (definition,), (
                    LicenseCandidate("a", "Example", "1", (), {"term": (fact,)}),), "synthetic")
                session = SelectionSession(snapshot)
                user = ["When supplying a customer"]
                session.answer("term", "conditional", strength="mandatory", conditions=user)
                self.assertEqual(session.progress()["candidate_count"], 1)
                with patch("tools.licensing_cli._read_line", side_effect=["1", "", "1", "y"]), \
                        patch("tools.licensing_cli._print_line") as lines:
                    def ask(**kwargs):
                        return _confirm_scoped_conflict(snapshot, "term", "conditional", **kwargs)
                    self.assertIsNone(ask())
                    self.assertIsNone(ask(conditions=user, context={"material": "data"}))
                    self.assertIsNone(ask(conditions=user))
                    confirmation = ask(conditions=user)
                self.assertIn(user[0], str(lines.call_args_list))
                self.assertEqual(confirmation["overlap"], {"state": request, "conditions": user})
                for conditions in ([], ["Different situation"]):
                    with self.assertRaises(DataError):
                        session.revise("term", "conditional", conditions=conditions,
                                       applicability_confirmation=confirmation)
                self.assertEqual(session.revise("term", "conditional",
                    applicability_confirmation=confirmation)["candidate_count"], 0)
                restored = SelectionSession.from_saved(snapshot, session.result())
                self.assertEqual(restored.progress()["candidate_count"], 0)
                self.assertEqual(restored.revise("term", "conditional",
                    conditions=["Different situation"])["candidate_count"], 1)

    def test_guided_edition_review_orders_conflicts_and_stops_on_exclusion(self):
        from tools.licensing_cli import _review_edition
        keys = ("use_software", "modify_software")
        definitions = tuple(AttributeDefinition(k, "sample", k, 1, ("permit", "prohibit", "no_preference"))
                            for k in keys)
        facts = {key: (AttributeFact(state, conditions=("During testing.",),
                                     claim={"kind": "claim", "id": key, "revision": 1},
                                     projection={"source_predicate": predicate}),)
                 for key, state, predicate in zip(keys, ("permit", "prohibit"), ("permission", "restriction"))}
        snapshot = KnowledgeSnapshot(REVISION, definitions, (
            LicenseCandidate("a", "Example", "1", (), facts),
            LicenseCandidate("b", "Other", "1", (), {})), "synthetic")
        session = SelectionSession(snapshot)
        for key in keys:
            session.answer(key, "permit", strength="mandatory")
        before = session.checkpoint()

        def review(*answers):
            with patch("tools.licensing_cli._read_line", side_effect=answers) as ask, patch(
                    "tools.licensing_cli._print_line") as lines:
                progress = _review_edition(session, "review a")
            self.assertEqual(ask.call_count, len(answers))
            return progress, str(lines.call_args_list)

        for choice in ("3", "1,01", "0", "1,"):
            with self.assertRaises(DataError):
                review(choice)
        review("")
        review("all", "", "")
        self.assertEqual(before, session.checkpoint())
        progress, output = review("2,1", "yes")
        self.assertLess(output.index("Possible conflict"), output.index("Check grant"))
        self.assertIn("now excluded", output)
        self.assertEqual(progress["candidate_count"], 1)
        self.assertFalse(session.answers[keys[0]].applicability_confirmation)
        session = SelectionSession.from_checkpoint(snapshot, before)
        review("all", "", "reject grant")
        self.assertFalse(session.answers[keys[1]].applicability_confirmation)
        self.assertEqual(session.remaining_ids(), {"b"})

    def test_review_edition_keeps_other_confirmations_and_checks_overlap(self):
        key = "distribute"
        definition = AttributeDefinition(key, "sample", "Allow distribution?", 1,
                                         ("permit", "conditional", "no_preference"))
        def edition(code):
            fact = AttributeFact("prohibit", conditions=("During trial " + code,),
                                 applicability={"activity": "distribution"},
                                 claim={"kind": "claim", "id": code, "revision": 1})
            return LicenseCandidate(code, "Example " + code, "1", (), {key: (fact,)})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            edition("one"), edition("two"), LicenseCandidate("other", "Other", "1", (), {})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer(key, "conditional", strength="mandatory", conditions=["For customers"])
        view = session.assess_candidate("two")
        review, = view["pending_term_reviews"]
        term, = review["terms"]
        self.assertEqual(term["claim"]["id"], "two")
        self.assertNotIn("confirmed", term)
        self.assertEqual(review["overlap"], {"state": "permit", "conditions": ["For customers"]})
        self.assertFalse(session.assess_candidate("other")["pending_term_reviews"])
        with TemporaryDirectory() as temp:
            path = Path(temp) / "saved.json"
            path.write_bytes(encode(session.checkpoint()))
            args = parser().parse_args(["choose", "--resume", str(path)])
            with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, {})),
                  patch("tools.licensing_cli._read_line", side_effect=[
                      "assess two", "review one distribute", "1", "yes",
                      "review one distribute", "review two distribute", "1", "",
                      "review two distribute", "1", "yes", "done"]),
                  patch("tools.licensing_cli._print_line") as display):
                result, _ = choose_command(SimpleNamespace(root=ROOT), args)
        shown = "\n".join(call.args[0] for call in display.call_args_list if call.args)
        self.assertIn("review two distribute", shown)
        self.assertIn("No pending opposing term", shown)
        self.assertIn("Your answers are unchanged", shown)
        self.assertEqual(result["candidate_count"], 1)
        restored = SelectionSession.from_saved(snapshot, result)
        self.assertEqual(restored.progress()["candidate_count"], 1)
        self.assertEqual(restored.revise(key, "permit")["candidate_count"], 3)

    def test_scope_menu_warns_before_reopening_a_confirmed_exclusion(self):
        key = "source_disclosure"
        definition = AttributeDefinition(key, "sample", "Require source?", 1,
                                         ("require", "explicit_absence", "no_preference"))
        ref = {"kind": "claim", "id": "binary-duty", "revision": 1}
        fact = AttributeFact("require", conditions=("Supply a copy to a customer.",),
                             applicability={"activity": "binary-distribution"}, claim=ref,
                             projection={"source_predicate": "source-disclosure"})
        other = replace(fact, applicability={"activity": "source-distribution"},
                        claim=dict(ref, id="source-duty"))
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            LicenseCandidate("a", "Example", "1", (), {key: (fact,)}),
            LicenseCandidate("b", "Other", "1", (), {key: (other,)})), "synthetic")
        confirmation = {"claim": ref, "context": {"activity": "binary-distribution"},
                        "conditions": list(fact.conditions), "confirmed": True}
        for value, remaining in ((None, {"b"}), ("source-distribution", {"a"}), ("other", {"a", "b"})):
            session = SelectionSession(snapshot)
            session.answer(key, "explicit_absence", strength="mandatory",
                           applicability_confirmation=confirmation)
            q = session.next_question()
            self.assertEqual(q["clears_confirmations"], [ref])
            keep = q["options"].index(q["preserve_confirmations_option"]) + 1
            with patch("tools.licensing_cli._print_line") as lines:
                _present_question(q, 1, "synthetic")
            self.assertIn(f"binary-duty@1. Excluded licenses may return. Choose {keep}", str(lines.call_args_list))
            session.answer_applicability(key, "activity", value)
            self.assertEqual(set(session.remaining_ids()), remaining)

    def test_mandatory_omission_can_confirm_a_duty_for_one_distribution_route(self):
        from tools.licensing_cli import _review_opposing_terms
        key = "source_disclosure"
        definition = AttributeDefinition(key, "synthetic", "Must recipients share source?", 1,
                                         ("require", "conditional", "explicit_absence", "no_preference"))
        fact = AttributeFact("require", conditions=("Supply a copy to a customer.",),
                             applicability={"activity": "binary-distribution"},
                             claim={"kind": "claim", "id": "binary-duty", "revision": 1},
                             projection={"source_predicate": "source-disclosure"})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            LicenseCandidate("a", "Example", "1", (), {key: (fact,)}),
            LicenseCandidate("b", "Unknown", "2", (), {})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer(key, "explicit_absence", strength="mandatory")
        pending = session.assess_candidate("a")["candidate"]["evaluations"][key]
        self.assertIn("a provision you want omitted", pending["reason"])
        self.assertEqual(session.progress()["candidate_count"], 2)
        with patch("tools.licensing_cli._read_line", side_effect=["1", "yes"]), \
                patch("tools.licensing_cli._print_line") as lines:
            self.assertIsNone(_review_opposing_terms(
                snapshot, key, "explicit_absence", "preference", (), {}))
            self.assertIsNone(_review_opposing_terms(
                snapshot, key, "explicit_absence", "mandatory", (), {"activity": "hosting"}))
            confirmation = _review_opposing_terms(snapshot, key, "explicit_absence", "mandatory", (), {})
        self.assertIn("provision to be absent", str(lines.call_args_list))
        for changed in (dict(confirmation, conditions=["Other route"]), dict(confirmation, context={})):
            self.assertEqual(session.revise(key, "explicit_absence",
                applicability_confirmation=changed)["candidate_count"], 2)
        self.assertEqual(session.revise(key, "explicit_absence",
            applicability_confirmation=confirmation)["candidate_count"], 1)
        self.assertEqual(SelectionSession.from_saved(snapshot, session.result()).progress()["candidate_count"], 1)
        def reason():
            return session.assess_candidate("a")["candidate"]["evaluations"][key]["reason"]
        self.assertIn("confirmed applicability", reason())
        session.revise(key, "explicit_absence", context={"activity": "binary-distribution"})
        self.assertNotIn("confirmed applicability", reason())
        self.assertEqual(session.revise(key, "no_preference")["candidate_count"], 2)

    def test_check_search_keeps_original_numbers_and_ignores_requested_conditions(self):
        from tools.licensing_cli import _find_check_terms

        def option(n):
            return {"attribute_id": "use_software", "requested_conditions": ["internal use"],
                    "terms": [{"statement": "Evaluation", "conditions": ["One week"],
                               "limitations": ["Internal   use"] if n % 2 == 0 else [],
                               "example": f"Example {n}", "claim": {"id": "term", "revision": n}}]}
        with patch("tools.licensing_cli._print_line") as output:
            _find_check_terms((option(n) for n in range(1, 19)), "check grant", ["internal", "USE"])
        text = [call.args[0] for call in output.call_args_list]
        self.assertEqual(len(text), 10)
        self.assertIn("check grant 2  Example 2 (use_software, limit, term@2)", text[0])
        self.assertIn("check grant 16  Example 16", text[7])
        self.assertIn("9 of 18 checks", text[8])
        self.assertIn("check grant page 2 find internal USE", text[9])
        with patch("tools.licensing_cli._print_line") as output:
            _find_check_terms((option(n) for n in range(1, 19)), "check grant", ["internal", "USE"], page=2)
        self.assertIn("check grant 18  Example 18", output.call_args_list[0].args[0])
        self.assertEqual(output.call_count, 2)

    def test_unresolved_leader_explains_opposing_findings_without_resolving_them(self):
        keys = ("use_software", "modify_software")
        definitions = tuple(AttributeDefinition(k, "usage", k, 1, ("permit", "prohibit", "no_preference"))
                            for k in keys)
        facts = tuple(AttributeFact(state, statement=statement, limitations=(limit,),
                                    claim={"kind": "claim", "id": state, "revision": 1})
                      for state, statement, limit in (("permit", "Use allowed.", "First limit."),
                                                      ("prohibit", "Use barred.", "Second limit.")))
        candidates = (LicenseCandidate("a", "First", "1", (), {keys[0]: facts, keys[1]: (facts[0],)}),
                      LicenseCandidate("b", "Second", "1", (), {}))
        session = SelectionSession(KnowledgeSnapshot(REVISION, definitions, candidates, "synthetic"))
        for key in keys:
            session.answer(key, "permit", strength="mandatory")
        result = session.result()
        before = encode(result)
        self.assertIsNone(result["recommended"])
        self.assertEqual(result["top_evidence_ids"], ["a"])
        text = _format_selection(result)
        self.assertIn("Unresolved leader for inspection only", text)
        self.assertIn("One finding opposes this requirement", text)
        self.assertIn("permit@1 [supported]: Use allowed.", text)
        self.assertIn("prohibit@1 [conflict]: Use barred.", text)
        self.assertLess(text.index("First limit."), text.index("prohibit@1 [conflict]"))
        self.assertIn("Second limit.", text)
        self.assertEqual(encode(result), before)

    def test_unresolved_leader_keeps_terms_without_printing_full_alternatives(self):
        keys = ("use_software", "modify_software")
        definitions = tuple(AttributeDefinition(k, "usage", k, 1, ("permit", "no_preference"))
                            for k in keys)
        fact = AttributeFact("conditional", conditions=("Only for research.",),
                             claim={"kind": "claim", "id": "research", "revision": 1},
                             projection={"source_predicate": "permission"})
        candidates = (LicenseCandidate("a", "First", "1", (), {keys[0]: (fact,)}),
                      LicenseCandidate("b", "Second", "1", (), {}))
        session = SelectionSession(KnowledgeSnapshot(REVISION, definitions, candidates, "synthetic"))
        for key in keys:
            session.answer(key, "permit", strength="mandatory")
        result = session.result()
        before = encode(result)
        self.assertIsNone(result["recommended"])
        self.assertEqual(result["top_evidence_ids"], ["a"])
        text = _format_selection(result)
        self.assertIn("Unresolved leader for inspection only", text)
        self.assertIn("Only for research.", text)
        self.assertIn("research@1", text)
        self.assertIn("No evidence for this attribute.", text)
        self.assertIn("modify_software", text)
        self.assertIn("Lower-ranked alternative", text)
        self.assertIn("--assess", text)
        self.assertNotIn("Candidate Second (b)", text)
        self.assertIn("Candidate Second (b)", _format_selection(result, detailed=True))
        self.assertEqual(encode(result), before)

    def test_grant_review_keeps_both_roles_and_each_edition_visible(self):
        from tools.licensing_cli import _show_term

        term = "For the first month only."
        pending = "Pending review and selection."
        package = {"edition": "1", "example": "Example", "claim": {"id": "scope", "revision": 1},
                   "candidate_id": "a", "identifiers": [], "statement": "Permission.",
                   "limitations": [term, pending, "No resale."], "context": {"purpose": "trial"},
                   "conditions": [term, pending, "No resale without approval."], "provenance": "Section 2"}
        before = json.dumps(package)
        with patch("tools.licensing_cli._print_line") as output:
            _show_term(1, package)
            _show_term(2, dict(package, candidate_id="b"))
        text = "\n".join(c.args[0] for c in output.call_args_list)
        self.assertEqual(text.count(term), 2)
        self.assertEqual(text.count("Condition and limitation: " + term), 2)
        for value in ("Check the release separately", "Limitation: No resale.", "• No resale without approval.",
                      "Source: Section 2", "purpose: trial", "scope@1"):
            self.assertEqual(text.count(value), 2)
        self.assertEqual(json.dumps(package), before)

    def test_grant_period_examples_are_scoped_and_read_only(self):
        from tools.licensing_cli import _check_conflict

        key = "use_software"
        definition = AttributeDefinition(key, "synthetic", "Allow use?", 1,
                                         ("permit", "conditional", "no_preference"))
        candidates = []
        for code, wording in zip("abcde", ["Version 2.", "Under 32 consecutive calendar days.",
                                           "Report within 30 days.", "Use for 1 year.", "Within 4 weeks."]):
            fact = AttributeFact("conditional", conditions=(wording,),
                                 claim={"kind": "claim", "id": code, "revision": 1},
                                 projection={"source_predicate": "permission"})
            candidates.append(LicenseCandidate(code, code, "1", (), {key: (fact,)}))
        session = SelectionSession(KnowledgeSnapshot(REVISION, (definition,), tuple(candidates), "synthetic"))
        session.answer(key, "permit", strength="mandatory")
        before = session.checkpoint()
        result = session.result()
        self.assertEqual(result["top_evidence_tie_count"], 5)
        self.assertEqual([r["wording"] for r in result["grant_period_examples"]],
                         ["32 consecutive calendar days", "30 days", "1 year"])
        text = _format_selection(result)
        self.assertIn("separate duty", text)
        full = _format_selection(result, detailed=True)
        self.assertIn("Review conditions and evidence with --assess", text)
        self.assertNotIn("Candidate a (a) [", text)
        self.assertIn("Candidate a (a) [", full)
        self.assertIn("32 consecutive calendar days", full)
        self.assertEqual(_format_selection(result), text)
        cmd = "check grant for b on use_software claim b@1"
        self.assertIn(cmd, text)
        with patch("tools.licensing_cli._print_line"), patch("tools.licensing_cli._read_line", return_value=""):
            _check_conflict(session, cmd)
        self.assertEqual(session.checkpoint(), before)
        from tools.licensing_cli import _scope_grant_hint, _show_grant_periods
        with patch("tools.licensing_cli._print_line") as early:
            shown = _scope_grant_hint(session)
        self.assertEqual(shown, result["grant_period_examples"])
        self.assertIn("check grant leaders 2  b ", early.call_args_list[1].args[0])
        self.assertEqual(session.checkpoint(), before)
        with patch("tools.licensing_cli._print_line") as repeated:
            _show_grant_periods(session, previous=shown)
        repeated.assert_not_called()
        with patch("tools.licensing_cli._print_line") as display:
            _show_grant_periods(session)
        lines = [call.args[0] for call in display.call_args_list]
        self.assertEqual(len(lines), 4)
        self.assertIn("check grant leaders 2  b ", lines[1])
        self.assertIn("check grant leaders 3  c ", lines[2])
        self.assertEqual(session.checkpoint(), before)
        with patch("tools.licensing_cli._print_line"), patch(
                "tools.licensing_cli._read_line", side_effect=["", "reject grant"]):
            _check_conflict(session, "check grant leaders 2")
            self.assertEqual(session.checkpoint(), before)
            _check_conflict(session, "check grant leaders 2")
        self.assertEqual(set(session.remaining_ids()), set("acde"))
        with patch("tools.licensing_cli._print_line") as display:
            _show_grant_periods(session, previous=shown)
        self.assertIn("check grant leaders 2  c ", display.call_args_list[1].args[0])
        session.revise(key, "no_preference")
        self.assertNotIn("grant_period_examples", session.result())

    def test_scope_index_preserves_noncontiguous_check_numbers(self):
        from tools.licensing_cli import _check_scope_index

        def entry(**context):
            identity = context.get("material", "unknown")
            return {"terms": [{"context": context, "example": "Shared name",
                               "edition": identity, "candidate_id": "id-" + identity,
                               "statement": "Shown\nonly " + "word " * 70 + "for 32 calendar days.", "conditions": []}]}

        first = entry(material="code", activity="run")
        options = [first, entry(activity="run", material="code"), entry(),
                   entry(activity="run", material="manual"), first]
        with patch("tools.licensing_cli._print_line") as output:
            _check_scope_index(iter(options), "check conflict on use_software")
        lines = [item.args[0] for item in output.call_args_list]
        self.assertEqual(lines[1:-1:2], ["  No scope recorded (1)  #3",
                                      "  activity=run, material=manual (1)  #4",
                                      "  activity=run, material=code (3)  #1-2, 5"])
        self.assertEqual(len(lines), 8)
        for number, line in zip((3, 4, 1), lines[2:-1:2], strict=True):
            edition = {3: "unknown", 4: "manual", 1: "code"}[number]
            self.assertIn(f"check conflict on use_software {number}  Shared name "
                          f"(edition {edition}, ID id-{edition}) (statement)  Shown only", line)
            self.assertTrue(line.endswith("for 32 calendar days."))
        self.assertIn("check conflict on use_software NUMBER", lines[-1])

    def test_leader_checks_follow_current_rank_without_deciding_for_the_user(self):
        from tools.licensing_cli import _check_conflict

        key = "use_software"
        definitions = (AttributeDefinition(key, "synthetic", "Allow use?", 1,
                                           ("permit", "conditional", "no_preference")),
                       AttributeDefinition("modify", "synthetic", "Modify?", 2,
                                           ("permit", "no_preference")))
        def candidate(code, extra):
            grant = AttributeFact("conditional", conditions=("Evaluation for one week.",),
                                  applicability={"activity": "evaluation"},
                                  claim={"kind": "claim", "id": code, "revision": 1},
                                  projection={"source_predicate": "permission"})
            return LicenseCandidate(code, code, "1", (), {key: (grant,), **extra})

        snapshot = KnowledgeSnapshot(REVISION, definitions, (
            candidate("a", {}), candidate("b", {"modify": (AttributeFact("permit"),)})), "synthetic")
        session = SelectionSession(snapshot)
        self.assertEqual(session.leading_check_records(), [])
        session.answer(key, "permit", strength="mandatory")
        self.assertEqual(len(session.leading_check_records()), 2)
        session.answer("modify", "permit", strength="mandatory")
        before = session.checkpoint()
        self.assertEqual([item["id"] for item in session.leading_check_records()], ["b"])
        self.assertEqual(len(list(session.grant_checks())), 2)
        with patch("tools.licensing_cli._print_line") as output, patch("tools.licensing_cli._read_line") as prompt:
            from tools.licensing_cli import _show_leading_grant_checks
            _show_leading_grant_checks(session)
            self.assertIn("Allow use? (1 scope)  check grant leaders on use_software scopes", str(output.call_args_list))
            self.assertNotIn("review examples", str(output.call_args_list))
            _check_conflict(session, "check grant leaders topics")
            _check_conflict(session, "check grant leaders on use_software scopes")
            self.assertIn("activity=evaluation (1)  #1", str(output.call_args_list))
            _check_conflict(session, "check grant on use_software scopes")
            self.assertIn("activity=evaluation (2)  #1-2", str(output.call_args_list))
            examples = [c.args[0] for c in output.call_args_list if "Example only" in c.args[0]]
            self.assertEqual(examples, [
                "    Example only  check grant leaders on use_software 1  b (edition 1, ID b) (first condition)  Evaluation for one week.",
                "    Example only  check grant on use_software 1  b (edition 1, ID b) (first condition)  Evaluation for one week."])
            self.assertNotIn("check grant leaders on use_software review NUMBER NUMBER", str(output.call_args_list))
            self.assertIn("check grant on use_software review NUMBER NUMBER", str(output.call_args_list))
            with self.assertRaises(DataError):
                _check_conflict(session, "check grant leaders scopes")
            self.assertIn("check grant leaders on use_software  Allow use? (1 edition, 1 term)",
                          str(output.call_args_list))
            _check_conflict(session, "check conflict leaders topics")
            _check_conflict(session, "check grant leaders on use_software 2")
            self.assertIn("No such single-term check", str(output.call_args_list))
            _check_conflict(session, "check grant leaders on use_software find ONE week")
            self.assertIn("check grant leaders on use_software 1  b (use_software, condition, b@1)",
                          str(output.call_args_list))
            output.reset_mock()
            _check_conflict(session, "check grant leaders on use_software periods")
            self.assertIn("check grant leaders on use_software 1  b (use_software, condition, b@1)",
                          str(output.call_args_list))
            self.assertIn("Evaluation for one week.", str(output.call_args_list))
            self.assertIn("Text matches in 1 of 1 checks", str(output.call_args_list))
            with self.assertRaises(DataError):
                _check_conflict(session, "check grant periods extra")
            output.reset_mock()
            _check_conflict(session, "check grant leaders on use_software scope EVALUATION")
            self.assertIn("scope activity, b@1", str(output.call_args_list))
            self.assertIn("does not establish applicability", str(output.call_args_list))
            _check_conflict(session, "check grant leaders on use_software page 2 periods")
            self.assertIn("No matches on this page", str(output.call_args_list))
            for invalid in ["page 0 periods", "page 2 1", "page 3 find", "scope", "page -1 scope use"]:
                with self.assertRaises(DataError):
                    _check_conflict(session, "check grant " + invalid)
            _check_conflict(session, "check grant find two years")
            self.assertIn("Text matches in 0 of 2 checks", str(output.call_args_list))
            _check_conflict(session, "check conflict leaders find week")
            self.assertIn("Text matches in 0 of 0 checks", str(output.call_args_list))
            with self.assertRaises(DataError):
                _check_conflict(session, "check grant find")
            prompt.assert_not_called()
        self.assertEqual(session.checkpoint(), before)
        session.revise("modify", "no_preference")
        self.assertEqual(len(session.leading_check_records()), 2)
        # b is now second. Never substitute a different position or revision.
        command = "check grant leaders on use_software claim b@"
        before = session.checkpoint()
        with patch("tools.licensing_cli._print_line") as output, patch(
                "tools.licensing_cli._read_line", return_value="") as prompt:
            for invalid in ("check grant claim b@1", command, command + "01", command + "1 extra"):
                with self.assertRaises(DataError):
                    _check_conflict(session, invalid)
            _check_conflict(session, command + "2")
            prompt.assert_not_called()
            self.assertIn("No such single-term check", str(output.call_args_list))
            _check_conflict(session, command + "1")
            prompt.assert_called_once()
            self.assertEqual(session.checkpoint(), before)
            prompt.return_value = "reject grant"
            _check_conflict(session, command + "1")
            self.assertEqual(set(session.remaining_ids()), {"a"})
            _check_conflict(session, command + "1")
            self.assertEqual(prompt.call_count, 2)

    def test_time_word_search_keeps_original_numbers_and_does_not_count_terms_twice(self):
        from tools.licensing_cli import _find_check_terms
        def check(text, limits=()):
            return {"attribute_id": "usage", "terms": [{
                "statement": text, "conditions": [], "limitations": limits, "example": "Example",
                "claim": {"id": "example", "revision": 1}}]}
        options = [check("Today and yesterday."), check("Less than 32 consecutive calendar DAYS.", ["One year."]),
                   check(None, ["The evaluation period expires."])]
        with patch("tools.licensing_cli._print_line") as output:
            _find_check_terms(options, "check grant", [], periods=True)
        text = str(output.call_args_list)
        self.assertNotIn("check grant 1 ", text)
        self.assertIn("check grant 2 ", text)
        self.assertIn("check grant 3 ", text)
        self.assertIn("32 consecutive calendar DAYS", text)
        self.assertIn("Text matches in 2 of 3 checks", text)
        self.assertIn("does not establish unlimited use", text)

    def test_guided_grant_examples_refresh_after_rejection_and_allow_stopping(self):
        from tools.licensing_cli import _check_conflict, _show_leading_grant_checks

        keys = ("use_software", "modify_software")
        definitions = tuple(AttributeDefinition(k, "sample", k, 1,
                            ("permit", "conditional", "no_preference")) for k in keys)

        def candidate(name):
            facts = {k: (AttributeFact("conditional", conditions=("Trial only.",),
                         applicability={"activity": name}, statement="Offer " + name,
                         claim={"kind": "claim", "id": name + k, "revision": 1},
                         projection={"source_predicate": "permission"}),) for k in keys}
            return LicenseCandidate(name, name, "1", (), facts)

        snapshot = KnowledgeSnapshot(REVISION, definitions,
                                     tuple(candidate(n) for n in "abc"), "synthetic")
        command = "check grant leaders review examples"
        for last, remaining in (("stop", {"b", "c"}), ("", {"b", "c"}),
                                ("reject grants 3", {"b", "c"}), ("reject grants 1", {"c"})):
            session = SelectionSession(snapshot)
            for key in keys:
                session.answer(key, "permit", strength="mandatory")
            with self.subTest(last=last), patch("tools.licensing_cli._print_line") as output, \
                    patch("tools.licensing_cli._read_line", side_effect=["reject grants 1", last]) as prompt, \
                    patch("tools.licensing_cli._show_term") as show:
                _show_leading_grant_checks(session)
                self.assertIn(command, str(output.call_args_list))
                self.assertIn("6 examples across 2 topics now", str(output.call_args_list))
                progress = _check_conflict(session, command)
                self.assertEqual(prompt.call_count, 2)
                self.assertEqual([c.args[1]["candidate_id"] for c in show.call_args_list], list("abcbc"))
                self.assertEqual(progress["candidate_count"], len(remaining))
                self.assertEqual(session.remaining_ids(), remaining)
                self.assertEqual(SelectionSession.from_checkpoint(snapshot, session.checkpoint()).remaining_ids(),
                                 remaining)

        for second in ("Research.", "Research only."):
            session = SelectionSession(snapshot)
            for key, condition in zip(keys, ("Research.", second)):
                session.answer(key, "conditional", strength="mandatory", conditions=[condition])
            before = session.checkpoint()
            with self.subTest(second=second), patch("tools.licensing_cli._print_line") as output, \
                    patch("tools.licensing_cli._read_line", side_effect=["", "limits", "stop"]) as prompt:
                _check_conflict(session, command)
                lines = [c.args[0] for c in output.call_args_list if c.args]
                self.assertEqual(prompt.call_count, 3)
                same = second == "Research."
                self.assertEqual(sum("Same requirements" in line for line in lines), int(same))
                shown = [line for line in lines if line.startswith("You want permission")]
                self.assertEqual(len(shown), 2 if same else 3)
                self.assertEqual(shown[-1], shown[-2])
                self.assertEqual(shown[0] == shown[-1], same)
                self.assertEqual(session.checkpoint(), before)

    def test_scope_examples_warn_when_only_findings_or_limits_differ(self):
        from tools.licensing_cli import _check_conflict

        key = "use_software"
        definition = AttributeDefinition(key, "sample", "Run it?", 1,
                                         ("permit", "conditional", "no_preference"))

        def candidate(name, scope="study"):
            grant = AttributeFact("conditional", conditions=("For research.",),
                                  applicability={"activity": scope},
                                  statement="Limited offer." if name == "b" else "Offer.",
                                  limitations=("Limit B." if name == "c" else "Limit A.",),
                                  claim={"kind": "claim", "id": name, "revision": 1},
                                  projection={"source_predicate": "permission"})
            return LicenseCandidate(name, name, "1", (), {key: (grant,)})

        snapshot = KnowledgeSnapshot(REVISION, (definition,),
                                     (candidate("a"), candidate("b"), candidate("c"), candidate("d", "trial")),
                                     "synthetic")
        session = SelectionSession(snapshot)
        session.answer(key, "conditional", strength="mandatory", conditions=["Research."])
        before = session.checkpoint()
        with patch("tools.licensing_cli._print_line") as display, patch("tools.licensing_cli._read_line", return_value=""):
            _check_conflict(session, f"check grant leaders on {key} review examples")
        shown = str(display.call_args_list)
        self.assertIn("conditions 0, findings 1, limitations 1", shown)
        self.assertNotIn("Limited offer.", shown)
        self.assertEqual(session.checkpoint(), before)

    def test_focused_review_recomputes_other_scope_without_erasing_a_prior_skip(self):
        from tools.licensing_cli import _check_conflict

        keys = ("modify_software", "commercial_use")
        definitions = tuple(AttributeDefinition(key, "sample", key, 1,
                                                ("permit", "conditional", "no_preference"))
                            for key in keys)
        candidates = []
        for name in ("a", "b", "c"):
            facts = {}
            for key in keys:
                scope = ({"activity": name} if key == "modify_software"
                         else {"expression": "edition-a"} if name == "a" else {"activity": "business"})
                fact = AttributeFact("conditional", conditions=(name + " terms.",), applicability=scope,
                                     claim={"kind": "claim", "id": name + key, "revision": 1},
                                     projection={"source_predicate": "permission"})
                facts[key] = (fact,)
            candidates.append(LicenseCandidate(name, name, "1", (), facts))
        snapshot = KnowledgeSnapshot(REVISION, definitions, tuple(candidates), "synthetic")
        for skip_first in (False, True):
            session = SelectionSession(snapshot)
            for key in keys:
                session.answer(key, "conditional", strength="mandatory", conditions=["Research only."])
            checklist = session.scope_checklist()
            self.assertIn("expression", next(g for g in checklist
                                             if g["attribute_id"] == "commercial_use")["dimensions"])
            if skip_first:
                session.leave_scope_uncertain(checklist)
            with patch("tools.licensing_cli._print_line"), patch(
                    "tools.licensing_cli._read_line", return_value="reject grants 1"):
                _check_conflict(session, "check grant leaders on modify_software review examples")
            self.assertEqual(session.remaining_ids(), {"b", "c"})
            if not skip_first:
                session.leave_scope_uncertain(session.scope_checklist())
            saved = session.checkpoint()
            self.assertEqual({"attribute_id": "commercial_use", "dimension": "expression"}
                             in saved["applicability_skips"], skip_first)
            restored = SelectionSession.from_checkpoint(snapshot, saved)
            self.assertEqual(restored.checkpoint(), saved)
            self.assertEqual(restored.remaining_ids(), {"b", "c"})

    def test_review_scope_examples_rejects_only_explicit_displayed_grants(self):
        from tools.licensing_cli import _check_conflict

        key = "use_software"
        definition = AttributeDefinition(key, "sample", "Run it?", 1,
                                         ("permit", "conditional", "no_preference"))
        def candidate(name, scope):
            grant = AttributeFact("conditional", conditions=(name + " purpose.",),
                                  applicability={"activity": scope}, statement="Offer " + name,
                                  limitations=("Limit " + name,),
                                  claim={"kind": "claim", "id": name, "revision": 1},
                                  projection={"source_predicate": "permission"})
            return LicenseCandidate(name, name, "1", (), {key: (grant,)})
        snapshot = KnowledgeSnapshot(REVISION, (definition,),
                                     (candidate("a", "study"), candidate("b", "study"),
                                      candidate("c", "trial"), candidate("d", "deploy")), "synthetic")
        for focus in ("", " leaders"):
            session = SelectionSession(snapshot)
            session.answer(key, "conditional", strength="mandatory", conditions=["Research."])
            start = session.checkpoint()
            command = f"check grant{focus} on {key} review examples"
            index = f"check grant{focus} on {key} scopes"
            with patch("tools.licensing_cli._print_line") as messages:
                _check_conflict(session, index)
                self.assertIn(command, str(messages.call_args_list))
                messages.reset_mock()
                with patch.object(session, "shortlist_grant_options", return_value={}):
                    _check_conflict(session, index)
                self.assertNotIn(command, str(messages.call_args_list))
            with patch("tools.licensing_cli._print_line") as display:
                from tools.licensing_cli import _show_leading_grant_checks
                _show_leading_grant_checks(session)
                self.assertIn("Run it? (3 scopes across 4 offers)  check grant leaders on use_software review examples",
                              str(display.call_args_list))
                self.assertIn("Other offers in that scope can have different terms", str(display.call_args_list))
                self.assertEqual(session.checkpoint(), start)
                for reply in ("", "reject grants 1 2", "reject grants 1 1", "reject grants 01",
                              "reject grants 0", "reject grants", "reject grants all", "reject grant 1"):
                    with patch("tools.licensing_cli._read_line", return_value=reply):
                        if reply:
                            with self.assertRaises(DataError):
                                _check_conflict(session, command)
                        else:
                            _check_conflict(session, command)
                    self.assertEqual(session.checkpoint(), start)
                with patch("tools.licensing_cli._read_line", side_effect=EOFError):
                    with self.assertRaises(EOFError):
                        _check_conflict(session, command)
                self.assertEqual(session.checkpoint(), start)
                display.reset_mock()
                def decide(prompt):
                    shown = str(display.call_args_list)
                    for text in ("Research.", "1. a", "3. c", "4. d", "Offer a", "Limit c", "d purpose.", "c@1"):
                        self.assertIn(text, shown)
                    self.assertIn("Showing 3 of 4 offers", shown)
                    self.assertIn("conditions 1, findings 1, limitations 1", shown)
                    self.assertIn(index, shown)
                    self.assertNotIn("Offer b", shown)
                    return "reject grants 3 1"
                with patch("tools.licensing_cli._read_line", side_effect=decide) as prompt:
                    _check_conflict(session, command)
                prompt.assert_called_once()
            self.assertEqual(session.remaining_ids(), {"b", "d"})
            restored = SelectionSession.from_checkpoint(snapshot, session.checkpoint())
            self.assertEqual(restored.remaining_ids(), {"b", "d"})
            self.assertEqual([c["claim"]["id"] for c in restored.answers[key].applicability_confirmation],
                             ["c", "a"])

    def test_unresolved_pair_review_order_is_stable_across_interviews(self):
        from tools.licensing_cli import _show_leading_grant_checks, _review_leading_examples, _scope_grant_hint
        keys = ("hard", "simple", "other", "missing")
        definitions = tuple(AttributeDefinition(key, "sample", "Check " + key + "?",
                            3 if key == "hard" else 1, ("permit", "conditional", "no_preference"))
                            for key in keys)
        candidates = []
        for name in ("a", "b"):
            facts = {key: (AttributeFact("conditional", conditions=(name + " only",),
                          applicability={"activity": name},
                          claim={"kind": "claim", "id": name + key, "revision": 1},
                          projection={"source_predicate": "permission"}),) for key in keys[:-1]}
            candidates.append(LicenseCandidate(name, name, "1", (), facts))
        snap = KnowledgeSnapshot(REVISION, definitions, tuple(candidates), "synthetic")
        for order in (keys, keys[::-1]):
            session = SelectionSession(snap)
            for key in order:
                session.answer(key, "permit", strength="mandatory")
            before = session.checkpoint()
            pair = session.result()["unresolved_grant_pair"]
            self.assertEqual(pair["attribute_ids"], ["simple", "other", "hard"])
            with patch("tools.licensing_cli._print_line") as hint:
                _scope_grant_hint(session)
            self.assertIn("check grant leaders on simple review examples", hint.call_args.args[0])
            self.assertEqual(session.checkpoint(), before)
            with patch("tools.licensing_cli._print_line") as display, patch(
                    "tools.licensing_cli._read_line", return_value="stop"):
                _show_leading_grant_checks(session)
                _review_leading_examples(session)
            lines = [call.args[0] for call in display.call_args_list if call.args]
            self.assertTrue(any("check grant between a b on simple" in line for line in lines))
            self.assertIn("simple", next(line for line in lines if line.startswith("Reviewing ")))
            self.assertEqual(before, session.checkpoint())

    def test_two_unresolved_leaders_can_review_grants_without_assuming_a_match(self):
        from tools.licensing_cli import _check_conflict
        definitions = tuple(AttributeDefinition(key, "sample", "Allowed?", 1,
                            ("permit", "conditional", "no_preference")) for key in ("use", "share"))
        candidates = []
        for name, condition in (("a", "For 31 days."), ("b", "For internal purposes.")):
            fact = AttributeFact("conditional", conditions=(condition,),
                                 claim={"kind": "claim", "id": name, "revision": 1},
                                 projection={"source_predicate": "permission"})
            candidates.append(LicenseCandidate(name, name, "1", (), {"use": (fact,)}))
        session = SelectionSession(KnowledgeSnapshot(REVISION, definitions, tuple(candidates), "synthetic"))
        for key in ("use", "share"):
            session.answer(key, "permit", strength="mandatory")
        before = session.checkpoint()
        result = session.result()
        self.assertEqual(result["unresolved_grant_pair"]["attribute_ids"], ["use"])
        self.assertEqual(result["grant_period_examples"][0]["wording"], "31 days")
        command = "check grant between a b on use"
        self.assertIn(command, _format_selection(result))
        from tools.licensing_cli import _scope_grant_hint
        with patch("tools.licensing_cli._print_line") as hint:
            _scope_grant_hint(session)
        self.assertIn(command, hint.call_args.args[0])
        with patch("tools.licensing_cli._print_line"), patch("tools.licensing_cli._read_line", return_value=""):
            _check_conflict(session, command)
        self.assertEqual(session.checkpoint(), before)
        self.assertIsNone(session.result()["recommended"])

    def test_paired_grants_require_separate_decisions_and_preserve_prior_reviews(self):
        from tools.licensing_cli import _check_conflict, _compare_remaining, _pair_summary
        key = "use_software"
        definition = AttributeDefinition(key, "sample", "Run it?", 1,
                                         ("permit", "conditional", "no_preference"))
        def candidate(name):
            grant = AttributeFact("conditional", conditions=(name + " purpose.",),
                                  claim={"kind": "claim", "id": name, "revision": 1},
                                  projection={"source_predicate": "permission"})
            return LicenseCandidate(name, name, "1", (), {key: (grant,)})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), tuple(map(candidate, "abc")), "synthetic")
        shortlist = SelectionSession(snapshot)
        shortlist.answer(key, "conditional", strength="mandatory", conditions=["Research."])
        start = shortlist.checkpoint()
        for focus in ("", " leaders"):
            numbered = SelectionSession.from_checkpoint(snapshot, start)
            prefix = f"check grant{focus} on {key} review "
            with patch("tools.licensing_cli._print_line") as display:
                with patch("tools.licensing_cli._read_line", side_effect=AssertionError):
                    for invalid in ("1", "1 1", "1 0", "2 4", "-1 3", "1 03", "2 a"):
                        with self.assertRaises(DataError):
                            _check_conflict(numbered, prefix + invalid)
                with patch("tools.licensing_cli._read_line", side_effect=["reject grant", EOFError]):
                    with self.assertRaises(EOFError):
                        _check_conflict(numbered, prefix + "3 1")
                self.assertEqual(start, numbered.checkpoint())
                with patch("tools.licensing_cli._read_line", side_effect=["reject grant", "reject gran"]):
                    with self.assertRaisesRegex(DataError, "No decisions recorded"):
                        _check_conflict(numbered, prefix + "3 1")
                self.assertEqual(start, numbered.checkpoint())
                with patch("tools.licensing_cli._read_line", side_effect=["reject grant", ""]):
                    _check_conflict(numbered, prefix + "3 1")
                self.assertIn("1 of 2  c", str(display.call_args_list))
                self.assertEqual(numbered.remaining_ids(), {"a", "b"})
                self.assertEqual(SelectionSession.from_checkpoint(snapshot, numbered.checkpoint()).remaining_ids(),
                                 {"a", "b"})
        command = f"check grant among c a b on {key}"
        with patch("tools.licensing_cli._print_line") as output:
            for invalid in ("a b", "a b a", "a b unknown"):
                with self.assertRaises(DataError):
                    _check_conflict(shortlist, f"check grant among {invalid} on {key}")
            with patch("tools.licensing_cli._read_line", side_effect=["reject grant", "", EOFError]):
                with self.assertRaises(EOFError):
                    _check_conflict(shortlist, command)
            self.assertEqual(start, shortlist.checkpoint())
            with patch("tools.licensing_cli._read_line", side_effect=["reject grant", "", "reject grant"]):
                _check_conflict(shortlist, command)
            self.assertIn("2 of 3  a", str(output.call_args_list))
            self.assertEqual(shortlist.remaining_ids(), {"a"})
            self.assertEqual(SelectionSession.from_checkpoint(snapshot, shortlist.checkpoint()).remaining_ids(), {"a"})
        for first, second in (("a", "b"), ("b", "a")):
            session = SelectionSession(snapshot)
            session.answer(key, "conditional", strength="mandatory", conditions=["Research."])
            before = session.checkpoint()
            command = f"check grant between {first} {second} on {key}"
            with self.assertRaises(DataError):
                _check_conflict(session, f"check grant between {first} {first} on {key}")
            with patch("tools.licensing_cli._print_line"), patch(
                    "tools.licensing_cli._read_line", side_effect=["reject grant", EOFError]):
                with self.assertRaises(EOFError):
                    _check_conflict(session, command)
            self.assertEqual(session.checkpoint(), before)
            pair = _compare_remaining(session, [first, second], attribute=key)
            self.assertIn(command, _pair_summary(pair))
            full = _compare_remaining(session, [first, second])
            self.assertEqual(full["paired_grant_reviews"], [pair["paired_grant_review"]])
            self.assertEqual(_pair_summary(full).count(command), 1)
            self.assertEqual(session.checkpoint(), before)
            with patch("tools.licensing_cli._print_line") as output, patch(
                    "tools.licensing_cli._read_line", side_effect=["", "", "reject grant", "", "reject grant",
                                                                 "reject grant"]) as prompt:
                self.assertIsNone(_check_conflict(session, command))
                self.assertEqual(session.checkpoint(), before)
                _check_conflict(session, command)
                self.assertEqual(session.remaining_ids(), {second, "c"})
                with self.assertRaises(DataError):
                    _check_conflict(session, command)
                _check_conflict(session, f"check grant between c {second} on {key}")
                self.assertEqual(prompt.call_count, 6)
                self.assertIn("Research.", str(output.call_args_list))
            restored = SelectionSession.from_checkpoint(snapshot, session.checkpoint())
            self.assertEqual(restored.remaining_ids(), set())
            self.assertEqual(len(restored.rejected_grant_evidence(key)), 3)

    def test_required_permission_can_reject_an_insufficient_offer_without_asserting_prohibition(self):
        from tools.licensing_cli import _review_edition, _format_assessment, _compare_remaining

        key = "use_software"
        definition = AttributeDefinition(key, "synthetic", "Allow use?", 1,
                                         ("permit", "prohibit", "conditional", "no_preference"))
        grant = AttributeFact("conditional", conditions=("Evaluation for one week.",),
                              applicability={"activity": "evaluation"},
                              claim={"kind": "claim", "id": "evaluation", "revision": 1},
                              projection={"source_predicate": "permission"})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            LicenseCandidate("a", "Limited", "1", (), {key: (grant,)}),
            LicenseCandidate("b", "Other", "1", (), {}),
            LicenseCandidate("c", "Multiple", "1", (), {key: (grant, AttributeFact("unresolved"))})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer(key, "permit", strength="mandatory")
        from tools.licensing_cli import _check_conflict, _format_selection
        before = session.checkpoint()
        checks = list(session.grant_checks())
        self.assertEqual([x["terms"][0]["candidate_id"] for x in checks], ["a"])
        self.assertEqual(list(session.grant_checks(candidate_id="c")), [])
        self.assertEqual(session.result()["first_grant_check"], checks[0])
        with patch("tools.licensing_cli._print_line") as output, patch("tools.licensing_cli._read_line") as prompt:
            _check_conflict(session, "check grant for a topics")
            self.assertIn("check grant for a on use_software  Allow use? (1 edition, 1 term)",
                          str(output.call_args_list))
            _check_conflict(session, "check grant for c topics")
            self.assertIn("No single-term checks", str(output.call_args_list))
            for command_line in ("check grant on", "check grant on unknown", "check grant on use_software 0",
                                 "check grant for a on use_software 2 extra"):
                with self.assertRaises(DataError):
                    _check_conflict(session, command_line)
            prompt.assert_not_called()
        self.assertEqual(before, session.checkpoint())
        self.assertIn("check grant for a on use_software claim evaluation@1", _format_selection(session.result()))
        with patch("tools.licensing_cli._read_line", side_effect=["", "yes", "reject grant"]), patch(
                "tools.licensing_cli._print_line") as lines:
            self.assertIsNone(_check_conflict(session, "check grant"))
            self.assertIsNone(_check_conflict(session, "check grant for a"))
            self.assertIn("This offer may meet your needs.", str(lines.call_args_list))
            self.assertIn("Evaluation for one week.", str(lines.call_args_list))
            self.assertEqual(before, session.checkpoint())
            guided = SelectionSession.from_checkpoint(snapshot, before)
            _check_conflict(guided, "check grant for a on use_software 1")
            self.assertEqual(guided.remaining_ids(), {"b", "c"})
            self.assertEqual(list(guided.grant_checks()), [])
            self.assertEqual(SelectionSession.from_checkpoint(snapshot, guided.checkpoint()).remaining_ids(), {"b", "c"})
        command = "review a use_software grant"
        self.assertIn(command, _format_assessment(session.assess_candidate("a")))
        self.assertNotIn("grant_reviews", session.assess_candidate("b"))
        before = session.checkpoint()
        from tools.licensing_cli import _pair_summary
        for order in (["a", "b"], ["b", "a"]):
            pair = _compare_remaining(session, order, attribute=key)
            self.assertEqual(pair["review_options"], [
                {"candidate_id": "a", "attribute_id": key, "kind": "grant", "claims": [grant.claim]}])
            self.assertIn(command, _pair_summary(pair))
        self.assertNotIn("review_options", _compare_remaining(session, ["a", "a"]))
        self.assertEqual(before, session.checkpoint())
        for choice in ("", "yes", "reject grant"):
            with patch("tools.licensing_cli._read_line", side_effect=["1", choice]), patch(
                    "tools.licensing_cli._print_line") as lines:
                _review_edition(session, command)
            self.assertIn("Evaluation for one week.", str(lines.call_args_list))
            self.assertIn("purpose, duration", str(lines.call_args_list))
            if choice != "reject grant":
                self.assertEqual(before, session.checkpoint())
        self.assertEqual(session.remaining_ids(), {"b", "c"})
        separate = SelectionSession.from_checkpoint(snapshot, before)
        with patch("tools.licensing_cli._read_line", side_effect=["1", "reject grant"]), patch(
                "tools.licensing_cli._print_line") as lines:
            _review_edition(separate, "review c use_software grant")
        self.assertIn("Another finding may apply", str(lines.call_args_list))
        self.assertIn("c", separate.remaining_ids())
        view = separate.assess_candidate("c")
        self.assertIn("Changing scope clears all grant rejections", _format_assessment(view))
        preview, = view["scope_previews"]
        option, = preview["options"]
        self.assertTrue(option["clears_term_decisions"])
        self.assertEqual(option["details"], {"activity": "evaluation"})
        self.assertTrue(separate.answers[key].applicability_confirmation)
        separate.answer_applicability(key, "activity", "evaluation")
        self.assertIsNone(separate.answers[key].applicability_confirmation)
        self.assertIn("a", separate.remaining_ids())
        actual = separate.assess_candidate("c")["candidate"]["evaluations"][key]
        self.assertEqual((actual["outcome"], actual["reason"]), (option["outcome"], option["reason"]))
        restored = SelectionSession.from_saved(snapshot, session.result())
        self.assertIn("You rejected a specific grant",
                      restored.assess_candidate("c")["candidate"]["evaluations"][key]["reason"])
        from tools.licensing_cli import _pair_summary
        for order, side, other in ((["c", "b"], "left", "right"), (["b", "c"], "right", "left")):
            pair = _compare_remaining(restored, order)
            self.assertNotIn("review_options", pair)
            row, = pair["rows"]
            self.assertEqual(row[side + "_evaluation"]["outcome"], "unknown")
            self.assertEqual(row[other + "_evaluation"]["outcome"], "unknown")
            self.assertNotIn("rejected_grants", row[other + "_evaluation"])
            rejected, = row[side + "_evaluation"]["rejected_grants"]
            self.assertEqual(rejected["claim"], dict(grant.claim))
            for detailed in (True, False):
                text = _pair_summary(pair, detailed=detailed)
                self.assertIn("Grant you rejected for Multiple — evaluation@1 (activity=evaluation)", text)
                self.assertNotIn("Grant you rejected for Other", text)
            rejected["context"].clear()
            self.assertEqual(restored.checkpoint(), session.checkpoint())
        pair = _compare_remaining(restored, ["a", "b"], include_excluded=True)
        self.assertIn("does not establish a prohibition", str(pair["eligibility"]))
        decision, = restored.answers[key].applicability_confirmation
        self.assertEqual(decision["requested_conditions"], [])
        for change in ({"context": {}}, {"requested_conditions": ["Trial."]}, {"confirmed": True},
                       {"conditions": ["Something else."]}, {"claim": dict(grant.claim, revision=2)}):
            with self.assertRaises(DataError):
                restored.revise(key, "permit", applicability_confirmation={**decision, **change})
        with self.assertRaises(DataError):
            restored.revise(key, "prohibit", applicability_confirmation=decision)
        restored.revise(key, "permit", strength="preference")
        self.assertNotIn("grant_reviews", restored.assess_candidate("a"))
        self.assertEqual(len(restored.remaining_ids()), 3)

    def test_conditional_grant_review_requires_exact_explicit_rejection_and_preserves_limits(self):
        from tools.licensing_cli import _review_edition, _format_assessment
        from tools.selection_engine import _confirmed_scope
        key = "commercial_use"
        definition = AttributeDefinition(key, "synthetic", "Allow commercial use?", 1,
                                         ("permit", "prohibit", "conditional", "no_preference"))
        grant = AttributeFact("permit", conditions=("Under this offer.",),
                              applicability={"activity": "paid-use"},
                              claim={"kind": "claim", "id": "business-grant", "revision": 1},
                              projection={"source_predicate": "permission"})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            LicenseCandidate("a", "Example", "1", (), {key: (grant,)}),
            LicenseCandidate("b", "Unknown", "1", (), {})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer(key, "conditional", strength="mandatory", conditions=["Trial only."])
        before = session.checkpoint()
        command = "review a commercial_use grant"
        assessment = session.assess_candidate("a")
        self.assertIn(command, _format_assessment(assessment))
        self.assertFalse(assessment["pending_term_reviews"])
        for choice in ("", "yes", "reject grant"):
            with patch("tools.licensing_cli._read_line", side_effect=["1", choice]), \
                    patch("tools.licensing_cli._print_line") as lines:
                _review_edition(session, command)
            self.assertIn("Trial only.", str(lines.call_args_list))
            if choice != "reject grant":
                self.assertEqual(before, session.checkpoint())
        self.assertEqual(set(session.remaining_ids()), {"b"})
        answer = session.answers[key]
        self.assertIsNone(_confirmed_scope(grant, answer))
        self.assertEqual(answer.state, "conditional")
        self.assertEqual(set(SelectionSession.from_saved(snapshot, session.result()).remaining_ids()), {"b"})
        from tools.licensing_cli import _compare_remaining, _pair_summary
        saved = session.checkpoint()
        report = _compare_remaining(session, ["a", "b"], include_excluded=True)
        reverse = _compare_remaining(session, ["b", "a"], include_excluded=True)
        self.assertEqual(report["eligibility"]["left"], reverse["eligibility"]["right"])
        conflict, = report["eligibility"]["left"]["mandatory_conflicts"]
        self.assertEqual(conflict["rejected_grants"], [dict(grant.claim)])
        self.assertEqual(conflict["conditions"], ["Trial only."])
        self.assertIn("Grant you rejected: business-grant@1", _pair_summary(report))
        self.assertIn("Whether its conditions apply remains open", _pair_summary(reverse))
        self.assertEqual(session.checkpoint(), saved)
        decision, = answer.applicability_confirmation
        for change in ({"conditions": ["Changed."]}, {"context": {}}, {"requested_conditions": ["Other."]},
                       {"confirmed": True}, {"reject_grant": False}):
            with self.assertRaises(DataError):
                session.revise(key, "conditional", applicability_confirmation={**decision, **change})
        with self.assertRaises(DataError):
            session.revise(key, "conditional", conditions=["Different."], applicability_confirmation=decision)
        with self.assertRaises(DataError):
            session.revise(key, "conditional", applicability_confirmation={
                "claim": dict(grant.claim), "context": dict(grant.applicability), "confirmed": True,
                "conditions": list(grant.conditions), "overlap": {"state": "permit", "conditions": ["Trial only."]}})
        session.revise(key, "conditional", strength="preference")
        self.assertNotIn("grant_reviews", session.assess_candidate("a"))
        self.assertEqual(len(session.remaining_ids()), 2)

    def test_guided_conflict_checks_skip_ambiguous_siblings_and_require_an_explicit_answer(self):
        from tools.licensing_cli import _check_conflict, _format_selection

        key = "redistribute_source"
        definition = AttributeDefinition(key, "synthetic", "Share source?", 1,
                                         ("permit", "prohibit", "conditional", "no_preference"))
        fact = AttributeFact("conditional", conditions=("Include the notice.",),
                             applicability={"material": "source"},
                             claim={"kind": "claim", "id": "source-grant", "revision": 1},
                             projection={"source_predicate": "permission"})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            LicenseCandidate("a", "First", "1", (), {key: (fact,)}),
            LicenseCandidate("b", "Second", "1", ("Alias",), {key: (replace(fact, claim=dict(fact.claim, id="other")),)}),
            LicenseCandidate("c", "Mixed", "1", (), {key: (fact, AttributeFact("unresolved"))})), "synthetic")
        session = SelectionSession(snapshot)
        session.answer(key, "prohibit", strength="preference")
        self.assertEqual(list(session.conflict_checks()), [])
        session.revise(key, "prohibit", strength="mandatory")
        before = session.checkpoint()
        self.assertEqual([r["terms"][0]["candidate_id"] for r in session.conflict_checks()], ["a", "b"])
        report = session.result()
        self.assertIn("check conflict for a on redistribute_source claim source-grant@1", _format_selection(report))
        self.assertEqual(report["first_conflict_check"]["terms"][0]["candidate_id"], "a")
        edited = SelectionSession.from_checkpoint(snapshot, before)
        command = "check conflict for a on redistribute_source claim source-grant@1"
        with patch("tools.licensing_cli._print_line") as messages, patch(
                "tools.licensing_cli._read_line", side_effect=["yes"]):
            _check_conflict(edited, command)
            self.assertEqual(next(edited.conflict_checks())["terms"][0]["candidate_id"], "b")
            saved = edited.checkpoint()
            _check_conflict(edited, command)
            self.assertIn("No such single-term check remains", str(messages.call_args_list))
            self.assertEqual(edited.checkpoint(), saved)
        with patch("tools.licensing_cli._print_line") as output, patch("tools.licensing_cli._read_line", return_value=""):
            _check_conflict(session, "check conflict topics")
            self.assertIn("2 editions, 2 terms", str(output.call_args_list))
            _check_conflict(session, "check conflict on redistribute_source")
            self.assertIn("check conflict on redistribute_source 2", str(output.call_args_list))
            _check_conflict(session, "check conflict for Alias topics")
            self.assertIn("check conflict for b on redistribute_source", str(output.call_args_list))
            self.assertEqual(session.checkpoint(), before)
        with patch("tools.licensing_cli._print_line") as lines, patch(
                "tools.licensing_cli._read_line", side_effect=["", "", "yes"]):
            self.assertIsNone(_check_conflict(session, "check conflict for alias"))
            self.assertNotIn("check conflict for b 2", str(lines.call_args_list))
            self.assertIn("No later single-term check", str(lines.call_args_list))
            self.assertIn("Second", str(lines.call_args_list))
            self.assertIsNone(_check_conflict(session, "check conflict"))
            self.assertIn("check conflict 2", str(lines.call_args_list))
            self.assertIn("Include the notice.", str(lines.call_args_list))
            self.assertEqual(session.checkpoint(), before)
            _check_conflict(session, "check conflict 2")
            self.assertEqual(session.remaining_ids(), {"a", "c"})
            self.assertIsNone(_check_conflict(session, "check conflict 2"))
        self.assertEqual(SelectionSession.from_checkpoint(snapshot, session.checkpoint()).remaining_ids(), {"a", "c"})
        session.revise(key, "no_preference")
        self.assertNotIn("first_conflict_check", session.result())

    def test_reject_exact_grant_does_not_confirm_applicability(self):
        from tools.licensing_cli import _confirm_scoped_conflict
        from tools.selection_engine import _confirmed_scope

        key = "redistribute_source"
        definition = AttributeDefinition(key, "synthetic", "Share source?", 1,
                                         ("permit", "prohibit", "conditional", "no_preference"))
        fact = AttributeFact("conditional", conditions=("Include the notice.",),
                             applicability={"material": "source"},
                             claim={"kind": "claim", "id": "source-grant", "revision": 1},
                             projection={"source_predicate": "permission"})
        snapshot = KnowledgeSnapshot(REVISION, (definition,), (
            LicenseCandidate("a", "A", "1", (), {key: (fact,)}),
            LicenseCandidate("b", "B", "1", (), {key: (replace(fact, claim=dict(fact.claim, id="other")),)}),
            LicenseCandidate("c", "C", "1", (), {})), "synthetic")
        with (patch("tools.licensing_cli._read_line", side_effect=["1", "reject grant"]),
              patch("tools.licensing_cli._print_line")):
            rejection = _confirm_scoped_conflict(snapshot, key, "prohibit")
        self.assertNotIn("confirmed", rejection)
        self.assertTrue(rejection["reject_grant"])
        session = SelectionSession(snapshot)
        self.assertEqual(session.answer(key, "prohibit", strength="mandatory")["candidate_count"], 3)
        from tools.licensing_cli import _compare_remaining, _pair_summary
        pair = _compare_remaining(session, ["a", "c"])
        option, = pair["review_options"]
        self.assertEqual(option["kind"], "opposing_term")
        self.assertIn("review a redistribute_source", _pair_summary(pair))
        result = session.revise(key, "prohibit", applicability_confirmation=rejection)
        after = _compare_remaining(session, ["a", "b"], include_excluded=True)
        self.assertEqual([o["candidate_id"] for o in after["review_options"]], ["b"])
        self.assertEqual(result["candidate_count"], 2)
        self.assertIsNone(_confirmed_scope(fact, session.answers[key]))
        restored = SelectionSession.from_saved(snapshot, session.result())
        outcome = restored.assess_candidate("a")["candidate"]["evaluations"][key]
        self.assertEqual(outcome["outcome"], "conflict")
        self.assertIn("rejected the recorded grant", outcome["reason"])
        self.assertEqual(restored.revise(key, "prohibit")["candidate_count"], 3)
        before = session.result()
        for change in ({"conditions": ["Different term."]}, {"context": {"material": "binary"}}):
            with self.assertRaisesRegex(DataError, "rejected grant must match"):
                session.revise(key, "prohibit", applicability_confirmation={**rejection, **change})
        with self.assertRaisesRegex(DataError, "rejected grant must match"):
            session.revise(key, "prohibit", context={"material": "binary"},
                           applicability_confirmation=rejection)
        self.assertEqual(session.result(), before)
        for invalid in (dict(rejection, confirmed=True), dict(rejection, reject_grant=False)):
            with self.assertRaises(DataError):
                session.revise(key, "prohibit", applicability_confirmation=invalid)
        with self.assertRaises(DataError):
            session.revise(key, "prohibit", strength="preference", applicability_confirmation=rejection)

    def test_confirmed_permission_can_conflict_with_a_mandatory_ban(self):
        from tools.licensing_cli import _confirm_scoped_conflict, _review_opposing_terms

        key = "redistribute_binary"
        definition = AttributeDefinition(key, "synthetic", "Share binaries?", 1,
                                         ("permit", "prohibit", "conditional", "no_preference"))
        claim = {"kind": "claim", "id": "grant", "revision": 1}
        context = {"activity": "redistribute", "material": "binaries"}
        fact = AttributeFact("conditional", conditions=("Keep the notice.",),
                             applicability=context, claim=claim,
                             projection={"source_predicate": "permission"})

        def model(*facts):
            return KnowledgeSnapshot(REVISION, (definition,), (
                LicenseCandidate("a", "Example", "1", (), {key: facts}),
                LicenseCandidate("b", "Other", "2", (), {})), "synthetic")

        with (patch("tools.licensing_cli._read_line", side_effect=["1", "yes"]),
              patch("tools.licensing_cli._print_line") as display):
            confirmation = _review_opposing_terms(model(fact), key, "prohibit", "mandatory",
                                                   (), {"material": "binaries"})
        with patch("tools.licensing_cli._read_line") as prompt:
            for state, opposing in (("permit", replace(fact, state="prohibit")),
                                    ("prohibit", fact),
                                    ("require", replace(fact, state="explicit_absence",
                                                        projection={"source_predicate": "explicit-absence"}))):
                self.assertIsNone(_review_opposing_terms(model(opposing), key, state, "mandatory",
                                                         (), {"material": "source"}))
            prompt.assert_not_called()
        self.assertIsNotNone(confirmation)
        self.assertIn("permits", str(display.call_args_list))
        for response in (["00"], ["1", "n"]):
            with (patch("tools.licensing_cli._read_line", side_effect=response),
                  patch("tools.licensing_cli._print_line")):
                self.assertIsNone(_confirm_scoped_conflict(model(fact), key, "prohibit"))
        for predicate in ("restriction", "condition", "textual-omission", "explicit-absence"):
            other = replace(fact, projection={"source_predicate": predicate})
            self.assertIsNone(_confirm_scoped_conflict(model(other), key, "prohibit"))
        for state in ("permit", "conditional"):
            snapshot = model(replace(fact, state=state))
            session = SelectionSession(snapshot)
            self.assertEqual(session.answer(key, "prohibit", strength="mandatory",
                                             context=context)["candidate_count"], 2)
            result = session.revise(key, "prohibit", applicability_confirmation=confirmation)
            self.assertEqual(result["candidate_count"], 1)
            restored = SelectionSession.from_saved(snapshot, session.result())
            self.assertEqual(restored.progress()["candidate_count"], 1)
            self.assertEqual(session.revise(key, "prohibit")["candidate_count"], 2)
            for change in ({"conditions": ["Something else."]},
                           {"context": {"activity": "redistribute"}},
                           {"context": dict(context, material="source")}):
                progress = session.revise(key, "prohibit", context={},
                                          applicability_confirmation={**confirmation, **change})
                self.assertEqual(progress["candidate_count"], 2)
            with self.assertRaises(DataError):
                session.answer(key, "prohibit", strength="preference",
                               applicability_confirmation=confirmation)
        session = SelectionSession(model(fact, AttributeFact("unresolved")))
        self.assertEqual(session.answer(key, "prohibit", strength="mandatory",
                                        applicability_confirmation=confirmation)["candidate_count"], 2)

    def test_scoped_negative_choices_require_same_state_predicate_and_overlap(self):
        from dataclasses import replace
        from tools.licensing_cli import _consider_revision
        for key, state, predicate in (("source_disclosure", "explicit_absence", "explicit-absence"),
                                      ("redistribute_binary", "prohibit", "restriction")):
            context = {"activity": "distribute"}
            other = "require" if state == "explicit_absence" else "permit"
            definition = AttributeDefinition(key, "sample", "Terms?", 1,
                                             (other, state, "conditional", "no_preference"))
            fact = AttributeFact(state, applicability=context, conditions=("Exact notice.",),
                                 claim={"kind": "claim", "id": "negative", "revision": 1},
                                 projection={"source_predicate": predicate})
            opposite = replace(fact, state=other, conditions=("When shared.",),
                               claim={**fact.claim, "id": "other"}, projection={"source_predicate": "permission"})
            def candidate(name, *terms):
                return LicenseCandidate(name, name, "1", (), {key: terms})
            snapshot = KnowledgeSnapshot(REVISION, (definition,), (
                candidate("a", fact), candidate("b", opposite),
                candidate("c", replace(fact, projection={"source_predicate": "condition"})),
                candidate("d", replace(fact, state="not_addressed")),
                candidate("e", fact, replace(fact, state="unresolved"))), "synthetic")
            session = SelectionSession(snapshot)
            session.answer(key, state, strength="mandatory")
            with self.assertRaises(DataError):
                session.revise(key, state, conditions=["Invented."])
            self.assertEqual(session.assess_candidate("c")["conditional_revisions"], [])
            with patch("tools.licensing_cli._print_line"), patch(
                    "tools.licensing_cli._read_line", side_effect=["y", "1", "y"]):
                _consider_revision(session, "consider a 1")
            restored = SelectionSession.from_checkpoint(snapshot, session.checkpoint())
            answer = restored.answers[key]
            self.assertEqual(answer.state, state)
            self.assertEqual(answer.conditions, fact.conditions)
            self.assertEqual(answer.context, context)
            def outcome(name):
                return restored.assess_candidate(name)["candidate"]["evaluations"][key]["outcome"]
            self.assertEqual(outcome("a"), "supported")
            self.assertEqual(outcome("b"), "conflict")
            for name in "cde":
                self.assertIn(outcome(name), {"unknown", "conditional"})
            with self.assertRaises(DataError):
                restored.revise(key, state, applicability_confirmation={
                    "claim": opposite.claim, "conditions": list(opposite.conditions),
                    "context": context, "confirmed": True})
            restored.revise(key, state, context={"activity": "private"})
            self.assertNotEqual(outcome("a"), "supported")
            restored.revise(key, "conditional")
            self.assertEqual(restored.answers[key].conditions, ())

    def test_confirmed_absence_of_duty_requires_exact_applicability(self):
        from dataclasses import replace
        from tools.licensing_cli import _confirm_scoped_conflict
        key = "source_disclosure"
        definition = AttributeDefinition(key, "synthetic", "Supply source?", 1,
                                         ("require", "conditional", "explicit_absence", "no_preference"))
        claim = {"kind": "claim", "id": "absence", "revision": 1}
        context = {"activity": "redistribute-binary", "material": "software"}
        fact = AttributeFact("explicit_absence", conditions=("Exact notice adopted.",),
                             applicability=context, claim=claim,
                             projection={"source_predicate": "explicit-absence"})
        def model(*facts):
            return KnowledgeSnapshot(REVISION, (definition,), (
                LicenseCandidate("a", "Example", "1", (), {key: facts}),
                LicenseCandidate("b", "Other", "2", (), {})), "synthetic")
        session = SelectionSession(model(fact))
        with patch("tools.licensing_cli._read_line", side_effect=["1", "yes"]), \
                patch("tools.licensing_cli._print_line") as display:
            confirmation = _confirm_scoped_conflict(model(fact), key, "require")
        self.assertIn("expressly lack", str(display.call_args_list))
        self.assertEqual(confirmation["context"], context)
        many = model(*(replace(fact, claim={**claim, "id": f"absence-{i}"}) for i in range(6)))
        with patch("tools.licensing_cli._read_line", return_value=""), \
                patch("tools.licensing_cli._print_line"):
            self.assertIsNone(_confirm_scoped_conflict(many, key, "require"))
        def apply(s, confirmed, **other):
            return s.answer(key, "require", strength="mandatory",
                            applicability_confirmation=confirmed, **other)["candidate_count"]
        self.assertEqual(apply(session, None), 2)
        for patch_data in ({"conditions": ["Other"]}, {"context": {}},
                           {"context": {**context, "activity": "internal-use"}}):
            self.assertEqual(apply(session, {**confirmation, **patch_data}), 2)
        self.assertEqual(apply(session, confirmation, context={"activity": "internal-use"}), 2)
        self.assertEqual(apply(session, confirmation), 1)
        self.assertEqual(SelectionSession.from_saved(model(fact), session.to_dict()).progress()["candidate_count"], 1)
        self.assertEqual(session.revise(key, "require")["candidate_count"], 2)
        with self.assertRaises(DataError):
            session.answer(key, "require", applicability_confirmation=confirmation)
        for other in (replace(fact, state="not_addressed"), replace(fact, projection={}),
                      replace(fact, qualification="archive-observation",
                              claim=dict(claim), statement="Fixture absence.",
                              projection={"kind": "direct-tagged-claim", "source_predicate": "explicit-absence"})):
            with self.assertRaises(DataError):
                apply(SelectionSession(model(other)), confirmation)
        ambiguous = model(fact, replace(fact, state="unresolved", claim=None, projection={}))
        self.assertEqual(apply(SelectionSession(ambiguous), confirmation), 2)

    def test_draft_discovery_preserves_constraints_and_ties(self):
        from tools.generation_engine import _draft_comparison_candidates
        from tools.licensing_cli import _format_draft_candidates
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (
            {"id": "z", "name": "Zulu", "facts": {"use_software": "permit"}},
            {"id": "a", "name": "Alpha", "facts": {"use_software": "permit"}},
            {"id": "missing", "name": "Unknown", "facts": {}},
            {"id": "opposite", "name": "Other", "facts": {"use_software": "prohibit"}},
        ), revision=REVISION)
        spec = dict(knowledge_revision=REVISION, category_decisions=[], decisions=[])
        search = lambda: _draft_comparison_candidates(snapshot, spec)
        self.assertIsNone(search())
        spec["decisions"].append(dict(attribute="use_software", decision="permit", parameters={}))
        self.assertEqual([r["id"] for r in search()["profiles"]], ["a", "z"])
        self.assertIn("--compare-profile", _format_draft_candidates(search()))
        spec["context"] = {"material": "software"}
        matches = search()
        self.assertEqual([r["id"] for r in matches["profiles"]], ["a", "z"])
        for row in matches["profiles"]:
            self.assertEqual(row["unmatched_draft_dimensions"], {"use_software": ["material"]})
        shared = _format_draft_candidates(matches)
        self.assertEqual(shared.count("Different labels can overlap."), 1)
        self.assertIn("For all editions shown here", shared)
        matches["profiles"][1].pop("unmatched_draft_dimensions")
        mixed = _format_draft_candidates(matches)
        self.assertNotIn("For all editions shown here", mixed)
        self.assertLess(mixed.index("Alpha"), mixed.index("Draft scope unconfirmed"))
        self.assertLess(mixed.index("Draft scope unconfirmed"), mixed.index("Zulu"))
        del spec["context"]
        spec["decisions"].append(dict(attribute="commercial_use", decision="permit", parameters={}))
        self.assertIsNone(search())
        spec["decisions"].pop()
        spec["category_decisions"].append(dict(category="warranty", decision="explicit_absence"))
        self.assertIsNone(search())
        spec["category_decisions"].clear()
        spec["decisions"][0]["parameters"] = {"threshold": 7}
        self.assertIsNone(search())
        spec["knowledge_revision"] = "other"
        with self.assertRaises(DataError):
            search()

    def test_empty_search_explains_joint_gaps_without_relaxing_the_draft(self):
        from tools.generation_engine import _draft_comparison_candidates, _draft_search_gaps
        from tools.licensing_cli import _format_draft_candidates, _format_search_gaps
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        keys = ["use_software", "commercial_use", "share_modifications"]
        rows = [{"id": str(i), "name": str(i), "facts": {
            key: "permit" for key in keys if key != excluded}}
            for i, excluded in enumerate(keys)]
        for state in ("unresolved", "not_addressed", "prohibit", ["permit", "permit"]):
            rows.append({"id": str(len(rows)), "name": "Other", "facts": {keys[0]: state}})
        rows.append({"id": "old", "name": "Old", "state": "historical",
                     "facts": dict.fromkeys(keys, "permit")})
        snapshot = KnowledgeSnapshot.from_fixture(definitions, rows, revision=REVISION)
        choices = [dict(attribute=k, decision="permit", parameters={}) for k in keys]
        spec = dict(knowledge_revision=REVISION, category_decisions=[], decisions=choices)
        before = json.dumps(spec)
        report = _draft_comparison_candidates(snapshot, spec, attributes=keys)
        self.assertEqual(report["profiles"], [])
        gaps = report["search_gaps"]
        self.assertEqual(gaps["active_editions"], 7)
        self.assertEqual(gaps["unmatched_combination"], sorted(keys))
        expected = [{"attributes": sorted(set(keys) - {excluded}), "editions": 1,
                     "outside_subset": [excluded]} for excluded in sorted(keys, reverse=True)]
        self.assertEqual(gaps["inspection_subsets"], expected)
        self.assertIn("--find-terms commercial_use share_modifications", _format_draft_candidates(report))
        self.assertEqual(gaps["label_counts"][keys[0]], dict(
            decision="permit", matching=2, missing=1, multiple=1, unresolved=1,
            not_addressed=1, other_label=1))
        for key in keys:
            subset = [k for k in keys if k != key]
            self.assertEqual(len(_draft_comparison_candidates(
                snapshot, spec, attributes=subset)["profiles"]), 1)
        self.assertIn("never together", _format_draft_candidates(report))
        self.assertEqual(json.dumps(spec), before)
        manual = dict(attribute="extra", decision="conditional", parameters={"limit": 2})
        gaps = _draft_search_gaps(snapshot, [manual, *reversed(choices)])
        self.assertEqual(gaps["manual_review"], ["extra"])
        self.assertNotIn("extra", gaps["label_counts"])
        self.assertIn("terms commercial_use", _format_search_gaps(gaps, interactive=True))
        self.assertTrue(all("extra" in row["outside_subset"] for row in gaps["inspection_subsets"]))
        self.assertEqual(gaps, _draft_search_gaps(snapshot, [*choices, manual]))

    def test_search_suggests_incomparable_sets_even_if_one_is_smaller(self):
        from tools.generation_engine import _draft_search_gaps
        keys = ["commercial_use", "share_modifications", "use_software"]
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        choices = [dict(attribute=k, decision="permit", parameters={}) for k in keys]
        rows = [{"id": str(i), "name": str(i), "facts": dict.fromkeys(group, "permit")}
                for i, group in enumerate((keys[:2], keys[:2], keys[:1], keys[2:]))]
        for order in (rows, rows[::-1]):
            snap = KnowledgeSnapshot.from_fixture(definitions, order, revision=REVISION)
            self.assertEqual(_draft_search_gaps(snap, choices)["inspection_subsets"], [
                {"attributes": keys[:2], "editions": 2, "outside_subset": keys[2:]},
                {"attributes": keys[2:], "editions": 1, "outside_subset": keys[:2]}])
            self.assertEqual(_draft_search_gaps(snap, choices[:2])["inspection_subsets"], [])
            self.assertEqual(_draft_search_gaps(snap, [dict(c, decision="conditional")
                                                       for c in choices])["inspection_subsets"], [])

    def test_bare_conditional_label_does_not_suggest_an_existing_license(self):
        from tools.generation_engine import _draft_comparison_candidates
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (
            {"id": "example", "name": "Example", "facts": {
                "share_modifications": {"state": "conditional", "conditions": ["limited grant"]}}},
        ), revision=REVISION)
        spec = dict(knowledge_revision=REVISION, category_decisions=[], decisions=[
            dict(attribute="share_modifications", decision="conditional", parameters={})])
        self.assertIsNone(_draft_comparison_candidates(snapshot, spec))

    def test_term_search_keeps_unchecked_draft_conditions_out_of_full_matches(self):
        from tools.generation_engine import _draft_comparison_candidates
        from tools.licensing_cli import _format_draft_candidates
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (
            {"id": "one", "name": "One", "facts": {"use_software": "permit"}},
            {"id": "two", "name": "Two", "facts": {"use_software": "unresolved"}},
        ), revision=REVISION)
        spec = dict(knowledge_revision=REVISION, category_decisions=[], decisions=[
            dict(attribute="use_software", decision="permit", parameters={}),
            dict(attribute="commercial_use", decision="conditional", parameters={"limit": 10}),
            dict(attribute="share_modifications", decision="conditional", parameters={})])
        self.assertIsNone(_draft_comparison_candidates(snapshot, spec))
        report = _draft_comparison_candidates(snapshot, spec, attributes=["use_software"])
        self.assertEqual([r["id"] for r in report["profiles"]], ["one"])
        self.assertEqual(report["outside_search"], ["commercial_use", "share_modifications"])
        self.assertIn("commercial_use, share_modifications", _format_draft_candidates(report))
        for keys in ([], ["unknown"], ["use_software"] * 2, ["share_modifications"],
                     ["use_software", "commercial_use"]):
            with self.assertRaises(DataError):
                _draft_comparison_candidates(snapshot, spec, attributes=keys)
        spec["decisions"][0]["decision"] = "prohibit"
        report = _draft_comparison_candidates(snapshot, spec, attributes=["use_software"])
        self.assertEqual(report["profiles"], [])
        self.assertIn("No edition", _format_draft_candidates(report))

    def test_generate_compares_category_omission_including_inactive_followups(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        complete = {"termination_for_breach": "explicit_absence",
                    "reinstatement_after_cure": "explicit_absence"}
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (
            {"id": "all", "name": "All", "facts": complete},
            {"id": "partial", "name": "Partial",
             "facts": {"termination_for_breach": "explicit_absence"}},
            {"id": "silent", "name": "Silent",
             "facts": {**complete, "reinstatement_after_cure": "not_addressed"}},
            {"id": "unknown", "name": "Unknown",
             "facts": {**complete, "reinstatement_after_cure": "unresolved"}},
        ), revision=REVISION)
        actions = [{"question_id": "category:termination", "decision": "explicit_absence"},
                   {"question_id": "category:usage", "decision": "no_preference"}]
        args = parser().parse_args(["generate", "--answers", "choices.json",
                                    "--compare-profile", "partial"])
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            compared, human = generate_command(SimpleNamespace(root=ROOT), args)
            args.compare_profile = None
            plain, _ = generate_command(SimpleNamespace(root=ROOT), args)
        report = compared.pop("profile_comparison")
        self.assertEqual(compared, plain)
        self.assertEqual(plain["package"]["license.json"]["decisions"], [])
        self.assertEqual(plain["package"]["existing_alternatives"], [])
        search = plain["comparison_candidates"]
        self.assertEqual(search["attributes"], sorted(complete))
        self.assertEqual([row["id"] for row in search["profiles"]], ["all"])
        cells = {row["attribute_id"]: row for row in report["decisions"]}
        self.assertEqual(set(cells), set(complete))
        self.assertEqual(cells["reinstatement_after_cure"]["facts"], [])
        for cell in cells.values():
            self.assertEqual(cell["omitted_category"], "termination")
            self.assertEqual(cell["draft_decision"], "explicit_absence")
        self.assertIn("omit the entire termination category", human)
        self.assertIn("No recorded finding", human)
        focused = parser().parse_args(["generate", "--answers", "choices.json",
                                      "--compare-profile", "partial",
                                      "--compare-attribute", "reinstatement_after_cure"])
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            filtered, text = generate_command(SimpleNamespace(root=ROOT), focused)
            view = filtered.pop("profile_comparison")
            self.assertEqual(filtered, plain)
            self.assertEqual(view["decisions"], [cells["reinstatement_after_cure"]])
            self.assertEqual(view["total_decisions"], len(complete))
            self.assertIn("Showing reinstatement_after_cure only", text)
            self.assertIn("Intent only. No license text was generated.", text)
            self.assertNotIn("cover the whole package", text)
            legal = parser().parse_args(["generate", "--answers", "choices.json", "--legal",
                                         "--compare-profile", "partial",
                                         "--compare-attribute", "reinstatement_after_cure"])
            checked, display = generate_command(SimpleNamespace(root=ROOT, packaged={}), legal)
            comparison = checked.pop("profile_comparison")
            self.assertEqual(checked, plain)
            self.assertEqual(comparison["legal"]["draft"]["excerpt_status"], "intent_only")
            self.assertIn("No license text was generated", display)
            self.assertIn("legal effect unassessed", display)
            legal.compare_attribute = None
            with self.assertRaisesRegex(DataError, "--legal requires"):
                generate_command(SimpleNamespace(root=ROOT), legal)
            focused.compare_attribute = "unknown"
            with self.assertRaisesRegex(DataError, "no explicit active"):
                generate_command(SimpleNamespace(root=ROOT), focused)
            focused.compare_profile = None
            with self.assertRaisesRegex(DataError, "requires --compare-profile"):
                generate_command(SimpleNamespace(root=ROOT), focused)

    def test_generate_compares_active_decisions_without_changing_package(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (
            {"id": "example", "name": "Example", "facts": {"use_software": "permit"}},
        ), revision=REVISION)
        actions = [{"question_id": "category:usage", "decision": "specify"},
                   {"question_id": "use_software", "decision": "permit"}]
        args = parser().parse_args(["generate", "--json", "--answers", "choices.json",
                                   "--compare-profile", "example", "--find-terms", "use_software"])
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            compared, human = generate_command(SimpleNamespace(root=ROOT), args)
            args.compare_profile = None
            args.find_terms = None
            plain, _ = generate_command(SimpleNamespace(root=ROOT), args)
        search = compared.pop("term_search")
        self.assertEqual(search["outside_search"], [])
        self.assertEqual(search["profiles"], plain["comparison_candidates"]["profiles"])
        self.assertIn("Checked only use_software", human)
        self.assertEqual(plain["comparison_candidates"]["profiles"][0]["id"], "example")
        self.assertEqual(plain["package"]["existing_alternatives"], [])
        report = compared.pop("profile_comparison")
        self.assertEqual(compared, plain)
        self.assertIn("Equal labels do not establish equivalence", human)
        self.assertIn("Recorded: permit", human)
        self.assertEqual(report["candidate_id"], "example")
        row, = report["decisions"]
        self.assertEqual(row["draft_decision"], "permit")
        self.assertEqual(row["facts"][0]["state"], "permit")
        self.assertIsNone(compared["package"]["LICENSE"])

    def test_draft_context_and_version_evidence_match_focused_views(self):
        from tools.generation_engine import _compare_generation_profile
        from tools.licensing_cli import _focus_generation_profile, _format_generation_profile

        def term(topic):
            return dict(topic=topic, claim=dict(id=topic, revision=1), sources=[],
                        predicate="permission", modality="conditional", statement="Finding for " + topic,
                        conditions=["Check the notice."], limitations=["This edition only."],
                        scope=dict(edition="1", authority="fixture", revision="1",
                                   activity="distribution", material="source"))

        spec = dict(knowledge_revision=REVISION, context={}, decisions=[
            dict(attribute="use", decision="permit", parameters={})])
        profile = dict(knowledge_revision=REVISION, name="Example", candidate_id="example",
                       cells=[dict(attribute_id="use", question="Use?", facts=[])],
                       version_elections=[term("version-election")], context_terms=[term("source-format")])
        report = _compare_generation_profile(spec, profile)
        original = encode(report)
        summary = _format_generation_profile(report)
        self.assertIn("No gain or loss", summary)
        boundary = "separate decision or clause, but its effect under these conditions is unassessed"
        self.assertIn(boundary, summary)
        self.assertIn(boundary, _format_generation_profile(report, detailed=True))
        overlapping = _compare_generation_profile(
            dict(spec, decisions=[dict(attribute="warranty_disclaimer", decision="require", parameters={})]),
            dict(profile, cells=[dict(attribute_id="warranty_disclaimer", question="Warranty?", facts=[])],
                 context_terms=[term("default-warranty"), term("damages-coverage")]))
        overlapping.update(draft_context={"activity": "private-internal"},
                           draft_confirmations=[dict(rule_id="original-private-v2-internal-authority",
                                                     message="Check any evaluation workflow.")])
        details = _format_generation_profile(overlapping, detailed=True)
        self.assertNotIn("one 768-hour correction period", details)
        self.assertNotIn("Internal use and sharing [", details)
        self.assertIn("with --compare-attribute warranty_disclaimer", details)
        self.assertNotIn("--compare-attribute liability_limit", details)
        self.assertIn("Check any evaluation workflow.", details)
        self.assertIn("does not change that selection", details)
        overlapping["draft_context"]["activity"] = "private-evaluation"
        self.assertNotIn("does not change that selection", _format_generation_profile(overlapping))
        self.assertIn("before switching versions", summary)
        for key, topic in (("version_comparisons", "version-election"), ("context_comparisons", "source-format")):
            self.assertIn(topic, summary)
            row, = report[key]
            self.assertEqual(row, dict(topic=topic, classification="insufficient_evidence",
                                       left=[], right=[term(topic)["claim"]]))
            focused = _focus_generation_profile(report, topic)
            self.assertEqual(focused["context_comparisons"], [row])
            self.assertNotIn("version_comparisons", focused)
            text = _format_generation_profile(focused)
            self.assertIn(boundary, text)
            self.assertNotIn("Only the existing edition", text)
            for expected in ("Finding for " + topic, "Check the notice.", "This edition only.", topic + "@1"):
                self.assertIn(expected, text)
        focused = _focus_generation_profile(report, "use")
        self.assertFalse({"context_terms", "version_elections", "version_comparisons",
                          "context_comparisons"} & focused.keys())
        self.assertEqual(encode(report), original)

    def test_shared_source_links_never_merge_findings(self):
        from types import SimpleNamespace as Record
        from tools.licensing_cli import _link_source_records, _source_record_lines
        digest = "sha256:" + "5" * 64
        def record(key, value=digest, *, state="active", qualification="selected-sces", topic="use"):
            fact = Record(scope={"provenance": value}, qualification=qualification)
            return Record(id=key, edition=key, kind="license", state=state, facts={topic: [fact]})
        snapshot = Record(qualification="selected-sces", candidates=[
            record("first"), record("second"), record("third"), record("obsolete", state="inactive"),
            record("archive", qualification="archive-observation"), record("different", digest[:-1]+"4"),
            record("different-topic", topic="modify")])
        view = dict(candidate_id="first", name="First")
        _link_source_records(view, snapshot, "use", compared=["first", "second"])
        self.assertEqual(view["other_source_records"], [
            dict(candidate_id="third", edition="third", attribute_id="use", provenance=digest)])
        self.assertIn("compare first third --attribute use", _source_record_lines(view)[1])
        self.assertIn("--compare-profile third", _source_record_lines(view, draft=True)[1])
        view.pop("other_source_records")
        snapshot.qualification = "archive-observation"
        _link_source_records(view, snapshot, "use")
        self.assertNotIn("other_source_records", view)
        snapshot.qualification = "selected-sces"
        snapshot.candidates = [record("first", "same"), record("second", "same")]
        _link_source_records(view, snapshot, "use")
        self.assertNotIn("other_source_records", view)

    def test_restriction_overview_requires_linked_choices_and_directional_permission(self):
        from tools.licensing_cli import _draft_restriction_overview
        fact = {"state": "conditional", "projection": {"source_predicate": "permission"},
                "qualification": "selected-sces", "claim": {"id": "grant", "revision": 2}}
        row = {"attribute_id": "redistribute_source", "draft_decision": "prohibit",
               "rendered_clauses": ["terms"], "facts": [fact]}
        view = {"decisions": [row, dict(row, attribute_id="hosted_service_use")],
                "comparison_basis": "rendered_specification", "license_sha256": "a" * 64,
                "knowledge_qualification": "selected-sces"}
        text = " ".join(_draft_restriction_overview(view))
        grant = dict(id="terms", version="1", rendered_text="Internal transfers allowed.\nStop on notice.\x1b",
                     license_utf8_range={"start": 0, "end": 44})
        units = [grant, dict(grant, id="other", rendered_text="Unrelated provision.")]
        rendered = "\n".join(_draft_restriction_overview(view, evidence=units))
        self.assertEqual(rendered.count("Internal transfers allowed."), 1)
        self.assertIn("Stop on notice.", rendered)
        self.assertIn("UTF-8 bytes 0 to 44", rendered)
        self.assertNotIn("Unrelated provision.", rendered)
        for activity, question in (("private-evaluation", "acquisition decision"),
                                   ("private-internal", "another violation")):
            limited = dict(view, draft_context={"activity": activity})
            guided = "\n".join(_draft_restriction_overview(limited, evidence=units))
            self.assertIn("[Reading guide]", guided)
            self.assertIn(question, guided)
            self.assertIn("Internal transfers allowed.", guided)
        self.assertNotIn("[Reading guide]", rendered)
        self.assertNotIn("\x1b", rendered)
        self.assertFalse(_draft_restriction_overview(dict(view, focused_attribute="redistribute_source"),
                                                     evidence=units))
        self.assertIn("Sharing source code [--compare-attribute redistribute_source]", text)
        self.assertIn("Hosting the software for others [--compare-attribute hosted_service_use]", text)
        self.assertIn("in its own scope", text)
        self.assertIn("redistribute_source", text)
        for change in (dict(focused_attribute="redistribute_source"), dict(comparison_basis="intent_only"),
                       dict(license_sha256=None),
                       dict(knowledge_qualification="archive-observation"), dict(legal={})):
            self.assertEqual(_draft_restriction_overview(dict(view, **change)), [])
        for change in (dict(facts=[]), dict(rendered_clauses=[]), dict(draft_decision="permit"),
                       dict(facts=[fact, dict(fact, state="unresolved")]),
                       dict(facts=[dict(fact, projection={"source_predicate": "condition"})])):
            self.assertEqual(_draft_restriction_overview(dict(view, decisions=[dict(row, **change)])), [])

    def test_distribution_overview_separates_duties_silence_and_missing_evidence(self):
        from tools.licensing_cli import _draft_distribution_overview

        row = dict(attribute_id="source_disclosure", draft_decision="require", rendered_clauses=["source"],
                   facts=[{"state": "require"}], draft_scope_comparison="unknown")
        view = dict(license_sha256="a" * 64, comparison_basis="rendered_specification",
                    knowledge_qualification="selected-sces", decisions=[row])
        for states, expected in ((["require"], "triggers and exceptions"),
                                 (["conditional"], "conditions to check"),
                                 (["explicit_absence"], "lacks this express duty"),
                                 (["not_addressed"], "leaves this question open"),
                                 (["require", "unresolved"], "uncertain"),
                                 (["explicit_absence", "require"], "uncertain"),
                                 ([], "uncertain")):
            with self.subTest(states=states):
                item = dict(row, facts=[{"state": value} for value in states])
                text = "\n".join(_draft_distribution_overview(dict(view, decisions=[item])))
                self.assertIn(expected, text)
                self.assertIn("--compare-attribute source_disclosure", text)
                self.assertIn("neither permission nor a waiver", text)
        coverage = dict(row, attribute_id="provide_coverage_statement")
        text = "\n".join(_draft_distribution_overview(dict(view, decisions=[coverage])))
        self.assertIn("who must identify the covered material", text)
        self.assertIn("copyright notice", text)
        self.assertNotIn("distribution duties", text)
        for change in (dict(license_sha256=None), dict(comparison_basis="intent_only"),
                       dict(knowledge_qualification="synthetic"), dict(focused_attribute="source_disclosure"),
                       dict(focused_context="source-format"), dict(legal={}),
                       dict(decisions=[dict(row, rendered_clauses=[])]),
                       dict(decisions=[dict(row, draft_decision="omit")])):
            self.assertEqual(_draft_distribution_overview(dict(view, **change)), [])

    def test_related_edition_terms_stay_separate_from_rendered_distribution_choice(self):
        from tools.licensing_cli import _focus_generation_profile
        key = "preserve_copyright_notice"
        choice = dict(attribute_id=key, draft_decision="require", rendered_clauses=["notice"], facts=[])
        change = dict(attribute_id="mark_changes", facts=[dict(state="conditional", conditions=["On conveyance."])])
        interface = dict(topic="modified-interface-notices", claim=dict(id="interface", revision=1))
        physical = dict(topic="physical-object-code-source-option", claim=dict(id="delivery", revision=1))
        report = dict(decisions=[choice], license_sha256="a" * 64, knowledge_qualification="selected-sces",
                      context_terms=[interface, physical], other_edition_terms=[change])
        before = encode(report)
        view = _focus_generation_profile(report, key)
        self.assertEqual(view["decisions"], [choice])
        self.assertEqual(view["related_edition_evidence"], {"attributes": [change], "context_terms": [interface]})
        self.assertEqual(encode(report), before)
        for update in (dict(knowledge_qualification="archive-observation"), dict(license_sha256=None),
                       dict(decisions=[dict(choice, rendered_clauses=[])]),
                       dict(decisions=[dict(choice, draft_decision="explicit_absence")])):
            self.assertNotIn("related_edition_evidence", _focus_generation_profile(report | update, key))
        source = dict(choice, attribute_id="source_disclosure")
        focused = _focus_generation_profile(report | {"decisions": [source]}, "source_disclosure")
        self.assertEqual(focused["related_edition_evidence"], {"attributes": [], "context_terms": [physical]})

    def test_related_legal_ranges_are_separate_and_require_exact_packaged_bytes(self):
        from hashlib import sha256
        from types import SimpleNamespace
        from tools.licensing_cli import _attach_generation_passages
        raw = b"intro\nexception\n"
        package = dict(representation="publisher plain text", source="publisher",
                       sha256=sha256(raw).hexdigest(), rights="fixture")
        catalog = SimpleNamespace(packaged={"X"}, resolve=str, text=lambda _: (raw, package))
        ref = dict(start=6, end=len(raw), sha256=sha256(raw[6:]).hexdigest(), locator="section")
        edge = dict(citation=ref, basis=dict(kind="source"))
        fact = dict(sources=[edge])
        related = dict(attributes=[dict(attribute_id="mark_changes", facts=[fact])],
                       context_terms=[dict(fact, topic="modified-interface-notices")])
        report = dict(name="Example", identifiers=["X"], focused_attribute="preserve_copyright_notice",
                      knowledge_qualification="selected-sces", draft_evidence=[], license_sha256="a" * 64,
                      decisions=[dict(facts=[])], related_edition_evidence=related)
        for status in ("verified", "no_verified_subrange", "no_packaged_text"):
            current = report.copy()
            _attach_generation_passages(catalog, current, "X")
            self.assertEqual(current["legal"]["edition"]["excerpt_status"], "no_reference")
            entries = current["related_edition_legal"]
            self.assertEqual([e["topic"] for e in entries], ["mark_changes", "modified-interface-notices"])
            for row in entries:
                cell = row["edition"]
                self.assertEqual(cell["excerpt_status"], status)
                self.assertEqual(cell["references"][0]["locator"], "section")
                self.assertEqual([e["text"] for e in cell["passages"]],
                                 ["exception\n"] if status == "verified" else [])
            if status == "verified":
                ref["sha256"] = "0" * 64
            else:
                catalog.packaged.clear()

    def test_distribution_summary_limits_and_related_filters(self):
        from tools.licensing_cli import _draft_distribution_summary, _focus_generation_profile
        row = dict(attribute_id="source_disclosure", draft_decision="require", rendered_clauses=["unit"],
                   facts=[dict(state="explicit_absence", statement="No express source duty here.")],
                   draft_scope_comparison="unknown")
        report = dict(decisions=[row], license_sha256="a" * 64, knowledge_qualification="selected-sces",
                      context_terms=[dict(topic=t) for t in ("source-format", "contribution-terms", "source-format")])
        focused = _focus_generation_profile(report, "source_disclosure")
        self.assertEqual(focused["related_edition_topics"], ["source-format"])
        text = "\n".join(_draft_distribution_summary(focused))
        for phrase in ("adds an express requirement", "neither permission nor a waiver",
                       "No express source duty here.", "scope [unknown]",
                       "one route", "--compare-attribute source-format", "does not verify"):
            self.assertIn(phrase, text)
        for change in (dict(legal={}), dict(knowledge_qualification="unverified"), dict(license_sha256=None),
                       dict(decisions=[dict(row, rendered_clauses=[])])):
            self.assertEqual(_draft_distribution_summary({**focused, **change}), [])
        row.update(attribute_id="preserve_copyright_notice", facts=[])
        focused = _focus_generation_profile(report, "preserve_copyright_notice")
        text = "\n".join(_draft_distribution_summary(focused))
        self.assertIn("which notices to keep", text)
        self.assertIn("No recorded finding", text)
        self.assertNotIn("--compare-attribute", text)

    def test_draft_profile_preserves_ambiguity_parameters_and_gaps(self):
        from tools.generation_engine import _compare_generation_profile
        from tools.licensing_cli import _format_generation_profile

        facts = [{"state": "conditional", "conditions": ["retain credit"],
                  "claim": {"id": "credit-source", "revision": 2},
                  "projection": {"source_predicate": "restriction",
                                 "mapping_claim": {"id": "credit-map", "revision": 1}},
                  "applicability": {"activity": "distribution"}},
                 {"state": "unresolved", "limitations": ["other material"]}]
        profile = {"knowledge_revision": REVISION, "candidate_id": "x", "name": "Example",
                   "cells": [{"question": key, "attribute_id": key, "facts": observations}
                             for key, observations in (("a", facts), ("b", []), ("c", []))]}
        spec = {"knowledge_revision": REVISION, "context": {"material": "draft"},
                "decisions": [{"attribute": "a", "decision": "conditional",
                               "parameters": {"condition": "a different credit"}},
                              {"attribute": "b", "decision": "prohibit", "parameters": {}}]}
        report = _compare_generation_profile(spec, profile)
        first, second = report["decisions"]
        self.assertEqual(first["facts"], facts)
        self.assertEqual(first["draft_parameters"], {"condition": "a different credit"})
        self.assertEqual(second["facts"], [])
        human = _format_generation_profile(report)
        for expected in ("a different credit", "retain credit", "other material",
                         'Draft scope: {"material": "draft"}', "credit-source@2", "credit-map@1",
                         "Source predicate: restriction", "alone does not grant permission",
                         "No recorded finding", "distribution"):
            self.assertIn(expected, human)
        unit = dict(id="clause", version=1, rendered_sha256="a" * 64, license_utf8_range=dict(start=0, end=10),
                    rendered_text="line\nnext\x1b")
        focused = dict(report, focused_attribute=first["attribute_id"], total_decisions=2,
                       decisions=[dict(first, rendered_clauses=["clause"])], draft_evidence=[unit])
        text = _format_generation_profile(focused)
        self.assertIn("    line\n    next\\u001b", text)
        self.assertNotIn("\x1b", text)
        with self.assertRaisesRegex(DataError, "different knowledge releases"):
            _compare_generation_profile(dict(spec, knowledge_revision="older"), profile)

    def test_draft_text_screen_is_offline_discovery_only_and_counts_uncovered_editions(self):
        from hashlib import sha256
        from tools.licensing_cli import _screen_draft_text, _draft_screen_lines
        from tools.licensing_framework import LicenseCandidate
        digest = sha256(b"Exact text\n").hexdigest()
        package = {"LICENSE": "Exact text\n", "status": "ready", "existing_alternatives": [],
                   "provenance.json": {"license_sha256": digest}}
        before = encode(package)
        candidates = [LicenseCandidate(key, key, "1", (key,), {}) for key in ("b", "a", "c")]
        snapshot = SimpleNamespace(candidates=candidates, qualification="selected-sces")
        entities = [{"id": key} for key in ("b", "a")]
        def routes(entity, options, sources):
            self.assertEqual(options, (entity["id"],))
            return [{"identifier": entity["id"], "kind": kind, "sha256": digest,
                     "crosswalk_claim": {"id": "link", "revision": 1}}
                    for kind in ("spdx_descriptor", "publisher_reference")] if entity["id"] == "a" else []
        catalog = SimpleNamespace(edition_text_routes=routes, text_options=tuple, publisher_sources=lambda _: [])
        screen = _screen_draft_text(catalog, snapshot, entities, package)
        self.assertEqual(screen["editions_checked"], 1)
        self.assertEqual(screen["editions_without_route"], 2)
        self.assertEqual(screen["routes_checked"], 2)
        self.assertEqual([m["candidate_id"] for m in screen["matches"]], ["a", "a"])
        self.assertEqual(before, encode(package))
        text = " ".join(_draft_screen_lines(screen))
        for fragment in ("link@1", "1 of 3", "neither legal equivalence", "--compare-profile a"):
            self.assertIn(fragment, text)
        package["LICENSE"] += " "
        with self.assertRaisesRegex(DataError, "reviewed LICENSE digest"):
            _screen_draft_text(catalog, snapshot, entities, package)
        package["provenance.json"]["license_sha256"] = sha256(package["LICENSE"].encode()).hexdigest()
        self.assertFalse(_screen_draft_text(catalog, snapshot, entities, package)["matches"])
        self.assertIsNone(_screen_draft_text(None, snapshot, entities, {"status": "incomplete"}))
        snapshot.qualification = "archive-observation"
        self.assertIsNone(_screen_draft_text(None, snapshot, entities, package))

    def test_generate_rejects_contradictory_machine_actions_before_writing(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), (), revision=REVISION)
        category = {"question_id": "category:usage", "decision": "specify"}
        grant = {"question_id": "use_software", "decision": "permit"}
        with (patch("tools.licensing_cli.load_knowledge", return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.generation_engine.GenerationSession.install_archive") as install):
            def replay(actions, *extra):
                args = parser().parse_args(["generate", "--answers", "-", "--json", *extra])
                with patch("tools.licensing_cli._answer_actions", return_value=actions):
                    return generate_command(SimpleNamespace(root=ROOT), args)[0]

            original = replay([category, grant])
            for action in (dict(grant, state="prohibit"), dict(grant, value="conditional"),
                           dict(grant, attribute_id="commercial_use"), dict(grant, decision=True, state=1),
                           dict(grant, action="remove"), dict(grant, action="revise", state="prohibit")):
                with self.assertRaisesRegex(DataError, "conflicting generation fields|remove cannot"):
                    replay([category, grant, action], "--write", "--output", "example.zip")
            install.assert_not_called()
            for equivalent in (dict(grant, state="permit", attribute_id="use_software"),
                               {"attribute_id": "use_software", "value": "permit"}):
                self.assertEqual(original, replay([category, equivalent]))

    def test_generate_context_change_requires_confirmation_and_replays_exactly(self):
        snapshot = KnowledgeSnapshot.from_fixture(
            load_definitions(ROOT / "licensing/attributes/v1.json"), (), revision=REVISION)
        context = {"activity": "use"}
        command = "scope " + json.dumps(context)
        actions = [{"question_id": "category:usage", "decision": "specify"},
                   {"question_id": "use_software", "decision": "permit"},
                   {"action": "revise_context", "context": context}]
        with (patch("tools.licensing_cli.load_knowledge",
                    return_value=(snapshot, TEST_GENERATION_PROVENANCE)),
              patch("tools.licensing_cli._print_line")):
            def run(*responses):
                with patch("tools.licensing_cli._read_line", side_effect=responses):
                    return generate_command(SimpleNamespace(root=ROOT), parser().parse_args(["generate"]))[0]

            original = run("specify", "permit", "done")
            self.assertEqual(original, run("specify", "permit", command, "", "done"))
            revised = run("specify", "permit", command, "apply", "done")
            self.assertEqual(revised["package"]["license.json"]["context"], context)
            with patch("tools.licensing_cli._answer_actions", return_value=actions):
                args = parser().parse_args(["generate", "--answers", "-", "--json"])
                replayed, _ = generate_command(SimpleNamespace(root=ROOT), args)
                self.assertEqual(revised, replayed)
                actions[-1]["decision"] = "permit"
                with self.assertRaisesRegex(DataError, "revise_context requires"):
                    generate_command(SimpleNamespace(root=ROOT), args)

    def test_generate_replays_choices_and_reports_unqualified_text(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        actions = [
            {"question_id": "category:usage", "decision": "specify"},
            {"question_id": "use_software", "decision": "permit"},
        ]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, human = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None,
                context=json.dumps({"material": "software", "activity": "use"})))
        self.assertIsNone(result["package"]["LICENSE"])
        self.assertEqual(result["package"]["license.json"]["context"],
                         {"material": "software", "activity": "use"})
        self.assertTrue(any(row.get("attribute") == "use_software"
                            for row in result["package"]["review.json"]["unsupported_provisions"]))
        self.assertIn("Generation status: incomplete", human)

    def test_generate_replay_rejects_detail_on_omitted_governing_law(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        prefix = [{"question_id": "category:legal_administration", "decision": "specify"}]
        args = Namespace(policy=None, answers=Path("synthetic.json"), json=True,
                         write=False, archive=None)
        for actions in (
            [*prefix, {"question_id": "governing_law", "decision": "explicit_absence"},
             {"question_id": "parameter:governing_law:jurisdiction", "value": "Wisconsin"}],
            [*prefix, {"question_id": "governing_law", "decision": "explicit_absence",
                       "parameters": {"jurisdiction": "Wisconsin"}}],
        ):
            with self.subTest(actions=actions), \
                    patch("tools.licensing_cli.load_knowledge",
                          return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                    patch("tools.licensing_cli._answer_actions", return_value=actions):
                with self.assertRaisesRegex(DataError, "not applicable"):
                    generate_command(SimpleNamespace(root=ROOT), args)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=[
                    *prefix, {"question_id": "governing_law",
                              "decision": "explicit_absence"}]):
            result, _ = generate_command(SimpleNamespace(root=ROOT), args)
        specification = result["package"]["license.json"]
        self.assertEqual(specification["decisions"][0]["parameters"], {})
        self.assertEqual(specification["relationships"]["definitions"], [])
        self.assertNotIn("Jurisdiction:", result["package"]["summary.txt"])

    def test_generate_replay_preserves_source_duty_after_conditional_binary_sharing(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        actions = [
            {"question_id": "category:distribution", "decision": "specify"},
            {"question_id": "redistribute_binary", "decision": "conditional"},
            {"question_id": "condition:redistribute_binary", "value": "Only with a notice"},
            {"question_id": "source_disclosure", "decision": "require"},
        ]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        specification = result["package"]["license.json"]
        decisions = {row["attribute"]: row["decision"]
                     for row in specification["decisions"]}
        self.assertEqual(decisions["redistribute_binary"], "conditional")
        self.assertEqual(decisions["source_disclosure"], "require")
        self.assertIn("make source code available", result["package"]["summary.txt"])

    def test_generate_replay_can_remove_an_answer(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        actions = [
            {"question_id": "category:usage", "decision": "specify"},
            {"question_id": "use_software", "decision": "permit"},
            {"action": "remove", "question_id": "use_software"},
        ]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertFalse(result["package"]["license.json"]["decisions"])
        self.assertEqual(result["next_question"]["id"], "use_software")

    def test_generate_replay_can_withdraw_category_decision(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        actions = [
            {"question_id": "category:usage", "decision": "specify"},
            {"question_id": "use_software", "decision": "permit"},
            {"action": "remove", "question_id": "category:usage"},
        ]
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli._answer_actions", return_value=actions):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=Path("synthetic.json"), json=True,
                write=False, archive=None))
        self.assertFalse(result["package"]["license.json"]["decisions"])
        self.assertFalse(any(row["category"] == "usage"
                             for row in result["package"]["license.json"]["category_decisions"]))
        self.assertEqual(result["next_question"]["id"], "category:usage")

    def test_generate_replay_rejects_malformed_action_ids_as_input_errors(self):
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        args = Namespace(policy=None, answers=Path("synthetic.json"), json=True,
                         write=False, archive=None)
        for actions, message in (([{}], "nonempty question_id"),
                                 ([{"question_id": "parameter:governing_law",
                                    "value": 500}], "parameter question ID")):
            with self.subTest(actions=actions), \
                    patch("tools.licensing_cli.load_knowledge",
                          return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                    patch("tools.licensing_cli._answer_actions", return_value=actions):
                with self.assertRaisesRegex(DataError, message):
                    generate_command(SimpleNamespace(root=ROOT), args)

    def test_generate_interactive_numeric_condition_and_revision(self):
        definition = AttributeDefinition(
            id="commercial_use", category="commercial", complexity=1,
            question="Set a conditional commercial threshold?",
            options=("conditional", "no_preference"),
            parameters={"condition": {"type": "integer", "min": 1,
                                      "prompt": "What is the threshold?"}})
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli.load_category_prompts",
                      return_value={"commercial": "Set commercial terms?"}), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "specify", "conditional", "42",
                    "revise condition:commercial_use 43", "done"]), \
                patch("tools.licensing_cli._print_line"):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        record = next(row for row in result["package"]["license.json"]["decisions"]
                      if row["attribute"] == "commercial_use")
        self.assertEqual(record["parameters"]["condition"], 43)

    def test_generate_interactive_numeric_revision_preserves_session_on_bad_input(self):
        definition = AttributeDefinition(
            id="commercial_use", category="commercial", complexity=1,
            question="Permit commercial use below a threshold?",
            options=("conditional", "no_preference"),
            parameters={"threshold": {"type": "integer", "prompt": "Annual threshold?",
                                      "required_when": ["conditional"], "min": 1}})
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli.load_category_prompts",
                      return_value={"commercial": "Set commercial terms?"}), \
                patch("tools.licensing_cli._read_line", side_effect=[
                    "specify", "conditional", "50000",
                    "revise parameter:missing value",
                    "revise parameter:commercial_use:threshold invalid",
                    "revise parameter:commercial_use:threshold 60000", "done"]), \
                patch("tools.licensing_cli._print_line") as printed:
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        record = next(row for row in result["package"]["license.json"]["decisions"]
                      if row["attribute"] == "commercial_use")
        self.assertEqual(record["parameters"]["threshold"], 60000)
        self.assertTrue(any("Invalid change: enter a number" in str(call)
                            for call in printed.call_args_list))
        self.assertTrue(any("Invalid change: parameter question ID" in str(call)
                            for call in printed.call_args_list))

    def test_generate_interactive_number_preserves_large_exact_integer(self):
        definition = AttributeDefinition(
            id="commercial_limit", category="commercial", complexity=1,
            question="Set a commercial revenue limit?",
            options=("conditional", "no_preference"),
            parameters={"threshold": {"type": "number", "prompt": "Annual limit?",
                                      "required_when": ["conditional"], "min": 0}})
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (), revision=REVISION)
        exact = 9007199254740993
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli.load_category_prompts",
                      return_value={"commercial": "Set commercial terms?"}), \
                patch("tools.licensing_cli._read_line",
                      side_effect=["specify", "conditional", str(exact), "done"]), \
                patch("tools.licensing_cli._print_line"):
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        decision = result["package"]["license.json"]["decisions"][0]
        self.assertEqual(decision["parameters"]["threshold"], exact)

    def test_generate_json_number_preserves_exact_decision_from_file_and_stdin(self):
        definition = AttributeDefinition(
            id="commercial_limit", category="commercial", complexity=1,
            question="Set a commercial revenue limit?",
            options=("conditional", "no_preference"),
            parameters={"threshold": {"type": "number", "prompt": "Annual limit?",
                                      "required_when": ["conditional"], "min": 0}})
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (), revision=REVISION)
        payload = (b'[{"question_id":"category:commercial","decision":"specify"},'
                   b'{"question_id":"commercial_limit","decision":"conditional",'
                   b'"parameters":{"threshold":9007199254740993.0}}]')
        with TemporaryDirectory() as directory:
            source = Path(directory) / "answers.json"
            source.write_bytes(payload)
            for answer_path in (source, Path("-")):
                with self.subTest(answer_path=str(answer_path)), \
                        patch("tools.licensing_cli.load_knowledge",
                              return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                        patch("tools.licensing_cli.load_category_prompts",
                              return_value={"commercial": "Set commercial terms?"}), \
                        patch("tools.licensing_cli.sys.stdin",
                              SimpleNamespace(buffer=BytesIO(payload))):
                    result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                        policy=None, answers=answer_path, json=True,
                        write=False, archive=None))
                decision = result["package"]["license.json"]["decisions"][0]
                self.assertEqual(decision["parameters"]["threshold"], 9007199254740993)

    def test_generate_json_number_rejects_lossy_fraction(self):
        payload = (b'[{"question_id":"commercial_limit","decision":"conditional",'
                   b'"parameters":{"threshold":0.10000000000000001}}]')
        with patch("tools.licensing_cli.sys.stdin",
                   SimpleNamespace(buffer=BytesIO(payload))):
            with self.assertRaisesRegex(DataError, "cannot be represented exactly"):
                _answer_actions(Path("-"))

    def test_answer_replay_rejects_duplicate_decisions_and_context_keys(self):
        payload = b'[{"question_id":"use_software","decision":"permit","decision":"prohibit"}]'
        with patch("tools.licensing_cli.sys.stdin",
                   SimpleNamespace(buffer=BytesIO(payload))):
            with self.assertRaisesRegex(DataError, "duplicate"):
                _answer_actions(Path("-"))
        definitions = load_definitions(ROOT / "licensing/attributes/v1.json")
        snapshot = KnowledgeSnapshot.from_fixture(definitions, (), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)):
            with self.assertRaisesRegex(DataError, "--context"):
                generate_command(SimpleNamespace(root=ROOT), Namespace(
                    policy=None, answers=Path("synthetic.json"), json=True,
                    write=False, archive=None,
                    context='{"material":"software","material":"documentation"}'))

    def test_generate_short_huge_exponent_is_bounded_for_json_and_interactive(self):
        payload = b'[{"question_id":"commercial_limit","value":1e1000000000}]'
        with patch("tools.licensing_cli.sys.stdin",
                   SimpleNamespace(buffer=BytesIO(payload))):
            with self.assertRaisesRegex(DataError, "supported decimal size"):
                _answer_actions(Path("-"))

        definition = AttributeDefinition(
            id="commercial_limit", category="commercial", complexity=1,
            question="Set a commercial revenue limit?",
            options=("conditional", "no_preference"),
            parameters={"threshold": {"type": "number", "prompt": "Annual limit?",
                                      "required_when": ["conditional"], "min": 0}})
        snapshot = KnowledgeSnapshot.from_fixture((definition,), (), revision=REVISION)
        with patch("tools.licensing_cli.load_knowledge",
                   return_value=(snapshot, TEST_GENERATION_PROVENANCE)), \
                patch("tools.licensing_cli.load_category_prompts",
                      return_value={"commercial": "Set commercial terms?"}), \
                patch("tools.licensing_cli._read_line",
                      side_effect=["specify", "typo", "conditional", "1e1000000000",
                                   "-1", "25", "done"]), \
                patch("tools.licensing_cli._print_line") as printed:
            result, _ = generate_command(SimpleNamespace(root=ROOT), Namespace(
                policy=None, answers=None, json=False, write=False, archive=None))
        messages = [call.args[0] for call in printed.call_args_list]
        self.assertIn("Invalid answer: enter a number for this detail", messages)
        self.assertEqual(sum(line.startswith("Invalid answer:") for line in messages), 3)
        self.assertIn("Question ID: parameter:commercial_limit:threshold", messages)
        record, = result["package"]["license.json"]["decisions"]
        self.assertEqual(record["parameters"]["threshold"], 25)

    def test_generation_prompts_show_engine_reason_consequence_and_revision_targets(self):
        from tools.licensing_cli import _show_generation_question
        definition = AttributeDefinition(id="share", category="synthetic", complexity=1,
                                         question="Allow sharing?", options=("permit", "no_preference"))
        session = SimpleNamespace(by_id={"share": definition}, answers={"share": {"decision": "permit"}},
                                  context={"material": "software"},
                                  library=ClauseLibrary(json.loads(TEST_GENERATION_PROVENANCE["clauses_bytes"])),
                                  attestations={"authority": "cannot_confirm"})
        prompt = {"kind": "attribute", "id": "share", "text": definition.question,
                  "reason": "Required by distribution.", "options": definition.options,
                  "consequences": {"permit": "Recipients may pass copies on."}}
        with patch("tools.licensing_cli._print_line") as printed:
            _show_generation_question(prompt, session)
            _show_generation_question({
                "id": "unsupported:composition", "kind": "unsupported",
                "text": "These answers do not fit the wording.",
                "linked_decisions": [{"attribute": "usage", "question": "Allow use?",
                                      "label": "Allow", "decision": "permit"}],
                "question_ids": ["share"],
            }, session)
            _show_generation_question({"id": "unsupported:authority", "kind": "unsupported",
                                       "text": "Review authority.", "question_ids": ["share"]}, session)
        lines = [call.args[0].strip() for call in printed.call_args_list]
        self.assertTrue(any(line.startswith("No clause is available") for line in lines))
        self.assertIn("Why: Required by distribution.", lines)
        self.assertIn("Allow use?  Allow (permit)", lines)
        self.assertTrue(any("No answers have changed" in line for line in lines))
        self.assertIn("Recipients may pass copies on.", lines)
        self.assertIn("share [permit]  Allow sharing?", lines)
        self.assertIn("To revisit your declaration, remove attestation:authority", lines)
        self.assertFalse(any("revise attestation:authority confirm" in line for line in lines))


class LegacyReleaseCatalogTests(unittest.TestCase):
    def test_legacy_offline_bundle_has_no_adaptive_catalog(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tools").mkdir()
            (root / "tools/licensing_framework.py").write_text("# bundled engine\n", encoding="utf-8")
            (root / "catalog.json").write_text("{}\n", encoding="utf-8")
            report = None  # Extracted offline bundles have no active SCES report.
            self.assertEqual(validate_licensing_inputs(SimpleNamespace(root=root), report, []),
                             {"attributes": 0, "clauses": 0, "composition_rules": 0})
            (root / "catalog.json").unlink()
            with self.assertRaisesRegex(DataError, "outside a legacy offline bundle"):
                validate_licensing_inputs(SimpleNamespace(root=root), report, [])

    def test_pre_engine_release_uses_only_empty_unqualified_catalogs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in ("attributes/v1.json", "attribute-bindings/v1.json", "clauses/v1.json"):
                target = root / "licensing" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / "licensing" / name).read_bytes())
            bindings_path = root / "licensing/attribute-bindings/v1.json"
            bindings = json.loads(bindings_path.read_bytes())
            bindings["bindings"] = []
            bindings_path.write_bytes(encode(bindings))
            report = {"release": "bulk-protected-integration-0-2-71"}
            safe = legacy_licensing_inputs(SimpleNamespace(root=root), report, [])
            self.assertEqual(json.loads(safe["licensing/attribute-bindings/v1.json"])["bindings"], [])
            self.assertEqual(json.loads(safe["licensing/clauses/v1.json"])["clauses"], [])
            self.assertEqual(json.loads(safe["licensing/clauses/v1.json"])["knowledge_revision"], report["release"])
            selected = [{"claim": {"scope": {"licensing-attribute": {"id": "use_software"}}}}]
            with self.assertRaisesRegex(DataError, "selected licensing facts require catalogs"):
                legacy_licensing_inputs(SimpleNamespace(root=root), report, selected)
            clauses = root / "licensing/clauses/v1.json"
            changed = json.loads(clauses.read_bytes())
            changed["equivalences"] = [{"unqualified": True}]
            clauses.write_bytes(encode(changed))
            with self.assertRaises(DataError):
                legacy_licensing_inputs(SimpleNamespace(root=root), report, [])


if __name__ == "__main__":
    unittest.main()
