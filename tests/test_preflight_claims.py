"""Integrity tests for release preflight, independent of policy admission."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.preflight_claims import read_release
from tools.preflight_claim_history import _check_rows, inspect_history
from tools.preflight_release_inputs import clause_reference_issues, inspect
from tools.qualification import PROPOSED_PARTS_POLICY, _blob_hash, _canonical
from tools.records import DataError


class HistoricalPayloadTests(TestCase):
    def test_history_checks_the_complete_frozen_edge_set_even_with_a_matching_digest(self):
        claim = {"kind": "claim", "id": "a", "revision": 1}
        first, second = [{"kind": "dependency", "id": name, "revision": 1, "claim": claim}
                         for name in ("first", "second")]
        records = {"sces/records/claim/a--1.json": claim,
                   "sces/records/dependency/second--1.json": second,
                   "sces/records/dependency/first--1.json": first}
        self.assertEqual(_check_rows([{"claim": claim, "dependencies": [first, second]}], records), 2)
        for edges in ([second], [second, first], [first, first], [first, dict(second, revision=True)]):
            with self.assertRaisesRegex(DataError, "historical dependencies"):
                _check_rows([{"claim": claim, "dependencies": edges}], records)
        with self.assertRaisesRegex(DataError, "historical claim"):
            _check_rows([{"claim": dict(claim, value="changed"), "dependencies": [first, second]}], records)

    def test_history_does_not_trust_a_rehashed_archive_or_skip_an_inactive_release(self):
        claim = {"kind": "claim", "id": "a", "revision": 1}
        raw = _canonical(claim)
        oid = _blob_hash(raw, "sha1")
        sources = {"sces/records/claim/a--1.json": oid}
        archive = {}
        data = {}
        for name in ("active", "retired"):
            prefix = f"sces/releases/{name}/"
            content = claim if name == "active" else dict(claim, value="substitution")
            payload = _canonical([{"claim": content, "dependencies": []}])
            report = _canonical({"release": name, "source_commit": "a" * 40, "claims": [claim],
                                 "artifacts": [{"path": prefix + "claims.json", "sha256": sha256(payload).hexdigest()}]})
            for path, blob in (("claims.json", payload), ("qualification.json", report)):
                key = _blob_hash(blob, "sha1")
                archive[prefix + path] = key
                data[key] = blob

        def git(root, operation, *args):
            return b"" if operation == "merge-base" else data[args[-1]]

        def missing_ancestor(root, operation, *args):
            if operation == "merge-base":
                raise DataError("not an ancestor")
            return git(root, operation, *args)

        with (patch("tools.preflight_claim_history._git", side_effect=missing_ancestor),
              patch("tools.preflight_claim_history._git_blobs", side_effect=[archive, sources])):
            with self.assertRaisesRegex(DataError, "active: cannot establish frozen source"):
                inspect_history(Path.cwd(), "b" * 40)

        with (patch("tools.preflight_claim_history._git", side_effect=git),
              patch("tools.preflight_claim_history._git_blobs", side_effect=[archive, sources, sources]),
              patch("tools.preflight_claim_history._read_git_blobs", side_effect=[{next(iter(sources)): raw}, {}])):
            with self.assertRaisesRegex(DataError, "historical claim"):
                inspect_history(Path.cwd(), "b" * 40)


class ClaimInputsTests(TestCase):
    def test_inherited_encoding_drift_is_distinct_from_edits_and_new_terms(self):
        from tools.preflight_release_inputs import inherited_encoding_issues

        previous = {"scope": "Example café", "exclusions": ["A–B", "ASCII"], "limitations": ["©"]}
        self.assertEqual(inherited_encoding_issues(previous, {
            "scope": "Example café plus additions", "exclusions": ["ASCII", "A–B"],
            "limitations": ["Revised ©", "Example Ã"]}), [])
        damaged = {"scope": "Example cafÃ© plus additions", "exclusions": ["ASCII", "Aâ€“B"],
                   "limitations": ["Â©"]}
        self.assertEqual(inherited_encoding_issues(previous, damaged),
                         ["inherited-encoding:scope", "inherited-encoding:exclusions[0]",
                          "inherited-encoding:limitations[0]"])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.directory = self.root / "sces/releases/sample"
        self.directory.mkdir(parents=True)
        self.report = self.directory / "qualification.json"
        self.rows = [{"claim": {"kind": "claim", "id": name, "revision": 1},
                      "dependencies": []} for name in ("a", "b", "c")]
        cap = patch("tools.qualification._CLAIM_PART_BYTES", len(_canonical(self.rows[:2])))
        cap.start()
        self.addCleanup(cap.stop)

    def write(self, *groups):
        artifacts = []
        for n, group in enumerate(groups, 1):
            name = "claims.json" if len(groups) == 1 else f"claims-{n:04d}.json"
            data = _canonical(group)
            path = self.directory / name
            path.write_bytes(data)
            artifacts.append({"path": path.relative_to(self.root).as_posix(),
                              "sha256": sha256(data).hexdigest()})
        report = {"release": "sample", "artifacts": artifacts,
                  "claims": [{k: row["claim"][k] for k in ("kind", "id", "revision")}
                             for group in groups for row in group]}
        self.report.write_bytes(_canonical(report))
        return report

    def test_legacy_artifact_and_full_row_partitions(self):
        self.write(self.rows)
        _, legacy, blobs = read_release(self.root, "sample")
        self.assertEqual(len(blobs), 2)
        self.assertEqual(legacy, self.rows)
        (self.directory / "claims.json").unlink()
        self.write(self.rows[:2], self.rows[2:])
        _, combined, blobs = read_release(self.root, "sample")
        self.assertEqual(len(blobs), 3)
        self.assertEqual(combined, legacy)

    def test_proposal_rejects_oversize_unsplit_payload_with_correct_digest(self):
        report = self.write(self.rows)
        report["policy_sha256"] = PROPOSED_PARTS_POLICY
        self.report.write_bytes(_canonical(report))
        with self.assertRaisesRegex(DataError, "part boundaries"):
            read_release(self.root, "sample")

    def test_rejects_ambiguous_and_missing_parts(self):
        self.write(self.rows[:2], self.rows[2:])
        extra = self.directory / "claims.json"
        extra.write_bytes(_canonical(self.rows))
        with self.assertRaisesRegex(DataError, "mixed"):
            read_release(self.root, "sample")
        extra.unlink()
        (self.directory / "claims-0001.json").unlink()
        with self.assertRaisesRegex(DataError, "incomplete"):
            read_release(self.root, "sample")

    def test_rejects_bad_partition_even_with_matching_digests(self):
        for groups in ((self.rows[:1], self.rows[1:]), (self.rows, self.rows[:1])):
            self.write(*groups)
            with self.assertRaisesRegex(DataError, "boundaries"):
                read_release(self.root, "sample")

    def test_rejects_substituted_paths_and_reordered_descriptors(self):
        report = self.write(self.rows[:2], self.rows[2:])
        report["artifacts"].reverse()
        self.report.write_bytes(_canonical(report))
        with self.assertRaisesRegex(DataError, "order"):
            read_release(self.root, "sample")
        report["artifacts"][0]["path"] = "../other/claims-0001.json"
        self.report.write_bytes(_canonical(report))
        with self.assertRaisesRegex(DataError, "order"):
            read_release(self.root, "sample")
        with self.assertRaisesRegex(DataError, "release name"):
            read_release(self.root, "../sample")

    def test_rejects_duplicate_claims_and_revision_type_substitution(self):
        self.write([self.rows[0], self.rows[0]])
        with self.assertRaisesRegex(DataError, "unordered"):
            read_release(self.root, "sample")
        report = self.write(self.rows)
        report["claims"][0]["revision"] = True
        self.report.write_bytes(_canonical(report))
        with self.assertRaisesRegex(DataError, "identity"):
            read_release(self.root, "sample")

    def test_history_detects_same_size_selection_swap_and_catalog_error(self):
        identity = "11111111111141118111111111111111"
        ref = dict(self.rows[0]["claim"])
        entity = dict(id=identity, kind="license", name="Example", state="active",
                      identity_claim=ref, aliases=[], crosswalks=[], relations=[],
                      candidate_ids=["22222222222242228222222222222222"])
        for row in self.rows:
            row["claim"].update(subject="e-" + identity, predicate="instrument-identity",
                                value='{"kind":"license","name":"Example","state":"active"}',
                                polarity="affirmative", modality="descriptive", scope={}, conditions=[])
        self.rows[0]["claim"]["conditions"] = ["Lookup requires registry admission."]
        report = self.write(self.rows)
        publication = {"release": "sample", "source_commit": "a" * 40, "claims": report["claims"]}
        raw = _canonical(publication)
        selection = "sces/publication.json"
        (self.root / selection).write_bytes(raw)
        report.update(source_commit=publication["source_commit"], selection_sha256=sha256(raw).hexdigest())
        self.report.write_bytes(_canonical(report))
        _, _, current = read_release(self.root, "sample")
        current[selection] = _blob_hash(raw, "sha1")
        (self.root / "sces/adoption.json").write_bytes(b"changed")
        changed = _canonical(dict(publication, claims=[*report["claims"][:2],
                                                       dict(report["claims"][2], id="d")]))
        assessment = {"qualification": {"selected_claims": 3}}
        archive = "registry/coverage/archive.json"
        (self.root / archive).parent.mkdir(parents=True)
        for path in (archive, "registry/coverage/current.json"):
            (self.root / path).write_bytes(_canonical(
                {"snapshot": archive, "assessment": assessment, "schema_version": 1}))
        old, new = "b" * 40, "c" * 40
        with (patch("tools.preflight_release_inputs.Catalog") as catalog,
              patch("tools.preflight_release_inputs.validate_licensing_inputs",
                    side_effect=DataError("stale binding")),
              patch("tools.preflight_release_inputs._git", side_effect=[
                  b"a"*40, new.encode(), (old + "\n" + new).encode(), changed]),
              patch("tools.preflight_release_inputs._git_blobs", side_effect=[
                  {"sces/adoption.json": _blob_hash(b"frozen", "sha1")},
                  {**current, selection: _blob_hash(changed, "sha1")}, current])):
            catalog.return_value.entities = {identity: entity}
            catalog.return_value.coverage.return_value = assessment
            result = inspect(self.root, "base")
        self.assertEqual(result["history_commits"], 2)
        self.assertEqual(result["issues"], [f"canonical-binding:{identity}: exact SCES claim does not bind "
                                            "the canonical field: ('a', 1)",
                                            "frozen-adoption-mismatch",
                                            "frozen-licensing-inputs:stale binding",
                                            "history-release-mismatch:" + old])
        self.assertFalse(result["authoritative"])

    def test_proposed_catalog_reports_every_missing_reference_and_stale_identity(self):
        def ref(name, revision=1):
            return dict(kind="claim", id=name, revision=revision)
        library = dict(
            clauses=[dict(id="grant", version="2.0.0", entity_id="a",
                          qualifications=dict(meaning=[ref("meaning")], reuse=ref("reuse", 2),
                                              composition=ref("compose")))],
            rules=[dict(id="check", profile_key="profile", profile_version="1.0.0",
                        profile_entity_id="b", qualification=ref("rule"))],
            equivalences=[dict(entity_id="c", spec_sha256="digest", qualification=ref("equivalent"))])
        entities = {
            "a": dict(kind="clause", state="active", clause_key="grant", identity_claim=ref("grant-id"),
                      identity_scope={"clause-version": "1.0.0"}),
            "b": dict(kind="composition-profile", state="active", profile_key="profile",
                      identity_claim=ref("profile-id")),
            "c": dict(kind="license", state="active", identity_claim=ref("license-id")),
        }
        refs = [ref("grant-id"), ref("meaning"), ref("license-id"), ref("reuse")]
        self.assertEqual(clause_reference_issues(library, entities, refs), [
            "a: identity scope does not cover this key and version",
            "b identity: missing profile-id@1", "equivalence digest: missing equivalent@1",
            "grant composition: missing compose@1", "grant reuse: missing reuse@2 (selected revision 1)",
            "rule check: missing rule@1"])
        entities["a"]["identity_scope"]["clause-version"] = "2.0.0"
        complete = refs[:-1] + [ref("reuse", 2), ref("profile-id"), ref("equivalent"), ref("compose"), ref("rule")]
        self.assertEqual(clause_reference_issues(library, entities, complete), [])
        with self.assertRaisesRegex(DataError, "duplicate"):
            clause_reference_issues(library, entities, complete + [ref("reuse")])
        entities["b"]["profile_key"] = "different"
        self.assertEqual(clause_reference_issues(library, entities, complete),
                         ["b: missing or incompatible active entity"])

    def test_rejects_tampered_and_noncanonical_bytes(self):
        report = self.write(self.rows)
        raw = _canonical(self.rows) + b" "
        (self.directory / "claims.json").write_bytes(raw)
        with self.assertRaisesRegex(DataError, "digest"):
            read_release(self.root, "sample")
        report["artifacts"][0]["sha256"] = sha256(raw).hexdigest()
        self.report.write_bytes(_canonical(report))
        with self.assertRaisesRegex(DataError, "noncanonical"):
            read_release(self.root, "sample")
