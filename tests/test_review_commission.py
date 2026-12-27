"""Synthetic observations for the read-only commissioning check."""

from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from tools.review_commission import (
    ACTIONS_APP_ID, APP_PERMISSIONS, CHECK_NAME, CI_CONTEXTS, LATEST_CHECKS,
    OwnerGitHub, observe_check, preflight,
)
from tools.review_snapshot import BASE_REF, REPOSITORY, REPOSITORY_ID, PullSnapshot, SnapshotError

APP_ID = 8421
RULESET = 27875276
NOW = datetime(2026, 11, 23, tzinfo=timezone.utc)
DECISION = "0" * 64
SNAPSHOT = PullSnapshot(REPOSITORY_ID, 1, "a" * 40, "b" * 40, "c" * 40)
REPO_PATH = f"/repos/{REPOSITORY}"
BRANCH_RULES = f"{REPO_PATH}/rules/branches/{BASE_REF}?per_page=100"
RULESET_PATH = f"{REPO_PATH}/rulesets/{RULESET}"
INSTALLATIONS = "/orgs/software-commons/installations?per_page=100"
TOKEN_SCOPE = "/installation/repositories?per_page=100"
CHECKS_HEAD = f"{REPO_PATH}/commits/{SNAPSHOT.head}{LATEST_CHECKS}"
CHECKS_MERGE = f"{REPO_PATH}/commits/{SNAPSHOT.merge}{LATEST_CHECKS}"
STATUS_HEAD = f"{REPO_PATH}/commits/{SNAPSHOT.head}/status?per_page=100"
STATUS_MERGE = f"{REPO_PATH}/commits/{SNAPSHOT.merge}/status?per_page=100"


def rows(key, items):
    return {key: items, "total_count": len(items)}


def rule(rule_type, parameters=None):
    return {"type": rule_type, "ruleset_id": RULESET, "parameters": parameters}


def run(name, app, commit, **changes):
    return {
        "name": name, "app": {"id": app}, "head_sha": commit, "id": 432,
        "completed_at": (NOW - timedelta(minutes=5)).isoformat(),
        "status": "completed", "conclusion": "success", "external_id": DECISION,
        **changes,
    }


def responses():
    return {
        BRANCH_RULES: [
            rule("deletion"), rule("non_fast_forward"),
            rule("pull_request", {"required_approving_review_count": 1, "require_code_owner_review": True}),
            rule("required_status_checks", {
                "strict_required_status_checks_policy": True, "do_not_enforce_on_create": False,
                "required_status_checks": [
                    *[{"context": name, "integration_id": ACTIONS_APP_ID} for name in CI_CONTEXTS],
                    {"context": CHECK_NAME, "integration_id": APP_ID},
                ],
            }),
        ],
        RULESET_PATH: {"id": RULESET, "target": "branch", "bypass_actors": [], "enforcement": "active"},
        INSTALLATIONS: rows("installations", [{
            "id": 781, "app_id": APP_ID, "app_slug": "codex-review-check",
            "target_type": "Organization", "account": {"login": "software-commons"},
            "repository_selection": "selected", "permissions": APP_PERMISSIONS.copy(), "suspended_at": None,
        }]),
        "/apps/codex-review-check": {"id": APP_ID, "owner": {"login": "software-commons"}, "public": False},
        CHECKS_HEAD: rows("check_runs", [run(name, ACTIONS_APP_ID, SNAPSHOT.head) for name in CI_CONTEXTS]),
        CHECKS_MERGE: rows("check_runs", [run(CHECK_NAME, APP_ID, SNAPSHOT.merge),
                                        *[run(name, ACTIONS_APP_ID, SNAPSHOT.merge) for name in CI_CONTEXTS]]),
        STATUS_HEAD: rows("statuses", []),
        STATUS_MERGE: rows("statuses", []),
        TOKEN_SCOPE: rows("repositories", [{"id": REPOSITORY_ID, "full_name": REPOSITORY}]),
    }


class FixtureGitHub:
    def __init__(self, values, after=SNAPSHOT):
        self.values = values
        self.snapshots = iter((SNAPSHOT, after))

    def _get_json(self, path):
        return deepcopy(self.values[path])

    def get_pull(self, number):
        if number != 1:
            raise AssertionError("Fixture expected PR #1")
        return next(self.snapshots)


class CommissionTests(unittest.TestCase):
    def inspect(self, values=None, *, after=SNAPSHOT, **options):
        github = FixtureGitHub(values if values is not None else responses(), after)
        options = {"app_id": APP_ID, "decision": DECISION, "owner_session": True,
                   "scope_github": github, "now": NOW, "phase": "additive", **options}
        return preflight(github, pull=1, **options)

    def test_issuer_checks_owner_controls_before_a_decision_exists(self):
        from tools.review_commission import trial_controls, commissioning_policy, REPOSITORY, BASE_REF, SnapshotError
        policy = commissioning_policy(REPOSITORY, BASE_REF, "additive", None)
        values = responses()
        del values[CHECKS_HEAD], values[CHECKS_MERGE]
        github = FixtureGitHub(values)
        self.assertEqual(trial_controls(github, APP_ID, policy)["installation"]["installation_id"], 781)
        values[INSTALLATIONS]["installations"][0]["suspended_at"] = "2026-12-01"
        with self.assertRaisesRegex(SnapshotError, "installation"):
            trial_controls(github, APP_ID, policy)
        values[INSTALLATIONS] = responses()[INSTALLATIONS]
        values[RULESET_PATH]["bypass_actors"] = [{}]
        with self.assertRaisesRegex(SnapshotError, "Branch control"):
            trial_controls(github, APP_ID, policy)

    def test_match_reports_observations_only_and_distinguishes_head_and_merge(self):
        result = self.inspect()
        self.assertEqual(result["status"], "matching-observations")
        self.assertFalse(result["live_branch_enforcement_proven"])
        self.assertFalse(result["approval_cutover_authorized"])
        self.assertFalse(result["app_installation"]["full_installation_repository_selection_proven"])
        self.assertEqual(result["app_installation"]["token_scope"], "target-only")
        self.assertEqual(result["checks"]["head"]["contexts"][CHECK_NAME]["classification"], "missing")
        self.assertEqual(result["checks"]["test_merge"]["contexts"][CHECK_NAME]["classification"], "matching-success")
        self.assertEqual(result["checks"]["head"]["contexts"][CI_CONTEXTS[0]]["classification"], "matching-success")

    def test_streamed_production_admission_checks_live_head_and_policy(self):
        from tools.qualification import POLICY_DIGEST
        with patch(__name__ + ".APP_ID", 5893334):
            values = responses()
        values[INSTALLATIONS]["installations"][0]["id"] = 185134053
        values[BRANCH_RULES][2]["parameters"].update(required_approving_review_count=0,
                                                      require_code_owner_review=False)
        jobs = {name: {"check_run_id": 432 + i} for i, name in enumerate(CI_CONTEXTS)}
        for row in values[CHECKS_HEAD]["check_runs"]:
            row["id"] = jobs[row["name"]]["check_run_id"]
        values[CHECKS_HEAD]["check_runs"].append(run(CHECK_NAME, 5893334, SNAPSHOT.head))
        values[CHECKS_HEAD]["total_count"] += 1
        values[CHECKS_MERGE] = rows("check_runs", [])
        evidence = {"workflows": {"fixture": {"jobs": jobs}}}
        opts = dict(phase="final", app_id=5893334, decision=None, admission=DECISION,
                    authorized_cutover_ruleset=RULESET, production_stream=True)
        receipt = {"tree": "f" * 40, "snapshot": asdict(SNAPSHOT),
                   "selection": {"policy_sha256": POLICY_DIGEST, "proposed_parts": False}}
        with (patch("tools.review_commission.require_queue_rules"),
              patch("tools.review_commission.capture_admission_observation", return_value=evidence),
              patch("tools.preflight_review_pull.inspect_pull", return_value=receipt)):
            result = self.inspect(values, **opts)
            self.assertEqual(result["mode"], "production-head")
            self.assertEqual(result["status"], "matching-observations", result["findings"])
            values[CHECKS_HEAD]["check_runs"].append(run(CHECK_NAME, 451, SNAPSHOT.head))
            values[CHECKS_HEAD]["total_count"] += 1
            self.assertEqual(self.inspect(values, **opts)["status"], "blocked")
            receipt["selection"]["proposed_parts"] = True
            with self.assertRaisesRegex(SnapshotError, "selection policy"):
                self.inspect(values, **opts)

    def test_trial_checks_admission_on_head_and_requires_the_verified_capture(self):
        values = responses()
        branch = "codex-gate-trial"
        rules = values.pop(BRANCH_RULES)
        values[BRANCH_RULES.replace(BASE_REF, branch)] = rules
        rules[2]["parameters"].update(required_approving_review_count=0, require_code_owner_review=False)
        receipt = {"tree": "f" * 40, "snapshot": asdict(SNAPSHOT)}
        opts = dict(phase="trial", decision=None, admission=DECISION)
        jobs = {name: {"check_run_id": 432 + i} for i, name in enumerate(CI_CONTEXTS)}
        for row in values[CHECKS_HEAD]["check_runs"]:
            row["id"] = jobs[row["name"]]["check_run_id"]
        evidence = {"workflows": {"fixture": {"jobs": jobs}}}
        with (patch("tools.review_commission.BASE_REF", branch),
              patch("tools.review_commission.require_queue_rules"),
              patch("tools.review_commission.capture_admission_observation", return_value=evidence) as ci,
              patch("tools.preflight_review_pull.inspect_pull", return_value=receipt) as capture):
            self.assertEqual(self.inspect(values, **opts)["status"], "blocked")
            values[CHECKS_HEAD]["check_runs"].append(run(CHECK_NAME, APP_ID, SNAPSHOT.head))
            values[CHECKS_HEAD]["total_count"] += 1
            values[CHECKS_MERGE] = rows("check_runs", [])
            result = self.inspect(values, **opts)
            self.assertEqual(result["status"], "matching-observations")
            self.assertEqual(result["mode"], "trial-head")
            self.assertEqual(result["trial_candidate_tree"], receipt["tree"])
            self.assertEqual(capture.call_count, 2)
            values[CHECKS_HEAD]["check_runs"].append(run(CHECK_NAME, 451, SNAPSHOT.head, id=987))
            values[CHECKS_HEAD]["total_count"] += 1
            self.assertEqual(self.inspect(values, **opts)["status"], "blocked")
            values[CHECKS_HEAD]["check_runs"].pop()
            values[CHECKS_HEAD]["total_count"] -= 1
            current = values[CHECKS_HEAD]["check_runs"][0]
            current["id"] += 100
            with self.assertRaisesRegex(SnapshotError, "exact current job"):
                self.inspect(values, **opts)
            current["id"] -= 100
            values[CHECKS_HEAD]["check_runs"].append(dict(current, app={"id": APP_ID}))
            values[CHECKS_HEAD]["total_count"] += 1
            with self.assertRaisesRegex(SnapshotError, "exact current job"):
                self.inspect(values, **opts)
            values[CHECKS_HEAD]["check_runs"].pop()
            values[CHECKS_HEAD]["total_count"] -= 1
            ci.side_effect = [evidence, {"attempt": 2}]
            with self.assertRaisesRegex(SnapshotError, "workflows changed"):
                self.inspect(values, **opts)
            ci.side_effect = None
            capture.return_value = dict(receipt, snapshot={})
            with self.assertRaisesRegex(SnapshotError, "capture differs"):
                self.inspect(values, **opts)

    def test_trial_queue_checks_must_match_their_own_jobs_without_status_conflicts(self):
        from tools.review_commission import require_trial_ci
        evidence = {"workflows": {"fixture": {"jobs": {
            name: {"check_run_id": i} for i, name in enumerate(CI_CONTEXTS, 1)}}}}
        queue = deepcopy(evidence)
        queue["merge"] = "d" * 40
        checks = {}
        for target, capture, offset in (("head", evidence, 0), ("queue", queue, 10)):
            contexts = {}
            for name, job in capture["workflows"]["fixture"]["jobs"].items():
                job["check_run_id"] += offset
                contexts[name] = observe_check([run(name, ACTIONS_APP_ID, target, id=job["check_run_id"])],
                                               [], target, name, ACTIONS_APP_ID, NOW)
            checks[target] = {"contexts": contexts}
        require_trial_ci(None, SNAPSHOT.head, evidence, queue, checks=checks)
        name = CI_CONTEXTS[0]
        for conflict in (checks["head"]["contexts"][name],
                         observe_check([run(name, ACTIONS_APP_ID, "queue", id=11)],
                                       [{"context": name.upper()}], "queue", name, ACTIONS_APP_ID, NOW)):
            checks["queue"]["contexts"][name] = conflict
            with self.assertRaisesRegex(SnapshotError, "Required queue CI"):
                require_trial_ci(None, SNAPSHOT.head, evidence, queue, checks=checks)

    def test_queue_commission_requires_distinct_admission_and_final_checks(self):
        values = responses()
        admission = "1" * 64
        candidate = "d" * 40
        values[CHECKS_HEAD]["check_runs"].append(run(CHECK_NAME, APP_ID, SNAPSHOT.head, external_id=admission))
        values[CHECKS_HEAD]["total_count"] += 1
        candidate_checks = f"{REPO_PATH}/commits/{candidate}{LATEST_CHECKS}"
        values[candidate_checks] = rows("check_runs", [
            run(CHECK_NAME, APP_ID, candidate),
            *[run(name, ACTIONS_APP_ID, candidate) for name in CI_CONTEXTS],
        ])
        values[f"{REPO_PATH}/commits/{candidate}/status?per_page=100"] = rows("statuses", [])
        options = {"queue_run": 321, "admission": admission}
        with (patch("tools.review_commission.require_queue_rules"),
              patch("tools.review_commission.capture_queue_observation", return_value={"merge": candidate})):
            result = self.inspect(values, **options)
            self.assertEqual(result["status"], "matching-observations")
            self.assertEqual(result["mode"], "mandatory-merge-queue")
            self.assertFalse(result["approval_cutover_authorized"])
            for check_path, sha in ((CHECKS_HEAD, SNAPSHOT.head), (candidate_checks, candidate)):
                values[check_path]["check_runs"].append(run(CHECK_NAME, 451, sha, id=987))
                values[check_path]["total_count"] += 1
                self.assertEqual(self.inspect(values, **options)["status"], "blocked")
                values[check_path]["check_runs"].pop()
                values[check_path]["total_count"] -= 1
            values[candidate_checks]["check_runs"][0]["external_id"] = admission
            result = self.inspect(values, **options)
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["checks"]["queue"]["contexts"][CHECK_NAME]["classification"], "wrong-decision")

    def test_queue_replacement_or_retry_during_commissioning_is_rejected(self):
        original = {"merge": "d" * 40, "workflows": {"domain": {"run_attempt": 1}}}
        for later in (dict(original, merge="e" * 40), dict(original, workflows={"domain": {"run_attempt": 2}})):
            with (self.subTest(later=later), patch("tools.review_commission.require_queue_rules"),
                  patch("tools.review_commission.capture_queue_observation", side_effect=[original, later]),
                  patch("tools.review_commission.read_checks", return_value={}) as checks,
                  self.assertRaisesRegex(SnapshotError, "queue candidate or workflow changed")):
                self.inspect(queue_run=321, admission="1" * 64)
            checks.assert_called_once()

    def test_queue_size_change_during_commissioning_is_rejected(self):
        from tools.records import DataError
        values = responses()
        parameters = dict(merge_method="MERGE", grouping_strategy="ALLGREEN", max_entries_to_build=1,
                          min_entries_to_merge=1, max_entries_to_merge=1)
        values[BRANCH_RULES].append(rule("merge_queue", parameters))

        def change_queue(*args, **kwargs):
            parameters["max_entries_to_build"] = 2
            return {}

        with (patch("tools.review_commission.capture_queue_observation", return_value={"merge": "d" * 40}),
              patch("tools.review_commission.read_checks", side_effect=change_queue) as checks,
              self.assertRaisesRegex(SnapshotError, "live branch rules changed")):
            self.inspect(values, queue_run=321, admission="1" * 64)
        checks.assert_called_once()

    def test_no_unprovisioned_or_misconfigured_installation_counts_as_verified(self):
        empty = responses()
        empty[INSTALLATIONS] = rows("installations", [])
        result = self.inspect(empty)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["app_installation"]["organization_installation_count"], 0)
        self.assertIsNone(result["app_installation"]["installation_id"])
        for update in ({"repository_selection": "all"}, {"suspended_at": NOW.isoformat()},
                       {"permissions": {**APP_PERMISSIONS, "administration": "write"}},
                       {"account": {"login": "another-org"}}):
            with self.subTest(update=update):
                values = responses()
                values[INSTALLATIONS]["installations"][0].update(update)
                self.assertFalse(self.inspect(values)["app_installation"]["configuration_matches"])
        result = self.inspect(owner_session=False)
        self.assertIsNone(result["app_installation"]["organization_installation_count"])
        self.assertEqual(self.inspect(scope_github=None)["status"], "blocked")

    def test_app_ownership_visibility_and_token_scope(self):
        values = responses()
        values["/apps/codex-review-check"]["owner"]["login"] = "another-org"
        self.assertEqual(self.inspect(values)["status"], "blocked")
        values = responses()
        values["/apps/codex-review-check"]["public"] = True
        self.assertEqual(self.inspect(values)["status"], "blocked")
        del values["/apps/codex-review-check"]["public"]
        self.assertEqual(self.inspect(values)["app_installation"]["app_visibility"], "unreported")
        values[TOKEN_SCOPE] = rows("repositories", [{"id": 77, "full_name": "software-commons/other"}])
        result = self.inspect(values)
        self.assertEqual(result["app_installation"]["token_scope"], "mismatch")
        self.assertEqual(result["status"], "blocked")

    def test_additive_approval_and_protection_rules_must_remain(self):
        for details in ({}, {"bypass_actors": [{"actor_id": APP_ID}]}, {"enforcement": "evaluate"}):
            with self.subTest(details=details):
                values = responses()
                if details:
                    values[RULESET_PATH].update(details)
                else:
                    del values[RULESET_PATH]["bypass_actors"]
                result = self.inspect(values)
                self.assertFalse(result["protection"]["active_rulesets_explicitly_without_bypass"])
                self.assertEqual(result["protection"]["approval"]["approving_review_count"], 1)
                self.assertEqual(result["status"], "blocked")
        values = responses()
        values[BRANCH_RULES][2]["parameters"].update(required_approving_review_count=0, require_code_owner_review=False)
        result = self.inspect(values)
        self.assertEqual(result["protection"]["approval"], {
            "ruleset_id": RULESET, "code_owner_review": False, "approving_review_count": 0,
        })
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("ordinary approval" in reason for reason in result["findings"]))
        self.assertEqual(self.inspect(values, phase="final", authorized_cutover_ruleset=RULESET)["status"],
                         "matching-observations")

    def test_protection_is_reread_and_changes_block_commissioning(self):
        values = responses()
        github = FixtureGitHub(values)
        get = github._get_json
        changed = deepcopy(values[BRANCH_RULES])
        changed[2]["parameters"]["required_approving_review_count"] = 0
        branch_reads = iter((values[BRANCH_RULES], changed))
        with patch.object(github, "_get_json", side_effect=lambda path: next(branch_reads) if path == BRANCH_RULES
                          else get(path)):
            with self.assertRaisesRegex(SnapshotError, "live branch rules changed"):
                preflight(github, pull=1, app_id=APP_ID, decision=DECISION, owner_session=True,
                          scope_github=github, now=NOW, phase="additive")

    def test_ruleset_context_requires_exact_app_and_strict_enforcement(self):
        for update in ({"integration_id": ACTIONS_APP_ID}, {"integration_id": None}):
            with self.subTest(update=update):
                values = responses()
                values[BRANCH_RULES][-1]["parameters"]["required_status_checks"][-1].update(update)
                self.assertFalse(self.inspect(values)["protection"]["contexts"][CHECK_NAME]["strict_source_bound"])
        values = responses()
        values[BRANCH_RULES][-1]["parameters"].update(strict_required_status_checks_policy=False)
        self.assertFalse(self.inspect(values)["protection"]["contexts"][CHECK_NAME]["strict_source_bound"])
        with self.assertRaisesRegex(SnapshotError, "separate from GitHub Actions"):
            self.inspect(app_id=ACTIONS_APP_ID)

    def test_review_checks_report_wrong_source_stale_digest_or_head_fallback(self):
        for status, replacements in (
            ("wrong-source-or-commit", {"app": {"id": ACTIONS_APP_ID}}),
            ("wrong-source-or-commit", {"head_sha": SNAPSHOT.head}),
            ("stale-or-invalid-time", {"completed_at": (NOW - timedelta(days=8)).isoformat()}),
            ("stale-or-invalid-time", {"completed_at": "undefined"}),
            ("not-successful", {"conclusion": "failure"}),
            ("pending", {"status": "in_progress"}),
            ("wrong-decision", {"external_id": "6" * 64}),
        ):
            with self.subTest(status=status, replacements=replacements):
                values = responses()
                values[CHECKS_MERGE]["check_runs"][0].update(replacements)
                self.assertEqual(self.inspect(values)["checks"]["test_merge"]["contexts"][CHECK_NAME]["classification"],
                                 status)
        unchecked = self.inspect(decision=None)
        self.assertEqual(unchecked["checks"]["test_merge"]["contexts"][CHECK_NAME]["classification"],
                         "decision-digest-unchecked")
        values = responses()
        values[STATUS_HEAD] = rows("statuses", [{"context": CHECK_NAME.lower()}])
        self.assertEqual(self.inspect(values)["status"], "blocked")
        values = responses()
        values[CHECKS_HEAD]["check_runs"].append(run(CHECK_NAME, APP_ID, SNAPSHOT.head))
        values[CHECKS_HEAD]["total_count"] += 1
        values[CHECKS_MERGE] = rows("check_runs", [])
        result = self.inspect(values)
        self.assertEqual(result["checks"]["test_merge"]["contexts"][CHECK_NAME]["classification"], "missing")
        self.assertEqual(result["status"], "blocked")

    def test_matching_check_requires_positive_integer_identifiers(self):
        for app, identifier in ((1.0, 1), (True, 1), (1, True), (1, 1.0), (1, 0), (1, -1)):
            check = run(CHECK_NAME, app, SNAPSHOT.head, id=identifier)
            result = observe_check([check], [], SNAPSHOT.head, CHECK_NAME, 1, NOW)
            self.assertEqual(result["classification"], "wrong-source-or-commit")

    def test_ambiguous_results_and_classic_status_remain_visible(self):
        checks = [run(CHECK_NAME, APP_ID, SNAPSHOT.merge), run(CHECK_NAME, APP_ID, SNAPSHOT.merge, id=781)]
        self.assertEqual(observe_check(checks, [], SNAPSHOT.merge, CHECK_NAME, APP_ID, NOW)["classification"],
                         "ambiguous")
        self.assertEqual(
            observe_check(checks[:1], [{"context": CHECK_NAME}], SNAPSHOT.merge, CHECK_NAME, APP_ID, NOW)["classification"],
            "matching-check-with-classic-status",
        )

    def test_head_success_does_not_mask_a_failing_test_merge_ci_run(self):
        values = responses()
        values[CHECKS_MERGE]["check_runs"][1]["conclusion"] = "failure"
        result = self.inspect(values)
        self.assertEqual(result["checks"]["head"]["contexts"][CI_CONTEXTS[0]]["classification"], "matching-success")
        self.assertEqual(result["status"], "blocked")
        self.assertIn(f"Expected CI result unconfirmed on test merge: {CI_CONTEXTS[0]} "
                      "(not-successful; head: matching-success)", result["findings"])

    def test_split_commit_checks_do_not_pass_commissioning(self):
        values = responses()
        values[CHECKS_MERGE] = rows("check_runs", [run(CHECK_NAME, APP_ID, SNAPSHOT.merge)])
        result = self.inspect(values)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["checks"]["test_merge"]["contexts"][CHECK_NAME]["classification"], "matching-success")
        self.assertIn(f"Expected CI result unconfirmed on test merge: {CI_CONTEXTS[0]} "
                      "(missing; head: matching-success)", result["findings"])

    def test_partial_data_and_snapshot_changes_fail(self):
        values = responses()
        values[CHECKS_MERGE]["total_count"] = 1000
        with self.assertRaisesRegex(SnapshotError, "only part of the check_runs"):
            self.inspect(values)
        changed = PullSnapshot(REPOSITORY_ID, 1, "d" * 40, SNAPSHOT.head, "e" * 40)
        with self.assertRaisesRegex(SnapshotError, "changed during commissioning"):
            self.inspect(after=changed)

    def test_owner_cli_selects_read_only_requests_without_interactive_input(self):
        with patch("tools.review_commission.subprocess.run") as process:
            process.return_value.returncode = 0
            process.return_value.stdout = b"{}"
            self.assertEqual(OwnerGitHub()._get_json(BRANCH_RULES), {})
            command, = process.call_args.args
            self.assertEqual(command[command.index("--method") + 1], "GET")
            self.assertEqual(command[command.index("--hostname") + 1], "github.com")
            self.assertEqual(process.call_args.kwargs["env"]["GH_PROMPT_DISABLED"], "1")


if __name__ == "__main__":
    unittest.main()
