"""Synthetic archive fixtures for byte verification, without publication authority."""

from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZipFile

from tools.distribution import archive_entry
from tools.qualification import (
    DATASET, POLICY_COMMIT, POLICY_DIGEST, PROPOSED_PARTS_POLICY, REPOSITORY, SCHEMA_VERSION, _canonical,
)
from tools.records import ROOT, DataError, decode, encode
from tools.stage_release import CHECKSUMS, CONTRACTS_ASSET, REQUEST_STATUS, checksum_listing
from tools.verify_release import GATES, main, verify


def describe(content):
    return {"bytes": len(content), "sha256": sha256(content).hexdigest()}


class VerifyReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.live = patch("tools.verify_release.current_publication_commit", return_value="b" * 40)
        self.main = self.live.start()
        self.addCleanup(self.live.stop)
        self.zip_path = Path(temporary.name) / "fixture.zip"
        self.request = {
            "repository": REPOSITORY, "dataset": DATASET, "schema_version": SCHEMA_VERSION,
            "release": "fixture", "dataset_version": "1.0.0", "source_commit": "a" * 40,
            "policy_sha256": POLICY_DIGEST, "selection_sha256": "f" * 64,
            "publication_candidate_commit": "b" * 40, "history_base_commit": "c" * 40,
            "policy_commit": POLICY_COMMIT, "status": REQUEST_STATUS,
            "evidence_deadline": "2099-01-01T00:00:00Z",
        }
        claim = {"kind": "claim", "id": "fixture", "revision": 1}
        serialize = _canonical if POLICY_DIGEST == PROPOSED_PARTS_POLICY else encode
        payload = serialize([{"claim": claim, "dependencies": []}])
        self.report = {
            **{name: self.request[name] for name in ("repository", "release", "dataset", "dataset_version",
                                                     "schema_version", "source_commit",
                                                     "policy_sha256", "selection_sha256")},
            "policy": "SCES-1.0", "synthetic": False, "gates": GATES.copy(), "claims": [claim],
            "review_kind": "separate-codex-executions", "outcome": "structure-and-recorded-review-qualified",
            "coverage": {"selected": 1},
            "artifacts": [{"path": "sces/releases/fixture/claims.json", "sha256": describe(payload)["sha256"]}],
        }
        self.assets = {"claims.json": payload, CONTRACTS_ASSET: b'{"fixture": true}\n'}
        schema_pin = patch("tools.verify_release.CONTRACTS_SHA256", describe(self.assets[CONTRACTS_ASSET])["sha256"])
        schema_pin.start()
        self.addCleanup(schema_pin.stop)

    def pack(self, *, extra=None, checksum_override=None):
        assets = {**self.assets, "qualification.json": encode(self.report)}
        assets[CHECKSUMS] = checksum_listing(assets) if checksum_override is None else checksum_override
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            for name, content in sorted(assets.items()):
                archive_entry(archive, name, content)
            if extra:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive_entry(archive, *extra)
        content = buffer.getvalue()
        self.zip_path.write_bytes(content)
        return encode({
            **self.request,
            "archive": {"name": self.zip_path.name, **describe(content)},
            "assets": [{"path": name, **describe(value)} for name, value in sorted(assets.items())],
        })

    def check_local(self, raw):
        return verify(raw, describe(raw)["sha256"], archive_path=self.zip_path)

    def test_recomputed_checksums_cannot_hide_wrong_parts(self):
        del self.assets["claims.json"]
        second = {"kind": "claim", "id": "second", "revision": 1}
        self.report["claims"].append(second)
        self.report["coverage"]["selected"] = 2
        self.report["artifacts"] = []
        for n, claim in enumerate(self.report["claims"], 1):
            name = f"claims-{n:04d}.json"
            data = self.assets[name] = _canonical([{"claim": claim, "dependencies": []}])
            self.report["artifacts"].append({"path": "sces/releases/fixture/" + name,
                                             "sha256": describe(data)["sha256"]})
        legacy = "14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce"
        self.report["policy_sha256"] = self.request["policy_sha256"] = legacy
        with (patch("tools.qualification.POLICY_DIGEST", legacy),
              patch("tools.verify_release.POLICY_DIGEST", legacy),
              self.assertRaisesRegex(DataError, "multipart policy pin")):
            self.check_local(self.pack())
        self.report["policy_sha256"] = self.request["policy_sha256"] = PROPOSED_PARTS_POLICY
        with (patch("tools.qualification.POLICY_DIGEST", PROPOSED_PARTS_POLICY),
              patch("tools.verify_release.POLICY_DIGEST", PROPOSED_PARTS_POLICY),
              patch("tools.qualification._CLAIM_PART_BYTES", len(self.assets["claims-0001.json"]))):
            self.assertEqual(self.check_local(self.pack())["selected_claims"], 2)
            self.report["artifacts"].reverse()
            with self.assertRaisesRegex(DataError, "out of order"):
                self.check_local(self.pack())
            self.report["artifacts"].reverse()
            last = self.assets.pop("claims-0002.json")
            with self.assertRaisesRegex(DataError, "asset names"):
                self.check_local(self.pack())
            self.assets["claims.json"] = last
            with self.assertRaisesRegex(DataError, "asset names"):
                self.check_local(self.pack())
            del self.assets["claims.json"]
            self.assets["claims-0002.json"] = self.assets["claims-0001.json"]
            with self.assertRaisesRegex(DataError, "digest mismatch"):
                self.check_local(self.pack())
            self.report["artifacts"][1]["sha256"] = self.report["artifacts"][0]["sha256"]
            with self.assertRaisesRegex(DataError, "unordered claim"):
                self.check_local(self.pack())
            self.assets["claims-0002.json"] = last
            self.report["artifacts"][1]["sha256"] = describe(last)["sha256"]
            with patch("tools.qualification._CLAIM_PART_BYTES", 1024):
                with self.assertRaisesRegex(DataError, "part boundaries"):
                    self.check_local(self.pack())

    def authorization(self, raw):
        return {
            "version": 1, "decision": "authorize-publication", "repository": REPOSITORY,
            "principal": "synthetic owner fixture", "approved_at": "2026-11-23T08:00:00Z",
            "request_sha256": describe(raw)["sha256"],
            "publication_commit": self.request["publication_candidate_commit"], "tag": "v1.0.0",
            "notes": {"name": "Fixture release", "body": "Fixture scope and data license.\n"},
            "data_license": "Fixture only", "scope": "One synthetic claim",
        }

    def test_verifies_exact_local_archive_without_approval(self):
        raw = self.pack()
        report = self.check_local(raw)
        self.assertEqual(report["status"], "local-archive-integrity-verified")
        self.assertEqual(report["selected_claims"], 1)
        self.assertEqual(report["publication_commit"], self.request["publication_candidate_commit"])
        self.assertEqual(report["archive"]["sha256"], describe(self.zip_path.read_bytes())["sha256"])
        self.assertNotIn("public_release", report)

    def test_rejects_request_and_zip_edits(self):
        raw = self.pack()
        with self.assertRaisesRegex(DataError, "independently recorded SHA-256"):
            verify(raw + b"\n", describe(raw)["sha256"], archive_path=self.zip_path)
        self.zip_path.write_bytes(self.zip_path.read_bytes() + b"\n")
        with self.assertRaisesRegex(DataError, "release size or SHA-256 mismatch"):
            self.check_local(raw)

    def test_rejects_an_extra_or_duplicate_zip_entry(self):
        for name in ("discovery.json", "claims.json"):
            with self.subTest(name=name), self.assertRaisesRegex(DataError, "ZIP members"):
                self.check_local(self.pack(extra=(name, b"unapproved")))

    def test_rejects_an_out_of_range_archive_size_before_io(self):
        raw = decode(self.pack())
        raw["archive"]["bytes"] = 10 ** 100
        with self.assertRaisesRegex(DataError, "attachment size limit"):
            self.check_local(encode(raw))

    def test_recomputes_manifest_checksums(self):
        with self.assertRaisesRegex(DataError, "SHA256SUMS differs"):
            self.check_local(self.pack(checksum_override=b"1  claims.json\n"))

    def test_rejects_report_drift_even_with_self_consistent_archive_hashes(self):
        self.report["coverage"]["selected"] = 2
        with self.assertRaisesRegex(DataError, "coverage does not match"):
            self.check_local(self.pack())
        self.report["coverage"]["selected"] = 1
        self.report["gates"]["C"] = "fail"
        with self.assertRaisesRegex(DataError, "policy result"):
            self.check_local(self.pack())

    def test_public_verification_requires_notes_and_the_staged_commit(self):
        raw = self.pack()
        digest = describe(raw)["sha256"]
        with self.assertRaisesRegex(DataError, "title and body SHA-256"):
            verify(raw, digest, tag="v1.0.0")
        notes = "d" * 64
        result = {"asset_created_at": "2026-11-23T07:59:58Z", "asset_updated_at": "2026-11-23T07:59:59Z",
                  "published_at": "2026-11-23T08:00:00Z",
                  "release_url": "https://github.com/software-commons/license-index/releases/tag/v1.0.0"}
        with patch("tools.verify_release.fetch_public_archive",
                   return_value=(self.zip_path.read_bytes(), result)) as fetch:
            output = verify(raw, digest, tag="v1.0.0", notes_digest=notes)
        self.assertEqual(output["status"], "public-release-integrity-verified")
        self.assertEqual(output["public_release"], result)
        args = fetch.call_args
        self.assertEqual(args.args[1:3], ("v1.0.0", self.request["publication_candidate_commit"]))
        self.assertEqual(args.kwargs["notes_sha256"], notes)

    def test_authorization_binds_local_zip_and_public_verification(self):
        raw = self.pack()
        decision = self.authorization(raw)
        receipt = encode(decision)
        receipt_digest = describe(receipt)["sha256"]
        options = {"authorization": receipt, "authorization_digest": receipt_digest}
        offline = verify(raw, archive_path=self.zip_path, **options)
        self.assertEqual(offline["request_sha256"], decision["request_sha256"])
        self.assertEqual(offline["authorization_record"]["sha256"], receipt_digest)
        self.assertEqual(offline["authorization_record"]["principal"], decision["principal"])
        with patch("tools.verify_release.fetch_public_archive",
                   return_value=(self.zip_path.read_bytes(),
                                 {"release_url": "fixture", "published_at": decision["approved_at"],
                                  "asset_created_at": decision["approved_at"],
                                  "asset_updated_at": decision["approved_at"]})) as fetch:
            public = verify(raw, **options)
        self.assertEqual(public["authorization_record"], offline["authorization_record"])
        self.assertEqual(fetch.call_args.args[1:3], (decision["tag"], decision["publication_commit"]))
        self.assertEqual(fetch.call_args.kwargs["notes_sha256"], describe(encode(decision["notes"]))["sha256"])

    def test_public_notes_must_be_observed_within_the_window(self):
        self.request["evidence_deadline"] = "2026-11-23T08:00:00Z"
        raw = self.pack()
        timestamp = self.request["evidence_deadline"]
        public = dict(published_at=timestamp, asset_created_at=timestamp, asset_updated_at=timestamp)
        options = dict(tag="v1.0.0", notes_digest="d" * 64)
        with patch("tools.verify_release.fetch_public_archive", return_value=(self.zip_path.read_bytes(), public)), \
                patch("tools.verify_release._observed_at") as clock:
            clock.return_value = datetime(2026, 11, 23, 8, tzinfo=timezone.utc)
            result = verify(raw, describe(raw)["sha256"], **options)
            self.assertEqual(result["observed_at"], clock.return_value.isoformat())
            for hour in (7, 9):
                clock.return_value = datetime(2026, 11, 23, hour, tzinfo=timezone.utc)
                with self.assertRaisesRegex(DataError, "public observation"):
                    verify(raw, describe(raw)["sha256"], **options)

    def test_withdrawal_blocks_authorized_local_and_public_but_not_integrity_replay(self):
        raw = self.pack()
        approval = encode(self.authorization(raw))
        auth = dict(authorization=approval, authorization_digest=describe(approval)["sha256"])
        timestamp = "2026-11-23T08:00:00Z"
        public = dict(published_at=timestamp, asset_created_at=timestamp, asset_updated_at=timestamp)
        self.main.side_effect = DataError("withdrawn selection")
        with patch("tools.verify_release.fetch_public_archive", return_value=(self.zip_path.read_bytes(), public)):
            for kwargs in (dict(archive_path=self.zip_path, **auth), auth,
                           dict(request_digest=describe(raw)["sha256"], tag="v1", notes_digest="d" * 64)):
                with self.assertRaisesRegex(DataError, "withdrawn selection"):
                    verify(raw, **kwargs)
                self.assertEqual(self.main.call_args.args[1], self.request["publication_candidate_commit"])
        self.main.reset_mock()
        result = verify(raw, describe(raw)["sha256"], archive_path=self.zip_path)
        self.main.assert_not_called()
        self.assertNotIn("protected_main", result)

    def test_deadline_binds_approval_and_publication(self):
        self.request["evidence_deadline"] = "2026-11-23T08:00:00Z"
        raw = self.pack()
        decision = self.authorization(raw)
        receipt = encode(decision)
        auth = dict(authorization=receipt, authorization_digest=describe(receipt)["sha256"])
        with self.assertRaisesRegex(DataError, "authorization expired"):
            verify(raw, archive_path=self.zip_path, **auth)
        late = "2026-11-23T08:00:01Z"
        other = encode(dict(decision, approved_at=late))
        with self.assertRaisesRegex(DataError, "authorization after"):
            verify(raw, authorization=other, authorization_digest=describe(other)["sha256"])
        public = {"published_at": decision["approved_at"], "asset_created_at": decision["approved_at"],
                  "asset_updated_at": decision["approved_at"]}
        with patch("tools.verify_release.fetch_public_archive", return_value=(self.zip_path.read_bytes(), public)):
            with self.assertRaisesRegex(DataError, "authorization expired"):
                with patch("tools.verify_release._observed_at",
                           return_value=datetime(2026, 11, 23, 8, 0, 1, tzinfo=timezone.utc)):
                    verify(raw, **auth)
            for key in ("asset_created_at", "asset_updated_at"):
                for value in (None, late, "2026-11-23T08:00:00"):
                    with self.subTest(key=key, value=value), self.assertRaises(DataError):
                        public[key] = value
                        verify(raw, **auth)
                public[key] = decision["approved_at"]
            public["published_at"] = late
            with self.assertRaisesRegex(DataError, "publication after"):
                verify(raw, **auth)
            with self.assertRaisesRegex(DataError, "publication after"):
                verify(raw, describe(raw)["sha256"], tag="v1.0.0", notes_digest="d" * 64)

    def test_local_authorization_must_already_be_effective(self):
        raw = self.pack()
        receipt = encode(dict(self.authorization(raw), approved_at="2098-12-31T23:59:59Z"))
        with self.assertRaisesRegex(DataError, "not yet effective"):
            verify(raw, archive_path=self.zip_path, authorization=receipt,
                   authorization_digest=describe(receipt)["sha256"])

    def test_public_release_cannot_precede_its_recorded_approval(self):
        raw = self.pack()
        receipt = encode(self.authorization(raw))
        options = {"authorization": receipt, "authorization_digest": describe(receipt)["sha256"]}
        archive = self.zip_path.read_bytes()
        for timestamp, message in (
            ("2026-11-23T07:59:59Z", "before the recorded owner approval"),
            ("2026-11-23T08:00:00", "GitHub publication timestamp must be in UTC"),
            ("2026-11-23T08:01:00+01:00", "GitHub publication timestamp must be in UTC"),
            ("2026-02-30T08:00:00Z", "invalid GitHub publication timestamp"),
            (None, "invalid GitHub publication timestamp"),
        ):
            with self.subTest(timestamp=timestamp), patch("tools.verify_release.fetch_public_archive",
                    return_value=(archive, {"published_at": timestamp})):
                with self.assertRaisesRegex(DataError, message):
                    verify(raw, **options)

        timestamp = "2026-11-23T08:00:00.100000+00:00"
        with patch("tools.verify_release.fetch_public_archive", return_value=(archive, {
                "published_at": timestamp, "asset_created_at": timestamp, "asset_updated_at": timestamp})):
            self.assertEqual(verify(raw, **options)["public_release"]["published_at"], timestamp)

    def test_cli_reads_the_authorization_and_pins_the_local_archive(self):
        raw = self.pack()
        request = self.zip_path.with_name("request.json")
        approval = self.zip_path.with_name("authorization.json")
        request.write_bytes(raw)
        approval.write_bytes(encode(self.authorization(raw)))
        digest = describe(approval.read_bytes())["sha256"]
        output = BytesIO()
        with patch("tools.verify_release.sys.stdout", SimpleNamespace(buffer=output)):
            main([str(request), "--authorization", str(approval), "--authorization-sha256", digest,
                  "--zip", str(self.zip_path)])
        self.assertEqual(decode(output.getvalue())["authorization_record"]["sha256"], digest)

    def test_cli_rejects_unpinned_schema_with_matching_archive_checksums(self):
        raw = self.pack()
        request = self.zip_path.with_name("request.json")
        request.write_bytes(raw)
        result = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/run_isolated.py"),
                                 "verify_release", str(request),
                                 "--request-sha256", describe(raw)["sha256"], "--zip", str(self.zip_path)],
                                capture_output=True)
        self.assertEqual(result.returncode, 1, result.stderr.decode())
        self.assertIn("staged SCES schema differs from the policy pin", result.stderr.decode())

    def test_authorization_requires_authenticated_digest_and_matching_request(self):
        raw = self.pack()
        decision = self.authorization(raw)
        receipt = encode(decision)
        receipt_digest = describe(receipt)["sha256"]
        with patch("tools.verify_release.fetch_public_archive") as fetch:
            with self.assertRaisesRegex(DataError, "digest from the authenticated owner decision"):
                verify(raw, authorization=receipt + b"\n", authorization_digest=receipt_digest)
            with self.assertRaisesRegex(DataError, "digest from the authenticated owner decision"):
                verify(raw, authorization=receipt)
            with self.assertRaisesRegex(DataError, "authorization supplies the tag and exact notes"):
                verify(raw, tag="v2.0.0", authorization=receipt, authorization_digest=receipt_digest)
            for field, changed, diagnostic in (
                ("request_sha256", "a" * 64, "staged request does not match"),
                ("publication_commit", "a" * 40, "publication commit differs"),
                ("version", True, "invalid owner authorization record"),
                ("decision", "decline-publication", "invalid owner authorization record"),
                ("scope", " ", "missing authorization scope"),
                ("approved_at", "2026-11-23T08:00:00", "timestamp must be in UTC"),
                ("notes", {"name": "Title", "body": ""}, "exact release name and body"),
            ):
                with self.subTest(field=field), self.assertRaisesRegex(DataError, diagnostic):
                    altered = encode({**decision, field: changed})
                    verify(raw, authorization=altered, authorization_digest=describe(altered)["sha256"])
            fetch.assert_not_called()
