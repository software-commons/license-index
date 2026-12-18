"""Integrity tests for release preflight, independent of policy admission."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.preflight_claims import read_release
from tools.preflight_release_inputs import inspect
from tools.qualification import PROPOSED_PARTS_POLICY, _blob_hash, _canonical
from tools.records import DataError


class ClaimInputsTests(TestCase):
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
