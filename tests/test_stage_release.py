"""Test candidate packaging with synthetic artifacts and a mocked policy boundary."""

from datetime import datetime, timezone
from hashlib import sha256
from contextlib import redirect_stderr
from io import BytesIO, StringIO
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools.atomic_file import InstallError
from tools.qualification import POLICY_DIGEST, PROPOSED_PARTS_POLICY, _canonical
from tools.records import DataError, encode
from tools.stage_release import stage, stage_pair
from tools.stage_reproduce import main as reproduce
from tools.verify_release import GATES, verify


class ReleaseStageTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.catalog = SimpleNamespace(root=self.root)
        self.output = self.root / "candidate.zip"
        self.release = "fixture"
        self.stem = f"sces/releases/{self.release}"
        self.selection = {"release": self.release, "source_commit": "a" * 40}
        claim = {"kind": "claim", "id": "fixture", "revision": 1}
        self.claims = [{"claim": claim, "dependencies": []}]
        self.selection_file = self.write("sces/publication.json", self.selection)
        self.payload = self.write(f"{self.stem}/claims.json", self.claims)
        if POLICY_DIGEST == PROPOSED_PARTS_POLICY:
            self.payload.write_bytes(_canonical(self.claims))
        self.report = {
            **self.selection, "repository": "software-commons/license-index", "dataset": "license-index",
            "dataset_version": "fixture", "schema_version": "1.0.0", "policy_sha256": POLICY_DIGEST,
            "policy": "SCES-1.0", "synthetic": False, "gates": GATES.copy(), "claims": [claim],
            "review_kind": "separate-codex-executions", "outcome": "structure-and-recorded-review-qualified",
            "coverage": {"selected": 1},
            "selection_sha256": sha256(self.selection_file.read_bytes()).hexdigest(),
            "artifacts": [{"path": f"{self.stem}/claims.json", "sha256": sha256(self.payload.read_bytes()).hexdigest()}],
        }
        self.report_file = self.write(f"{self.stem}/qualification.json", self.report)
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "--allow-empty", "-m", "Synthetic trusted base")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("add", "sces")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Synthetic release artifacts")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.deadline = datetime(2099, 1, 1, tzinfo=timezone.utc)
        policy_boundary = patch("tools.stage_release.validate", return_value=(self.report, self.claims, self.deadline))
        self.validate = policy_boundary.start()
        self.addCleanup(policy_boundary.stop)
        pin = patch("tools.stage_release._pinned_validator")
        self.recheck = pin.start()
        self.addCleanup(pin.stop)
        schema_bytes = b"synthetic schema\n"
        schema = patch("tools.stage_release.policy_schema", return_value=schema_bytes)
        schema.start()
        self.addCleanup(schema.stop)
        schema_pin = patch("tools.verify_release.CONTRACTS_SHA256", sha256(schema_bytes).hexdigest())
        schema_pin.start()
        self.addCleanup(schema_pin.stop)

    def write(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encode(value))
        return path

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.root), *arguments], check=True,
                              capture_output=True, text=True).stdout

    def test_numbered_payloads_round_trip_only_with_the_matching_policy(self):
        self.payload.unlink()
        second = {"kind": "claim", "id": "second", "revision": 1}
        self.claims.append({"claim": second, "dependencies": []})
        self.report["claims"].append(second)
        self.report["coverage"]["selected"] = 2
        self.report["artifacts"] = []
        parts = {}
        for number, row in enumerate(self.claims, 1):
            name = f"claims-{number:04d}.json"
            data = parts[name] = _canonical([row])
            path = f"{self.stem}/{name}"
            (self.root / path).write_bytes(data)
            self.report["artifacts"].append({"path": path, "sha256": sha256(data).hexdigest()})
        self.report["policy_sha256"] = PROPOSED_PARTS_POLICY
        self.report_file.write_bytes(encode(self.report))
        self.git("add", "sces")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Synthetic multipart candidate")
        legacy = "14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce"
        with (patch("tools.qualification.POLICY_DIGEST", legacy),
              patch("tools.stage_release.POLICY_DIGEST", legacy),
              self.assertRaisesRegex(DataError, "policy pin")):
            stage(self.catalog, self.root, self.output, base=self.base)
        self.assertFalse(self.output.exists())
        with (patch("tools.qualification.POLICY_DIGEST", PROPOSED_PARTS_POLICY),
              patch("tools.stage_release.POLICY_DIGEST", PROPOSED_PARTS_POLICY),
              patch("tools.verify_release.POLICY_DIGEST", PROPOSED_PARTS_POLICY),
              patch("tools.qualification._CLAIM_PART_BYTES", max(map(len, parts.values())))):
            request = stage(self.catalog, self.root, self.output, base=self.base)
            with ZipFile(self.output) as archive:
                self.assertEqual(set(archive.namelist()), {*parts, "SHA256SUMS", "qualification.json",
                                                          "sces-contracts.schema.json"})
                for name, data in parts.items():
                    self.assertEqual(archive.read(name), data)
            raw = encode(request)
            checked = verify(raw, sha256(raw).hexdigest(), archive_path=self.output)
            self.assertEqual(checked["selected_claims"], 2)
        with (patch("tools.qualification.POLICY_DIGEST", legacy),
              patch("tools.verify_release.POLICY_DIGEST", legacy),
              self.assertRaisesRegex(DataError, "policy pin")):
            verify(raw, sha256(raw).hexdigest(), archive_path=self.output)

    def test_expiry_at_zip_publication_preserves_destination(self):
        from tools.atomic_file import write_license
        with patch("tools.stage_release.datetime") as clock:
            clock.now.return_value = self.deadline

            def expire_before_write(*args, **kwargs):
                if not kwargs.get("dry_run"):
                    clock.now.return_value = datetime.max.replace(tzinfo=timezone.utc)
                return write_license(*args, **kwargs)

            with patch("tools.stage_release.write_license", side_effect=expire_before_write) as writer:
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    stage(self.catalog, self.root, self.output, base=self.base)
        self.assertEqual([call.kwargs.get("dry_run", False) for call in writer.call_args_list], [True, False])
        self.assertFalse(self.output.exists())

    def test_standalone_expiry_after_zip_blocks_request(self):
        from tools.atomic_file import write_license
        with patch("tools.stage_release.datetime") as clock:
            clock.now.return_value = self.deadline

            def expire_after_write(*args, **kwargs):
                write_license(*args, **kwargs)
                if not kwargs.get("dry_run"):
                    clock.now.return_value = datetime.max.replace(tzinfo=timezone.utc)

            with patch("tools.stage_release.write_license", side_effect=expire_after_write):
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    stage(self.catalog, self.root, self.output, base=self.base)
        self.assertTrue(self.output.is_file())
        self.validate.assert_called_once()

    def test_policy_change_after_replica_collection_blocks_requests(self):
        from tools.stage_release import collect
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()

        def change_policy(*args, **kwargs):
            result = collect(*args, **kwargs)
            if "checked" in kwargs:
                self.recheck.side_effect = DataError("late policy change")
            return result

        with patch("tools.stage_release.collect", side_effect=change_policy):
            with self.assertRaisesRegex(DataError, "late policy change"):
                stage_pair(self.catalog, self.root, first, second, base=self.base)
        self.validate.assert_called_once()

    def test_same_size_edit_during_hashing_invalidates_either_replica(self):
        from tools.stage_release import _verify_staged_files
        first, second = self.output, self.root / "replica.zip"
        content = b"a" * (1024 * 1024 + 1)
        request = {"archive": {"sha256": sha256(content).hexdigest(), "bytes": len(content)}}
        for edit in (first, second):
            with self.subTest(edit=edit):
                for path in (first, second):
                    path.write_bytes(content)
                original = edit.stat()
                hasher = sha256()

                def update(block):
                    hasher.update(block)
                    if len(block) > 1:
                        with edit.open("r+b") as writer:
                            writer.write(b"b")
                        # Make the change visible even on coarse timestamp filesystems.
                        os.utime(edit, ns=(original.st_atime_ns, original.st_mtime_ns + 4000000000))

                wrapped = SimpleNamespace(update=update, hexdigest=hasher.hexdigest)
                with patch("tools.stage_release.sha256", side_effect=[sha256(), wrapped]):
                    with self.assertRaisesRegex(DataError, "staged ZIP changed"):
                        _verify_staged_files((first, second), request)
                self.assertEqual(hasher.hexdigest(), request["archive"]["sha256"])

    def test_changed_first_zip_blocks_replica_requests(self):
        from tools.stage_release import collect
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()

        def change_archive(*args, **kwargs):
            if "checked" in kwargs:
                with first.open("r+b") as stream:
                    stream.write(b"XX")
            return collect(*args, **kwargs)

        with patch("tools.stage_release.collect", side_effect=change_archive):
            with self.assertRaisesRegex(DataError, "staged ZIP"):
                stage_pair(self.catalog, self.root, first, second, base=self.base)
        self.validate.assert_called_once()

    def test_changed_policy_blocks_second_replica(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        self.recheck.side_effect = DataError("policy file failed the pinned digest")
        with self.assertRaisesRegex(DataError, "pinned digest"):
            stage_pair(self.catalog, self.root, first, second, base=self.base)
        self.recheck.assert_called_once_with(self.root)
        self.validate.assert_called_once()
        self.assertTrue(first.is_file())
        self.assertFalse(second.exists())

    def test_expiry_during_replica_collection_stops_reuse(self):
        from tools.stage_release import collect
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        with patch("tools.stage_release.datetime") as clock:
            clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)

            def advance(*args, **kwargs):
                result = collect(*args, **kwargs)
                if "checked" in kwargs:
                    clock.now.return_value = datetime.max.replace(tzinfo=timezone.utc)
                return result

            with patch("tools.stage_release.collect", side_effect=advance):
                with self.assertRaisesRegex(DataError, "revalidation deadline"):
                    stage_pair(self.catalog, self.root, first, second, base=self.base)
        self.validate.assert_called_once()
        self.assertTrue(first.is_file())
        self.assertFalse(second.exists())

    def test_unavailable_replica_destination_prevents_qualification_and_partial_staging(self):
        first = self.root / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        second.parent.mkdir()
        second.write_bytes(b"preserve")
        with self.assertRaises(InstallError):
            stage_pair(self.catalog, self.root, first, second, base=self.base)
        self.assertEqual(second.read_bytes(), b"preserve")
        self.assertFalse(first.exists())
        self.validate.assert_not_called()
        missing = self.root / "absent" / "candidate.zip"
        with self.assertRaises((InstallError, OSError)):
            stage_pair(self.catalog, self.root, first, missing, base=self.base)
        self.assertFalse(first.exists())
        self.assertFalse(missing.parent.exists())
        self.validate.assert_not_called()
        with self.assertRaises(InstallError):
            stage(self.catalog, self.root, second, base=self.base)
        self.validate.assert_not_called()

    def test_new_destination_after_preflight_is_preserved(self):
        def qualify(*args, **kwargs):
            self.output.write_bytes(b"arrived during qualification")
            return self.report, self.claims, self.deadline

        self.validate.side_effect = qualify
        with self.assertRaises(InstallError):
            stage(self.catalog, self.root, self.output, base=self.base)
        self.validate.assert_called_once()
        self.assertEqual(self.output.read_bytes(), b"arrived during qualification")

    def test_two_replicas_match_standalone_staging_after_one_qualification(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        request, repeated = stage_pair(self.catalog, self.root, first, second, base=self.base)
        self.validate.assert_called_once_with(self.catalog, base=self.base, policy=self.root, live_session=True)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(request, repeated)
        standalone = self.root / "third" / "candidate.zip"
        standalone.parent.mkdir()
        self.assertEqual(stage(self.catalog, self.root, standalone, base=self.base), request)
        self.assertEqual(standalone.read_bytes(), first.read_bytes())
        self.assertEqual(self.validate.call_count, 2)

    def test_two_replicas_reject_changed_committed_input_before_writing(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        self.payload.write_bytes(self.payload.read_bytes() + b"changed")
        with self.assertRaisesRegex(DataError, "differs from the candidate commit"):
            stage_pair(self.catalog, self.root, first, second, base=self.base)
        self.validate.assert_not_called()
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())

    def test_schema_failure_blocks_both_replicas_after_qualification(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        with patch("tools.stage_release._schema_gate", side_effect=DataError("schema rejected")) as check:
            with self.assertRaisesRegex(DataError, "schema rejected"):
                stage_pair(self.catalog, self.root, first, second, base=self.base, schema=True)
        self.validate.assert_called_once_with(self.catalog, base=self.base, policy=self.root, live_session=True)
        check.assert_called_once_with(self.root, self.base, (self.report, self.claims), self.catalog)
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())

    def test_reproduction_request_refuses_canonical_and_replica_destinations(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        preserved = self.payload.read_bytes()
        for request in (self.payload, first, second, second.parent / ".." / "REQUEST.json"):
            with self.subTest(request=request), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit):
                    reproduce([str(first), str(second), "--policy", str(self.root),
                               "--base", self.base, "--root", str(self.root),
                               "--second-request", str(request)])
            self.validate.assert_not_called()
            self.assertEqual(self.payload.read_bytes(), preserved)
            self.assertFalse(first.exists())
            self.assertFalse(second.exists())

    def test_reproduction_request_writes_only_a_separate_new_file(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        request = second.parent / "REQUEST.json"
        output = SimpleNamespace(buffer=BytesIO())
        with patch("sys.stdout", output):
            reproduce([str(first), str(second), "--policy", str(self.root),
                       "--base", self.base, "--root", str(self.root),
                       "--second-request", str(request)])
        self.assertEqual(output.buffer.getvalue(), request.read_bytes())
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.validate.assert_called_once()

    def test_reproduction_rolls_back_request_on_final_failure(self):
        from tools.stage_release import _check_request

        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        request = second.parent / "REQUEST.json"
        output = SimpleNamespace(buffer=BytesIO())
        published = []

        def expire_after_publication(policy, deadline):
            if request.exists():
                published.append(True)
                raise DataError("expired after request publication")
            _check_request(policy, deadline)

        with patch("sys.stdout", output), redirect_stderr(StringIO()), \
                patch("tools.stage_reproduce._check_request", side_effect=expire_after_publication):
            with self.assertRaises(SystemExit):
                reproduce([str(first), str(second), "--policy", str(self.root),
                           "--base", self.base, "--root", str(self.root),
                           "--second-request", str(request)])
        self.assertEqual(published, [True])
        self.assertFalse(request.exists())
        self.assertEqual(output.buffer.getvalue(), b"")

    def test_reproduction_rolls_back_request_on_short_stdout_write(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        request = second.parent / "REQUEST.json"
        output = SimpleNamespace(buffer=BytesIO())
        with patch("sys.stdout", output), redirect_stderr(StringIO()), \
                patch.object(output.buffer, "write", return_value=0) as send:
            with self.assertRaises(SystemExit):
                reproduce([str(first), str(second), "--policy", str(self.root),
                           "--base", self.base, "--root", str(self.root),
                           "--second-request", str(request)])
        send.assert_called_once()
        self.assertFalse(request.exists())

    def test_reproduction_request_rejects_a_link_to_canonical_input(self):
        first = self.root / "first" / "candidate.zip"
        second = self.root / "second" / "candidate.zip"
        first.parent.mkdir()
        second.parent.mkdir()
        alias = self.root / "request-alias.json"
        try:
            alias.symlink_to(self.payload)
        except OSError as error:
            self.skipTest(f"file symlinks unavailable: {error}")
        preserved = self.payload.read_bytes()
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            reproduce([str(first), str(second), "--policy", str(self.root),
                       "--base", self.base, "--root", str(self.root),
                       "--second-request", str(alias)])
        self.validate.assert_not_called()
        self.assertEqual(self.payload.read_bytes(), preserved)

    def test_exact_bytes_and_checksums_are_reproducible(self):
        request = stage(self.catalog, self.root, self.output, base=self.base)
        self.validate.assert_called_once_with(self.catalog, base=self.base, policy=self.root, live_session=True)
        self.assertEqual(request["status"], "awaiting-separate-release-authorization")
        self.assertEqual(request["publication_candidate_commit"], self.commit)
        self.assertEqual(request["history_base_commit"], self.base)
        self.assertEqual(request["evidence_deadline"], self.deadline.isoformat())
        self.assertEqual(request["source_commit"], "a" * 40)
        self.assertEqual(request["archive"]["sha256"], sha256(self.output.read_bytes()).hexdigest())
        with ZipFile(self.output) as bundle:
            self.assertEqual(set(bundle.namelist()), {
                "claims.json", "qualification.json", "sces-contracts.schema.json", "SHA256SUMS",
            })
            self.assertEqual(bundle.read("claims.json"), self.payload.read_bytes())
            self.assertEqual(bundle.read("qualification.json"), self.report_file.read_bytes())
            for line in bundle.read("SHA256SUMS").decode().splitlines():
                digest, name = line.split("  ")
                self.assertEqual(digest, sha256(bundle.read(name)).hexdigest())
        repeat = self.root / "repeat.zip"
        stage(self.catalog, self.root, repeat, base=self.base)
        self.assertEqual(repeat.read_bytes(), self.output.read_bytes())
        raw = encode(request)
        observed = verify(raw, sha256(raw).hexdigest(), archive_path=self.output)
        self.assertEqual(observed["selected_claims"], 1)
        self.assertEqual(observed["publication_commit"], self.commit)
        with self.assertRaises(InstallError):
            stage(self.catalog, self.root, self.output, base=self.base)

    def test_no_active_release_or_policy_failure_preserves_no_output(self):
        self.validate.return_value = (None, [], None)
        with self.assertRaisesRegex(DataError, "no active SCES"):
            stage(self.catalog, self.root, self.output, base=self.base)
        self.validate.side_effect = DataError("fixture policy rejection")
        with self.assertRaisesRegex(DataError, "policy rejection"):
            stage(self.catalog, self.root, self.output, base=self.base)
        self.assertFalse(self.output.exists())

    def test_even_equivalent_dirty_json_is_rejected(self):
        self.payload.write_bytes(self.payload.read_bytes() + b"\n")
        with self.assertRaisesRegex(DataError, "differs from the candidate commit"):
            stage(self.catalog, self.root, self.output, base=self.base)
        self.assertFalse(self.output.exists())

    def test_git_replacement_cannot_stage_different_artifacts_under_the_candidate_sha(self):
        self.payload.write_bytes(self.payload.read_bytes() + b"\n")
        self.report["artifacts"][0]["sha256"] = sha256(self.payload.read_bytes()).hexdigest()
        self.report_file.write_bytes(encode(self.report))
        self.git("add", "sces")
        tree = self.git("write-tree").strip()
        replacement = self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                               "commit-tree", tree, "-p", self.base, "-m", "Synthetic replacement").strip()
        self.git("replace", self.commit, replacement)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.commit)
        self.assertEqual(self.git("show", f"{self.commit}:{self.stem}/claims.json").encode(), self.payload.read_bytes())
        with self.assertRaisesRegex(DataError, "differs from the candidate commit"):
            stage(self.catalog, self.root, self.output, base=self.base)
        self.validate.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_git_graft_cannot_supply_a_false_predecessor(self):
        tree = self.git("rev-parse", "HEAD^{tree}").strip()
        unrelated = self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                             "commit-tree", tree, "-m", "Synthetic unrelated commit").strip()
        (self.root / ".git/info/grafts").write_bytes(f"{self.commit} {unrelated}\n".encode("ascii"))
        self.git("merge-base", "--is-ancestor", unrelated, self.commit)
        with self.assertRaisesRegex(DataError, "Git failed"):
            stage(self.catalog, self.root, self.output, base=unrelated)
        self.validate.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_local_only_validation_inputs_are_rejected_before_validation(self):
        for relative in ("sces/records/fixture.json", "registry/entities/fixture.json"):
            with self.subTest(relative=relative):
                local = self.write(relative, {})
                with self.assertRaisesRegex(DataError, "paths differ from the candidate commit"):
                    stage(self.catalog, self.root, self.output, base=self.base)
                self.validate.assert_not_called()
                self.assertFalse(self.output.exists())
                local.unlink()

    def assert_protected_output_rejected(self, output):
        with patch("tools.stage_release.collect") as collect:
            with self.assertRaisesRegex(DataError, "outside the validated input directories"):
                stage(self.catalog, self.root, output, base=self.base)
        collect.assert_not_called()
        self.validate.assert_not_called()
        self.assertFalse(output.exists())

    def test_output_under_validated_input_directory_is_rejected_before_collection(self):
        for section in ("sces", "registry", "research", "legal-texts", "licensing"):
            with self.subTest(section=section):
                parent = self.root / section / "staging"
                parent.mkdir(parents=True)
                self.assert_protected_output_rejected(parent / "candidate.zip")
                self.assertEqual(list(parent.iterdir()), [])

    def test_output_parent_symlink_into_validated_inputs_is_rejected_before_collection(self):
        destination = self.root / "registry"
        destination.mkdir()
        with TemporaryDirectory() as outside:
            alias = Path(outside).resolve() / "alias"
            try:
                alias.symlink_to(destination, target_is_directory=True)
            except (OSError, NotImplementedError) as error:
                self.skipTest(f"directory symlinks unavailable: {error}")
            self.assert_protected_output_rejected(alias / "candidate.zip")
            self.assertEqual(list(destination.iterdir()), [])

    def test_checked_views_cannot_be_replaced_with_a_different_payload(self):
        self.validate.return_value = (self.report, [{"claim": {"id": "different"}}], self.deadline)
        with self.assertRaisesRegex(DataError, "differ from the checked release"):
            stage(self.catalog, self.root, self.output, base=self.base)
        self.assertFalse(self.output.exists())

    def test_candidate_cannot_supply_its_own_trusted_history(self):
        with self.assertRaisesRegex(DataError, "trusted predecessor"):
            stage(self.catalog, self.root, self.output, base=self.commit)
        self.validate.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_archive_filename_must_survive_github_upload(self):
        output = self.root / "candidate version.zip"
        with self.assertRaisesRegex(DataError, "GitHub-safe ZIP filename"):
            stage(self.catalog, self.root, output, base=self.base)
        self.validate.assert_not_called()
        self.assertFalse(output.exists())
