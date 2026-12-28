"""Test exact publisher rights bytes without acquiring or distributing real statements."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

from tools.distribution import (
    CC_LEGAL_TEXTS, CC_RIGHTS, CC_RIGHTS_SHA256, COVERAGE, POLYFORM_RIGHTS, RIGHTS_DOCUMENTS, RIGHTS_MAX_BYTES,
    BUNDLE_SUPPORT,
    bundle, licensing_catalog_bytes, licensing_projection_artifacts, qualified_export, read_rights_document,
    validate, validate_discovery, validate_incoming_snapshots,
    validate_licensing_inputs, validate_texts,
)
from tools.records import COVERAGE_VERSION_V3, Catalog, DataError, NoRedirects, decode, encode


class ParallelValidationTests(unittest.TestCase):
    def setUp(self):
        from tools import distribution as dist
        self.dist = dist
        self.catalog = SimpleNamespace(root=Path.cwd())
        self.saved = {"source_manifest": "manifest.json", "snapshot": "first"}
        self.source = {"release": "sample"}
        self.result = ({"release": "current"}, ["validated"])
        self.current = self.enterContext(patch.object(dist, "qualified", return_value=self.result))
        self.history = self.enterContext(patch.object(dist, "validate_incoming_snapshots"))
        self.enterContext(patch.object(dist, "check_history"))
        self.enterContext(patch.object(dist, "_current_snapshot", return_value=self.saved))
        self.discover = self.enterContext(patch.object(dist, "_validate_discovery", return_value=(self.saved, {})))
        self.read = self.enterContext(patch.object(dist, "read", return_value=self.source))
        from tools.spdx_replay import archive_origins
        self.real_origins = archive_origins
        self.origins = self.enterContext(patch("tools.spdx_replay.archive_origins", return_value=["origin"]))
        self.compare = self.enterContext(patch("tools.spdx_replay.compare_registry"))
        self.download = self.enterContext(patch("tools.spdx_replay.replay_download"))

    def run_local(self, **changes):
        args = dict(policy="policy", base="base", spdx_archive="local", parallel_sces=True)
        return self.dist._validate_registry(self.catalog, **(args | changes))

    def test_local_overlap_replays_only_matching_history_then_current_once(self):
        from threading import Event
        started, visited = Event(), Event()

        def current(*args, **kwargs):
            started.set()
            self.assertTrue(visited.wait(5))
            return self.result

        def incoming(*args, replay_spdx, **kwargs):
            self.assertTrue(started.wait(5))
            visited.set()
            self.assertFalse(replay_spdx("different", {"release": "old"}, "base"))
            self.assertTrue(replay_spdx("historic", dict(self.source), "base"))
            return "verified"

        self.current.side_effect = current
        self.history.side_effect = incoming
        self.assertEqual(self.run_local(), self.result)
        self.origins.assert_called_once_with(self.source, "local")
        self.assertEqual([c.args for c in self.compare.call_args_list],
                         [("historic", ["origin"], self.source, "base"),
                          (self.catalog, ["origin"], self.source, "verified")])
        self.download.assert_not_called()

    def test_local_overlap_rejects_changed_manifest_or_ledger(self):
        self.read.side_effect = [self.source, {"release": "changed"}]
        with self.assertRaisesRegex(DataError, "source changed"):
            self.run_local()
        self.read.side_effect = None
        self.discover.return_value = (dict(self.saved, snapshot="changed"), {})
        with self.assertRaisesRegex(DataError, "coverage"):
            self.run_local()
        self.compare.assert_not_called()

    def test_synchronous_replay_rereads_manifest_and_coverage_after_history(self):
        self.read.side_effect = [self.source, {"release": "changed"}]
        with self.assertRaisesRegex(DataError, "source changed"):
            self.run_local(parallel_sces=False)
        self.read.side_effect = None
        self.discover.return_value = (dict(self.saved, snapshot="changed"), {})
        with self.assertRaisesRegex(DataError, "coverage"):
            self.run_local(parallel_sces=False)
        self.compare.assert_not_called()

    def test_malformed_archive_pin_raises_domain_error_before_reading_file(self):
        self.origins.side_effect = self.real_origins
        for source in ({}, {"data_commit": 42, "archive": {}},
                       {"data_commit": "a" * 40, "archive": {"sha256": []}}):
            self.read.return_value = source
            with self.subTest(source=source), self.assertRaisesRegex(DataError, "malformed local SPDX manifest"):
                self.run_local()
        self.current.assert_not_called()

    def test_local_overlap_preserves_errors_and_requires_one_archive(self):
        for invalid in ({"base": None}, {"policy": None}, {"spdx_archive": None},
                        {"fetch_spdx_archive": True}, {"live_session": True}):
            with self.subTest(invalid=invalid), self.assertRaises(DataError):
                self.run_local(**invalid)
        self.current.assert_not_called()
        for gate in (self.origins, self.current, self.history, self.discover, self.compare):
            gate.side_effect = DataError("gate failed")
            with self.subTest(gate=gate), self.assertRaisesRegex(DataError, "gate failed"):
                self.run_local()
            gate.side_effect = None
        self.download.assert_not_called()

    def test_fetched_overlap_keeps_one_download_cache(self):
        self.history.return_value = "verified"
        self.assertEqual(self.run_local(spdx_archive=None, fetch_spdx_archive=True), self.result)
        replay = self.history.call_args.kwargs["replay_spdx"]
        self.assertTrue(replay.keywords["historical"])
        self.assertIs(replay.keywords["archives"], self.download.call_args.kwargs["archives"])
        self.origins.assert_not_called()


class DistributionTests(unittest.TestCase):
    def test_offline_projection_must_fit_recorded_selection(self):
        from tools.distribution import check_archive_selection
        saved = {"assessment": {"catalog": {"accepted_entities": 2},
                                "qualification": {"selected_claims": 3,
                                                  "recorded_claim_revisions": 5,
                                                  "status": "qualified-selection"}}}
        with TemporaryDirectory() as directory, \
             patch("tools.distribution._current_snapshot", return_value=saved) as current:
            catalog = Catalog(Path(directory).resolve())
            check_archive_selection(catalog, [{}], [{}])
            current.assert_not_called()
            (catalog.root / "catalog.json").write_bytes(b"{}")
            check_archive_selection(catalog, [{}] * 3, [{}])
            current.assert_called_once_with(catalog)
            for count in (2, 4):
                with self.assertRaisesRegex(DataError, "claim count"):
                    check_archive_selection(catalog, [{}] * count, [{}])
            with self.assertRaisesRegex(DataError, "entities exceed"):
                check_archive_selection(catalog, [{}] * 3, [{}] * 3)

    def test_validate_extracted_adaptive_archive_checks_snapshot_manifest(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            projection = root / "licensing/qualified-snapshot-v1.json"
            projection.parent.mkdir(parents=True)
            projection.write_bytes(b"{}\n")
            catalog = SimpleNamespace(root=root)
            with patch("tools.distribution.qualified", return_value=(None, ())), \
                 patch("tools.distribution._validate_discovery",
                       return_value=({"source_manifest": "unused"}, ())):
                with self.assertRaisesRegex(DataError, "offline"):
                    validate(catalog)
                with patch("tools.knowledge.load_knowledge",
                           return_value=(None, {"archived_bytes": {}})) as checked, \
                     patch("tools.distribution.validate_licensing_inputs") as legacy:
                    self.assertEqual(validate(catalog), (None, ()))
                    checked.assert_called_once_with(catalog, None)
                    legacy.assert_not_called()

    def test_legacy_release_rejects_selected_mapping_with_ordinary_scope(self):
        from tools.distribution import legacy_licensing_inputs
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in ("licensing/attributes/v1.json",
                         "licensing/attribute-bindings/v1.json",
                         "licensing/clauses/v1.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((Path(__file__).resolve().parent.parent / name).read_bytes())
            binding_path = root / "licensing/attribute-bindings/v1.json"
            binding = decode(binding_path.read_bytes())
            binding["bindings"] = []
            binding_path.write_bytes(encode(binding))
            catalog = SimpleNamespace(root=root)
            report = {"release": "adaptive-attribute-reference-0-2-72"}
            self.assertEqual(len(legacy_licensing_inputs(catalog, report, [])), 3)
            for predicate in ("attribute-mapping", "rule-composition",
                              "license-equivalence", "composition-profile-identity"):
                with self.subTest(predicate=predicate):
                    selected = [{"claim": {"predicate": predicate, "scope": {
                        "edition": "2.0", "material": "software", "activity": "use"}}}]
                    with self.assertRaisesRegex(DataError, "selected licensing facts"):
                        legacy_licensing_inputs(catalog, report, selected)

    def test_data_only_tree_rejects_selected_engine_claims_without_catalogs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            catalog = SimpleNamespace(root=root)
            report = {"release": "pre-engine-fixture", "source_commit": "a" * 40}
            for predicate in ("attribute-mapping", "rule-composition",
                              "composition-profile-identity", "license-equivalence"):
                with self.subTest(predicate=predicate):
                    claims = [{"claim": {"predicate": predicate, "scope": {
                        "edition": "2.0", "material": "software"}}}]
                    with self.assertRaisesRegex(DataError, "selected licensing facts"):
                        validate_licensing_inputs(catalog, report, claims)

    def test_legacy_release_rejects_malformed_clause_header(self):
        from tools.distribution import legacy_licensing_inputs
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in ("licensing/attributes/v1.json",
                         "licensing/attribute-bindings/v1.json",
                         "licensing/clauses/v1.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((Path(__file__).resolve().parent.parent / name).read_bytes())
            header = root / "licensing/clauses/v1.json"
            malformed = decode(header.read_bytes())
            del malformed["clauses"]
            header.write_bytes(encode(malformed))
            with self.assertRaisesRegex(DataError, "clause catalog header"):
                legacy_licensing_inputs(SimpleNamespace(root=root), {"release": "fixture"}, [])

    def test_legacy_offline_validation_rejects_orphan_clause_record(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "catalog.json").write_bytes(b"{}\n")
            orphan = root / "licensing/clauses/records/orphan.json"
            orphan.parent.mkdir(parents=True)
            orphan.write_bytes(b"{}\n")
            with self.assertRaisesRegex(DataError, "clause records require"):
                validate_licensing_inputs(SimpleNamespace(root=root), None, [])

    def test_legacy_offline_rebundle_does_not_read_missing_catalogs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name, data in (
                    ("tools/licensing_framework.py", b"# legacy bundled engine\n"),
                    ("catalog.json", b"{}\n"),
                    ("research/sources/offline.json", b"{}\n"),
                    ("registry/coverage/snapshots/offline.json", b"{}\n")):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            catalog = SimpleNamespace(root=root, candidates={}, packaged={}, profiles={})
            coverage = {"schema_version": "3.0.0",
                        "source_manifest": "research/sources/offline.json",
                        "snapshot": "registry/coverage/snapshots/offline.json"}
            with patch("tools.distribution._has_active_selection", return_value=False), \
                    patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                    patch("tools.distribution.discovery_export", return_value={}), \
                    patch("tools.distribution.BUNDLE_SUPPORT", set(
                        ("licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
                         "licensing/clauses/v1.json"))):
                output = root / "bundle.zip"
                bundle(catalog, output)
                repeat = root / "repeat.zip"
                bundle(catalog, repeat)
            self.assertEqual(output.read_bytes(), repeat.read_bytes())
            with ZipFile(output) as archive:
                self.assertFalse(any(name.startswith("licensing/") for name in archive.namelist()))
                self.assertIn("catalog.json", archive.namelist())

    def test_legacy_offline_rebundle_keeps_previous_support_member_set(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            # Frozen BUNDLE_SUPPORT from protected 0.2.71 at 654fbf12.
            producer_support = {
                "LICENSE", "README.md", "license-index", "license-index.cmd", COVERAGE,
                "docs/CLI.md", "docs/CODEX_GATE.md", "docs/GOVERNANCE_REVIEW.md", "docs/MAINTENANCE.md",
                "docs/PROFILE_QUALIFICATION.md", "docs/PUBLICATION.md", "docs/RESEARCH_STATUS.md", "docs/SCOPE.md",
                "research/sources/predecessor-assessment.md", "schemas/domain/registry-v1.schema.json",
                "tools/__init__.py", "tools/coverage_context.py", "tools/distribution.py", "tools/index.py", "tools/li_install.py",
                "tools/qualification.py", "tools/reconcile.py", "tools/records.py", "tools/review_plan.py",
                "tools/sces_batched_git.py",
                "tools/run_isolated.py", "tools/schema_check.py", "tools/spdx_replay.py",
            }
            source_root = Path(__file__).resolve().parents[1]
            for name in (*sorted(producer_support),
                         "research/sources/offline.json",
                         "registry/coverage/snapshots/offline.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                original = source_root / name
                target.write_bytes(original.read_bytes() if original.is_file()
                                   else b"{}\n")
            catalog = SimpleNamespace(root=root, candidates={}, packaged={}, profiles={})
            coverage = {"schema_version": "3.0.0",
                        "source_manifest": "research/sources/offline.json",
                        "snapshot": "registry/coverage/snapshots/offline.json"}
            with patch("tools.distribution._has_active_selection", return_value=False), \
                    patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                    patch("tools.distribution.discovery_export", return_value={}):
                output = root / "legacy-rebundle.zip"
                bundle(catalog, output)
            with ZipFile(output) as archive:
                members = set(archive.namelist())
            self.assertEqual(members, producer_support | {
                "catalog.json", coverage["source_manifest"], coverage["snapshot"]})
            (root / "tools/atomic_file.py").write_bytes(b"")
            with patch("tools.distribution._has_active_selection", return_value=False), \
                    patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                    patch("tools.distribution.discovery_export", return_value={}):
                with self.assertRaisesRegex(DataError, "ambiguous legacy"):
                    bundle(catalog, root / "mixed.zip")

    def test_current_launcher_starts_with_pre_engine_qualified_release(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source_root = Path(__file__).resolve().parents[1]
            for name in (*sorted(BUNDLE_SUPPORT - set((
                    "licensing/attributes/v1.json",
                    "licensing/attribute-bindings/v1.json",
                    "licensing/clauses/v1.json"))),
                         "research/sources/offline.json",
                         "registry/coverage/snapshots/offline.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                original = source_root / name
                target.write_bytes(original.read_bytes() if original.is_file()
                                   else b"{}\n")
            catalog = SimpleNamespace(root=root, candidates={}, packaged={}, profiles={})
            coverage = {"schema_version": "3.0.0",
                        "source_manifest": "research/sources/offline.json",
                        "snapshot": "registry/coverage/snapshots/offline.json"}
            with patch("tools.distribution._has_active_selection", return_value=True), \
                    patch("tools.distribution.qualified", return_value=(
                        {"release": "pre-engine-fixture"}, ())), \
                    patch("tools.distribution.licensing_catalog_bytes", return_value=None), \
                    patch("tools.distribution.validate_licensing_inputs"), \
                    patch("tools.distribution._validate_discovery", return_value=(coverage, ())), \
                    patch("tools.distribution.discovery_export", return_value={}):
                output = root / "legacy-current-launcher.zip"
                bundle(catalog, output)
            extracted = root / "extracted"
            with ZipFile(output) as archive:
                archive.extractall(extracted)
                self.assertIn("tools/clause_library.py", archive.namelist())
                self.assertNotIn("licensing/clauses/v1.json", archive.namelist())
            result = subprocess.run((sys.executable, "-m", "tools.index", "--help"),
                                    cwd=extracted, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("coverage", result.stdout)

    def test_projection_entities_are_selected_identities_only(self):
        def entity(identifier, claim_id):
            return {"id": identifier, "kind": "clause",
                    "identity_claim": {"kind": "claim", "id": claim_id, "revision": 1}}
        selected = entity("selected", "selected-identity")
        staged = entity("staged", "staged-identity")
        catalog = SimpleNamespace(entities={"selected": selected, "staged": staged})
        claims = [{"claim": {"id": "selected-identity", "revision": 1,
                              "subject": "e-selected"}}]
        report = {"release": "fixture", "source_commit": "a" * 40}
        self.assertEqual(qualified_export(catalog, report, claims)["entities"], [selected])
        chosen = {**selected, "kind": "license", "crosswalks": [
            {"origin": "spdx", "key": "Selected-1",
             "claim": {"kind": "claim", "id": "selected-crosswalk", "revision": 1}},
            {"origin": "spdx", "key": "Unselected-1",
             "claim": {"kind": "claim", "id": "unselected-crosswalk", "revision": 1}}]}
        chosen["aliases"] = [
            {"name": "Selected alias", "claim": {"kind": "claim",
              "id": "selected-alias", "revision": 1}},
            {"name": "Unselected alias", "claim": {"kind": "claim",
              "id": "unselected-alias", "revision": 1}}]
        chosen["relations"] = [
            {"type": "related", "target": {"id": "selected"}, "claim": {"kind": "claim",
              "id": "selected-relation", "revision": 1}},
            {"type": "related", "target": {"id": "selected"}, "claim": {"kind": "claim",
              "id": "unselected-relation", "revision": 1}}]
        chosen_catalog = SimpleNamespace(entities={"selected": chosen})
        chosen_claims = [*claims, *({"claim": {"id": identifier,
                                               "revision": 1, "subject": "e-selected"}}
                                     for identifier in ("selected-crosswalk", "selected-alias",
                                                        "selected-relation"))]
        filtered = qualified_export(chosen_catalog, report, chosen_claims)["entities"][0]
        self.assertEqual([item["key"] for item in filtered["crosswalks"]], ["Selected-1"])
        self.assertEqual([item["key"] for item in chosen["crosswalks"]],
                         ["Selected-1", "Unselected-1"])
        self.assertEqual([item["name"] for item in filtered["aliases"]],
                         ["Selected alias"])
        self.assertEqual(len(filtered["relations"]), 1)
        self.assertEqual(filtered["relations"][0]["claim"]["id"], "selected-relation")
        dangling = {**chosen, "relations": [
            {**chosen["relations"][0], "target": {"id": "staged"}}]}
        with self.assertRaisesRegex(DataError, "unselected or unknown local target"):
            qualified_export(SimpleNamespace(entities={"selected": dangling,
                                                       "staged": staged}),
                             report, chosen_claims)
        self.assertEqual(len(chosen["aliases"]), 2)
        self.assertEqual(len(chosen["relations"]), 2)
        catalog_bytes = {name: b"{}" for name in (
            "licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json")}
        catalog_bytes["licensing/clauses/v1.json"] = encode({
            "schema_version": "1.0.0", "knowledge_revision": "fixture",
            "clauses": [], "rules": [], "equivalences": []})
        with patch("tools.licensing_framework.load_definitions", return_value=()), \
                patch("tools.licensing_framework.load_attribute_bindings", return_value=()), \
                patch("tools.licensing_framework.KnowledgeSnapshot._from_pinned_export",
                      return_value=SimpleNamespace(to_dict=lambda: {})) as project:
            artifacts = licensing_projection_artifacts(
                catalog, report, claims, catalog_bytes=catalog_bytes)
        self.assertEqual(project.call_args.kwargs["question_vocabulary_qualification"],
                         "frozen-source-unselected")
        self.assertEqual(project.call_args.args[0]["entities"], [selected])
        self.assertEqual(decode(artifacts["licensing/qualified-entities-v1.json"]), [selected])
        manifest = decode(artifacts["licensing/qualified-snapshot-manifest-v1.json"])
        self.assertEqual(manifest["qualified_entities_sha256"],
                         sha256(artifacts["licensing/qualified-entities-v1.json"]).hexdigest())

    def test_serialized_projection_does_not_select_frozen_question_catalog(self):
        report = {"repository": "software-commons/license-index",
                  "synthetic": False,
                  "outcome": "structure-and-recorded-review-qualified",
                  "release": "fixture", "source_commit": "a" * 40}
        catalog_bytes = {
            "licensing/attributes/v1.json": b"{}",
            "licensing/attribute-bindings/v1.json": b"{}",
            "licensing/clauses/v1.json": encode({
                "schema_version": "1.0.0", "knowledge_revision": "fixture",
                "clauses": [], "rules": [], "equivalences": []}),
        }
        with patch("tools.licensing_framework.load_definitions", return_value=()), \
             patch("tools.licensing_framework.load_attribute_bindings", return_value=()), \
             patch("tools.distribution.qualified_export", return_value={
                 "release": report, "entities": [], "claims": []}):
            artifacts = licensing_projection_artifacts(
                SimpleNamespace(), report, [], catalog_bytes=catalog_bytes)
        snapshot = decode(artifacts["licensing/qualified-snapshot-v1.json"])
        self.assertEqual(snapshot["qualification"], "selected-sces")
        self.assertEqual(snapshot["question_vocabulary_qualification"],
                         "frozen-source-unselected")

    def test_clause_records_are_bound_to_frozen_source_path_set_and_bytes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            names = ("licensing/attributes/v1.json",
                     "licensing/attribute-bindings/v1.json", "licensing/clauses/v1.json",
                     "licensing/clauses/records/alpha.json")
            frozen = {name: (b"{}\n" if name.endswith("alpha.json")
                             else (Path(__file__).resolve().parent.parent / name).read_bytes())
                      for name in names}
            for name, payload in frozen.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            blobs = {name: character * 40 for name, character in zip(names, "abcd")}
            report = {"source_commit": "e" * 40}
            with patch("tools.distribution._git_blobs", return_value=blobs), \
                    patch("tools.distribution._git",
                          side_effect=lambda _root, *_args: frozen[next(
                              name for name, oid in blobs.items() if oid == _args[-1])]):
                self.assertEqual(licensing_catalog_bytes(SimpleNamespace(root=root), report), frozen)
                record = root / names[-1]
                record.write_bytes(b"changed\n")
                with self.assertRaisesRegex(DataError, "clause record differs"):
                    licensing_catalog_bytes(SimpleNamespace(root=root), report)
                record.unlink()
                with self.assertRaisesRegex(DataError, "differ from the frozen qualified source"):
                    licensing_catalog_bytes(SimpleNamespace(root=root), report)

    def test_active_release_rejects_removed_frozen_catalogs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "tools").mkdir()
            (root / "tools/licensing_framework.py").write_bytes(b"# engine\n")
            (root / "catalog.json").write_bytes(b"{}\n")
            report = {"source_commit": "a" * 40, "release": "fixture"}
            with patch("tools.distribution._git_blobs", return_value={
                    "licensing/attributes/v1.json": "b" * 40}):
                with self.assertRaisesRegex(DataError, "frozen licensing catalogs are missing"):
                    licensing_catalog_bytes(SimpleNamespace(root=root), report)
                with self.assertRaisesRegex(DataError, "frozen licensing catalogs are missing"):
                    validate_licensing_inputs(SimpleNamespace(root=root), report, [])

    def test_nonempty_frozen_clause_record_reaches_normal_validation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            names = ("licensing/attributes/v1.json",
                     "licensing/attribute-bindings/v1.json", "licensing/clauses/v1.json")
            frozen = {name: (Path(__file__).resolve().parent.parent / name).read_bytes()
                      for name in names}
            text = "Synthetic alpha clause."
            row = {"id": "alpha", "version": "1.0.0", "order": 10,
                   "text": text, "text_sha256": sha256(text.encode()).hexdigest(),
                   "expresses": [], "requires": [], "excludes": [], "variables": [],
                   "qualifications": {}, "reuse_scope": "compose",
                   "source": {"kind": "test"},
                   "entity_id": "123456789abc4def8abc123456789abc",
                   "applicability": {}}
            record_path = "licensing/clauses/records/alpha.json"
            frozen[record_path] = encode(row)
            for name, payload in frozen.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            blobs = {name: character * 40 for name, character in zip(frozen, "abcd")}
            revision = decode(frozen["licensing/clauses/v1.json"])["knowledge_revision"]
            report = {"source_commit": "e" * 40, "release": revision}
            from tools.clause_library import ClauseError, ClauseLibrary
            validate_catalog = ClauseLibrary.validate_catalog

            def checked_library(data, definitions, **kwargs):
                self.assertEqual(data["clauses"], [row])
                self.assertTrue(definitions)
                with self.assertRaises(ClauseError):
                    validate_catalog(data, definitions, **kwargs)
                return revision, 1, 0
            with patch("tools.distribution._git_blobs", return_value=blobs), \
                    patch("tools.distribution._git",
                          side_effect=lambda _root, *_args: frozen[next(
                              name for name, oid in blobs.items() if oid == _args[-1])]), \
                    patch.object(ClauseLibrary, "validate_catalog", side_effect=checked_library), \
                    patch("tools.distribution.qualified_export",
                          return_value={"entities": [], "claims": [], "release": report}), \
                    patch("tools.licensing_framework.KnowledgeSnapshot._from_pinned_export"):
                result = validate_licensing_inputs(SimpleNamespace(root=root), report, [])
            self.assertEqual(result["clauses"], 1)

    def test_offline_rebundle_uses_exact_checked_archive_bytes(self):
        names = ("selection/qualification.json", "licensing/qualified-snapshot-v1.json",
                 "licensing/selected-claims-v1.json",
                 "licensing/qualified-entities-v1.json",
                 "licensing/qualified-snapshot-manifest-v1.json",
                 "licensing/attributes/v1.json",
                 "licensing/attribute-bindings/v1.json",
                 "licensing/clauses/v1.json")
        frozen = {name: ("checked " + name).encode() for name in names}
        frozen["selection/qualification.json"] = encode({"release": "fixture"})
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in (*names, "research/sources/offline.json",
                         "registry/coverage/snapshots/offline.json"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(frozen.get(name, b"{}"))
            catalog = SimpleNamespace(root=root, candidates={}, packaged={}, profiles={})

            def change_after_check(*_args, **_kwargs):
                for name in names:
                    (root / name).write_bytes(b"changed after integrity check")
                return ({"schema_version": "3.0.0",
                         "source_manifest": "research/sources/offline.json",
                         "snapshot": "registry/coverage/snapshots/offline.json"}, ())

            with patch("tools.distribution._has_active_selection", return_value=False), \
                    patch("tools.knowledge.load_knowledge",
                          return_value=(None, {"archived_bytes": frozen})), \
                    patch("tools.distribution._validate_discovery",
                          side_effect=change_after_check), \
                    patch("tools.distribution.discovery_export", return_value={}), \
                    patch("tools.distribution.BUNDLE_SUPPORT", set(names)):
                output = root / "bundle.zip"
                bundle(catalog, output)
            with ZipFile(output) as archive:
                for name in names:
                    self.assertEqual(archive.read(name), frozen[name])
            # The source and offline routes must serialize the complete ZIP
            # identically, including member order and metadata.
            source_bundle = root / "source-bundle.zip"
            source_catalog = {**frozen}
            report_path = root / "sces/releases/fixture/qualification.json"
            report_path.parent.mkdir(parents=True)
            report_path.write_bytes(frozen["selection/qualification.json"])
            projected = {name: frozen[name] for name in names
                         if name.startswith("licensing/qualified-")
                         or name == "licensing/selected-claims-v1.json"}
            with patch("tools.distribution._has_active_selection", return_value=True), \
                    patch("tools.distribution.qualified", return_value=({"release": "fixture"}, ())), \
                    patch("tools.distribution.licensing_catalog_bytes", return_value=source_catalog), \
                    patch("tools.distribution.validate_licensing_inputs"), \
                    patch("tools.distribution.licensing_projection_artifacts",
                          return_value=projected), \
                    patch("tools.distribution._validate_discovery",
                          return_value=({"schema_version": "3.0.0",
                                         "source_manifest": "research/sources/offline.json",
                                         "snapshot": "registry/coverage/snapshots/offline.json"}, ())), \
                    patch("tools.distribution.discovery_export", return_value={}), \
                    patch("tools.distribution.BUNDLE_SUPPORT", set(names)):
                bundle(catalog, source_bundle)
            self.assertEqual(output.read_bytes(), source_bundle.read_bytes())

    def test_bundle_keeps_frozen_licensing_bytes_after_worktree_changes(self):
        names = ("licensing/attributes/v1.json", "licensing/attribute-bindings/v1.json",
                 "licensing/clauses/v1.json")
        frozen = {name: ("frozen " + name).encode() for name in names}
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in (*names, "research/sources/offline.json",
                         "registry/coverage/snapshots/offline.json"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(frozen.get(name, b"{}"))
            catalog = SimpleNamespace(root=root, candidates={}, packaged={}, profiles={})

            report_path = root / "sces/releases/fixture/qualification.json"
            report_path.parent.mkdir(parents=True)
            report_path.write_bytes(encode({"release": "fixture"}))

            def change_after_validation(*_args, **_kwargs):
                for name in names:
                    (root / name).write_bytes(b"changed after validation")
                return ({"schema_version": "3.0.0",
                         "source_manifest": "research/sources/offline.json",
                         "snapshot": "registry/coverage/snapshots/offline.json"}, ())

            with patch("tools.distribution._has_active_selection", return_value=True), \
                    patch("tools.distribution.qualified", return_value=({"release": "fixture"}, ())), \
                    patch("tools.distribution.licensing_catalog_bytes", return_value=frozen), \
                    patch("tools.distribution.validate_licensing_inputs"), \
                    patch("tools.distribution._validate_discovery",
                          side_effect=change_after_validation), \
                    patch("tools.distribution.discovery_export", return_value={}), \
                    patch("tools.distribution.licensing_projection_artifacts",
                          return_value={"licensing/qualified-snapshot-v1.json": b"{}"}) as projection, \
                    patch("tools.distribution.BUNDLE_SUPPORT", set(names)):
                output = root / "bundle.zip"
                bundle(catalog, output)
            self.assertIs(projection.call_args.kwargs["catalog_bytes"], frozen)
            with ZipFile(output) as archive:
                for name in names:
                    self.assertEqual(archive.read(name), frozen[name])

    def test_bundle_rejects_nested_registry_inputs_before_validation_or_writes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            catalog = Catalog(root)
            with (patch("tools.distribution.validate_discovery",
                        side_effect=AssertionError("discovery validation should not start")) as validate,
                  patch("tools.distribution.write_license") as write):
                for section in ("registry", "sces", "research", "legal-texts", "licensing"):
                    with self.subTest(section=section):
                        output = root / section / "nested" / "discovery.zip"
                        output.parent.mkdir(parents=True)
                        with self.assertRaisesRegex(DataError, "outside.*input"):
                            bundle(catalog, output)
                        self.assertFalse(output.exists())
                validate.assert_not_called()
                write.assert_not_called()

    @patch("tools.distribution.COVERAGE_VERSION", COVERAGE_VERSION_V3)
    def test_bundle_retains_removed_and_historical_spdx_origin_manifests(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()

            def write(name, data):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(encode(data))
                return path

            identity = "123456789abc4def8123456789abcdef"
            source_pin = "a" * 40
            history_pin = "b" * 40
            current_pin = "c" * 40
            origin = {
                "kind": "spdx", "identifier": "Removed-Fixture", "name": "Retained fixture",
                "source": source_pin, "release": "3.28.0", "list_kind": "license", "deprecated": False,
                "metadata": {"licenseId": "Removed-Fixture", "name": "Retained fixture", "isDeprecatedLicenseId": False},
                "artifacts": {"detail": {"path": "json/details/Removed-Fixture.json", "sha256": "d" * 64, "bytes": 1}},
            }
            candidate = {
                "id": identity, "disposition": "historical", "reason": "Synthetic removal fixture",
                "origin": origin,
                "history": [{"origin": {**origin, "release": "3.27.0", "source": history_pin}}],
                "membership": {"status": "removed", "release": "3.29.0", "source": current_pin},
            }
            candidate_path = f"registry/candidates/{identity[:2]}/{identity}.json"
            write(candidate_path, candidate)
            current_source = "research/sources/spdx-3.29.0.json"
            write(current_source, {
                "release": "3.29.0", "data_commit": current_pin, "xml_commit": current_pin,
                "manifests": {}, "population": dict.fromkeys((
                    "licenses", "exceptions", "deprecated_licenses", "deprecated_exceptions",
                    "missing_text", "missing_template",
                ), 0),
            })
            catalog = Catalog(root)
            assessment = catalog.coverage(schema_version=COVERAGE_VERSION_V3)
            counts = assessment["catalog"]
            self.assertEqual(counts["spdx_licenses"], 0)
            self.assertEqual(counts["spdx_historical_only"], 1)
            self.assertEqual(counts["candidate_dispositions"], {"historical": 1})
            snapshot = "registry/coverage/snapshots/3.29.0.json"
            coverage = {
                "schema_version": COVERAGE_VERSION_V3, "cutoff": "2026-11-23", "method": "Synthetic removal fixture",
                "source_manifest": current_source, "snapshot": snapshot,
                "assessment": assessment,
            }
            write(COVERAGE, coverage)
            write(snapshot, coverage)
            older_sources = {
                "research/sources/spdx-3.28.0.json": {"release": "3.28.0", "data_commit": source_pin},
                "research/sources/spdx-3.27.0.json": {"release": "3.27.0", "data_commit": history_pin},
            }
            output = root / "discovery.zip"
            with patch("tools.distribution.BUNDLE_SUPPORT", {COVERAGE}):
                with self.assertRaisesRegex(DataError, "unregistered retained SPDX source pin"):
                    bundle(catalog, output)
                self.assertFalse(output.exists())
                for name, source in older_sources.items():
                    write(name, source)
                bundle(catalog, output)
                repeat = root / "repeat.zip"
                bundle(catalog, repeat)
            self.assertEqual(output.read_bytes(), repeat.read_bytes())
            with ZipFile(output) as archive:
                for name, source in older_sources.items():
                    self.assertEqual(archive.read(name), encode(source))
                self.assertEqual(archive.read(candidate_path), encode(candidate))
                exported = decode(archive.read("catalog.json"))
                self.assertEqual(exported["candidates"][0]["record"], candidate)
                self.assertEqual(exported["coverage"], coverage)


    @patch("tools.distribution.COVERAGE_VERSION", COVERAGE_VERSION_V3)
    def test_snapshot_restoration_replays_the_original_archival_inputs(self):
        for original_matches in (False, True):
            with self.subTest(original_matches=original_matches), TemporaryDirectory() as directory:
                root = Path(directory).resolve()

                def git(*arguments):
                    return subprocess.run(["git", "-C", str(root), *arguments], check=True,
                                          capture_output=True, text=True).stdout.strip()

                def commit(message):
                    git("add", "-A")
                    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", message)
                    return git("rev-parse", "HEAD")

                def write(name, value):
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(encode(value))

                identity = "123456789abc4def8123456789abcdef"
                candidate_path = f"registry/candidates/{identity[:2]}/{identity}.json"
                source_path = "research/sources/spdx-3.29.0.json"
                candidate = {
                    "id": identity, "reason": "Synthetic restoration fixture", "history": [],
                    "origin": {"kind": "publisher", "identifier": "Fixture", "name": "Fixture",
                               "source": "https://example.invalid/fixture"},
                }

                def set_disposition(disposition):
                    write(candidate_path, {**candidate, "disposition": disposition})

                def snapshot(name, *, assessment=None):
                    row = {"schema_version": COVERAGE_VERSION_V3, "cutoff": "2026-11-23", "method": "Synthetic coverage fixture",
                           "source_manifest": source_path, "snapshot": f"registry/coverage/snapshots/{name}.json",
                           "assessment": (Catalog(root).coverage(schema_version=COVERAGE_VERSION_V3)
                                          if assessment is None else assessment)}
                    write(row["snapshot"], row)
                    write(COVERAGE, row)
                    return row

                git("init", "--quiet")
                git("config", "core.autocrlf", "false")
                write(source_path, {"release": "3.29.0", "data_commit": "a" * 40, "xml_commit": "b" * 40,
                                    "manifests": {}, "population": dict.fromkeys((
                                        "licenses", "exceptions", "deprecated_licenses", "deprecated_exceptions",
                                        "missing_text", "missing_template",
                                    ), 0)})
                set_disposition("excluded")
                restored_assessment = Catalog(root).coverage(schema_version=COVERAGE_VERSION_V3)
                set_disposition("unresolved")
                base = commit("Set a synthetic discovery baseline")

                if original_matches:
                    set_disposition("excluded")
                archived = snapshot("original", assessment=restored_assessment)
                original = commit("Archive the first assessment")

                set_disposition("unresolved")
                snapshot("intervening")
                commit("Select a second assessment")

                set_disposition("excluded")
                write(COVERAGE, archived)
                commit("Restore the first assessment after the registry changes")
                validate_discovery(Catalog(root))

                if original_matches:
                    replays = []

                    def replay(catalog, _source, predecessor):
                        replays.append((catalog.candidates[identity]["disposition"], predecessor))

                    validate_incoming_snapshots(root, base, replay_spdx=replay)
                    self.assertEqual(replays, [("excluded", base), ("unresolved", original)])
                else:
                    with self.assertRaisesRegex(DataError, f"original.json: coverage differs.*{original}"):
                        validate_incoming_snapshots(root, base)


class RightsTests(unittest.TestCase):
    def test_approved_cc_installers_require_exact_current_publisher_pins(self):
        for identifier in CC_LEGAL_TEXTS:
            with self.subTest(identifier=identifier):
                catalog = Catalog()
                original = catalog.packaged[identifier]
                self.assertEqual((original["rights"], original["rights_sha256"]), (CC_RIGHTS, CC_RIGHTS_SHA256))
                catalog.packaged = {identifier: original}
                validate_texts(catalog)

                missing = {key: value for key, value in original.items() if key != "rights_sha256"}
                catalog.packaged[identifier] = missing
                with self.assertRaisesRegex(DataError, f"invalid rights digest for {identifier}"):
                    validate_texts(catalog)

                catalog.packaged[identifier] = {**original, "rights_sha256": "0" * 64}
                with self.assertRaisesRegex(DataError, f"invalid rights digest for {identifier}"):
                    validate_texts(catalog)
                catalog.packaged[identifier] = missing
                with self.assertRaisesRegex(DataError, f"(?:unverified archival publisher reference|invalid rights digest) for {identifier}"):
                    validate_texts(catalog, archived=True)

                catalog.packaged[identifier] = original
                with self.assertRaisesRegex(DataError, f"publisher rights SHA-256 mismatch for {identifier}"):
                    validate_texts(catalog, rights_reader=lambda _: b"Tampered publisher archive")

    def test_one_cc_edition_cannot_supply_another_edition(self):
        catalog = Catalog()
        wanted = "CC-BY-NC-SA-4.0"
        original = catalog.packaged[wanted]
        other = catalog.packaged["CC-BY-SA-4.0"]
        alternate = (catalog.root / other["path"]).read_bytes()
        catalog.packaged = {wanted: {**original, "bytes": len(alternate), "sha256": sha256(alternate).hexdigest(),
                                    "source": other["source"]}}
        with self.assertRaisesRegex(DataError, f"unexpected admitted publisher text digest for {wanted}"):
            validate_texts(catalog, lambda _: alternate)
        wrong_locator = {**original, "source": other["source"]}
        wrong_revision = {**original, "revision": "0" * 40}
        for attempted in (wrong_locator, wrong_revision):
            with self.subTest(attempted=attempted):
                catalog.packaged[wanted] = attempted
                with self.assertRaisesRegex(DataError, f"unapproved publisher text locator for {wanted}"):
                    validate_texts(catalog)

    def test_polyform_installation_cannot_exchange_publisher_editions(self):
        catalog = Catalog()
        noncommercial = "PolyForm-Noncommercial-1.0.0"
        small_business = "PolyForm-Small-Business-1.0.0"
        originals = {name: catalog.packaged[name] for name in (noncommercial, small_business)}
        catalog.packaged = originals
        self.assertNotEqual(originals[noncommercial]["sha256"], originals[small_business]["sha256"])
        self.assertEqual({row["rights"] for row in originals.values()}, {POLYFORM_RIGHTS})
        self.assertEqual(len({row["rights_sha256"] for row in originals.values()}), 1)
        validate_texts(catalog)
        validate_texts(catalog, archived=True)

        for identifier, other in ((noncommercial, small_business), (small_business, noncommercial)):
            with self.subTest(identifier=identifier):
                catalog.packaged = {identifier: originals[other], other: originals[identifier]}
                with self.assertRaisesRegex(DataError, f"unexpected admitted publisher text digest for {identifier}"):
                    validate_texts(catalog)

    def test_legacy_cc_bindings_are_only_for_exact_archived_publisher_editions(self):
        for identifier in ("CC-BY-4.0", "CC0-1.0"):
            with self.subTest(identifier=identifier):
                catalog = Catalog()
                row = dict(catalog.packaged[identifier])
                del row["rights_sha256"]
                row["rights"] = "https://creativecommons.org/policies/"
                row["source"] = f"https://creativecommons.org/{CC_LEGAL_TEXTS[identifier][0]}"
                catalog.packaged = {identifier: row}
                validate_texts(catalog, archived=True)
                with self.assertRaisesRegex(DataError, f"unapproved publisher text locator for {identifier}"):
                    validate_texts(catalog)
                with self.assertRaisesRegex(DataError, f"publisher rights SHA-256 mismatch for {identifier}"):
                    validate_texts(catalog, archived=True, rights_reader=lambda _: b"Tampered publisher archive")

                changed = (catalog.root / row["path"]).read_bytes() + b"\nChanged example\n"
                catalog.packaged[identifier] = {**row, "bytes": len(changed), "sha256": sha256(changed).hexdigest()}
                with self.assertRaisesRegex(DataError, f"unexpected admitted publisher text digest for {identifier}"):
                    validate_texts(catalog, lambda _: changed, archived=True)

    def test_custody_reader_rejects_wrong_bytes_locator_and_missing_digest(self):
        catalog = Catalog()
        identifier = "CC-BY-SA-4.0"
        fixture = b"Synthetic rights statement.\n"
        row = {**catalog.packaged[identifier], "rights_sha256": sha256(fixture).hexdigest()}
        catalog.packaged = {identifier: row}
        with TemporaryDirectory() as directory, patch("tools.distribution.CC_RIGHTS_SHA256", row["rights_sha256"]):
            root = Path(directory).resolve()
            path = root / RIGHTS_DOCUMENTS[CC_RIGHTS]
            path.write_bytes(fixture)

            def read(url):
                return read_rights_document(url, root=root)

            validate_texts(catalog, rights_reader=read)
            path.write_bytes(fixture.lower())
            with self.assertRaisesRegex(DataError, "publisher rights SHA-256 mismatch"):
                validate_texts(catalog, rights_reader=read)
            row["rights"] = POLYFORM_RIGHTS
            with self.assertRaisesRegex(DataError, "unapproved publisher rights locator"):
                validate_texts(catalog, rights_reader=read)
            row["rights"] = CC_RIGHTS
            del row["rights_sha256"]
            with self.assertRaisesRegex(DataError, "invalid rights digest"):
                validate_texts(catalog, rights_reader=read)

    def test_rights_get_retries_only_bounded_unavailable_responses(self):
        from io import BytesIO
        from urllib.error import HTTPError

        def rejection(code=503, headers=None):
            return HTTPError(CC_RIGHTS, code, "unavailable", headers or {}, BytesIO())

        body = MagicMock(status=200)
        body.__enter__.return_value = body
        body.geturl.return_value = CC_RIGHTS
        body.read.return_value = b"expected"
        with patch("tools.distribution.build_opener") as build, patch("tools.reconcile.sleep") as pause:
            attempt = build.return_value.open
            failures = [rejection(headers={"Retry-After": "10"}), rejection()]
            attempt.side_effect = [*failures, body]
            self.assertEqual(read_rights_document(CC_RIGHTS), b"expected")
            self.assertEqual([c.args for c in pause.call_args_list], [(10,), (15,)])
            self.assertTrue(all(e.closed for e in failures))
            self.assertEqual(len({id(c.args[0]) for c in attempt.call_args_list}), 1)
            self.assertEqual(attempt.call_count, 3)
            for error in (rejection(301), rejection(403), rejection(headers={"Retry-After": "60"}),
                          rejection(headers={"Retry-After": "later"})):
                pause.reset_mock()
                attempt.side_effect = [error]
                with self.assertRaises(HTTPError):
                    read_rights_document(CC_RIGHTS)
                pause.assert_not_called()
            attempt.side_effect = [rejection() for _ in range(3)]
            with self.assertRaises(HTTPError):
                read_rights_document(CC_RIGHTS)
            self.assertEqual(pause.call_count, 2)

    def test_network_reader_is_allowlisted_bounded_and_redirect_free(self):
        body = MagicMock(status=200)
        body.__enter__.return_value = body
        body.geturl.return_value = CC_RIGHTS
        body.read.return_value = b"Synthetic document"
        with patch("tools.distribution.build_opener") as opener:
            opener.return_value.open.return_value = body
            with self.assertRaisesRegex(DataError, "unapproved publisher rights locator"):
                read_rights_document("https://example.invalid/backup")
            opener.assert_not_called()
            self.assertEqual(read_rights_document(CC_RIGHTS), b"Synthetic document")
            request, = opener.return_value.open.call_args.args
            handler, = opener.call_args.args
            self.assertEqual(request.full_url, CC_RIGHTS)
            self.assertEqual(request.get_method(), "GET")
            self.assertIsInstance(handler, NoRedirects)
            self.assertIsNone(handler.redirect_request(request, None, 302, None, None, POLYFORM_RIGHTS))
            body.read.assert_called_once_with(RIGHTS_MAX_BYTES + 1)
            body.read.return_value = bytes(RIGHTS_MAX_BYTES + 1)
            with self.assertRaisesRegex(DataError, "invalid size"):
                read_rights_document(CC_RIGHTS)


if __name__ == "__main__":
    unittest.main()
