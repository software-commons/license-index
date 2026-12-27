"""Synthetic technical-gate fixtures. They never supply production review evidence."""

from dataclasses import asdict, replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from tools.records import DataError
from tools.review_gate import (
    ACTIONS_APP_ID, APP_TOKEN, CHECK_NAME, CI_CONTEXTS, AuthorizationPaths, Reviewer, capture_reviewer_streams, create_check, launch_review,
    load_issuer, load_reviewer, main, protected_path, require_queue_rules, review_result, run, passing_checks, supersede_checks,
    verify_issued_check,
)
from tools.review_protection import commissioning_policy
from tools.review_snapshot import AdmissionHead, PullSnapshot, QueuePull, REPOSITORY, SnapshotError

EXECUTION = "90c3284d-c009-4e34-bc00-beb41319adad"
SNAPSHOT = PullSnapshot(repository_id=1468281504, number=1, base="a" * 40, head="b" * 40, merge="c" * 40)
ADMISSION = AdmissionHead(SNAPSHOT.repository_id, SNAPSHOT.number, SNAPSHOT.head)
QUEUE_PULL = QueuePull(SNAPSHOT.repository_id, SNAPSHOT.number, SNAPSHOT.base, SNAPSHOT.head)
DOMAIN = ".github/workflows/domain.yml"
QUEUE = {"merge": "d" * 40, "queue_ref": "refs/heads/gh-readonly-queue/main/pr-1-" + "c" * 40,
         "workflows": {DOMAIN: {"workflow_id": 123, "id": 321}}}
QUEUE_TARGET = {"merge": QUEUE["merge"], "queue_ref": QUEUE["queue_ref"], "workflow": DOMAIN,
                "workflow_id": 123, "observed_run_id": 321}
PATCH = b"diff --git a/tools/index.py b/tools/index.py\n@@ -1,0 +2 @@\n+fixture change\n"
BINDING = {"merge": SNAPSHOT.merge, "diff_sha256": sha256(PATCH).hexdigest()}
LEGACY_TOKEN = "ghs_" + "a" * 36
STATELESS_TOKEN = "ghs_12345_" + "A" * 120 + "." + "_-" * 100 + "." + "B" * 180
TOKEN_REPOSITORY = {"id": SNAPSHOT.repository_id, "full_name": REPOSITORY}
SCOPE_PATH = "/installation/repositories?per_page=100"
RULESET = 27875276
ADDITIVE = commissioning_policy(REPOSITORY, "main", "additive")
OWNER_BINDING = {"grant_commit": "e" * 40, "grant_sha256": "e" * 64,
                 "record_sha256": "f" * 64, "state_sha256": "1" * 64}


def make_trace(token="abc", *, verdict=None, inspect=True, terminal="turn.completed", proof=True, evidence=None,
               diff=PATCH, displayed=None):
    diff_digest = sha256(diff).hexdigest()
    output = {"decision": "approve", "inspection_token": token, "merge_sha": BINDING["merge"],
              "diff_sha256": diff_digest, "findings": [], "rationale": "Synthetic fixture outcome"}
    output.update(verdict or {})
    events = [{"type": "thread.started", "thread_id": EXECUTION}, {"type": "turn.started"}]
    if inspect:
        if displayed is None:
            displayed = diff.decode() if proof else diff.decode().splitlines()[0]
        digest = sha256(token.encode() + diff).hexdigest() if proof else diff_digest
        events.append({"type": "item.completed", "item": {
            "type": "command_execution", "status": "completed", "exit_code": 0,
            "command": "inspect review.diff",
            "aggregated_output": digest + "\n" + displayed,
        }})
    if evidence:
        names = sorted(evidence)
        batches = []
        for number, start in enumerate(range(0, len(names), 128)):
            content = "".join(f"{name} {sha256(token.encode() + evidence[name]).hexdigest()}\n"
                              for name in names[start:start + 128])
            batches.append(f"sces-proof {number} {sha256(content.encode()).hexdigest()}")
        events.append({"type": "item.completed", "item": {
            "type": "command_execution", "status": "completed", "exit_code": 0,
            "command": "inspect evidence listed in review-input.json",
            "aggregated_output": "\n".join(batches),
        }})
    events.extend([{"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(output)}},
                   {"type": terminal}])
    return ("\n".join(json.dumps(event) for event in events) + "\n").encode()


def api_check(payload, app=123):
    return {**payload, "app": {"id": app}, "id": 42}


def active_queue_rules(policy=ADDITIVE, *, ruleset=None):
    checks = [{"context": name, "integration_id": ACTIONS_APP_ID} for name in CI_CONTEXTS]
    approval = policy.approval
    rules = [
        {"type": "pull_request", "parameters": {
            "require_code_owner_review": approval.code_owner_review,
            "required_approving_review_count": approval.approving_review_count,
        }},
        *[{"type": kind} for kind in ("deletion", "non_fast_forward")],
        {"type": "merge_queue", "parameters": {
            "merge_method": "MERGE", "grouping_strategy": "ALLGREEN",
            "max_entries_to_build": 1, "min_entries_to_merge": 1, "max_entries_to_merge": 1,
        }},
        {"type": "required_status_checks", "parameters": {
            "required_status_checks": [*checks, {"context": CHECK_NAME, "integration_id": 123}],
            "strict_required_status_checks_policy": True,
            "do_not_enforce_on_create": False,
        }},
    ]
    source = ruleset or approval.ruleset_id or 27933278
    return [{**rule, "ruleset_id": source} for rule in rules]


def use_queue_rules(github, rules=None, *, bypass=None, on_read=None):
    rules = active_queue_rules() if rules is None else rules

    def read(path):
        if "/rules/branches/" in path:
            return on_read() if on_read is not None else rules
        ruleset = int(path.rsplit("/", 1)[1])
        return {"id": ruleset, "target": "branch", "enforcement": "active",
                "bypass_actors": [] if bypass is None else bypass}

    github._get_json.side_effect = read


class CheckHistoryTests(unittest.TestCase):
    def test_publication_history_rejects_conflicting_suite_rows(self):
        pending = dict(self.check(17, 1), status="in_progress", conclusion=None)
        rows = [pending]
        client = self.github([self.suite(1)], {1: rows})
        from tools.review_gate import _publication_history

        def verify(check_id):
            _publication_history(client, SNAPSHOT, SNAPSHOT.head, 123, "a" * 64, check_id)

        verify(17)
        failed = self.check(18, 1)
        rows[:] = [failed]
        verify(None)
        for conflict in ([pending], [dict(pending, id=20)], [dict(pending, external_id="b" * 64)],
                         [dict(pending, external_id=None)], [dict(pending, status="queued")],
                         [dict(failed, conclusion="unknown")], [pending, dict(pending, id=19)],
                         [dict(failed, conclusion="success", external_id=None)],
                         [pending, dict(failed, conclusion="neutral")],
                         [pending, dict(failed, conclusion="skipped")]):
            with self.subTest(conflict=conflict):
                rows[:] = conflict
                with self.assertRaises(DataError):
                    verify(None)
                if conflict != [pending]:
                    with self.assertRaises(DataError):
                        verify(17)

    @unittest.skipUnless(os.name == "posix", "protected issuer lock requires POSIX")
    def test_protected_retirement_recovery(self):
        from tools import review_gate as gate
        for case in ("rollback", "partial", "denied", "inventory_failure", "suspension",
                     "target_file", "target_directory", "inventory_file", "inventory_directory",
                     "rollback_legacy", "rollback_malformed", "rollback_unknown", "rollback_interrupted"):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                state = Path(directory).resolve(strict=True)
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, app_id=5893334,
                                       reviewer=Reviewer(4001, 4002, state), queue_admission=True,
                                       revoke_only=True, expected_head=SNAPSHOT.head)
                rows = [dict(self.check(i, 1, value), app={"id": args.app_id}, external_id=None)
                        for i, value in enumerate(("neutral", "skipped"), 1)]
                if case in ("rollback", "denied"):
                    rows[1].update(status="in_progress", conclusion=None, external_id="a" * 64)
                if case.startswith("rollback_"):
                    rows.append(dict(self.check(3, 1, "success"), app={"id": args.app_id}, external_id=None))
                if case == "rollback_unknown":
                    rows[-1].update(conclusion="unknown")
                if case == "rollback_malformed":
                    rows[-1].update(status="queued", conclusion=None)
                if case.startswith("rollback"):
                    (state / "issuance-suspended").touch()
                if case == "rollback_interrupted":
                    (state / "write-unresolved.json").write_bytes(b"existing incident")
                github = self.github([dict(self.suite(1), app={"id": args.app_id})], {1: rows}, args.app_id)
                github.get_admission_head.return_value = ADMISSION
                record = gate._durable_record
                sync = os.fsync
                sync_dir = gate._sync_directory

                def persist(path, data):
                    if case == "inventory_failure" and path.name == "superseded-checks.json":
                        raise OSError(28, "no space")
                    prefix = "target" if path.name == "revocation-target.json" else "inventory"
                    with (patch.object(os, "fsync", side_effect=OSError(28, "file") if case == prefix + "_file" else sync),
                          patch.object(gate, "_sync_directory",
                                       side_effect=OSError(28, "dir") if case == prefix + "_directory" else sync_dir)):
                        record(path, data)

                def publish(token, body, *, check_id):
                    marker = state / ("rollback-unresolved.json" if case.startswith("rollback") else "write-unresolved.json")
                    intent = json.loads(marker.read_bytes())
                    audit = state / intent["audit"]
                    self.assertEqual(json.loads((audit / "revocation-target.json").read_bytes())["checked_sha"],
                                     SNAPSHOT.head)
                    self.assertEqual(sha256((audit / "superseded-checks.json").read_bytes()).hexdigest(),
                                     intent["decision_sha256"])
                    row = rows.pop(0)
                    if case in ("partial", "rollback_interrupted"):
                        raise TimeoutError("lost retirement")
                    if case == "suspension":
                        (state / "issuance-suspended").touch()
                    return dict(row, status="completed", conclusion="failure")

                def dispatch(options, client, *, token_input):
                    return run(options, client, token_input=token_input, publisher=publish)

                with (patch.object(gate, "capture_admission_head", return_value="e" * 40),
                      patch.object(gate, "token_is_target_only", return_value=True),
                      patch.object(gate, "_durable_record", persist),
                      patch.object(gate, "run", dispatch)):
                    if case in ("rollback", "rollback_legacy"):
                        gate.run_serialized(args, github, lambda: LEGACY_TOKEN)
                        self.assertFalse(rows)
                        gate._require_reconciled(state)
                    elif case.startswith("rollback_"):
                        if case == "rollback_interrupted":
                            with self.assertRaises(TimeoutError):
                                gate.run_serialized(args, github, lambda: LEGACY_TOKEN)
                            self.assertTrue((state / "rollback-unresolved.json").exists())
                            self.assertEqual((state / "write-unresolved.json").read_bytes(), b"existing incident")
                            self.assertEqual(len(rows), 2)
                        else:
                            with self.assertRaisesRegex(DataError, "operator reconciliation"):
                                gate.run_serialized(args, github, lambda: LEGACY_TOKEN)
                            self.assertEqual(len(rows), 3)
                    else:
                        error = DataError if case in ("denied", "suspension") else OSError
                        with self.assertRaises(error):
                            gate.run_serialized(args, github, lambda: LEGACY_TOKEN)
                        interrupted = case in ("partial", "suspension")
                        self.assertEqual(len(rows), 1 if interrupted else 2)
                        self.assertEqual((state / "write-unresolved.json").exists(), interrupted)

    def suite(self, suite_id):
        return {"id": suite_id, "head_sha": SNAPSHOT.head, "app": {"id": 123}, "repository": TOKEN_REPOSITORY}

    def check(self, check_id, suite_id, conclusion="failure"):
        return {"id": check_id, "head_sha": SNAPSHOT.head, "name": CHECK_NAME, "app": {"id": 123},
                "check_suite": {"id": suite_id}, "status": "completed", "conclusion": conclusion, "external_id": "a" * 64}

    def github(self, suites, runs, app_id=123):
        def respond(url):
            path = urlsplit(url)
            query = parse_qs(path.query)
            self.assertEqual(query.pop("per_page"), ["100"])
            page, = query.pop("page")
            index = (int(page) - 1) * 100
            repo = f"/repos/{REPOSITORY}"
            if path.path == f"{repo}/commits/{SNAPSHOT.head}/check-suites":
                self.assertEqual(query, {"app_id": [str(app_id)]})
                key, rows = "check_suites", suites
            else:
                match = path.path.removeprefix(f"{repo}/check-suites/").removesuffix("/check-runs")
                self.assertEqual(path.path, f"{repo}/check-suites/{match}/check-runs")
                self.assertEqual(query, {"check_name": [CHECK_NAME], "filter": ["all"]})
                key, rows = "check_runs", runs[int(match)]
            return {"total_count": len(rows), key: rows[index:index + 100]}

        return Mock(_get_json=Mock(side_effect=respond))

    def test_revokes_success_on_second_run_page_of_second_suite_page(self):
        suites = [self.suite(suite_id) for suite_id in range(1, 102)]
        runs = {suite["id"]: [] for suite in suites}
        runs[101] = [self.check(check_id, 101) for check_id in range(1, 102)]
        prior = {**runs[101][-1], "conclusion": "success"}
        runs[101][-1] = prior
        github = self.github(suites, runs)
        self.assertEqual(passing_checks(github, SNAPSHOT, SNAPSHOT.head, 123), [prior])

        def publish(token, payload, *, check_id):
            self.assertEqual((token, payload["conclusion"], check_id), (LEGACY_TOKEN, "failure", prior["id"]))
            replacement = {**prior, "conclusion": "failure"}
            runs[101][-1] = replacement
            return replacement

        freshness = Mock()
        with patch("tools.review_gate.token_is_target_only", return_value=True):
            supersede_checks(github, SNAPSHOT, SNAPSHOT.head, 123, LEGACY_TOKEN, [prior], publish, freshness)
        freshness.assert_called_once()
        self.assertEqual(passing_checks(github, SNAPSHOT, SNAPSHOT.head, 123), [])

    def test_suspended_issuer_can_reconcile_pending_without_accepting_it(self):
        pending = dict(self.check(1, 1), status="in_progress", conclusion=None)
        runs = {1: [pending]}
        github = self.github([self.suite(1)], runs)
        self.assertFalse(passing_checks(github, SNAPSHOT, SNAPSHOT.head, 123))

        def publish(token, body, *, check_id):
            self.assertEqual((body["conclusion"], check_id), ("failure", 1))
            runs[1] = [self.check(1, 1)]
            return runs[1][0]

        with patch("tools.review_gate.token_is_target_only", return_value=True):
            supersede_checks(github, SNAPSHOT, SNAPSHOT.head, 123, LEGACY_TOKEN, [pending], publish, Mock(),
                             include_pending=True)
        self.assertFalse(passing_checks(github, SNAPSHOT, SNAPSHOT.head, 123, include_pending=True))

    def test_does_not_apply_a_per_suite_limit_globally(self):
        suites = [self.suite(1), self.suite(2)]
        runs = {1: [self.check(check_id, 1) for check_id in range(1, 1001)],
                2: [self.check(1001, 2, "success")]}
        self.assertEqual(passing_checks(self.github(suites, runs), SNAPSHOT, SNAPSHOT.head, 123), runs[2])

    def test_denial_revokes_an_authenticated_success_without_an_approval_digest(self):
        for digest in (None, "legacy-unstructured-identifier"):
            with self.subTest(digest=digest):
                prior = self.check(42, 1, "success")
                prior["external_id"] = digest
                runs = {1: [prior]}
                github = self.github([self.suite(1)], runs)

                def publish(token, payload, *, check_id):
                    self.assertEqual((token, payload["conclusion"], check_id), (LEGACY_TOKEN, "failure", prior["id"]))
                    replacement = {**prior, "conclusion": "failure"}
                    runs[1][0] = replacement
                    return replacement

                with patch("tools.review_gate.token_is_target_only", return_value=True):
                    supersede_checks(github, SNAPSHOT, SNAPSHOT.head, 123, LEGACY_TOKEN, [prior], publish, Mock())
                self.assertEqual(passing_checks(github, SNAPSHOT, SNAPSHOT.head, 123), [])
                with self.assertRaisesRegex(DataError, "wrong-source review check"):
                    verify_issued_check(prior, SNAPSHOT.head, 123, "a" * 64, "completed", "success")

    def test_admission_revocation_retires_neutral_and_skipped_checks(self):
        for retained in (None, "neutral", "skipped"):
            with self.subTest(retained=retained), TemporaryDirectory() as directory:
                state = Path(directory)
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, app_id=123,
                                       reviewer=Reviewer(4001, 4002, state), queue_admission=True,
                                       revoke_only=True, expected_head=SNAPSHOT.head)
                rows = [self.check(1, 1, "neutral"), self.check(2, 1, "skipped"), self.check(3, 1, "cancelled")]
                github = self.github([self.suite(1)], {1: rows})
                github.get_admission_head.return_value = ADMISSION

                def publish(token, payload, *, check_id):
                    self.assertEqual((token, payload["status"], payload["conclusion"]),
                                     (LEGACY_TOKEN, "completed", "failure"))
                    prior = rows[check_id - 1]
                    replacement = {**prior, "conclusion": "failure"}
                    if prior["conclusion"] != retained:
                        rows[check_id - 1] = replacement
                    return replacement

                for prior in rows[:2]:
                    with self.assertRaisesRegex(DataError, "wrong-source review check"):
                        verify_issued_check(prior, SNAPSHOT.head, 123, "a" * 64, "completed", "success")
                publisher = Mock(side_effect=publish)
                with (patch("tools.review_gate.capture_admission_head", return_value="e" * 40),
                      patch("tools.review_gate.token_is_target_only", return_value=True),
                      patch("tools.review_gate.launch_review") as reviewer):
                    if retained is None:
                        result = run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                        self.assertEqual(result["revoked_check_ids"], [1, 2])
                        self.assertEqual(passing_checks(github, SNAPSHOT, SNAPSHOT.head, 123), [])
                    else:
                        with self.assertRaisesRegex(DataError, "superseded passing check remains visible"):
                            run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                self.assertEqual([call.kwargs["check_id"] for call in publisher.call_args_list], [1, 2])
                self.assertEqual(rows[2]["conclusion"], "cancelled")
                github.get_pull.assert_not_called()
                reviewer.assert_not_called()

    def test_unstable_partial_duplicate_or_wrong_scope_history_is_rejected(self):
        runs = [self.check(check_id, 12) for check_id in range(1, 102)]
        for page in ({"total_count": 102, "check_runs": runs[-1:]},
                     {"total_count": 101, "check_runs": []},
                     {"total_count": 101, "check_runs": runs[:1]},
                     {"total_count": 101, "check_runs": [{**runs[-1], "check_suite": {"id": 13}}]},
                     {"total_count": 101, "check_runs": [{**runs[-1], "app": {"id": 13}}]}):
            with self.subTest(page=page):
                github = Mock(_get_json=Mock(side_effect=[{"total_count": 1, "check_suites": [self.suite(12)]},
                                                          {"total_count": 101, "check_runs": runs[:100]}, page]))
                with self.assertRaises(DataError):
                    passing_checks(github, SNAPSHOT, SNAPSHOT.head, 123)

        for suites, runs in (([{**self.suite(12), "repository": {"id": 1468265981, "full_name": "software-commons/language-index"}}], {12: []}),
                             ([self.suite(12), self.suite(13)], {12: [self.check(1, 12)], 13: [self.check(1, 13)]})):
            with self.subTest(suites=suites):
                with self.assertRaises(DataError):
                    passing_checks(self.github(suites, runs), SNAPSHOT, SNAPSHOT.head, 123)


class ReviewGateTests(unittest.TestCase):
    def setUp(self):
        capture = patch("tools.review_gate.capture_publication", return_value=({}, None))
        self.capture_evidence = capture.start()
        self.addCleanup(capture.stop)
        checks = patch("tools.review_gate.passing_checks", return_value=[])
        self.passing_checks = checks.start()
        self.addCleanup(checks.stop)
        targets = patch("tools.review_gate.capture_queue_target", return_value=QUEUE_TARGET)
        self.capture_queue_target = targets.start()
        self.addCleanup(targets.stop)
        controls = patch("tools.review_gate.capture_control_paths", return_value=[])
        controls.start()
        self.addCleanup(controls.stop)

    def test_license_control_authorization_matches_each_exact_candidate(self):
        for admission, merge in ((True, SNAPSHOT.merge), (False, QUEUE["merge"])):
            for authorized, has_record in ((None, False), (SNAPSHOT.head, True), (merge, False), (merge, True)):
                valid = authorized == merge and has_record
                with (self.subTest(admission=admission, authorized=authorized, has_record=has_record),
                      TemporaryDirectory() as directory):
                    root = Path(directory)
                    github = Mock(get_pull=Mock(return_value=SNAPSHOT), get_admission_head=Mock(return_value=ADMISSION),
                                  get_queue_pull=Mock(return_value=QUEUE_PULL))
                    paths = AuthorizationPaths(root / "auth.json", root / "grant.json") if has_record else None
                    args = SimpleNamespace(state_dir=root, mode="review", pull=1, app_id=123, model="fixture",
                                           codex=Path("fixture"), reviewer=Reviewer(4001, 4002, root),
                                           queue_admission=admission, queue_run=None if admission else 321,
                                           commissioning_policy=ADDITIVE, authorized_control_merge=authorized,
                                           authorization_paths=paths)
                    credential = Mock()
                    with (patch("tools.review_gate.require_queue_rules", return_value=ADDITIVE.approval),
                          patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                          patch("tools.review_gate.capture_admission_head", return_value="f" * 40),
                          patch("tools.review_gate.capture_control_paths", return_value=["sces/publication.json"]) as capture,
                          patch("tools.review_gate.capture_queue_observation", return_value=QUEUE),
                          patch("tools.review_gate.protected_staging", return_value=root),
                          patch("tools.review_gate.share_reviewer_inputs"),
                          patch("tools.review_gate.validate_control_authorization", return_value=OWNER_BINDING) as authorizes,
                          patch("tools.review_gate.launch_review", side_effect=DataError("fixture launch")) as launch):
                        diagnostic = ("fixture launch" if valid else "authenticated owner authorization"
                                      if authorized == merge else "separate authorization")
                        with self.assertRaisesRegex(DataError, diagnostic):
                            run(args, github, token_input=credential)
                    self.assertEqual(capture.call_args.args[1].merge, merge)
                    self.assertEqual(launch.call_count, int(valid))
                    self.assertEqual(authorizes.call_count, int(valid))
                    credential.assert_not_called()
                    binding, = root.glob("*/binding.json")
                    data = json.loads(binding.read_bytes())
                    self.assertEqual(data["protected_paths"], ["sces/publication.json"])
                    self.assertEqual(data["protected_control_authorization"], {
                        "required": True, "authorized_merge": authorized,
                        **(OWNER_BINDING if valid else {}),
                    })

    def test_changed_owner_grant_blocks_token_access_after_review(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            github = Mock(get_pull=Mock(return_value=SNAPSHOT), get_admission_head=Mock(return_value=ADMISSION))
            args = SimpleNamespace(state_dir=root, mode="review", pull=1, app_id=123, model="fixture",
                                   codex=Path("fixture"), reviewer=Reviewer(4001, 4002, root),
                                   queue_admission=True, commissioning_policy=ADDITIVE,
                                   authorized_control_merge=SNAPSHOT.merge,
                                   authorization_paths=AuthorizationPaths(root / "auth.json", root / "grant.json"))
            token_input = Mock()
            publisher = Mock()

            def fake_launch(_codex, _model, inputs, _schema, _audit, *, reviewer):
                staged = json.loads((inputs / "review-input.json").read_bytes())
                self.assertEqual(staged["protected_control_authorization"]["grant_commit"], OWNER_BINDING["grant_commit"])
                return make_trace(staged["inspection_token"])

            with (patch("tools.review_gate.require_queue_rules", return_value=ADDITIVE.approval),
                  patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                  patch("tools.review_gate.capture_admission_head", return_value="f" * 40),
                  patch("tools.review_gate.capture_control_paths", return_value=["sces/publication.json"]),
                  patch("tools.review_gate.protected_staging", return_value=root),
                  patch("tools.review_gate.share_reviewer_inputs"),
                  patch("tools.review_gate.validate_control_authorization",
                        side_effect=[OWNER_BINDING, {**OWNER_BINDING, "state_sha256": "0" * 64}]),
                  patch("tools.review_gate.launch_review", side_effect=fake_launch)):
                with self.assertRaisesRegex(DataError, "owner authorization changed after review"):
                    run(args, github, token_input=token_input, publisher=publisher)
            token_input.assert_not_called()
            publisher.assert_not_called()

    def test_license_trial_rejects_unstreamed_approval_before_any_capture(self):
        trial_branch = "codex-gate-trial"
        policy = commissioning_policy(REPOSITORY, trial_branch, "trial")
        with patch("tools.review_gate.BASE_REF", trial_branch), TemporaryDirectory() as directory:
            root = Path(directory)
            github = Mock(get_pull=Mock(return_value=SNAPSHOT), get_admission_head=Mock(return_value=ADMISSION))
            args = SimpleNamespace(state_dir=root, mode="review", pull=1, app_id=123, model="fixture",
                                   codex=Path("fixture"), reviewer=Reviewer(4001, 4002, root),
                                   queue_admission=True, commissioning_policy=policy)
            credential = Mock()
            with self.assertRaisesRegex(DataError, "trial approval requires bounded streaming"):
                run(args, github, token_input=credential)
            credential.assert_not_called()
            github.get_pull.assert_not_called()
            self.assertFalse(list(root.glob("*/binding.json")))

    def test_review_rejects_nonlocal_tool_events_even_with_a_bound_verdict(self):
        for stage in ("started", "completed"):
            for tool in ("mcp_tool_call", "web_search", "dynamic_tool_call", "file_change"):
                with self.subTest(stage=stage, tool=tool):
                    events = make_trace().splitlines()
                    events.insert(2, json.dumps({
                        "type": f"item.{stage}", "item": {"type": tool},
                    }).encode())
                    with self.assertRaisesRegex(DataError, "outside the isolated reviewer profile"):
                        review_result(b"\n".join(events), BINDING, "abc", PATCH)

    def test_accepts_only_complete_bound_verdicts(self):
        execution, verdict = review_result(make_trace(), BINDING, "abc", PATCH)
        self.assertEqual(execution, EXECUTION)
        self.assertEqual(verdict["decision"], "approve")
        for trace in (b"", make_trace(terminal="turn.failed"), make_trace(inspect=False), make_trace(proof=False),
                      make_trace(token="forged"), make_trace(verdict={"merge_sha": "d" * 40}),
                      make_trace(verdict={"findings": ["Material defect"]})):
            with self.subTest(trace=trace), self.assertRaises(DataError):
                review_result(trace, BINDING, "abc", PATCH)
        _, verdict = review_result(make_trace(verdict={"decision": "inconclusive"}, inspect=False), BINDING, "abc", PATCH)
        self.assertEqual(verdict["decision"], "inconclusive")

    def test_approval_requires_evidence_binding_and_each_successful_byte_proof(self):
        binding = {**BINDING, "sces_evidence_sha256": "e" * 64}
        evidence = {"sces-00001.data": b"claim", "sces-00002.data": b"unchanged verification"}
        verdict = {"sces_evidence_sha256": binding["sces_evidence_sha256"]}
        for trace, message in (
            (make_trace(evidence=evidence), "does not bind"),
            (make_trace(verdict={**verdict, "sces_evidence_sha256": "f" * 64}, evidence=evidence), "does not bind"),
            (make_trace(verdict=verdict, evidence={"sces-00001.data": b"claim"}), "lacks exact selected SCES"),
            (make_trace(verdict=verdict, evidence={**evidence, "sces-00002.data": b"other"}), "lacks exact selected SCES"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(DataError, message):
                review_result(trace, binding, "abc", PATCH, evidence)
        _, decision = review_result(make_trace(verdict=verdict, evidence=evidence), binding, "abc", PATCH, evidence)
        self.assertEqual(decision["decision"], "approve")

    def test_approval_requires_bound_policies_and_a_complete_nonce_proof(self):
        token = "abc"
        binding = {**BINDING, "review_policy_sha256": "1" * 64}
        policies = {"policy-00001.data": b"fixture evidence standard",
                    "policy-00002.data": b"fixture registry standard"}
        verdict = {"review_policy_sha256": binding["review_policy_sha256"]}

        def trace(echo, inspected=None):
            events = make_trace(token, verdict=echo).splitlines()
            if inspected is not None:
                statement = "".join(f"{name} {sha256(token.encode() + data).hexdigest()}\n"
                                    for name, data in sorted(inspected.items()))
                proof = f"policy-proof 0 {sha256(statement.encode()).hexdigest()}"
                events.insert(-2, json.dumps({"type": "item.completed", "item": {
                    "type": "command_execution", "status": "completed", "exit_code": 0,
                    "command": "inspect policies listed in review-input.json",
                    "aggregated_output": proof,
                }}).encode())
            return b"\n".join(events) + b"\n"

        execution, approved = review_result(trace(verdict, policies), binding, token, PATCH, policy_files=policies)
        self.assertEqual((execution, approved["decision"]), (EXECUTION, "approve"))
        for label, candidate, error in (
            ("missing digest", trace({}, policies), "does not bind"),
            ("wrong digest", trace({"review_policy_sha256": "2" * 64}, policies), "does not bind"),
            ("missing proof", trace(verdict), "lacks.*polic"),
            ("partial proof", trace(verdict, {"policy-00001.data": policies["policy-00001.data"]}), "lacks.*polic"),
            ("wrong bytes", trace(verdict, {**policies, "policy-00002.data": b"changed standard"}), "lacks.*polic"),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(DataError, error):
                review_result(candidate, binding, token, PATCH, policy_files=policies)

    def test_approval_requires_a_separate_review_history_digest_and_proof(self):
        token = "abc"
        history_name = "review-history.zip"
        history = b"synthetic review history archive"
        history_files = {history_name: history}
        evidence = {"sces-00001.data": b"synthetic selected evidence"}
        policies = {"policy-00001.data": b"synthetic policy"}
        other_digests = {"sces_evidence_sha256": "1" * 64, "review_policy_sha256": "2" * 64}
        history_digest = {"review_history_sha256": sha256(history).hexdigest()}
        binding = {**BINDING, **other_digests, **history_digest}

        def proof(label, files):
            entries = "".join(f"{name} {sha256(token.encode() + raw).hexdigest()}\n"
                              for name, raw in sorted(files.items()))
            return f"{label} 0 {sha256(entries.encode()).hexdigest()}"

        def result(echo, inspected, label="history-proof", *, inner_only=False):
            events = make_trace(token, verdict={**other_digests, **echo}, evidence=evidence).splitlines()
            outputs = [proof("policy-proof", policies)]
            if inner_only:
                outputs.append(f"{label} 0 {sha256(token.encode() + inspected).hexdigest()}")
            elif inspected is not None:
                outputs.append(proof(label, {history_name: inspected}))
            events.insert(-2, json.dumps({"type": "item.completed", "item": {
                "type": "command_execution", "status": "completed", "exit_code": 0,
                "command": "inspect policy and history listed in review-input.json",
                "aggregated_output": "\n".join(outputs),
            }}).encode())
            return review_result(b"\n".join(events), binding, token, PATCH, evidence,
                                 policy_files=policies, history_files=history_files)

        execution, approved = result(history_digest, history)
        self.assertEqual((execution, approved["decision"]), (EXECUTION, "approve"))
        with self.assertRaisesRegex(DataError, "lacks.*histor"):
            result(history_digest, history, inner_only=True)
        for echo in ({}, {"review_history_sha256": "3" * 64}):
            with self.subTest(echo=echo), self.assertRaisesRegex(DataError, "does not bind"):
                result(echo, history)
        for inspected, label in ((None, "history-proof"), (b"other archive", "history-proof"),
                                 (history, "policy-proof")):
            with self.subTest(inspected=inspected, label=label), self.assertRaisesRegex(DataError, "lacks.*histor"):
                result(history_digest, inspected, label)

    def test_truncated_multiple_batch_proof_cannot_authorize_approval(self):
        binding = {**BINDING, "sces_evidence_sha256": "e" * 64}
        evidence = {f"sces-{index:05}.data": f"fixture {index}".encode() for index in range(129)}
        verdict = {"sces_evidence_sha256": binding["sces_evidence_sha256"]}
        trace = make_trace(verdict=verdict, evidence=evidence)
        review_result(trace, binding, "abc", PATCH, evidence)
        first_batch = {name: evidence[name] for name in sorted(evidence)[:128]}
        with self.assertRaisesRegex(DataError, "lacks exact selected SCES"):
            review_result(make_trace(verdict=verdict, evidence=first_batch), binding, "abc", PATCH, evidence)

    def test_segmented_proofs_require_every_global_batch_from_successful_commands(self):
        binding = {**BINDING, "sces_evidence_sha256": "e" * 64}
        evidence = {f"sces-{i:05}.data": str(i).encode() for i in range(64 * 128 + 1)}
        verdict = {"sces_evidence_sha256": binding["sces_evidence_sha256"]}
        events = [json.loads(line) for line in make_trace(verdict=verdict, evidence=evidence).splitlines()]
        command = events[-3]["item"]
        proofs = command["aggregated_output"].splitlines()
        self.assertEqual(len(proofs), 65)

        def segmented(middle):
            groups = [dict(command, aggregated_output="\n".join(proofs[start:start + 32]))
                      for start in range(0, len(proofs), 32)]
            groups[1].update(middle)
            emitted = [{"type": "item.completed", "item": item} for item in groups]
            return b"".join(json.dumps(e).encode() + b"\n" for e in events[:-3] + emitted + events[-2:])

        review_result(segmented({}), binding, "abc", PATCH, evidence)
        for bad in ({"aggregated_output": "\n".join(proofs[33:64])},
                    {"aggregated_output": "\n".join(proofs[:32])},
                    {"exit_code": 1}, {"command": "unrelated"}):
            with self.subTest(fault=next(iter(bad))), self.assertRaisesRegex(DataError, "lacks exact selected SCES"):
                review_result(segmented(bad), binding, "abc", PATCH, evidence)

    def test_large_selection_requires_every_ordered_nonce_bound_batch(self):
        binding = {**BINDING, "sces_evidence_sha256": "e" * 64}
        evidence = {f"sces-{i:05}.data": str(i).encode() for i in reversed(range(16385))}
        verdict = {"sces_evidence_sha256": binding["sces_evidence_sha256"]}
        events = [json.loads(line) for line in make_trace(verdict=verdict, evidence=evidence).splitlines()]
        command = events[-3]["item"]
        lines = command["aggregated_output"].splitlines()
        self.assertEqual(len(lines), 129)

        def root(rows):
            digest = sha256(("\n".join(rows) + "\n").encode("ascii")).hexdigest()
            return f"sces-root-v1 16385 129 {digest}"

        def verify(output, token="abc", code=0):
            command.update(aggregated_output=output, exit_code=code)
            trace = b"".join(json.dumps(event).encode() + b"\n" for event in events)
            review_result(trace, binding, token, PATCH, evidence)

        good = root(lines)
        verify(good)
        for bad in (good[:-1], good.replace(" 129 ", " 128 "), good.replace(" 16385 ", " 16384 "),
                    root(lines[:-1]), root(lines[::-1]), root(lines[:-1] + lines[:1]), "\n".join(lines)):
            with self.subTest(output=bad[:85]), self.assertRaisesRegex(DataError, "lacks exact selected SCES"):
                verify(bad)
        with self.assertRaisesRegex(DataError, "lacks exact selected SCES"):
            verify(good, code=1)
        evidence["sces-16384.data"] += b"x"
        with self.assertRaisesRegex(DataError, "lacks exact selected SCES"):
            verify(good)

    def test_protected_history_is_required_for_a_single_coverage_snapshot(self):
        coverage_diff = (
            b"diff --git a/registry/coverage/snapshots/new.json b/registry/coverage/snapshots/new.json\n"
        )
        history_bytes = b"synthetic exact history archive"
        digest = sha256(history_bytes).hexdigest()
        receipt = {"sha256": digest}
        github = Mock(get_pull=Mock(return_value=SNAPSHOT))
        quoted = (b'diff --git "a/registry/coverage/snapshots/x\\t.json" '
                  b'"b/registry/coverage/snapshots/x\\t.json"\n')
        # Capture uses --no-renames, so a move is a deletion plus an addition.
        moved = PATCH.splitlines(keepends=True)[0] + b"deleted file mode 100644\n" + quoted + b"new file mode 100644\n"
        for diff, number in ((PATCH, 0), (PATCH + coverage_diff, 1), (moved, 1),
                             (quoted + b"deleted file mode 100644\n", 1),
                             (PATCH + coverage_diff + coverage_diff, 2)):
            with (self.subTest(coverage_snapshots=number), TemporaryDirectory() as directory,
                  patch("tools.review_gate.capture_diff", return_value=("e" * 40, diff)),
                  patch("tools.review_gate.load_review_policy", return_value=(b"{}\n", {}, {})),
                  patch("tools.review_gate.load_review_history",
                        return_value=(b"{}\n", receipt, {"review-history.zip": history_bytes})) as history):
                args = SimpleNamespace(state_dir=Path(directory), mode="inspect", pull=1, app_id=None,
                                       review_policy_required=True)
                result = run(args, github)
                if number == 0:
                    history.assert_not_called()
                    self.assertNotIn("review_history_sha256", result["binding"])
                    continue
                history.assert_called_once_with(SNAPSHOT.base, SNAPSHOT.head)
                self.assertEqual(result["binding"]["review_history_sha256"], digest)
                self.assertEqual(result["binding"]["review_history"], receipt)
                history.side_effect = DataError("The exact history is absent")
                with self.assertRaisesRegex(DataError, "exact history is absent"):
                    run(args, github)

    def test_stages_exact_selected_bytes_and_requires_them_in_review(self):
        evidence = {"sces/releases/r/claims.json": b"published bytes",
                    "sces/records/verification/example--1.json": b"unchanged verification"}
        self.capture_evidence.return_value = evidence, None
        github = Mock(get_pull=Mock(return_value=SNAPSHOT), get_admission_head=Mock(return_value=ADMISSION))
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(state_dir=Path(directory), mode="review", pull=1, model="fixture",
                                   codex=Path("fixture"), app_id=None)

            def inspect(_, __, input_dir, schema, ___, *, reviewer):
                review_input = json.loads((input_dir / "review-input.json").read_bytes())
                opened = {name: (input_dir / name).read_bytes() for name in review_input["sces_review_files"]}
                self.assertEqual({path: opened[name] for name, path in review_input["sces_review_files"].items()},
                                 evidence)
                self.assertIn("sces_evidence_sha256", json.loads(schema.read_bytes())["required"])
                return make_trace(review_input["inspection_token"], evidence=opened, verdict={
                    "sces_evidence_sha256": review_input["sces_evidence_sha256"],
                })

            with (patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)) as capture,
                  patch("tools.review_gate.launch_review", side_effect=inspect)):
                result = run(args, github)
            self.capture_evidence.assert_called_once_with(capture.call_args.args[1], SNAPSHOT.merge, REPOSITORY,
                                                          base=SNAPSHOT.base)
            self.assertEqual(result["status"], "reviewed-locally")
            self.assertEqual(result["binding"]["sces_evidence"],
                             {path: sha256(raw).hexdigest() for path, raw in evidence.items()})

    def test_short_patch_lines_qualify_but_text_headers_do_not(self):
        diff = (b"diff --git a/mode b/mode\nold mode 100644\nnew mode 100755\n"
                b"diff --git a/file b/file\nnew file mode 100644\n--- /dev/null\n+++ b/file\n"
                b"@@ -0,0 +1,2 @@\n+x\n+++ y\n")
        binding = {**BINDING, "diff_sha256": sha256(diff).hexdigest()}
        for displayed in ("new file mode 100644", "new mode 100755", "+++ b/file", "@@ -0,0 +1,2 @@"):
            with self.subTest(displayed=displayed), self.assertRaisesRegex(DataError, "patch body inspection"):
                review_result(make_trace(diff=diff, displayed=displayed), binding, "abc", diff)
        for displayed in ("+x", "+++ y"):
            with self.subTest(displayed=displayed):
                execution, verdict = review_result(make_trace(diff=diff, displayed=displayed), binding, "abc", diff)
                self.assertEqual((execution, verdict["decision"]), (EXECUTION, "approve"))

    def test_only_lf_delimits_patch_and_displayed_records(self):
        header = b"diff --git a/file b/file\n--- a/file\n+++ b/file\n@@ -1,2 +1,2 @@\n"
        for separator in ("\r", "\f", "\u2028"):
            context = f" unchanged{separator}+context material\n".encode()
            changed = f"+real{separator}value"
            diff = header + context + b"-old value\n" + changed.encode() + b"\n"
            binding = {**BINDING, "diff_sha256": sha256(diff).hexdigest()}
            for displayed in ("+context material", "+real", f"other output{separator}-old value"):
                with self.subTest(separator=separator, displayed=displayed):
                    with self.assertRaisesRegex(DataError, "patch body inspection"):
                        review_result(make_trace(diff=diff, displayed=displayed), binding, "abc", diff)
            execution, verdict = review_result(make_trace(diff=diff, displayed=changed), binding, "abc", diff)
            self.assertEqual((execution, verdict["decision"]), (EXECUTION, "approve"))

    def test_patch_record_proof_preserves_trailing_carriage_return(self):
        diff = b"diff --git a/file b/file\n--- a/file\n+++ b/file\n@@ -1 +1 @@\n-old\r\n+new\r\n"
        binding = {**BINDING, "diff_sha256": sha256(diff).hexdigest()}
        with self.assertRaisesRegex(DataError, "patch body inspection"):
            review_result(make_trace(diff=diff, displayed="+new\n"), binding, "abc", diff)
        execution, verdict = review_result(make_trace(diff=diff, displayed="+new\r\n"), binding, "abc", diff)
        self.assertEqual((execution, verdict["decision"]), (EXECUTION, "approve"))

    def test_mode_only_and_binary_patches_require_their_own_content(self):
        cases = (
            (b"diff --git a/file b/file\nold mode 100644\nnew mode 100755\n",
             "diff --git a/file b/file", "new mode 100755"),
            (b"diff --git a/file b/file\nnew file mode 100644\nGIT binary patch\nliteral 3\nKc${Nk^?r|oO9I;v\n",
             "GIT binary patch\nnew file mode 100644\nliteral 3", "Kc${Nk^?r|oO9I;v"),
        )
        for diff, header, body in cases:
            binding = {**BINDING, "diff_sha256": sha256(diff).hexdigest()}
            with self.subTest(diff=diff):
                with self.assertRaisesRegex(DataError, "patch body inspection"):
                    review_result(make_trace(diff=diff, displayed=header), binding, "abc", diff)
                execution, verdict = review_result(make_trace(diff=diff, displayed=body), binding, "abc", diff)
                self.assertEqual((execution, verdict["decision"]), (EXECUTION, "approve"))

    def test_installation_token_accepts_supported_formats_without_header_delimiters(self):
        for token in (LEGACY_TOKEN, STATELESS_TOKEN):
            self.assertIsNotNone(APP_TOKEN.fullmatch(token))
        for token in ("ghp_" + "a" * 36, "ghs_short", LEGACY_TOKEN + "\r\nAuthorization: fixture"):
            self.assertIsNone(APP_TOKEN.fullmatch(token))

    def test_issuer_refuses_unverified_repository_scope_before_writing(self):
        scope = Mock()
        publisher = Mock()
        fresh = Mock()
        other = {"id": SNAPSHOT.repository_id + 1, "full_name": "software-commons/other-index"}
        wrong_rows = ([], [TOKEN_REPOSITORY, TOKEN_REPOSITORY], [TOKEN_REPOSITORY, other], [None],
                      [{**TOKEN_REPOSITORY, "id": SNAPSHOT.repository_id + 1}],
                      [{**TOKEN_REPOSITORY, "id": float(SNAPSHOT.repository_id)}],
                      [{**TOKEN_REPOSITORY, "full_name": "software-commons/other-index"}])
        responses = [{"total_count": len(rows), "repositories": rows} for rows in wrong_rows]
        responses.extend(({"total_count": 2, "repositories": [TOKEN_REPOSITORY]},
                          {"total_count": True, "repositories": [TOKEN_REPOSITORY]},
                          {"total_count": 1, "repositories": {}}, None))
        with patch("tools.review_gate.GitHub", return_value=scope) as client:
            for response in responses:
                scope._get_json.return_value = response
                with self.subTest(response=response), self.assertRaisesRegex(
                    (DataError, SnapshotError), "installation token|repositories",
                ):
                    create_check(SNAPSHOT, 123, LEGACY_TOKEN, {}, publisher, fresh)
            scope._get_json.side_effect = SnapshotError("GitHub could not supply the review target")
            with self.assertRaises(SnapshotError):
                create_check(SNAPSHOT, 123, LEGACY_TOKEN, {}, publisher, fresh)
        self.assertEqual(client.call_count, len(responses) + 1)
        scope._get_json.assert_called_with(SCOPE_PATH)
        publisher.assert_not_called()
        fresh.assert_not_called()

    def test_issuer_publishes_final_review_only_to_the_current_queue_result(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            args = SimpleNamespace(state_dir=state, mode="review", pull=1, model="fixture", codex=Path("fixture"),
                                   app_id=123, reviewer=Reviewer(4001, 4002, state / "reviewer-home"), queue_run=321,
                                   commissioning_policy=ADDITIVE)
            github = Mock()
            use_queue_rules(github)
            def respond(_, payload, *, check_id=None):
                return api_check({"name": CHECK_NAME, "head_sha": QUEUE["merge"],
                                  "external_id": publisher.call_args_list[-2].args[1]["external_id"],
                                  **payload} if check_id is not None else payload)

            publisher = Mock(side_effect=respond)
            scope = Mock()
            scope._get_json.return_value = {"total_count": 1, "repositories": [TOKEN_REPOSITORY]}
            github.get_pull.return_value = SNAPSHOT
            github.get_admission_head.return_value = ADMISSION
            github.get_queue_pull.return_value = QUEUE_PULL

            def fake_launch(_codex, _model, input_dir, _schema, _audit, *, reviewer):
                bound = json.loads((input_dir / "review-input.json").read_bytes())
                return make_trace(bound["inspection_token"], verdict={"merge_sha": bound["merge"]})

            with (patch("tools.review_gate.GitHub", return_value=scope) as client,
                  patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                  patch("tools.review_gate.capture_candidate_tree", return_value="e" * 40) as fresh_tree,
                  patch("tools.review_gate.capture_queue_observation", return_value=QUEUE) as observed,
                  patch("tools.review_gate.protected_staging", return_value=state),
                  patch("tools.review_gate.share_reviewer_inputs"),
                  patch("tools.review_gate.launch_review", side_effect=fake_launch)):
                result = run(args, github, token_input=lambda: STATELESS_TOKEN, publisher=publisher)
                self.assertEqual(result["status"], "check-issued")
                self.assertEqual(fresh_tree.call_count, 3)
                for capture in fresh_tree.call_args_list:
                    self.assertEqual(capture.args[0], replace(SNAPSHOT, merge=QUEUE["merge"]))
                    self.assertEqual(capture.kwargs, {"queue_ref": QUEUE["queue_ref"]})
                client.assert_called_once_with(STATELESS_TOKEN)
                scope._get_json.assert_called_once_with(SCOPE_PATH)
                first, last = publisher.call_args_list
                self.assertEqual(first.args[0], STATELESS_TOKEN)
                self.assertEqual(first.args[1]["head_sha"], QUEUE["merge"])
                self.assertIn("Final merge-queue review", last.args[1]["output"]["title"])
                self.assertEqual(result["binding"]["queue_ci"], QUEUE)
                self.assertEqual(result["binding"]["test_merge"], SNAPSHOT.merge)
                self.assertEqual(first.args[1]["status"], "in_progress")
                self.assertEqual(last.kwargs["check_id"], 42)
                self.assertTrue((Path(result["audit"]) / "decision.json").is_file())
                self.assertEqual(first.args[1]["external_id"], result["decision_sha256"])
                self.assertEqual(result["binding"]["commissioning"], {"phase": "additive", "approval": {
                    "ruleset_id": RULESET, "code_owner_review": True, "approving_review_count": 1,
                }})
                wrong_approvals = active_queue_rules()
                wrong_approvals[0]["parameters"]["required_approving_review_count"] = 0
                live_reads = iter((active_queue_rules(), wrong_approvals))
                use_queue_rules(github, on_read=lambda: next(live_reads))
                publisher.reset_mock()
                credential = Mock()
                with self.assertRaisesRegex(DataError, "ordinary approval"):
                    run(args, github, token_input=credential, publisher=publisher)
                credential.assert_not_called()
                publisher.assert_not_called()
                use_queue_rules(github)
                for stale in (replace(SNAPSHOT, head="f" * 40), replace(SNAPSHOT, base="f" * 40),
                              replace(SNAPSHOT, merge="f" * 40)):
                    with self.subTest(stale=stale):
                        publisher.reset_mock()
                        github.get_pull.side_effect = [SNAPSHOT, SNAPSHOT, stale]
                        with self.assertRaisesRegex(DataError, "changed after review"):
                            run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                        publisher.assert_not_called()
                github.get_pull.side_effect = None
                publisher.reset_mock(side_effect=True)
                publisher.side_effect = lambda _, payload: api_check(payload, 999)
                with self.assertRaisesRegex(DataError, "wrong-source"):
                    run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                self.assertEqual(publisher.call_count, 1)
                self.assertEqual(publisher.call_args.args[1]["status"], "in_progress")
                github.get_pull.side_effect = [SNAPSHOT, SNAPSHOT, SNAPSHOT, replace(SNAPSHOT, base="f" * 40)]
                publisher.reset_mock(side_effect=True)
                publisher.side_effect = respond
                with self.assertRaisesRegex(DataError, "changed after review"):
                    run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                self.assertEqual(publisher.call_count, 1)
                self.assertEqual(publisher.call_args.args[1]["status"], "in_progress")
                github.get_pull.side_effect = None
                observed.side_effect = [QUEUE, {**QUEUE, "merge": "f" * 40}]
                credential = Mock()
                publisher.reset_mock(side_effect=True)
                with self.assertRaisesRegex(DataError, "candidate or CI evidence changed"):
                    run(args, github, token_input=credential, publisher=publisher)
                credential.assert_not_called()
                publisher.assert_not_called()

    def test_issuance_rechecks_live_git_refs_when_rest_still_reports_the_reviewed_candidate(self):
        scenarios = (("admission", "merge", False), ("admission", "head", True),
                     ("queue", "merge", True), ("admission", None, False))
        for phase, stale_ref, after_pending in scenarios:
            with self.subTest(phase=phase, stale_ref=stale_ref), TemporaryDirectory() as directory:
                state = Path(directory)
                admission = phase == "admission"
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, model="fixture", codex=Path("fixture"),
                                       app_id=123, reviewer=Reviewer(4001, 4002, state), queue_admission=admission,
                                       queue_run=None if admission else 321, commissioning_policy=ADDITIVE)
                github = Mock(get_pull=Mock(return_value=SNAPSHOT), get_admission_head=Mock(return_value=ADMISSION),
                              get_queue_pull=Mock(return_value=QUEUE_PULL))
                candidate = SNAPSHOT if admission else replace(SNAPSHOT, merge=QUEUE["merge"])
                git_moved = False
                checked_sha = candidate.head if admission else candidate.merge

                def fresh_merge(snapshot, _directory, **options):
                    self.assertEqual(snapshot, candidate)
                    self.assertEqual(options, {"linear_head": True} if admission else {"queue_ref": QUEUE["queue_ref"]})
                    if git_moved and stale_ref == "merge":
                        raise SnapshotError("Fixture Git ref moved")
                    return "e" * 40

                def fresh_head(identity, _directory):
                    self.assertEqual(identity, ADMISSION)
                    if git_moved and stale_ref == "head":
                        raise SnapshotError("Fixture Git ref moved")
                    return "f" * 40

                def inspect(_codex, _model, input_dir, _schema, _audit, *, reviewer):
                    nonlocal git_moved
                    git_moved = not after_pending
                    bound = json.loads((input_dir / "review-input.json").read_bytes())
                    return make_trace(bound["inspection_token"], verdict={"merge_sha": candidate.merge})

                def publish(_token, payload, *, check_id=None):
                    nonlocal git_moved
                    if check_id is None:
                        git_moved = True
                        return api_check(payload)
                    return api_check({"name": CHECK_NAME, "head_sha": checked_sha,
                                      "external_id": publisher.call_args_list[0].args[1]["external_id"], **payload})

                publisher = Mock(side_effect=publish)
                with (patch("tools.review_gate.require_queue_rules", return_value=ADDITIVE.approval),
                      patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                      patch("tools.review_gate.capture_queue_observation", return_value=QUEUE),
                      patch("tools.review_gate.capture_candidate_tree", side_effect=fresh_merge),
                      patch("tools.review_gate.capture_admission_head", side_effect=fresh_head),
                      patch("tools.review_gate.token_is_target_only", return_value=True),
                      patch("tools.review_gate.protected_staging", return_value=state),
                      patch("tools.review_gate.share_reviewer_inputs"),
                      patch("tools.review_gate.launch_review", side_effect=inspect)):
                    if stale_ref is None:
                        self.assertEqual(run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                                         ["status"], "check-issued")
                    else:
                        with self.assertRaisesRegex(SnapshotError, "Fixture Git ref moved"):
                            run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)

                expected = (["in_progress", "completed"] if stale_ref is None else
                            ["in_progress"] if after_pending else [])
                self.assertEqual([call.args[1]["status"] for call in publisher.call_args_list], expected)

    def test_queue_admission_targets_only_the_head_and_records_its_purpose(self):
        checks = []
        def publish(_token, payload, *, check_id=None):
            checks.append(payload)
            if check_id is None:
                return api_check(payload)
            return api_check({"name": CHECK_NAME, "head_sha": SNAPSHOT.head,
                              "external_id": checks[0]["external_id"], **payload})

        fresh = Mock()
        scope = Mock()
        scope._get_json.return_value = {"total_count": 1, "repositories": [TOKEN_REPOSITORY]}
        with patch("tools.review_gate.GitHub", return_value=scope) as client:
            create_check(SNAPSHOT, 123, STATELESS_TOKEN, {"execution": EXECUTION}, publish, fresh, admission=True)
        client.assert_called_once_with(STATELESS_TOKEN)
        scope._get_json.assert_called_once_with(SCOPE_PATH)
        self.assertEqual(checks[0]["head_sha"], SNAPSHOT.head)
        self.assertIn("Queue admission", checks[1]["output"]["title"])
        self.assertEqual(fresh.call_count, 2)

    def test_exact_pending_trial_check_must_survive_until_completion(self):
        from tools.review_gate import _require_trial_target

        scope = Mock()
        scope._get_json.return_value = {"total_count": 1, "repositories": [TOKEN_REPOSITORY]}
        from itertools import product
        for mode, admission in product(("bounded-stream-v1", "bounded-stream-history-v1"), (True, False)):
            decision = {"execution": EXECUTION, "binding": {"trial_capture": mode}}
            target = SNAPSHOT.head if admission else SNAPSHOT.merge
            for fault in ("missing", "replacement", "failure", "wrong-digest", "late-status", "valid"):
                published = []
                def publish(token, payload, *, check_id=None):
                    row = api_check({**(published[0] if published else {}), **payload})
                    published.append(row)
                    return row

                def fresh(*, pending=None):
                    runs = []
                    if published and fault != "missing":
                        row = dict(published[0])
                        if fault == "replacement":
                            row.update(id=43)
                        if fault == "failure":
                            row.update(status="completed", conclusion="failure")
                        if fault == "wrong-digest":
                            row.update(external_id="0" * 64)
                        runs.append(row)
                    from datetime import datetime, timezone
                    jobs = {name: {"check_run_id": n} for n, name in enumerate(CI_CONTEXTS, 1)}
                    for name, job in jobs.items():
                        runs.append(dict(name=name, head_sha=target, id=job["check_run_id"],
                                         app={"id": ACTIONS_APP_ID}, status="completed", conclusion="success",
                                         completed_at=datetime.now(timezone.utc).isoformat()))
                    classic = [{"context": CI_CONTEXTS[0]}] if published and fault == "late-status" else []
                    with patch("tools.review_commission.current_checks", return_value=(runs, classic)):
                        _require_trial_target(scope, target, 123, pending, evidence={"workflows": {"ci": {"jobs": jobs}}})

                with self.subTest(mode=mode, admission=admission, fault=fault), patch(
                        "tools.review_gate.GitHub", return_value=scope):
                    args = (SNAPSHOT, 123, STATELESS_TOKEN, decision, publish, fresh)
                    if fault == "valid":
                        create_check(*args, admission=admission)
                        self.assertEqual(published[-1]["conclusion"], "success")
                    else:
                        with self.assertRaises(SnapshotError if fault == "late-status" else DataError):
                            create_check(*args, admission=admission)
                        self.assertEqual(len(published), 1)

    def test_pending_admission_cannot_complete_if_index_persistence_fails(self):
        scope = Mock()
        scope._get_json.return_value = {"total_count": 1, "repositories": [TOKEN_REPOSITORY]}
        publisher = Mock(side_effect=lambda token, payload: api_check(payload))
        prepare = Mock(side_effect=OSError("disk full"))
        with patch("tools.review_gate.GitHub", return_value=scope), self.assertRaisesRegex(OSError, "disk full"):
            create_check(SNAPSHOT, 123, STATELESS_TOKEN, {"execution": EXECUTION}, publisher, Mock(),
                         admission=True, prepare_admission=prepare)
        prepare.assert_called_once()
        publisher.assert_called_once()
        self.assertEqual(publisher.call_args.args[1]["status"], "in_progress")

    def test_queue_rules_require_replay_protection_and_source_pins(self):
        github = Mock()
        use_queue_rules(github)
        require_queue_rules(github, 123, policy=ADDITIVE)
        github._get_json.assert_any_call(f"/repos/{REPOSITORY}/rulesets/{RULESET}")
        with self.assertRaisesRegex(DataError, "exact integration"):
            require_queue_rules(github, 321, policy=ADDITIVE)
        for key, value in (("merge_method", "SQUASH"), ("grouping_strategy", "HEADGREEN"),
                           ("max_entries_to_merge", 2), ("max_entries_to_build", True)):
            rules = active_queue_rules()
            rules[3]["parameters"][key] = value
            use_queue_rules(github, rules)
            with self.subTest(key=key), self.assertRaisesRegex(DataError, "single-entry"):
                require_queue_rules(github, 123, policy=ADDITIVE)
        for key, value in (("strict_required_status_checks_policy", False),
                           ("strict_required_status_checks_policy", 1), ("do_not_enforce_on_create", True),
                           ("do_not_enforce_on_create", None)):
            rules = active_queue_rules()
            rules[-1]["parameters"][key] = value
            use_queue_rules(github, rules)
            with self.subTest(key=key, value=value), self.assertRaisesRegex(DataError, "enforce strict checks"):
                require_queue_rules(github, 123, policy=ADDITIVE)
        use_queue_rules(github, [row for row in active_queue_rules() if row["type"] != "merge_queue"])
        with self.assertRaisesRegex(DataError, "mandatory merge queue"):
            require_queue_rules(github, 123, policy=ADDITIVE)
        use_queue_rules(github, bypass=[{"actor_id": 123}])
        with self.assertRaisesRegex(DataError, "no-bypass"):
            require_queue_rules(github, 123, policy=ADDITIVE)

    def test_exact_approval_rule_for_every_commissioning_phase(self):
        github = Mock()
        for phase, base, owner, count, authorized in (
            ("trial", "codex-gate-trial", False, 0, None),
            ("additive", "main", True, 1, None),
            ("final", "main", False, 0, RULESET),
        ):
            with self.subTest(phase=phase), patch("tools.review_gate.BASE_REF", base):
                policy = commissioning_policy(REPOSITORY, base, phase, authorized)
                rules = active_queue_rules(policy)
                use_queue_rules(github, rules)
                observed = require_queue_rules(github, 123, policy=policy)
                self.assertIs(observed.code_owner_review, owner)
                self.assertEqual(observed.approving_review_count, count)
                use_queue_rules(github, [*rules, rules[0]])
                with self.assertRaisesRegex(DataError, "ordinary approval"):
                    require_queue_rules(github, 123, policy=policy)
                if phase != "trial":
                    use_queue_rules(github, active_queue_rules(policy, ruleset=14))
                    with self.assertRaisesRegex(DataError, "ordinary approval"):
                        require_queue_rules(github, 123, policy=policy)
        for wrong in (True, None, 14, str(RULESET)):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(DataError, "exact production ruleset"):
                commissioning_policy(REPOSITORY, "main", "final", wrong)
        with self.assertRaisesRegex(DataError, "pinned trial branch"):
            commissioning_policy(REPOSITORY, "main", "trial")

    def test_protected_issuance_uses_owner_transport_and_local_inspection_uses_public_transport(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            settings = (root, root / "codex", "fixture", 123, Reviewer(4001, 4002, root), ADDITIVE, SNAPSHOT.merge, None)
            with (patch("tools.review_gate.load_issuer", return_value=settings),
                  patch("tools.review_commission.OwnerGitHub") as owner,
                  patch("tools.review_gate.GitHub") as public,
                  patch("tools.review_gate.run_serialized", return_value={"status": "check-issued"}) as issuer,
                  patch("tools.review_gate.run", return_value={"status": "inspection-only"}) as execute,
                  patch("tools.review_gate.sys.stdout", SimpleNamespace(buffer=BytesIO()))):
                self.assertEqual(main(["review", "1", "--issuer-config", str(root / "config"), "--queue-admission"]), 0)
                self.assertIs(issuer.call_args.args[1], owner.return_value)
                self.assertEqual(issuer.call_args.args[0].authorized_control_merge, SNAPSHOT.merge)
                self.assertTrue(callable(issuer.call_args.args[2]))
                execute.assert_not_called()
                public.assert_not_called()
                owner.reset_mock()
                self.assertEqual(main(["inspect", "1", "--state-dir", str(root)]), 0)
                self.assertIs(execute.call_args.args[1], public.return_value)
                owner.assert_not_called()

    def test_wrong_source_and_stale_returned_checks_are_rejected(self):
        payload = {"name": CHECK_NAME, "head_sha": SNAPSHOT.merge,
                   "status": "completed", "conclusion": "success", "external_id": "expected"}
        verify_issued_check(api_check(payload), SNAPSHOT.merge, 123, "expected", "completed", "success")
        for check in (api_check(payload, 999), api_check({**payload, "head_sha": SNAPSHOT.head}),
                      api_check({**payload, "external_id": "unrelated"}), api_check({**payload, "conclusion": "failure"})):
            with self.subTest(check=check), self.assertRaisesRegex(DataError, "wrong-source"):
                verify_issued_check(check, SNAPSHOT.merge, 123, "expected", "completed", "success")

    def test_same_head_adverse_review_revokes_old_success_before_launch(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            args = SimpleNamespace(state_dir=state, mode="review", pull=1, model="fixture", codex=Path("fixture"),
                                   app_id=123, reviewer=Reviewer(4001, 4002, state / "reviewer-home"),
                                   queue_admission=True, commissioning_policy=ADDITIVE)
            github = Mock()
            use_queue_rules(github)
            github.get_pull.return_value = SNAPSHOT
            github.get_admission_head.return_value = ADMISSION
            prior = api_check({"name": CHECK_NAME, "head_sha": SNAPSHOT.head, "external_id": "a" * 64,
                               "status": "completed", "conclusion": "success"})
            self.passing_checks.side_effect = [[prior], [prior], []]
            publisher = Mock(return_value={**prior, "conclusion": "failure"})

            def negative(_codex, _model, input_dir, _schema, _audit, *, reviewer):
                publisher.assert_called_once()
                self.assertEqual(publisher.call_args.kwargs["check_id"], prior["id"])
                self.assertEqual(publisher.call_args.args[1]["conclusion"], "failure")
                staged = (input_dir / "review-input.json").read_bytes()
                self.assertNotIn(LEGACY_TOKEN.encode(), staged)
                token = json.loads(staged)["inspection_token"]
                return make_trace(token, verdict={"decision": "changes-required", "findings": ["Fixture finding"]})

            with (patch("tools.review_gate.capture_admission_head", return_value="e" * 40) as capture,
                  patch("tools.review_gate.capture_candidate_tree", return_value="f" * 40),
                  patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                  patch("tools.review_gate.protected_staging", return_value=state),
                  patch("tools.review_gate.share_reviewer_inputs"),
                  patch("tools.review_gate.token_is_target_only", return_value=True),
                  patch("tools.review_gate.launch_review", side_effect=negative)):
                result = run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
            self.assertEqual(capture.call_args.args[0], ADMISSION)
            self.assertEqual(result["status"], "changes-required")
            self.assertEqual(json.loads((Path(result["audit"]) / "superseded-checks.json").read_bytes()), [prior])
            self.assertFalse((Path(result["audit"]) / "issued-check.json").exists())

    def test_rechecks_role_and_revokes_before_a_failed_domain_or_grant_precondition(self):
        for failure in ("evidence", "authorization", "CI", "rules"):
            with self.subTest(failure=failure), TemporaryDirectory() as directory:
                state = Path(directory)
                queue = failure == "CI"
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, model="fixture", codex=Path("fixture"),
                                       app_id=123, reviewer=Reviewer(4001, 4002, state),
                                       queue_admission=not queue, queue_run=321 if queue else None,
                                       expected_merge=QUEUE["merge"] if queue else SNAPSHOT.merge,
                                       commissioning_policy=ADDITIVE, authorized_control_merge=SNAPSHOT.merge,
                                       authorization_paths=AuthorizationPaths(state / "record", state / "grant"))
                github = Mock()
                use_queue_rules(github)
                if failure == "rules":
                    drifted = active_queue_rules()
                    drifted[-1]["parameters"]["strict_required_status_checks_policy"] = False
                    use_queue_rules(github, drifted)
                github.get_pull.return_value = SNAPSHOT
                github.get_admission_head.return_value = ADMISSION
                github.get_queue_pull.return_value = QUEUE_PULL
                check_target = QUEUE["merge"] if queue else SNAPSHOT.head
                prior = api_check({"name": CHECK_NAME, "head_sha": check_target, "external_id": "a" * 64,
                                   "status": "completed", "conclusion": "success"})
                self.passing_checks.side_effect = [[prior], [prior], []]
                publisher = Mock(return_value={**prior, "conclusion": "failure"})

                def reject(*_args, **_kwargs):
                    self.assertEqual(publisher.call_args.kwargs["check_id"], prior["id"])
                    raise DataError("Rejected " + failure)

                with (patch("tools.review_gate.capture_admission_head", return_value="e" * 40) as head,
                      patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                      patch("tools.review_gate.capture_candidate_tree", return_value="e" * 40) as tree,
                      patch("tools.review_gate.capture_candidate_patch", return_value=PATCH),
                      patch("tools.review_gate.capture_control_paths", return_value=["tools/review_gate.py"]),
                      patch("tools.review_gate.capture_publication", return_value=({}, None),
                            side_effect=reject if failure == "evidence" else None),
                      patch("tools.review_gate.validate_control_authorization", side_effect=reject),
                      patch("tools.review_gate.capture_queue_observation", side_effect=reject),
                      patch("tools.review_gate.token_is_target_only", return_value=True),
                      patch("tools.review_gate.launch_review") as reviewer):
                    message = "enforce strict checks" if failure == "rules" else "Rejected " + failure
                    with self.assertRaisesRegex(DataError, message):
                        run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                if queue:
                    self.assertEqual(tree.call_args.kwargs, {"queue_ref": QUEUE["queue_ref"]})
                    head.assert_not_called()
                else:
                    self.assertEqual(head.call_args.args[0], ADMISSION)
                    self.assertEqual(tree.call_count, 2)
                    self.assertTrue(all(call.args[0] == SNAPSHOT and call.kwargs == {"linear_head": True}
                                        for call in tree.call_args_list))
                reviewer.assert_not_called()
                publisher.assert_called_once()

    def test_protected_revoke_only_checks_exact_merge_and_skips_new_approval_gates(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            args = SimpleNamespace(state_dir=state, mode="review", pull=1, app_id=123,
                                   reviewer=Reviewer(4001, 4002, state), queue_admission=True,
                                   commissioning_policy=ADDITIVE, revoke_only=True, expected_merge="e" * 40)
            github = Mock()
            use_queue_rules(github)
            github.get_pull.return_value = SNAPSHOT
            github.get_admission_head.return_value = ADMISSION
            github.get_queue_pull.return_value = QUEUE_PULL
            credential = Mock(return_value=LEGACY_TOKEN)
            publisher = Mock()
            with patch("tools.review_gate.capture_candidate_tree",
                       side_effect=SnapshotError("GitHub merge candidate changed during capture")) as wrong_pin:
                with self.assertRaisesRegex(SnapshotError, "merge candidate changed during capture"):
                    run(args, github, token_input=credential, publisher=publisher)
            wrong_pin.assert_called_once()
            self.assertEqual(wrong_pin.call_args.args[0], replace(SNAPSHOT, merge=args.expected_merge))
            self.assertEqual(wrong_pin.call_args.kwargs, {"linear_head": True})
            credential.assert_not_called()
            publisher.assert_not_called()

            prior = api_check({"name": CHECK_NAME, "head_sha": SNAPSHOT.head, "external_id": "a" * 64,
                               "status": "completed", "conclusion": "success"})
            args.expected_merge = SNAPSHOT.merge
            with patch("tools.review_gate.capture_candidate_tree", return_value="f" * 40) as merge_tree:
                result = run(args, github, token_input=credential, publisher=publisher)
            self.assertEqual(result["revoked_check_ids"], [])
            merge_tree.assert_called_once()
            credential.assert_not_called()
            publisher.assert_not_called()

            self.passing_checks.side_effect = [[prior]]
            with patch("tools.review_gate.capture_admission_head", side_effect=SnapshotError("single-parent")):
                with self.assertRaisesRegex(SnapshotError, "single-parent"):
                    run(args, github, token_input=credential, publisher=publisher)
            credential.assert_not_called()
            publisher.assert_not_called()

            self.passing_checks.side_effect = [[prior], [prior], []]
            publisher.return_value = {**prior, "conclusion": "failure"}
            github._get_json.side_effect = AssertionError("denial-only must not read issuance protection policy")
            with (patch("tools.review_gate.capture_admission_head", return_value="e" * 40),
                  patch("tools.review_gate.capture_candidate_tree", return_value="f" * 40) as merge_tree,
                  patch("tools.review_gate.capture_candidate_patch") as diff,
                  patch("tools.review_gate.token_is_target_only", return_value=True),
                  patch("tools.review_gate.validate_control_authorization") as grant,
                  patch("tools.review_gate.launch_review") as reviewer):
                result = run(args, github, token_input=credential, publisher=publisher)
            self.assertEqual(result["revoked_check_ids"], [prior["id"]])
            self.assertEqual(result["checked_sha"], SNAPSHOT.head)
            self.assertEqual(merge_tree.call_count, 2)
            target = json.loads((Path(result["audit"]) / "revocation-target.json").read_bytes())
            self.assertEqual((target["base"], target["test_merge"], target["test_merge_tree"]),
                             (SNAPSHOT.base, SNAPSHOT.merge, "f" * 40))
            diff.assert_not_called()
            grant.assert_not_called()
            reviewer.assert_not_called()
            github.get_pull.assert_not_called()

    def test_admission_merges_must_bind_fresh_git_ref_and_ordered_parents_before_revocation(self):
        for captures, expected_token_reads in (
            ([SnapshotError("Test merge commit does not have the exact ordered base and head parents")], 0),
            (["f" * 40, SnapshotError("GitHub merge candidate changed during capture")], 1),
        ):
            with self.subTest(captures=captures), TemporaryDirectory() as directory:
                state = Path(directory)
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, app_id=123, queue_admission=True,
                                       reviewer=Reviewer(4001, 4002, state), expected_head=SNAPSHOT.head,
                                       expected_merge=SNAPSHOT.merge, commissioning_policy=ADDITIVE)
                github = Mock(get_pull=Mock(return_value=SNAPSHOT),
                              get_admission_head=Mock(return_value=ADMISSION),
                              get_queue_pull=Mock(return_value=QUEUE_PULL))
                prior = api_check({"name": CHECK_NAME, "head_sha": SNAPSHOT.head,
                                   "status": "completed", "conclusion": "success"})
                self.passing_checks.side_effect = [[prior], [prior]]
                publisher = Mock()
                credential = Mock(return_value=LEGACY_TOKEN)
                with (patch("tools.review_gate.capture_admission_head", return_value="e" * 40),
                      patch("tools.review_gate.capture_candidate_tree", side_effect=captures) as merge_tree,
                      patch("tools.review_gate.token_is_target_only", return_value=True),
                      patch("tools.review_gate.launch_review") as launch):
                    with self.assertRaisesRegex(SnapshotError, str(captures[-1])):
                        run(args, github, token_input=credential, publisher=publisher)
                self.assertEqual(merge_tree.call_count, len(captures))
                self.assertEqual(credential.call_count, expected_token_reads)
                publisher.assert_not_called()
                launch.assert_not_called()
                github.get_pull.assert_not_called()

    def test_protected_admission_can_deny_an_exact_head_without_a_mergeable_test_commit(self):
        for reason in ("Review requires a non-draft pull request", "GitHub has not established a mergeable test commit"):
            with self.subTest(reason=reason), TemporaryDirectory() as directory:
                state = Path(directory)
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, app_id=123,
                                       reviewer=Reviewer(4001, 4002, state), queue_admission=True,
                                       commissioning_policy=ADDITIVE, revoke_only=True, expected_head="e" * 40)
                github = Mock(get_admission_head=Mock(return_value=ADMISSION), get_pull=Mock(side_effect=SnapshotError(reason)))
                prior = api_check({"name": CHECK_NAME, "head_sha": SNAPSHOT.head,
                                   "status": "completed", "conclusion": "success"})
                credential = Mock(return_value=LEGACY_TOKEN)
                publisher = Mock(return_value={**prior, "conclusion": "failure"})
                with (patch("tools.review_gate.capture_admission_head", return_value="e" * 40),
                      patch("tools.review_gate.capture_candidate_tree", return_value="f" * 40) as merge_tree,
                      patch("tools.review_gate.capture_diff") as diff,
                      patch("tools.review_gate.token_is_target_only", return_value=True),
                      patch("tools.review_gate.launch_review") as reviewer):
                    with self.assertRaisesRegex(DataError, "differs from the expected review head"):
                        run(args, github, token_input=credential, publisher=publisher)
                    credential.assert_not_called()
                    publisher.assert_not_called()

                    args.expected_head = SNAPSHOT.head
                    github.get_admission_head.side_effect = [ADMISSION, replace(ADMISSION, head="f" * 40)]
                    self.passing_checks.side_effect = [[prior], [prior]]
                    with self.assertRaisesRegex(DataError, "live admission head changed before revocation"):
                        run(args, github, token_input=credential, publisher=publisher)
                    publisher.assert_not_called()
                    github.get_admission_head.side_effect = None
                    self.passing_checks.side_effect = [[prior], [prior], []]
                    result = run(args, github, token_input=credential, publisher=publisher)
                    self.assertEqual(result["checked_sha"], ADMISSION.head)
                    self.assertEqual(result["revoked_check_ids"], [prior["id"]])
                    github.get_pull.assert_not_called()
                    merge_tree.assert_not_called()

                    publisher.reset_mock()
                    args.revoke_only = False
                    args.expected_merge = SNAPSHOT.merge
                    self.passing_checks.side_effect = None
                    with self.assertRaisesRegex(SnapshotError, reason):
                        run(args, github, token_input=credential, publisher=publisher)
                    publisher.assert_not_called()
                    github.get_pull.side_effect = None
                    github.get_pull.return_value = replace(SNAPSHOT, merge="f" * 40)
                    with self.assertRaisesRegex(DataError, "live review target differs from the expected review merge"):
                        run(args, github, token_input=credential, publisher=publisher)
                    publisher.assert_not_called()

                    github.get_pull.reset_mock()
                    github.get_queue_pull.side_effect = [QUEUE_PULL, replace(QUEUE_PULL, base="f" * 40)]
                    self.passing_checks.side_effect = [[prior], [prior]]
                    with self.assertRaisesRegex(DataError, "live test merge changed before revocation"):
                        run(args, github, token_input=credential, publisher=publisher)
                    publisher.assert_not_called()
                    github.get_pull.assert_not_called()
                    diff.assert_not_called()
                    reviewer.assert_not_called()

    def test_rerun_retires_prior_check_before_pending_pull_eligibility(self):
        for admission in (True, False):
            with self.subTest(admission=admission), TemporaryDirectory() as directory:
                state = Path(directory)
                merge = SNAPSHOT.merge if admission else QUEUE["merge"]
                target = SNAPSHOT.head if admission else merge
                prior = api_check({"name": CHECK_NAME, "head_sha": target,
                                   "status": "completed", "conclusion": "neutral"})
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, app_id=123,
                                       reviewer=Reviewer(4001, 4002, state), queue_admission=admission,
                                       queue_run=None if admission else 321, commissioning_policy=ADDITIVE,
                                       expected_head=SNAPSHOT.head if admission else None, expected_merge=merge)
                self.passing_checks.side_effect = [[prior], [prior], []]
                publisher = Mock(return_value={**prior, "conclusion": "failure"})

                def eligible(_number):
                    publisher.assert_called_once()
                    self.assertEqual(publisher.call_args.kwargs["check_id"], prior["id"])
                    self.assertEqual(publisher.call_args.args[1]["conclusion"], "failure")
                    raise SnapshotError("GitHub has not established a mergeable test commit")

                github = Mock(get_admission_head=Mock(return_value=ADMISSION),
                              get_queue_pull=Mock(return_value=QUEUE_PULL), get_pull=Mock(side_effect=eligible))
                with (patch("tools.review_gate.capture_admission_head", return_value="e" * 40),
                      patch("tools.review_gate.capture_candidate_tree", return_value="f" * 40) as tree,
                      patch("tools.review_gate.token_is_target_only", return_value=True),
                      patch("tools.review_gate.require_queue_rules") as rules,
                      patch("tools.review_gate.capture_queue_observation") as ci,
                      patch("tools.review_gate.launch_review") as launch):
                    with self.assertRaisesRegex(SnapshotError, "has not established a mergeable test commit"):
                        run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                self.assertEqual(tree.call_count, 2 if admission else 1)
                options = {"linear_head": True} if admission else {"queue_ref": QUEUE["queue_ref"]}
                self.assertTrue(all(call.args[0] == QUEUE_PULL.bind_merge(merge) and call.kwargs == options
                                    for call in tree.call_args_list))
                github.get_pull.assert_called_once_with(1)
                result, = state.glob("*/revocation-result.json")
                self.assertEqual(json.loads(result.read_bytes())["revoked_check_ids"], [prior["id"]])
                self.assertEqual(list(state.glob("*/issued-check.json")), [])
                rules.assert_not_called()
                ci.assert_not_called()
                launch.assert_not_called()

    def test_issuer_without_reviewer_fails_before_capture_or_credential_read(self):
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(state_dir=Path(directory), mode="review", pull=1,
                                   model="fixture", codex=Path("fixture"), app_id=123)
            github = Mock()
            credential = Mock()
            publisher = Mock()
            with self.assertRaisesRegex(DataError, "requires the isolated reviewer identity"):
                run(args, github, token_input=credential, publisher=publisher)
            github.get_pull.assert_not_called()
            credential.assert_not_called()
            publisher.assert_not_called()

    def test_queue_revocation_uses_exact_live_group_without_the_test_merge(self):
        identity = QueuePull(SNAPSHOT.repository_id, SNAPSHOT.number, SNAPSHOT.base, SNAPSHOT.head)
        prior = api_check({"name": CHECK_NAME, "head_sha": QUEUE["merge"],
                           "status": "completed", "conclusion": "success"})
        for drift in (False, True):
            with self.subTest(drift=drift), TemporaryDirectory() as directory:
                state = Path(directory)
                args = SimpleNamespace(state_dir=state, mode="review", pull=1, app_id=123,
                                       reviewer=Reviewer(4001, 4002, state), queue_run=321,
                                       revoke_only=True, expected_merge=QUEUE["merge"])
                github = Mock(get_queue_pull=Mock(side_effect=[identity, replace(identity, base="f" * 40) if drift else identity]),
                              get_pull=Mock(side_effect=SnapshotError("GitHub has not established a mergeable test commit")))
                self.passing_checks.side_effect = [[prior], [prior], []]
                publisher = Mock(return_value={**prior, "conclusion": "failure"})
                with (patch("tools.review_gate.capture_queue_target", return_value=QUEUE_TARGET) as queue,
                      patch("tools.review_gate.capture_candidate_tree", return_value="e" * 40) as tree,
                      patch("tools.review_gate.capture_queue_observation") as approval_ci,
                      patch("tools.review_gate.token_is_target_only", return_value=True)):
                    if drift:
                        with self.assertRaisesRegex(DataError, "pull request changed after review target capture"):
                            run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                        publisher.assert_not_called()
                    else:
                        result = run(args, github, token_input=lambda: LEGACY_TOKEN, publisher=publisher)
                        self.assertEqual(result["revoked_check_ids"], [prior["id"]])
                        publisher.assert_called_once()
                self.assertEqual(github.get_queue_pull.call_count, 2)
                github.get_pull.assert_not_called()
                self.assertEqual(queue.call_count, 1 if drift else 2)
                self.assertEqual(tree.call_args.args[0], replace(SNAPSHOT, merge=QUEUE["merge"]))
                self.assertEqual(tree.call_args.kwargs, {"queue_ref": QUEUE["queue_ref"]})
                approval_ci.assert_not_called()

    def test_incomplete_review_does_not_read_credential_or_issue(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            args = SimpleNamespace(state_dir=state, mode="review", pull=1, model="fixture", codex=Path("fixture"),
                                   app_id=123, reviewer=Reviewer(4001, 4002, state / "reviewer-home"),
                                   queue_admission=True, commissioning_policy=ADDITIVE)
            github = Mock()
            use_queue_rules(github)
            github.get_pull.return_value = SNAPSHOT
            github.get_admission_head.return_value = ADMISSION
            credential = Mock()
            publisher = Mock()
            with (patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                  patch("tools.review_gate.capture_admission_head", return_value="f" * 40),
                  patch("tools.review_gate.protected_staging", return_value=state),
                  patch("tools.review_gate.share_reviewer_inputs"),
                  patch("tools.review_gate.launch_review", return_value=b"")):
                with self.assertRaises(DataError):
                    run(args, github, token_input=credential, publisher=publisher)
            credential.assert_not_called()
            publisher.assert_not_called()

    def test_bound_negative_reviews_save_decisions_without_reading_credential(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            args = SimpleNamespace(state_dir=state, mode="review", pull=1, model="fixture", codex=Path("fixture"),
                                   app_id=123, reviewer=Reviewer(4001, 4002, state / "reviewer-home"),
                                   queue_admission=True, commissioning_policy=ADDITIVE)
            github = Mock()
            use_queue_rules(github)
            github.get_pull.return_value = SNAPSHOT
            github.get_admission_head.return_value = ADMISSION
            credential = Mock()
            publisher = Mock()
            for disposition in ("changes-required", "inconclusive"):
                with self.subTest(disposition=disposition):
                    def fake_launch(_codex, _model, input_dir, _schema, _audit, *, reviewer):
                        token = json.loads((input_dir / "review-input.json").read_bytes())["inspection_token"]
                        return make_trace(token, verdict={"decision": disposition, "findings": ["Fixture finding"]},
                                          inspect=disposition != "inconclusive")

                    with (patch("tools.review_gate.capture_diff", return_value=("e" * 40, PATCH)),
                          patch("tools.review_gate.capture_admission_head", return_value="f" * 40),
                          patch("tools.review_gate.protected_staging", return_value=state),
                          patch("tools.review_gate.share_reviewer_inputs"),
                          patch("tools.review_gate.launch_review", side_effect=fake_launch)):
                        result = run(args, github, token_input=credential, publisher=publisher)
                    self.assertEqual(result["status"], disposition)
                    data = (Path(result["audit"]) / "decision.json").read_bytes()
                    record = json.loads(data)
                    self.assertEqual(record["decision"], disposition)
                    self.assertEqual(record["findings"], ["Fixture finding"])
                    self.assertEqual(record["binding"]["merge"], SNAPSHOT.merge)
                    self.assertEqual(result["decision_sha256"], sha256(data).hexdigest())
            credential.assert_not_called()
            publisher.assert_not_called()

    def test_protected_launcher_uses_separate_identity_and_scoped_filesystem(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            reviewer = Reviewer(4001, 4002, root / "reviewer-home")
            original = {"HOME": "issuer-home", "CODEX_HOME": "issuer-codex-home", "GH_TOKEN": "fixture"}
            catalog = root / "model-catalog.json"
            catalog.write_bytes(b'{"models":[{"slug":"fixture"}]}')
            catalog_digest = sha256(catalog.read_bytes()).hexdigest()

            def fake_run(*_args, **kwargs):
                _args[2].write(b"fixture trace")
                return 0

            # Replace the mapping without rewriting the host's native environment.
            with (patch("tools.review_gate.os.environ", original),
                  patch("tools.review_gate.PROTECTED_MODEL_CATALOG", catalog),
                  patch("tools.review_gate.PROTECTED_CATALOG_SHA256", catalog_digest),
                  patch("tools.review_gate.trusted_executable"),
                  patch("tools.review_gate.capture_reviewer_streams", side_effect=fake_run) as process):
                with patch("tools.review_gate.PROTECTED_CATALOG_SHA256", "0" * 64):
                    with self.assertRaisesRegex(DataError, "catalog differs from the protected issuer pin"):
                        launch_review(root / "codex", "fixture", root / "inputs", root / "schema.json", root,
                                      reviewer=reviewer)
                with self.assertRaisesRegex(DataError, "reviewer model differs from the pinned catalog"):
                    launch_review(root / "codex", "other-model", root / "inputs", root / "schema.json", root,
                                  reviewer=reviewer)
                process.assert_not_called()
                trace = launch_review(root / "codex", "fixture", root / "inputs", root / "schema.json", root,
                                      reviewer=reviewer)
            self.assertEqual(trace, b"fixture trace")
            invocation = process.call_args
            self.assertIn(b"at most 32 proof lines per command", invocation.args[1])
            self.assertEqual(invocation.kwargs["user"], reviewer.uid)
            self.assertEqual(invocation.kwargs["group"], reviewer.gid)
            self.assertEqual(invocation.kwargs["extra_groups"], ())
            self.assertTrue(invocation.kwargs["start_new_session"])
            self.assertEqual(invocation.kwargs["env"]["CODEX_HOME"], str(reviewer.home / ".codex"))
            self.assertNotIn("GH_TOKEN", invocation.kwargs["env"])
            self.assertNotIn("--sandbox", invocation.args[0])
            for feature in {"apps", "plugins", "remote_plugin", "computer_use", "browser_use",
                            "browser_use_external", "in_app_browser", "image_generation", "view_image",
                            "multi_agent", "multi_agent_v2", "goals"}:
                self.assertIn(("--disable", feature), zip(invocation.args[0], invocation.args[0][1:]))
            self.assertIn("tools.experimental_request_user_input.enabled=false", invocation.args[0])
            self.assertIn('model_reasoning_effort="xhigh"', invocation.args[0])
            self.assertIn(b"sces-root-v1 FILECOUNT BATCHCOUNT HEXDIGEST", invocation.args[1])
            self.assertIn(f"model_catalog_json={json.dumps(str(catalog))}", invocation.args[0])
            self.assertIn('default_permissions="review-inputs"', invocation.args[0])
            profile, = [arg for arg in invocation.args[0] if arg.startswith("permissions.review-inputs=")]
            permissions = tomllib.loads(profile)["permissions"]["review-inputs"]
            self.assertEqual(permissions, {
                "network": {"enabled": False},
                "filesystem": {":minimal": "read", str(root / "inputs"): "read", str(root / "codex"): "read"},
            })

    def test_reviewer_output_caps_both_streams_while_the_process_is_running(self):
        command = lambda stream: [sys.executable, "-c", "import sys,time; "
                                  f"sys.{stream}.buffer.write(b'x' * 65536); sys.{stream}.flush(); time.sleep(30)"]
        with (TemporaryDirectory() as directory, patch("tools.review_gate.MAX_TRACE_BYTES", 2048),
              patch("tools.review_gate.MAX_REVIEW_STDERR_BYTES", 1024), patch("tools.review_gate.REVIEW_TIMEOUT", 5)):
            for stream, message, maximum in (("stdout", "trace", 2048), ("stderr", "stderr", 1024)):
                output, errors = BytesIO(), BytesIO()
                with self.subTest(stream=stream), self.assertRaisesRegex(DataError, f"{message} exceeds .* capture limit"):
                    capture_reviewer_streams(command(stream), b"prompt", output, errors, cwd=directory, env=os.environ)
                limited, other = (output, errors) if stream == "stdout" else (errors, output)
                self.assertEqual(len(limited.getvalue()), maximum)
                other_limit = 1024 if stream == "stdout" else 2048
                self.assertLessEqual(len(other.getvalue()), other_limit)

    def test_reviewer_output_keeps_complete_streams_and_preserves_timeout(self):
        with TemporaryDirectory() as directory:
            command = [sys.executable, "-c", "import sys; "
                       "sys.stdout.buffer.write(sys.stdin.buffer.read()); sys.stderr.buffer.write(b'notice')"]
            output, errors = BytesIO(), BytesIO()
            self.assertEqual(capture_reviewer_streams(command, b"exact prompt", output, errors,
                                                      cwd=directory, env=os.environ), 0)
            self.assertEqual(output.getvalue(), b"exact prompt")
            self.assertEqual(errors.getvalue(), b"notice")
            with patch("tools.review_gate.REVIEW_TIMEOUT", 0.2), self.assertRaises(subprocess.TimeoutExpired):
                capture_reviewer_streams([sys.executable, "-c", "import time; time.sleep(30)"], b"", BytesIO(),
                                         BytesIO(), cwd=directory, env=os.environ)

    def test_protected_rehearsal_records_a_review_without_reading_a_token_or_writing_a_check(self):
        self._exercise_protected_rehearsal(stream=False)

    def test_streamed_rehearsal_verifies_proof_before_closing_private_capture(self):
        self._exercise_protected_rehearsal(stream=True)

    def test_streamed_queue_rehearsal_binds_group_and_rechecks_ci_without_app(self):
        self._exercise_protected_rehearsal(stream=True, queue=True)

    def test_streamed_queue_rehearsal_discards_changed_commit_ci_or_pull(self):
        for change in ("commit", "workflow", "pull"):
            with self.subTest(change=change):
                self._exercise_protected_rehearsal(stream=True, queue=True, moved=change)

    def test_streamed_queue_cli_rejects_issuer_or_missing_rehearsal_before_config_load(self):
        base = ["review", "1", "--stream-selection", QUEUE["merge"], "--queue-run"]
        with patch("tools.review_gate.load_issuer") as load, patch("sys.stderr"):
            for extra in (["321", "--issuer-config", "issuer.json"], ["321"],
                          ["0", "--rehearsal-config", "fixture.json"],
                          ["321", "--rehearsal-config", "fixture.json", "--revoke-only"]):
                with self.subTest(extra=extra), self.assertRaises(SystemExit) as error:
                    main(base + extra)
                self.assertEqual(error.exception.code, 2)
            load.assert_not_called()

    def test_streamed_capture_rejects_issuance_queue_inspection_and_unprotected_review(self):
        with TemporaryDirectory() as directory:
            for changes in ({"app_id": 123}, {"queue_admission": True}, {"queue_run": 10},
                            {"mode": "review"}, {"revoke_only": True}, {"stream_selection": "short"}):
                args = SimpleNamespace(state_dir=Path(directory), app_id=None, mode="inspect",
                                       reviewer=None, stream_selection=SNAPSHOT.merge)
                vars(args).update(changes)
                github = Mock()
                with self.subTest(changes=changes), self.assertRaises(DataError):
                    run(args, github)
                self.assertFalse(github.mock_calls)
            self.assertFalse(list(Path(directory).iterdir()))

    def test_streamed_rehearsal_discards_changed_git_trees_and_late_pull_changes(self):
        for queue in (False, True):
            for change in ("tree", "late_pull", *(() if queue else ("head_tree",))):
                with self.subTest(queue=queue, change=change):
                    self._exercise_protected_rehearsal(stream=True, queue=queue, moved=change)

    def test_streamed_rehearsal_checks_capacity_before_writing_reviewer_files(self):
        from tools.review_payload import CapturedFile

        def insufficient(directory, payloads):
            self.assertEqual(list(directory.iterdir()), [])
            files = list(payloads)
            self.assertEqual(sum(isinstance(v, CapturedFile) for v in files), 2)
            self.assertTrue(any(isinstance(v, bytes) and b"sces_review_files" in v for v in files))
            raise DataError("insufficient staging space")

        for queue in (False, True):
            with patch("tools.review_gate.check_staging_capacity", side_effect=insufficient) as check:
                self._exercise_protected_rehearsal(stream=True, queue=queue, mismatch="capacity")
                check.assert_called_once()

    def test_streamed_rehearsal_rejects_mismatched_receipt_before_launch(self):
        for queue in (False, True):
            for field in ("snapshot", "base", "candidate", "digest", "size", "selection", "missing_due",
                          "false_count", "inactive", "unselected_deadline"):
                with self.subTest(queue=queue, field=field):
                    self._exercise_protected_rehearsal(stream=True, queue=queue, mismatch=field)
        self._exercise_protected_rehearsal(stream=True, mismatch="queue")

    def test_bounded_trial_requires_isolated_branch_context_and_phase(self):
        from tools.review_gate import _require_stream_trial
        branch = "codex-gate-trial"
        policy = replace(commissioning_policy(REPOSITORY, branch, "trial"), stream_trial=True)
        with self.assertRaisesRegex(DataError, "isolated trial"):
            _require_stream_trial(policy)
        with (patch("tools.review_gate.BASE_REF", branch), patch("tools.review_snapshot.BASE_REF", branch),
              patch("tools.review_queue.BASE_REF", branch)):
            with self.assertRaisesRegex(DataError, "isolated trial"):
                _require_stream_trial(policy)
            with patch("tools.review_gate.CHECK_NAME", CHECK_NAME + " trial"):
                _require_stream_trial(policy)
                with self.assertRaisesRegex(DataError, "isolated trial"):
                    _require_stream_trial(replace(ADDITIVE, stream_trial=True))

    def test_queue_rejects_late_head_status_after_recapturing_the_candidate(self):
        self._exercise_protected_rehearsal(stream=True, queue=True, trial="late_head_status")

    def test_bounded_trial_exercises_both_phases_without_real_credentials(self):
        for case in ("retire", "different_tree", "late_failure", "missing", "stale", "reuse", "replaced",
                     "tree_drift", "diff_drift", "paths_drift", "selection_drift", "history_drift", "ci_drift", "controls_drift",
                     "new_failure", "pending", "policy_change", "evidence_change", "expired", "corrupt"):
            self._exercise_protected_rehearsal(stream=True, queue=True, trial=case)
        for queue in (False, True):
            for case in ("valid", "proposal", "missing_pin", "foreign_policy", "collision", "classic", "late_ci"):
                with self.subTest(queue=queue, case=case):
                    self._exercise_protected_rehearsal(stream=True, queue=queue, trial=case)

    def test_history_trial_binds_the_mode_and_requires_frozen_proof(self):
        for queue in (False, True):
            for case in ("expanded", "legacy_limit", "bad_archive", "missing_proof", "wrong_nonce"):
                with self.subTest(queue=queue, case=case):
                    self._exercise_protected_rehearsal(stream=True, queue=queue, trial=case)
        for case in ("mode_drift", "reverse_drift", "no_history_drift", "digest_drift"):
            with self.subTest(case=case):
                self._exercise_protected_rehearsal(stream=True, queue=True, trial=case)

    def test_streamed_inspect_cli_requires_history_without_issuer_config(self):
        self._exercise_protected_rehearsal(stream=True, trial="inspect_history")

    def _check_history_inspection(self, root, target, history, stdout):
        from tools.records import encode
        digest = sha256(history).hexdigest()
        options = ["inspect", "1", "--stream-selection", target, "--state-dir", str(root)]
        archive = root / (SNAPSHOT.head + ".zip")
        receipt = dict(repository=REPOSITORY, base=SNAPSHOT.base, head=SNAPSHOT.head,
                       bytes=len(history), sha256=digest)
        (root / (SNAPSHOT.head + ".json")).write_bytes(encode(receipt))
        from contextlib import ExitStack
        with ExitStack() as storage:
            storage.enter_context(patch("tools.review_gate.PROTECTED_HISTORY_ROOT", root))
            storage.enter_context(patch("tools.review_gate.protected_path"))
            storage.enter_context(patch("tools.review_gate.MAX_HISTORY_BYTES", 8))
            storage.enter_context(patch("tools.review_gate._MAX_INSPECTION_HISTORY_BYTES", len(history)))
            storage.enter_context(patch("tools.review_payload._BLOCK", 7))
            for content in (None, history[::-1]):
                if content is not None:
                    archive.write_bytes(content)
                with patch("sys.stderr"), self.assertRaises(SystemExit) as failure:
                    main(options)
                self.assertEqual(failure.exception.code, 1)
            archive.write_bytes(history)
            self.assertEqual(main(options), 0)
            binding = json.loads(stdout.getvalue())["binding"]
            self.assertEqual(binding["review_history_sha256"], digest)
            self.assertEqual(binding["review_history"], receipt)

    def test_production_build_and_retirement(self):
        from tools.review_gate import production_build, production_identity, _PRODUCTION_CAPTURE
        from tools.records import encode
        import time

        with TemporaryDirectory() as directory, patch("tools.review_gate.protected_path"), (
                patch("tools.review_gate.trusted_executable")):
            state = Path(directory)
            args = SimpleNamespace(state_dir=state, app_id=5893334, reviewer=Reviewer(4001, 4002, state),
                                   codex=state / "fixture", model="fixture")
            args.codex.write_bytes(b"test")
            build = sha256(encode(production_build(args))).hexdigest()
            review = encode(dict(decision="approve", build_sha256=build, repository=REPOSITORY,
                                 capture=_PRODUCTION_CAPTURE, execution=EXECUTION))
            digest = sha256(review).hexdigest()
            evidence = state / f"review-{digest}.json"
            evidence.write_bytes(review)
            receipt = dict(schema="license-index-production-stream-v1", active=True, private=True,
                           installation=185134053, app=args.app_id, ruleset=27875276, build_sha256=build,
                           repositories=["software-commons/language-index", REPOSITORY],
                           independent_review_sha256=digest, activation_id="a" * 64, confirmed_at=int(time.time()))
            (state / "production-stream.json").write_bytes(encode(receipt))
            self.assertEqual(production_identity(args), sha256(encode(receipt)).hexdigest())
            args.model = "different"
            with self.assertRaisesRegex(DataError, "unreviewed"):
                production_identity(args)
            args.model = "fixture"
            evidence.write_bytes(review + b" ")
            with self.assertRaisesRegex(DataError, "changed independent"):
                production_identity(args)
            evidence.write_bytes(review)
            (state / ("retired-" + receipt["activation_id"])).touch()
            with self.assertRaisesRegex(DataError, "retired"):
                production_identity(args)

    def test_deployment_receipt_rejects_stale_scope_and_suspension(self):
        from tools.review_gate import production_identity
        with TemporaryDirectory() as directory, patch("tools.review_gate.protected_path"):
            state = Path(directory)
            args = SimpleNamespace(state_dir=state, app_id=5893334)
            receipt = dict(schema="license-index-production-stream-v1", active=True, private=True,
                           installation=185134053, app=args.app_id, ruleset=27875276,
                           repositories=["software-commons/language-index", REPOSITORY],
                           independent_review_sha256="c" * 64, activation_id="a" * 64, confirmed_at=0)
            path = state / "production-stream.json"
            path.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(DataError, "stale installation"):
                production_identity(args)
            path.write_text(json.dumps(dict(receipt, private=False)))
            with self.assertRaisesRegex(DataError, "private installation"):
                production_identity(args)
            (state / "issuance-suspended").touch()
            with self.assertRaisesRegex(DataError, "suspended"):
                production_identity(args)

    def test_production_stream(self):
        for queue in (False, True):
            for case in ("expanded", "withdrawn", "expired_during_review", "bad_archive", "missing_proof", "wrong_nonce",
                         "foreign_policy", "proposal",
                         "unauthorized", "pending_before", "pending_after"):
                with self.subTest(queue=queue, case=case):
                    self._exercise_protected_rehearsal(stream=True, queue=queue, trial=case, production=True)
        for case in ("stale", "tree_drift", "digest_drift", "selection_drift", "controls_drift", "ci_drift", "index_drift"):
            with self.subTest(case=case):
                self._exercise_protected_rehearsal(stream=True, queue=True, trial=case, production=True)

    @unittest.skipUnless(os.name == "posix", "protected issuer lock requires POSIX")
    def test_serialized_production_writes(self):
        for queue in (False, True):
            for case in ("success", "lost_post", "lost_patch", "late_post", "late_patch", "receipt",
                         "suspend", "contention", "index", "current_pending", "current_success", "current_unknown",
                         "index_sync", "receipt_sync", "response_sync", "suspend_patch", "suspend_post",
                         "suspend_finish", "denied_after_retire", "suspend_before_patch", "second_sync",
                         "terminal_failure", "head_pending", "head_unknown", "head_malformed",
                         "head_terminal", "head_late", "head_completion", "expiry_pending", "expiry_patch",
                         "during_create_ci", "during_complete_ci", "during_create_base", "during_complete_base",
                         "during_create_group", "during_complete_group"):
                if case.endswith("_group") and not queue:
                    continue
                if case.startswith("head_") and not queue:
                    continue
                if queue and case in ("index", "index_sync"):
                    continue
                with self.subTest(queue=queue, case=case):
                    self._exercise_protected_rehearsal(stream=True, queue=queue, trial="expanded",
                                                       production=True, fault=case)

    def _exercise_protected_rehearsal(self, *, stream, queue=False, moved=False, mismatch=None, trial=None,
                                      production=False, fault=None):
        from contextlib import contextmanager
        from tools.records import encode
        from tools.review_payload import CapturedFile

        with TemporaryDirectory() as directory:
            # Use the real state path for both the writer and fault injection.
            root = Path(directory).resolve(strict=True)
            reviewer = Reviewer(4001, 4002, root / "reviewer-home")
            config = root / "rehearsal.json"
            github = Mock()
            github.get_pull.return_value = SNAPSHOT
            github.get_admission_head.return_value = ADMISSION
            stdout = BytesIO()
            stdin = Mock()
            expanded = production or trial in ("expanded", "bad_archive", "missing_proof", "wrong_nonce", "mode_drift",
                                 "no_history_drift", "digest_drift")
            history = b"exact synthetic history" if (
                expanded and trial != "no_history_drift" or
                trial in ("legacy_limit", "reverse_drift", "inspect_history")) else None
            diff = PATCH.replace(b"tools/index.py", b"registry/coverage/snapshots/example.json") if history and not production else PATCH
            mode = "bounded-stream-history-v1" if expanded else "bounded-stream-v1"
            key = "production_capture" if production else "trial_capture"
            if production:
                mode = "bounded-production-history-v1"
            policy_files = {"policy-00001.data": b"fixture protected policy"}
            policy_sources = {"policy-00001.data": {"path": "policy.md"}}
            policy_manifest = json.dumps({"files": policy_sources}).encode()
            policy_digest = sha256(policy_manifest).hexdigest()

            opened = []
            evidence = {"sces-00001.data": b"bound record"}
            observed = dict(QUEUE, observed_run_id=321)
            if trial and not production:
                observed["queue_ref"] = QUEUE["queue_ref"].replace("/main/", "/codex-gate-trial/")
            target = observed["merge"] if queue else SNAPSHOT.merge
            withdrawn = trial == "withdrawn" or mismatch == "unselected_deadline"
            path = "base:sces/publication.json" if withdrawn else "sces/publication.json"
            hashes = {path: sha256(evidence["sces-00001.data"]).hexdigest()}
            evidence_digest = sha256(encode(hashes)).hexdigest()

            @contextmanager
            def mapped(api, snapshot, checkout, pin, observation=None):
                self.assertIs(api, github)
                self.assertEqual(snapshot, SNAPSHOT)
                self.assertEqual(pin, target)
                self.assertEqual(observation, observed if queue else None)
                raw = evidence["sces-00001.data"]
                receipt = {"tree": "e" * 40, "protected_paths": ["tools/sample.py"], "authoritative": False,
                           "handoff": {"files": 1, "bytes": len(raw), "sces_evidence_sha256": evidence_digest}}
                receipt.update(snapshot=asdict(replace(snapshot, merge=target)), base=snapshot.base, candidate=target,
                               streams={"patch": {"bytes": len(diff), "sha256": sha256(diff).hexdigest()}})
                if queue:
                    receipt.update(pull=asdict(snapshot), queue=observed)
                from tools.qualification import POLICY_DIGEST
                receipt["selection"] = {"release": "sample", "selected": 1, "revalidation_due": "2099-01-01T00:00:00Z",
                                        "proposed_parts": trial == "proposal",
                                        "policy_sha256": "0" * 64 if trial == "foreign_policy" else POLICY_DIGEST}
                if trial == "withdrawn":
                    receipt["selection"].update(release=None, selected=0)
                    del receipt["selection"]["revalidation_due"]
                if mismatch in ("size", "digest"):
                    receipt["streams"]["patch"]["bytes" if mismatch == "size" else "sha256"] = 0
                elif mismatch == "missing_due":
                    del receipt["selection"]["revalidation_due"]
                elif mismatch == "false_count":
                    receipt["selection"]["selected"] = True
                elif mismatch in ("inactive", "unselected_deadline"):
                    receipt["selection"].update(release=None, selected=0)
                elif mismatch and mismatch != "capacity":
                    receipt[mismatch] = None
                opened.append(True)
                try:
                    yield (receipt, {path: CapturedFile(b"private" + raw, 7, len(raw), hashes[path])},
                           CapturedFile(diff, 0, len(diff), sha256(diff).hexdigest()))
                finally:
                    opened.pop()

            def fake_launch(_codex, _model, input_dir, _schema, _audit, *, reviewer):
                self.assertEqual(reviewer.uid, 4001)
                self.assertEqual((input_dir / "review.diff").read_bytes(), diff)
                review_input = json.loads((input_dir / "review-input.json").read_bytes())
                token = review_input["inspection_token"]
                self.assertEqual(review_input["review_policy"], policy_sources)
                self.assertEqual(review_input["review_policy_sha256"], policy_digest)
                raw = (input_dir / "policy-00001.data").read_bytes()
                self.assertEqual(raw, policy_files["policy-00001.data"])
                line = f"policy-00001.data {sha256(token.encode() + raw).hexdigest()}\n"
                proof = f"policy-proof 0 {sha256(line.encode()).hexdigest()}"
                verdict = {"review_policy_sha256": policy_digest, "merge_sha": target}
                if queue:
                    self.assertEqual(review_input["merge"], target)
                    self.assertEqual(review_input["test_merge"], SNAPSHOT.merge)
                    self.assertEqual(review_input["queue_ci"], observed)
                if stream:
                    self.assertTrue(opened)
                    self.assertEqual(review_input["sces_review_files"], {"sces-00001.data": path})
                    self.assertEqual((input_dir / "sces-00001.data").read_bytes(), evidence["sces-00001.data"])
                    self.assertEqual((input_dir / "capture.json").exists(), production)
                    if production:
                        from tools.review_gate import evidence_proofs
                        for name, field, label in (("qualification.json", "production_qualification_sha256",
                                                    "qualification-proof"),
                                                   ("operation.json", "operation_sha256", "operation-proof")):
                            payload = (input_dir / name).read_bytes()
                            verdict[field] = sha256(payload).hexdigest()
                            proof += "\n" + next(evidence_proofs(token, {name: payload}, label=label))
                        documents = {key: (input_dir / key).read_bytes()
                                     for key in ("admission-ci.json", "capture.json", "trial-controls.json")}
                        proof += "\n" + next(evidence_proofs(token, documents, label="live-proof"))
                    verdict["sces_evidence_sha256"] = evidence_digest
                if history:
                    self.assertEqual((input_dir / "review-history.zip").read_bytes(), history)
                    verdict["review_history_sha256"] = sha256(history).hexdigest()
                    if trial != "missing_proof":
                        nonce = b"stale" if trial == "wrong_nonce" else token.encode()
                        line = f"review-history.zip {sha256(nonce + history).hexdigest()}\n"
                        proof += f"\nhistory-proof 0 {sha256(line.encode()).hexdigest()}"
                events = make_trace(token, verdict=verdict, evidence=evidence if stream else None,
                                    diff=diff).splitlines()
                events.insert(-2, json.dumps({"type": "item.completed", "item": {
                    "type": "command_execution", "status": "completed", "exit_code": 0,
                    "command": "read policy listed in review-input.json", "aggregated_output": proof,
                }}).encode())
                return b"\n".join(events) + b"\n"

            with (patch("tools.review_gate.load_issuer",
                        return_value=(root, root / "codex", "fixture", None, reviewer, None, None, None)) as load,
                  patch("tools.preflight_review_pull.open_pull_capture", side_effect=mapped) as pull_capture,
                  patch("tools.preflight_review_pull.open_queue_capture", side_effect=mapped) as queue_capture,
                  patch("tools.review_gate.capture_queue_observation", return_value=observed) as observe,
                  patch("tools.review_gate.GitHub", return_value=github),
                  patch("tools.review_gate.capture_diff", return_value=("e" * 40, diff)) as capture,
                  patch("tools.review_gate.linear_head_tree", return_value="1" * 40) as initial_head,
                  patch("tools.review_gate.capture_admission_head", return_value="1" * 40) as final_head,
                  patch("tools.review_gate.capture_candidate_tree", return_value="e" * 40) as fresh,
                  patch("tools.review_gate.load_review_policy",
                        return_value=(policy_manifest, policy_sources, policy_files)),
                  patch("tools.review_gate.protected_staging", return_value=root),
                  patch("tools.review_gate.share_reviewer_inputs") as share,
                  patch("tools.review_gate.launch_review", side_effect=fake_launch) as launch,
                  patch("tools.review_gate.create_check") as issuer,
                  patch("tools.review_gate.sys.stdout", SimpleNamespace(buffer=stdout)),
                  patch("tools.review_gate.sys.stdin", stdin)):
                if trial == "inspect_history":
                    self._check_history_inspection(root, target, history, stdout)
                    issuer.assert_not_called()
                    launch.assert_not_called()
                    return
                if trial:
                    branch = "codex-gate-trial"
                    policy = replace(commissioning_policy(REPOSITORY, branch, "trial"), stream_trial=True,
                                     stream_history=expanded)
                    app = 5893334 if production else 123
                    check = CHECK_NAME if production else CHECK_NAME + " trial"
                    controls = {"installation": {"installation_id": 185134053}} if production else {"id": 1}
                    if production:
                        branch = "main"
                        policy = replace(commissioning_policy(REPOSITORY, branch, "final", 27875276),
                                         stream_production=True, stream_history=True)
                    github.get_queue_pull.return_value = QUEUE_PULL
                    args = SimpleNamespace(mode="review", pull=1, app_id=app, state_dir=root,
                                           queue_admission=not queue, queue_run=321 if queue else None,
                                           reviewer=reviewer, review_policy_required=True, model="fixture",
                                           expected_merge=None if trial == "missing_pin" else target,
                                           expected_head=None if queue or trial == "missing_pin" else SNAPSHOT.head,
                                           codex=root / "codex", commissioning_policy=policy)
                    def scoped(value):
                        return SimpleNamespace(value=value, scope={
                            "app": 5893334, "installation": 185134053, "repositories": [1468281504],
                            "permissions": {"checks": "write", "metadata": "read"}}) if production else value
                    credential = Mock(return_value=scoped("fixture"))
                    issuer.return_value = {"id": 17}
                    from contextlib import ExitStack
                    with ExitStack() as stack:
                        if production:
                            stack.enter_context(patch("tools.review_gate.production_identity", return_value="a" * 64))
                            stack.enter_context(patch("tools.review_gate._qualification_bytes", return_value=b"{}"))
                            stack.enter_context(patch("tools.review_gate._operation_target", return_value={"test": True}))
                            stack.enter_context(patch("tools.review_gate._qualified_candidate"))
                            def confirm(request):
                                if fault and fault.startswith("during_" + request["step"] + "_"):
                                    if fault.endswith("_ci"):
                                        ci.return_value = {"attempt": 2}
                                    elif fault.endswith("_group"):
                                        observe.return_value = dict(observed, observed_run_id=100099)
                                    else:
                                        github.get_pull.return_value = replace(SNAPSHOT, base="9" * 40)
                                return {
                                "request": request, "app": 5893334, "installation": 185134053, "private": True,
                                "active": True, "repositories": [1468265981, 1468281504],
                                "permissions": {"checks": "write", "metadata": "read", "statuses": "write"},
                                "observed": request["issued"]}
                            args.confirm_operation = confirm
                        if production and trial != "unauthorized":
                            args.authorized_control_merge = target
                            args.authorization_paths = SimpleNamespace(record=root / "record", grant_state=root / "grant")
                            stack.enter_context(patch("tools.review_gate.validate_control_authorization", return_value={}))
                        stack.enter_context(patch("tools.review_commission.trial_controls", return_value=controls))
                        if history:
                            stack.enter_context(patch("tools.review_gate.PROTECTED_HISTORY_ROOT", root))
                            if trial != "reverse_drift":
                                stack.enter_context(patch("tools.review_gate.MAX_HISTORY_BYTES", 8))
                            receipt = dict(repository=REPOSITORY, base=SNAPSHOT.base, head=SNAPSHOT.head,
                                           bytes=len(history), sha256=sha256(history).hexdigest())
                            (root / (SNAPSHOT.head + ".json")).write_bytes(encode(receipt))
                            (root / (SNAPSHOT.head + ".zip")).write_bytes(
                                history[::-1] if trial == "bad_archive" else history)
                        head_ci = {"attempt": 1}
                        if trial == "late_head_status":
                            jobs = {name: {"check_run_id": n} for n, name in enumerate(CI_CONTEXTS, 1)}
                            head_ci["workflows"] = {"fixture": {"jobs": jobs}}
                        else:
                            stack.enter_context(patch("tools.review_commission.require_current_jobs"))
                        stack.enter_context(patch("tools.review_commission.require_trial_ci"))
                        ci = stack.enter_context(patch("tools.review_gate.capture_admission_observation",
                                                       return_value=head_ci))
                        if trial == "late_ci":
                            ci.side_effect = lambda *a, **kw: {"attempt": 2 if launch.called else 1}
                        for module in ("review_gate", "review_snapshot", "review_queue"):
                            stack.enter_context(patch(f"tools.{module}.BASE_REF", branch))
                        stack.enter_context(patch("tools.review_gate.CHECK_NAME", check))
                        rules = stack.enter_context(patch("tools.review_gate.require_queue_rules",
                                                          return_value=policy.approval))
                        retire = trial in ("retire", "different_tree")
                        previous = [{"id": 25}] if retire else []
                        from datetime import datetime, timezone
                        from tools.qualification import POLICY_DIGEST
                        from tools.review_gate import _save_trial_admission
                        if trial == "expired_during_review" or fault in ("expiry_pending", "expiry_patch"):
                            class Clock(datetime):
                                @classmethod
                                def now(cls, tz):
                                    late = ((trial == "expired_during_review" and launch.called)
                                            or (fault == "expiry_pending" and remote)
                                            or (fault == "expiry_patch" and list(root.glob("*/*-2-request.json"))))
                                    return datetime(2100 if late else 2098, 1, 1, tzinfo=tz)

                            stack.enter_context(patch("tools.review_evidence.datetime", Clock))
                        if os.name != "posix":
                            stack.enter_context(patch("tools.review_gate._sync_directory"))
                        if os.name == "nt" and production:
                            # The real issuer is POSIX-only. Windows needs write access
                            # to flush a file handle, even after the writer closed it.
                            # Keep real fsync calls on the two synthetic audit files.
                            original_open = Path.open

                            def open_audit(path, mode="r", *args, **kwargs):
                                if (mode == "rb" and path.parent.parent == root
                                        and path.name in ("decision.json", "issued-check.json")):
                                    mode = "r+b"
                                return original_open(path, mode, *args, **kwargs)

                            stack.enter_context(patch.object(Path, "open", open_audit))
                        from tools.records import encode
                        prior = {"binding": {**asdict(SNAPSHOT), "base_ref": branch, "repository": REPOSITORY,
                                             "trial_controls_sha256": sha256(encode(
                                                 {"id": 2} if trial == "controls_drift" else controls)).hexdigest(),
                                             "admission_ci_sha256": sha256(encode({"attempt": 2} if trial == "ci_drift" else head_ci)).hexdigest(),
                                             "phase": "queue-admission", key: "bounded-stream-v1",
                                             "tree": ("a" if trial == "tree_drift" else "e") * 40,
                                             "protected_paths": [] if trial == "paths_drift" else ["tools/sample.py"],
                                             "diff_sha256": "a" * 64 if trial == "diff_drift" else sha256(diff).hexdigest(),
                                             "sces_evidence_sha256": ("a" * 64 if trial == "selection_drift"
                                                                      else evidence_digest),
                                             **({"review_history_sha256": "a" * 64} if trial == "history_drift" else {}),
                                             "review_policy_sha256": "old" if trial == "policy_change" else policy_digest,
                                             "evidence_policy_sha256": "old" if trial == "evidence_change" else POLICY_DIGEST,
                                             "commissioning": {"phase": policy.phase, "approval": asdict(policy.approval)}},
                                 "decision": "approve", "execution": EXECUTION if trial == "reuse" else "1" + EXECUTION[1:]}
                        if production:
                            prior["binding"]["deployment_sha256"] = "b" * 64 if trial == "controls_drift" else "a" * 64
                        if history:
                            prior["binding"]["review_history_sha256"] = (
                                "b" * 64 if trial == "digest_drift" else sha256(history).hexdigest())
                            if trial != "mode_drift":
                                prior["binding"][key] = (
                                    "bounded-stream-history-v1" if trial == "reverse_drift" else mode)
                        if trial == "valid" and queue:
                            prior["binding"]["sces_evidence"] = {"large": "a" * 65536}
                        if trial == "stale":
                            prior["binding"]["merge"] = "0" * 40
                        if production and queue:
                            from tools.review_gate import _admission_scope, _admission_commitment
                            approved = replace(SNAPSHOT, merge=prior["binding"]["merge"])
                            prior["admission_sha256"] = _admission_commitment(
                                _admission_scope(approved, prior["binding"]), prior["execution"])
                        live = {"id": 19, "name": check, "head_sha": SNAPSHOT.head,
                                "app": {"id": app}, "status": "completed", "conclusion": "success",
                                "external_id": sha256(encode(prior)).hexdigest()}
                        if queue and trial != "missing":
                            audit = root / EXECUTION
                            audit.mkdir()
                            (audit / "decision.json").write_bytes(encode(prior))
                            _save_trial_admission(audit, replace(SNAPSHOT, merge=prior["binding"]["merge"]),
                                                  prior, app, live["id"], live["external_id"])
                            if trial == "index_drift":
                                index = root / f"trial-admission-{live['external_id']}.json"
                                record = json.loads(index.read_bytes())
                                record["execution"] = "2" + record["execution"][1:]
                                index.write_bytes(encode(record))
                            if trial == "corrupt":
                                (audit / "decision.json").write_bytes(b"changed")
                        remote = []
                        def latest(path):
                            publication = target if queue else SNAPSHOT.head
                            if f"/commits/{publication}/" in path:
                                if "/status?" in path:
                                    rows = [{"context": live["name"]}] if trial == "classic" and launch.called else []
                                    return {"total_count": len(rows), "statuses": rows}
                                pending = dict(live, head_sha=publication, status="in_progress", conclusion=None)
                                if fault in ("current_pending", "current_success", "current_unknown"):
                                    if fault != "current_pending":
                                        pending.update(status="completed", conclusion=fault.split("_")[1])
                                    return {"total_count": 1, "check_runs": [pending]}
                                if fault == "terminal_failure" and not remote:
                                    return {"total_count": 1, "check_runs": [dict(pending, status="completed",
                                                                               conclusion="failure")]}
                                if production:
                                    return {"total_count": len(remote), "check_runs": list(remote)}
                                runs = [pending]
                                if trial == "collision" and launch.called:
                                    runs.append(dict(pending, id=21, app={"id": 456}))
                                return {"total_count": len(runs), "check_runs": runs}
                            if "/status?" in path:
                                if trial == "late_head_status" and launch.called and observe.call_count > 1:
                                    return {"total_count": 1, "statuses": [{"context": CI_CONTEXTS[0]}]}
                                return {"total_count": 0, "statuses": []}
                            current = dict(live, completed_at=datetime.now(timezone.utc).isoformat())
                            if trial == "new_failure" or (trial == "late_failure" and launch.called
                                                          and observe.call_count > 1):
                                current.update(id=20, conclusion="failure")
                            if trial == "pending":
                                current.update(id=20, status="in_progress", conclusion=None)
                            if trial == "expired":
                                current.update(completed_at="2020-01-01T00:00:00Z")
                            runs = [current]
                            if trial == "late_head_status":
                                runs.extend(dict(current, name=name, app={"id": ACTIONS_APP_ID}, id=job["check_run_id"])
                                            for name, job in jobs.items())
                            return {"total_count": len(runs), "check_runs": runs}
                        github._get_json.side_effect = latest
                        if not queue:
                            def issue(*args, **kwargs):
                                kwargs["prepare_admission"](17, sha256(encode(args[3])).hexdigest())
                                return {"id": 17}
                            issuer.side_effect = issue
                        stack.enter_context(patch("tools.review_gate.protected_path"))
                        def passing_history(client, snapshot, sha, app, *, include_pending=False):
                            if sha != SNAPSHOT.head or not queue:
                                if fault:
                                    rows = list(remote)
                                    if ((fault == "late_post" and list(root.glob("*/admission-1-request.json" if not queue
                                                                             else "*/queue-1-request.json")))
                                            or (fault == "late_patch" and rows)):
                                        rows.append(dict(live, id=33, status="queued", conclusion=None))
                                    return rows
                                if trial == "pending_before" or (trial == "pending_after" and launch.called):
                                    self.assertTrue(include_pending)
                                    return [{"id": 29, "status": "in_progress", "conclusion": None}]
                                return previous
                            if fault and fault.startswith("head_"):
                                self.assertTrue(include_pending)
                                fixture = CheckHistoryTests()
                                suite = dict(fixture.suite(1), app={"id": app})
                                rows = [dict(live, check_suite={"id": 1})]
                                extra = dict(rows[0], id=33, status="in_progress", conclusion=None)
                                if fault == "head_malformed":
                                    extra.update(external_id=None)
                                elif fault in ("head_unknown", "head_terminal"):
                                    extra.update(status="completed", conclusion="failure" if fault == "head_terminal"
                                                 else "unknown")
                                if ((fault != "head_late" or launch.called)
                                        and (fault != "head_completion" or remote)):
                                    rows.append(extra)
                                client = fixture.github([suite], {1: rows}, app)
                                return passing_checks(client, snapshot, sha, app, include_pending=include_pending)
                            return [dict(live, id=20)] if trial == "replaced" and launch.called else [live]
                        stack.enter_context(patch("tools.review_gate.passing_checks", side_effect=passing_history))
                        supersede = stack.enter_context(patch("tools.review_gate.supersede_checks"))
                        if fault:
                            from tools import review_gate as gate
                            root.chmod(0o700)
                            credential.return_value = scoped(LEGACY_TOKEN)
                            stack.enter_context(patch.object(gate, "create_check", create_check))
                            stack.enter_context(patch.object(gate, "token_is_target_only", return_value=True))
                            original_save = gate.save
                            directory_sync = gate._sync_directory
                            if fault == "denied_after_retire":
                                remote.append(dict(live, head_sha=target if queue else SNAPSHOT.head, external_id=None))
                                stack.enter_context(patch.object(gate, "supersede_checks", supersede_checks))
                                launch.side_effect = DataError("review unavailable after retirement")

                            def sync(path):
                                directory_sync(path)
                                if fault == "index_sync" and path == root and list(root.glob("trial-admission-*.json")):
                                    raise OSError(28, "index sync")
                                if fault == "response_sync" and list(path.glob("*-1-response.json")):
                                    raise OSError(28, "response sync")
                                if fault == "second_sync" and list(path.glob("*-2-response.json")):
                                    raise OSError(28, "completion sync")
                                if fault == "suspend_before_patch" and list(path.glob("*-2-request.json")):
                                    (root / "issuance-suspended").touch()
                                if fault == "receipt_sync" and (path / "issued-check.json").exists():
                                    raise OSError(28, "receipt sync")
                                if fault == "suspend_finish" and (path / "issued-check.json").exists():
                                    (root / "issuance-suspended").touch()
                                if fault == "suspend_post" and list(path.glob("*-1-request.json")):
                                    (root / "issuance-suspended").touch()

                            stack.enter_context(patch.object(gate, "_sync_directory", sync))

                            def failed_save(path, data):
                                if fault == "receipt" and path.name == "issued-check.json":
                                    raise OSError(28, "no space")
                                original_save(path, data)

                            def publish(token, body, *, check_id=None):
                                if fault == "denied_after_retire":
                                    self.assertEqual((check_id, body["conclusion"]), (19, "failure"))
                                    return dict(remote.pop(), conclusion="failure")
                                if check_id is None:
                                    remote.append(dict(body, id=17, app={"id": app}, conclusion=None))
                                    if fault == "lost_post":
                                        raise TimeoutError("lost creation response")
                                    if fault == "suspend":
                                        (root / "issuance-suspended").touch()
                                else:
                                    self.assertEqual(check_id, 17)
                                    remote[0].update(body)
                                    if fault == "suspend_patch":
                                        (root / "issuance-suspended").touch()
                                    if fault == "lost_patch":
                                        raise TimeoutError("lost completion response")
                                return dict(remote[0])

                            def dispatch(options, client, *, token_input):
                                if fault == "contention":
                                    with self.assertRaisesRegex(DataError, "another protected review"):
                                        gate.run_serialized(options, client, token_input)
                                return run(options, client, token_input=token_input, publisher=publish)

                            stack.enter_context(patch.object(gate, "run", dispatch))
                            stack.enter_context(patch.object(gate, "save", failed_save))
                            if fault == "index":
                                stack.enter_context(patch.object(gate, "_save_trial_admission", side_effect=OSError(28, "index")))
                        if trial == "different_tree":
                            fresh.return_value = "2" * 40
                        stack.enter_context(patch("tools.review_gate.capture_queue_target",
                                                  return_value=dict(QUEUE_TARGET, queue_ref=observed["queue_ref"])))
                        if trial == "late_head_status":
                            with self.assertRaisesRegex(SnapshotError, "Required head CI"):
                                run(args, github, token_input=credential)
                            launch.assert_called_once()
                            self.assertGreater(observe.call_count, 1)
                            issuer.assert_not_called()
                            return
                        if trial == "expired_during_review":
                            with self.assertRaisesRegex(DataError, "revalidation overdue"):
                                run(args, github, token_input=credential)
                            launch.assert_called_once()
                            issuer.assert_not_called()
                            self.assertEqual(len(list(root.glob("*/decision.json"))), int(queue))
                            return
                        if fault:
                            if fault in ("expiry_pending", "expiry_patch"):
                                with self.assertRaisesRegex(DataError, "revalidation overdue"):
                                    gate.run_serialized(args, github, credential)
                                self.assertEqual([row["status"] for row in remote], ["in_progress"])
                                self.assertIsNone(remote[0]["conclusion"])
                                self.assertTrue((root / "write-unresolved.json").exists())
                                self.assertFalse(list(root.glob("*/issued-check.json")))
                                return
                            if fault == "denied_after_retire":
                                with self.assertRaisesRegex(DataError, "prior production check requires separate reconciliation"):
                                    gate.run_serialized(args, github, credential)
                                self.assertEqual(len(remote), 1)
                                launch.assert_not_called()
                                credential.assert_not_called()
                                self.assertFalse(list(root.glob("*/revocation-result.json")))
                                self.assertFalse(list(root.glob("*/issued-check.json")))
                                return
                            if fault.startswith("during_"):
                                with self.assertRaisesRegex(DataError, "CI changed|pull request changed|CI evidence changed"):
                                    gate.run_serialized(args, github, credential)
                                self.assertEqual(len(remote), int("complete" in fault))
                                self.assertTrue(all(row["status"] == "in_progress" for row in remote))
                                self.assertTrue((root / "write-unresolved.json").exists())
                                return
                            if fault.startswith("current_"):
                                with self.assertRaisesRegex(DataError, "current review check"):
                                    gate.run_serialized(args, github, credential)
                                self.assertFalse(remote)
                                return
                            if fault.startswith("head_") and fault != "head_terminal":
                                with self.assertRaisesRegex(DataError, "exactly one live|operator reconciliation"):
                                    gate.run_serialized(args, github, credential)
                                self.assertEqual(len(remote), int(fault == "head_completion"))
                                self.assertTrue(all(row["status"] == "in_progress" for row in remote))
                                return
                            if fault in ("success", "contention", "terminal_failure", "head_terminal"):
                                result = gate.run_serialized(args, github, credential)
                                self.assertEqual(result["check_id"], 17)
                                self.assertEqual(remote[0]["conclusion"], "success")
                                gate._require_reconciled(root)
                            else:
                                error = DataError if fault.startswith("suspend") or fault in ("late_post", "late_patch") else OSError
                                with self.assertRaises(error):
                                    gate.run_serialized(args, github, credential)
                                self.assertTrue((root / "write-unresolved.json").exists())
                                self.assertEqual(len(remote), int(fault not in ("late_post", "suspend_post")))
                                if remote:
                                    self.assertEqual(remote[0]["conclusion"],
                                                     "success" if fault in ("lost_patch", "receipt", "receipt_sync",
                                                                            "suspend_patch", "suspend_finish",
                                                                            "second_sync") else None)
                                with self.assertRaisesRegex(DataError, "reconciliation|suspended"):
                                    gate.run_serialized(args, github, credential)
                                launch.assert_called_once()
                            return
                        if trial == "unauthorized":
                            with self.assertRaisesRegex(DataError, "separate authorization"):
                                run(args, github, token_input=credential)
                            launch.assert_not_called()
                            issuer.assert_not_called()
                            return
                        if trial == "late_ci":
                            with self.assertRaisesRegex(DataError, "CI changed during review"):
                                run(args, github, token_input=credential)
                            launch.assert_called_once()
                            issuer.assert_not_called()
                            return
                        if trial in ("late_failure", "index_drift", "missing", "stale", "reuse", "replaced", "new_failure", "pending",
                                     "tree_drift", "diff_drift", "paths_drift", "selection_drift", "history_drift", "ci_drift", "controls_drift",
                                     "policy_change", "evidence_change", "expired", "corrupt"):
                            with self.assertRaisesRegex(DataError, "admission"):
                                run(args, github, token_input=credential)
                            self.assertEqual(launch.called, trial in ("late_failure", "reuse", "replaced"))
                            issuer.assert_not_called()
                            return
                        if trial in ("collision", "classic"):
                            with self.assertRaisesRegex(DataError, "conflicting trial publication"):
                                run(args, github, token_input=credential)
                            launch.assert_called_once()
                            issuer.assert_not_called()
                            return
                        if trial in ("pending_before", "pending_after"):
                            with self.assertRaisesRegex(DataError, "unresolved"):
                                run(args, github, token_input=credential)
                            self.assertEqual(launch.called, trial == "pending_after")
                            issuer.assert_not_called()
                            supersede.assert_not_called()
                            return
                        errors = {"legacy_limit": "archive size", "bad_archive": "differs from its receipt",
                                  "missing_proof": "exact protected history inspection", "mode_drift": "admission",
                                  "wrong_nonce": "exact protected history inspection",
                                  "reverse_drift": "admission", "no_history_drift": "admission",
                                  "digest_drift": "admission"}
                        if trial in errors:
                            with self.assertRaisesRegex(DataError, errors[trial]):
                                run(args, github, token_input=credential)
                            self.assertEqual(launch.called, trial in ("missing_proof", "wrong_nonce"))
                            issuer.assert_not_called()
                            return
                        if trial not in ("valid", "retire", "expanded", "withdrawn"):
                            with self.assertRaisesRegex(DataError, "streamed trial"):
                                run(args, github, token_input=credential)
                            if retire:
                                supersede.assert_called_once()
                                credential.assert_called_once()
                            else:
                                credential.assert_not_called()
                            launch.assert_not_called()
                            issuer.assert_not_called()
                            self.assertFalse(opened)
                            return
                        result = run(args, github, token_input=credential)
                        if queue:
                            self.assertEqual(result["binding"]["trial_admission"]["check_id"], live["id"])
                        else:
                            self.assertTrue((root / f"trial-admission-{result['decision_sha256']}.json").exists())
                        self.assertEqual(result["binding"]["protected_paths"], ["tools/sample.py"])
                        self.assertEqual(result["binding"]["protected_control_authorization"],
                                         {"required": production, "authorized_merge": target if production else None})
                        self.assertEqual(result["binding"][key], mode)
                        self.assertEqual(result["binding"]["merge"], target)
                        self.assertEqual(result["binding"]["phase"], "queue-merge" if queue else "queue-admission")
                        self.assertEqual(rules.call_count, 2)
                        self.assertEqual(issuer.call_args.kwargs["admission"], not queue)
                        self.assertEqual(issuer.call_args.args[0].merge, target)
                        self.assertFalse(opened)
                        credential.assert_called_once()
                        launch.assert_called_once()
                        capture.assert_not_called()
                        if retire:
                            supersede.assert_called_once()
                            self.assertEqual(fresh.call_count, 2)
                            self.assertNotEqual(fresh.call_args_list[0].args[1], queue_capture.call_args.args[2])
                        else:
                            fresh.assert_called_once()
                        return
                options = ["--stream-selection", target] if stream else ["--queue-admission"]
                if queue:
                    options.extend(["--queue-run", "321"])
                if mismatch:
                    with self.assertRaises(SystemExit) as error, patch("sys.stderr") as stderr:
                        main(["review", "1", "--rehearsal-config", str(config), *options])
                    self.assertEqual(error.exception.code, 1)
                    expected = "insufficient staging space" if mismatch == "capacity" else "streamed"
                    self.assertIn(expected, "".join(c.args[0] for c in stderr.write.call_args_list))
                    launch.assert_not_called()
                    issuer.assert_not_called()
                    stdin.readline.assert_not_called()
                    self.assertFalse(opened)
                    self.assertEqual(len(list(root.rglob("capture.json"))), int(mismatch == "capacity"))
                    self.assertFalse(list(root.rglob("decision.json")))
                    return
                if moved in ("tree", "head_tree", "late_pull"):
                    if moved == "late_pull":
                        github.get_pull.side_effect = [SNAPSHOT] * (3 if queue else 2) + [
                            replace(SNAPSHOT, head="9" * 40)]
                    else:
                        (fresh if moved == "tree" else final_head).return_value = "f" * 40
                    with self.assertRaises(SystemExit) as error, patch("sys.stderr") as stderr:
                        main(["review", "1", "--rehearsal-config", str(config), *options])
                    self.assertEqual(error.exception.code, 1)
                    message = "during final Git capture" if moved == "late_pull" else "before saving rehearsal"
                    self.assertIn(message, "".join(c.args[0] for c in stderr.write.call_args_list))
                    launch.assert_called_once()
                    issuer.assert_not_called()
                    stdin.readline.assert_not_called()
                    self.assertFalse(opened)
                    self.assertFalse(list(root.rglob("decision.json")))
                    return
                if moved:
                    final = dict(observed)
                    if moved == "commit":
                        final["merge"] = "f" * 40
                    elif moved == "workflow":
                        final["workflows"] = {DOMAIN: dict(observed["workflows"][DOMAIN], id=322)}
                    else:
                        github.get_pull.side_effect = [SNAPSHOT, SNAPSHOT, replace(SNAPSHOT, merge="f" * 40)]
                    observe.side_effect = [observed, final]
                    with self.assertRaises(SystemExit) as error, patch("sys.stderr") as stderr:
                        main(["review", "1", "--rehearsal-config", str(config), *options])
                    self.assertEqual(error.exception.code, 1)
                    message = ("pull request changed during final queue" if moved == "pull"
                               else "merge queue candidate or CI evidence changed")
                    self.assertIn(message, "".join(c.args[0] for c in stderr.write.call_args_list))
                    launch.assert_called_once()
                    self.assertEqual(observe.call_count, 2)
                    self.assertFalse(opened)
                    self.assertFalse(list(root.rglob("decision.json")))
                    issuer.assert_not_called()
                    stdin.readline.assert_not_called()
                    return
                self.assertEqual(main(["review", "1", "--rehearsal-config", str(config), *options]), 0)

            if queue:
                self.assertEqual(observe.call_count, 2)
                queue_capture.assert_called_once()
                pull_capture.assert_not_called()
            else:
                queue_capture.assert_not_called()
            load.assert_called_once_with(config, rehearsal=True, revocation=False)
            if stream:
                capture.assert_not_called()
                self.assertFalse(opened)
                captured = json.loads(stdout.getvalue())
                receipt = (Path(captured["audit"]) / "capture.json").read_bytes()
                self.assertEqual(captured["binding"]["inspection_capture_sha256"], sha256(receipt).hexdigest())
            else:
                self.assertTrue(capture.call_args.kwargs["linear_head"])
            self.assertEqual(share.call_args.args[1], reviewer.gid)
            self.assertEqual(launch.call_args.kwargs["reviewer"], reviewer)
            if stream:
                fresh.assert_called_once()
                self.assertEqual(fresh.call_args.args[0], replace(SNAPSHOT, merge=target))
                self.assertEqual(fresh.call_args.kwargs,
                                 {"queue_ref": observed["queue_ref"]} if queue else {"linear_head": True})
                if queue:
                    initial_head.assert_not_called()
                    final_head.assert_not_called()
                else:
                    self.assertEqual(initial_head.call_args.args[1], SNAPSHOT.head)
                    self.assertEqual(final_head.call_args.args[0], ADMISSION)
                    self.assertEqual(captured["binding"]["rehearsal_head_tree"], "1" * 40)
            else:
                fresh.assert_not_called()
            self.assertEqual(len(github.method_calls), (3 if queue else 2) + int(stream))
            self.assertTrue(all(method[0] == "get_pull" for method in github.method_calls))
            stdin.readline.assert_not_called()
            issuer.assert_not_called()
            result = json.loads(stdout.getvalue())
            self.assertEqual(result["status"], "protected-rehearsal")
            self.assertEqual(result["binding"]["review_policy_sha256"], policy_digest)
            self.assertEqual((Path(result["audit"]) / "review-policy-manifest.json").read_bytes(), policy_manifest)
            decision = (Path(result["audit"]) / "decision.json").read_bytes()
            self.assertTrue(json.loads(decision)["rehearsal"])
            self.assertEqual(result["decision_sha256"], sha256(decision).hexdigest())
            self.assertFalse((Path(result["audit"]) / "issued-check.json").exists())

    @unittest.skipUnless(os.name == "posix", "issuer deployment requires POSIX permissions")
    def test_protected_issuer_config_rejects_unpinned_runner_and_shared_permissions(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            codex = root / "codex"
            codex.write_bytes(b"synthetic executable")
            config = root / "review.json"
            settings = {
                "app_id": 123, "audit_dir": str(root), "codex": str(codex), "model": "fixture",
                "codex_sha256": sha256(codex.read_bytes()).hexdigest(),
                "reviewer_uid": 4001, "reviewer_gid": 4002, "reviewer_home": str(root / "reviewer-home"),
                "commissioning_phase": "additive",
            }
            config.write_text(json.dumps(settings), encoding="utf-8")
            config.chmod(0o600)
            reviewer = Reviewer(4001, 4002, root / "reviewer-home")
            with patch("tools.review_gate.load_reviewer", return_value=reviewer):
                self.assertEqual(load_issuer(config), (root, codex, "fixture", 123, reviewer, ADDITIVE, None, None))
                config.write_text(json.dumps(dict(settings, trial_capture="bounded-stream-history-v1")),
                                  encoding="utf-8")
                with self.assertRaisesRegex(DataError, "isolated trial"):
                    load_issuer(config)
                production = dict(settings, commissioning_phase="final", authorized_cutover_ruleset=27875276,
                                  app_id=5893334, production_capture="bounded-production-history-v1")
                config.write_text(json.dumps(production), encoding="utf-8")
                self.assertTrue(load_issuer(config)[-3].stream_production)
                for invalid in ({"trial_capture": "bounded-stream-v1"}, {"app_id": 123},
                                {"production_capture": "bounded-stream-history-v1"},
                                {"authorized_cutover_ruleset": 1}, {"commissioning_phase": "additive"}):
                    config.write_text(json.dumps(production | invalid), encoding="utf-8")
                    with self.assertRaises(DataError):
                        load_issuer(config)
                trial_settings = dict(settings, trial_capture="bounded-stream-v1")
                config.write_text(json.dumps(trial_settings), encoding="utf-8")
                with self.assertRaisesRegex(DataError, "isolated trial"):
                    load_issuer(config)
                self.assertIsNone(load_issuer(config, revocation=True)[-3])
                branch = "codex-gate-trial"
                with (patch("tools.review_gate.BASE_REF", branch), patch("tools.review_snapshot.BASE_REF", branch),
                      patch("tools.review_queue.BASE_REF", branch),
                      patch("tools.review_gate.CHECK_NAME", CHECK_NAME + " trial")):
                    trial_settings["commissioning_phase"] = "trial"
                    config.write_text(json.dumps(dict(settings, commissioning_phase="trial")), encoding="utf-8")
                    with self.assertRaisesRegex(DataError, "trial approval requires bounded streaming"):
                        load_issuer(config)
                    self.assertIsNone(load_issuer(config, revocation=True)[-3])
                    config.write_text(json.dumps(trial_settings), encoding="utf-8")
                    self.assertTrue(load_issuer(config)[-3].stream_trial)
                    self.assertFalse(load_issuer(config)[-3].stream_history)
                    trial_settings["trial_capture"] = "bounded-stream-history-v1"
                    config.write_text(json.dumps(trial_settings), encoding="utf-8")
                    self.assertTrue(load_issuer(config)[-3].stream_history)
                    trial_settings["trial_capture"] = True
                    config.write_text(json.dumps(trial_settings), encoding="utf-8")
                    with self.assertRaisesRegex(DataError, "invalid trial"):
                        load_issuer(config)
                with self.assertRaisesRegex(DataError, "exact production ruleset"):
                    config.write_text(json.dumps({**settings, "commissioning_phase": "final"}), encoding="utf-8")
                    load_issuer(config)
                config.write_text(json.dumps({**settings, "commissioning_phase": "final",
                                              "authorized_cutover_ruleset": RULESET}), encoding="utf-8")
                self.assertEqual(load_issuer(config)[-3], commissioning_policy(REPOSITORY, "main", "final", RULESET))
                config.write_text(json.dumps({**settings, "authorized_control_merge": SNAPSHOT.merge}), encoding="utf-8")
                self.assertEqual(load_issuer(config)[-2], SNAPSHOT.merge)
                record = root / "private-record.json"
                grant = root / "private-grant.json"
                for path in (record, grant):
                    path.touch(mode=0o600)
                config.write_text(json.dumps({**settings, "authorized_control_merge": SNAPSHOT.merge,
                                              "authorized_control_record": str(record), "owner_grant_state": str(grant)}),
                                  encoding="utf-8")
                self.assertEqual(load_issuer(config)[-1], AuthorizationPaths(record, grant))
                config.write_text(json.dumps({**settings, "authorized_control_merge": SNAPSHOT.merge,
                                              "authorized_control_record": str(record)}), encoding="utf-8")
                with self.assertRaisesRegex(DataError, "owner authorization configuration"):
                    load_issuer(config)
                config.write_text(json.dumps({**settings, "authorized_control_merge": "short"}), encoding="utf-8")
                with self.assertRaisesRegex(DataError, "protected control authorization"):
                    load_issuer(config)
                self.assertEqual(load_issuer(config, revocation=True),
                                 (root, codex, "fixture", 123, reviewer, None, None, None))
                config.write_text(json.dumps(settings), encoding="utf-8")
                with self.assertRaisesRegex(DataError, "invalid protected issuer configuration"):
                    load_issuer(config, rehearsal=True)
                config.chmod(0o640)
                with self.assertRaisesRegex(DataError, "must be private"):
                    load_issuer(config)
                config.chmod(0o600)
                codex.chmod(0o666)
                with self.assertRaisesRegex(DataError, "shared write bits"):
                    load_issuer(config)
                codex.chmod(0o644)
                codex.write_bytes(b"another executable")
                with self.assertRaisesRegex(DataError, "differs from"):
                    load_issuer(config)
                codex.write_bytes(b"synthetic executable")
                del settings["app_id"]
                del settings["commissioning_phase"]
                config.write_text(json.dumps(settings), encoding="utf-8")
                self.assertEqual(load_issuer(config, rehearsal=True),
                                 (root, codex, "fixture", None, reviewer, None, None, None))
                with self.assertRaisesRegex(DataError, "invalid protected issuer configuration"):
                    load_issuer(config)

    @unittest.skipUnless(os.name == "posix", "issuer deployment requires POSIX permissions")
    def test_protected_storage_rejects_shared_write_on_an_ancestor(self):
        with TemporaryDirectory() as directory:
            shared = Path(directory).resolve() / "parent"
            shared.mkdir(mode=0o700)
            private = shared / "issuer-audit"
            private.mkdir(mode=0o700)
            protected_path(private, directory=True)
            shared.chmod(0o777)
            with self.assertRaisesRegex(DataError, "trusted ancestor directories"):
                protected_path(private, directory=True)

    @unittest.skipUnless(os.name == "posix", "issuer deployment requires POSIX permissions")
    def test_protected_reviewer_cannot_reuse_the_issuer_identity(self):
        with self.assertRaisesRegex(DataError, "UID and GID separate from the issuer"):
            load_reviewer({"reviewer_uid": os.geteuid(), "reviewer_gid": os.getegid(), "reviewer_home": "/fixture"})
