"""Queue evidence fixtures using the GitHub Actions and Git refs REST shapes."""

from copy import deepcopy
from contextlib import nullcontext
from dataclasses import replace
from json import dumps
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote

from tools.review_queue import capture_admission_observation, capture_queue_observation, capture_queue_target
from tools import preflight_review_pull as preflight
from tools.records import DataError
from tools.review_snapshot import REPOSITORY, REPOSITORY_ID, PullSnapshot, QueuePull, SnapshotError


PULL = PullSnapshot(REPOSITORY_ID, 17, "a" * 40, "b" * 40, "c" * 40)
QUEUE_SHA = "d" * 40
BRANCH = f"gh-readonly-queue/main/pr-17-{'e' * 40}"
REF = f"refs/heads/{BRANCH}"
APP = 15368
REPOSITORY_DATA = {"id": REPOSITORY_ID, "full_name": REPOSITORY}
ROOT = f"/repos/{REPOSITORY}"
DOMAIN_PATH = ".github/workflows/domain.yml"
SCES_PATH = ".github/workflows/sces-ci.yml"
DOMAIN_RUN = f"{ROOT}/actions/runs/11"
SCES_RUN = f"{ROOT}/actions/runs/12"
REF_API = f"{ROOT}/git/ref/heads/{BRANCH}"
RUN_LIST = f"{ROOT}/actions/runs?event=merge_group&branch={quote(BRANCH, safe='')}&head_sha={QUEUE_SHA}&per_page=100"
DOMAIN_JOBS = f"{DOMAIN_RUN}/attempts/2/jobs?per_page=100"
SCES_JOBS = f"{SCES_RUN}/attempts/1/jobs?per_page=100"
CHECKS = f"{ROOT}/commits/{QUEUE_SHA}/check-runs?filter=all&per_page=100"


def _check_path(identifier):
    return f"{ROOT}/check-runs/{identifier}"


def _rows(key, values):
    return {key: values, "total_count": len(values)}


def _run(run_id, name, path, attempt, suite):
    return {"id": run_id, "name": name, "path": path, "run_attempt": attempt, "run_number": 7,
            "workflow_id": run_id + 100, "check_suite_id": suite, "event": "merge_group", "head_branch": BRANCH,
            "head_sha": QUEUE_SHA, "repository": dict(REPOSITORY_DATA), "head_repository": dict(REPOSITORY_DATA),
            "status": "completed", "conclusion": "success"}


def _expected_job(job_id, check_id, suite):
    return {"job_id": job_id, "check_run_id": check_id, "app_id": APP, "head_sha": QUEUE_SHA,
            "check_suite_id": suite, "job_status": "completed", "job_conclusion": "success",
            "check_status": "completed", "check_conclusion": "success"}


def _job(name, job_id, run):
    return {"name": name, "id": job_id, "run_id": run["id"], "run_attempt": run["run_attempt"],
            "workflow_name": run["name"], "head_sha": QUEUE_SHA, "head_branch": BRANCH,
            "check_run_url": f"https://api.github.com{ROOT}/check-runs/{job_id}",
            "status": "completed", "conclusion": "success"}


def _check(job, suite):
    return {"name": job["name"], "id": job["id"], "head_sha": QUEUE_SHA, "app": {"id": APP},
            "check_suite": {"id": suite}, "status": "completed", "conclusion": "success"}


def _responses():
    domain = _run(11, "Domain", DOMAIN_PATH, 2, 1001)
    sces = _run(12, "SCES", SCES_PATH, 1, 1002)
    domain_jobs = [
        _job("Registry validation", 201, domain), _job("Tests on ubuntu-24.04", 202, domain),
        _job("Tests on windows-2025", 203, domain), _job("Tests on macos-15-intel", 204, domain),
        _job("Release staging validation", 205, domain),
    ]
    sces_job = _job("Evidence / SCES validation", 301, sces)
    checks = [*(_check(job, 1001) for job in domain_jobs), _check(sces_job, 1002)]
    # A check of the same name from another suite or App cannot replace the linked job check.
    checks.append({**checks[0], "id": 991, "check_suite": {"id": 993}, "app": {"id": 992}})
    return {DOMAIN_RUN: deepcopy(domain), SCES_RUN: deepcopy(sces),
            REF_API: {"ref": REF, "object": {"type": "commit", "sha": QUEUE_SHA}},
            RUN_LIST: _rows("workflow_runs", [domain, sces]), DOMAIN_JOBS: _rows("jobs", domain_jobs),
            SCES_JOBS: _rows("jobs", [sces_job]), **{_check_path(check["id"]): check for check in checks}}


class FixtureGitHub:
    def __init__(self, responses=None, *, later_ref=None, later_listing=None):
        self.responses = responses if responses is not None else _responses()
        self.calls = []
        self.later = {REF_API: later_ref, RUN_LIST: later_listing}

    def _get_json(self, path):
        result = self.responses[path]
        if path in self.calls and self.later.get(path) is not None:
            result = self.later[path]
        self.calls.append(path)
        return deepcopy(result)


class AdmissionObservationTests(unittest.TestCase):
    def setUp(self):
        self.api = FixtureGitHub()
        self.api.get_pull = Mock(return_value=PULL)
        rows = self.api.responses
        self.endpoint = f"{ROOT}/actions/runs?event=pull_request&branch=candidate&head_sha={PULL.head}&per_page=100"
        rows[self.endpoint] = rows.pop(RUN_LIST)
        request = {"number": PULL.number,
                   "head": {"sha": PULL.head, "ref": "candidate", "repo": REPOSITORY_DATA},
                   "base": {"sha": PULL.base, "ref": "main", "repo": REPOSITORY_DATA}}
        rows[f"{ROOT}/pulls/{PULL.number}"] = request
        self.runs = rows[self.endpoint]["workflow_runs"]
        for run in self.runs:
            run.update(event="pull_request", head_sha=PULL.head, head_branch="candidate",
                       pull_requests=[deepcopy(request)])
        for endpoint in (DOMAIN_JOBS, SCES_JOBS):
            for job in rows[endpoint]["jobs"]:
                job.update(head_sha=PULL.head, head_branch="candidate")
                rows[_check_path(job["id"])]["head_sha"] = PULL.head

    def observe(self):
        return capture_admission_observation(self.api, PULL, actions_app_id=APP)

    def test_collects_both_exact_successful_attempts_and_rechecks(self):
        observed = self.observe()
        self.assertEqual(observed["workflows"][DOMAIN_PATH]["run_attempt"], 2)
        self.assertEqual(observed["workflows"][SCES_PATH]["jobs"]["Evidence / SCES validation"]["job_id"], 301)
        self.assertEqual(self.api.calls.count(self.endpoint), 2)

    def test_shared_commit_scopes_both_reads_and_refuses_mixed_results(self):
        foreign = deepcopy(self.runs[0])
        foreign.update(id=913, head_branch="other", run_number=6, check_suite_id=914)
        foreign["pull_requests"][0]["number"] += 1
        foreign["pull_requests"][0]["head"]["ref"] = "other"
        shared = _rows("workflow_runs", [foreign, *self.runs])
        self.api.responses[self.endpoint.replace("&branch=candidate", "")] = shared

        self.assertEqual(self.observe()["workflows"][DOMAIN_PATH]["id"], 11)
        self.assertEqual(self.api.calls.count(self.endpoint), 2)
        self.api.calls.clear()
        self.api.later[self.endpoint] = shared
        with self.assertRaises(SnapshotError):
            self.observe()

    def test_previous_base_does_not_block_current_runs_or_supply_a_fallback(self):
        old = deepcopy(self.runs)
        for run in old:
            run.update(id=run["id"] + 900, run_number=6, check_suite_id=run["check_suite_id"] + 900)
            run["pull_requests"][0]["base"]["sha"] = QUEUE_SHA
        self.api.responses[self.endpoint] = _rows("workflow_runs", [old[0], *self.runs, old[1]])
        observed = self.observe()["workflows"]
        self.assertEqual([observed[path]["id"] for path in (DOMAIN_PATH, SCES_PATH)], [11, 12])
        for run in self.runs:
            with self.subTest(path=run["path"]):
                run["conclusion"] = "failure"
                with self.assertRaisesRegex(SnapshotError, "latest GitHub"):
                    self.observe()
                run["conclusion"] = "success"

    def test_latest_stale_base_cannot_be_skipped_for_an_older_matching_success(self):
        stale = deepcopy(self.runs[0])
        stale.update(id=913, run_number=8, check_suite_id=914)
        stale["pull_requests"][0]["base"]["sha"] = QUEUE_SHA
        self.api.responses[self.endpoint] = _rows("workflow_runs", [*self.runs, stale])
        with self.assertRaisesRegex(SnapshotError, "pull request base"):
            self.observe()

    def test_reused_branch_only_selects_runs_for_this_pull(self):
        foreign = deepcopy(self.runs[0])
        foreign.update(id=913, run_number=8, check_suite_id=914, conclusion="failure")
        pull = foreign["pull_requests"][0]
        pull["number"] += 1
        self.api.responses[self.endpoint] = _rows("workflow_runs", [foreign, *self.runs])
        self.assertEqual(self.observe()["workflows"][DOMAIN_PATH]["id"], 11)
        foreign["head_repository"] = pull["head"]["repo"] = {"id": 91, "full_name": "fork/license-index"}
        self.assertEqual(self.observe()["workflows"][DOMAIN_PATH]["id"], 11)
        for pulls in ([], [pull, self.runs[0]["pull_requests"][0]], [{"number": True}], [dict(pull, number=PULL.number)]):
            with self.subTest(pulls=pulls), self.assertRaises(SnapshotError):
                foreign["pull_requests"] = pulls
                self.observe()

    def test_rejects_stale_and_mixed_evidence(self):
        for mutation in ("base", "head", "number", "attempt", "app", "event", "changed"):
            with self.subTest(mutation=mutation):
                other = AdmissionObservationTests()
                other.setUp()
                run = other.runs[0]
                request = run["pull_requests"][0]
                if mutation in ("base", "head"):
                    request[mutation]["sha"] = QUEUE_SHA
                elif mutation == "number":
                    request["number"] += 1
                elif mutation == "attempt":
                    other.api.responses[DOMAIN_JOBS]["jobs"][0]["run_attempt"] = 1
                elif mutation == "app":
                    other.api.responses[_check_path(301)]["app"]["id"] += 1
                elif mutation == "event":
                    run["event"] = "merge_group"
                else:
                    listing = deepcopy(other.api.responses[other.endpoint])
                    listing["workflow_runs"][0]["run_attempt"] += 1
                    other.api.later[other.endpoint] = listing
                with self.assertRaises(SnapshotError):
                    other.observe()


class StreamedQueueInspectionTests(unittest.TestCase):
    def setUp(self):
        self.github = FixtureGitHub()
        self.github.get_pull = Mock(return_value=PULL)
        self.tree = self.enterContext(patch.object(preflight, "capture_candidate_tree", return_value="5"*40))
        self.controls = self.enterContext(patch.object(preflight, "capture_control_paths", return_value=[]))
        self.git = self.enterContext(patch.object(preflight, "_git", return_value=QUEUE_SHA.encode()))
        self.enterContext(patch.object(preflight, "frozen_source_id", return_value="6" * 40))
        self.capture = self.enterContext(patch.object(preflight, "open_capture"))
        receipt = {"authoritative": False, "streams": {"patch": {"sha256": "digest"}}}
        diff = Mock()
        diff.transfer.return_value = "digest"
        self.capture.return_value = nullcontext((receipt, {}, diff))

    def test_queue_receipt_uses_verified_ref_twice_and_preserves_both_commits(self):
        result = preflight.inspect_queue(self.github, PULL.number, QUEUE_SHA, 11)
        queued = replace(PULL, merge=QUEUE_SHA)
        directory = self.tree.call_args.args[1]
        self.tree.assert_called_once_with(queued, directory, queue_ref=REF)
        self.controls.assert_called_once_with(directory, queued)
        self.assertEqual(self.git.call_args_list[0].args[-1], REF)
        self.capture.assert_called_once_with(directory, PULL.base, QUEUE_SHA, check_selection=True)
        self.assertFalse(directory.exists())
        self.assertFalse(result["authoritative"])
        self.assertEqual(result["pull"]["merge"], PULL.merge)
        self.assertEqual(result["snapshot"]["merge"], QUEUE_SHA)
        self.assertEqual(result["queue"]["queue_ref"], REF)
        self.assertEqual(self.github.calls.count(DOMAIN_JOBS), 2)
        self.assertEqual(self.github.calls.count(SCES_JOBS), 2)

    def test_queue_rehearsal_only_uses_observed_commit_and_installed_policy(self):
        observed = preflight._queue_observation(self.github, PULL, 11)
        with self.assertRaisesRegex(DataError, "unexpected GitHub merge group"):
            with preflight.open_queue_capture(self.github, PULL, None, PULL.merge, observed):
                self.fail("test merge must not substitute for a queue commit")
        reused = dict(observed, merge=PULL.merge)
        with self.assertRaisesRegex(DataError, "reuses the pull request test merge"):
            with preflight.open_queue_capture(self.github, PULL, None, PULL.merge, reused):
                self.fail("a matching observation cannot authorize test merge reuse")
        with self.assertRaises(TypeError):
            with preflight.open_queue_capture(self.github, PULL, None, QUEUE_SHA, observed, proposed_parts=True):
                self.fail("queue rehearsal must use the installed policy")
        self.tree.assert_not_called()
        with preflight.open_queue_capture(self.github, PULL, None, QUEUE_SHA, observed) as (receipt, _, _diff):
            self.assertEqual(receipt["queue"], observed)
            self.assertEqual(receipt["snapshot"]["merge"], QUEUE_SHA)
            self.assertEqual(receipt["pull"]["merge"], PULL.merge)
        self.capture.assert_called_once_with(None, PULL.base, QUEUE_SHA, check_selection=True)
        self.assertEqual(self.github.calls.count(SCES_JOBS), 2)

    def test_queue_proposal_rechecks_the_observed_group_without_app_access(self):
        receipt = {"authoritative": False, "streams": {"patch": {"sha256": "digest"}},
                   "selection": {"proposed_parts": True, "policy_sha256": preflight.PROPOSED_PARTS_POLICY}}
        diff = Mock()
        diff.transfer.return_value = "digest"
        self.capture.return_value = nullcontext((receipt, {}, diff))
        result = preflight.inspect_queue(self.github, PULL.number, QUEUE_SHA, 11, proposed_parts=True)
        self.assertEqual(self.capture.call_args.args[2], QUEUE_SHA)
        self.assertTrue(self.capture.call_args.kwargs["proposed_parts"])
        self.assertIn("unadopted multipart proposal", result["scope"])
        self.assertEqual(self.github.calls.count(SCES_JOBS), 2)
        self.assertFalse(result["authoritative"])

    def test_wrong_commit_or_failed_ci_stops_before_fetch(self):
        with self.assertRaisesRegex(DataError, "unexpected GitHub merge group"):
            preflight.inspect_queue(self.github, PULL.number, PULL.merge, 11)
        self.github.responses[SCES_JOBS]["jobs"][0]["conclusion"] = "failure"
        with self.assertRaises(SnapshotError):
            preflight.inspect_queue(self.github, PULL.number, QUEUE_SHA, 11)
        self.tree.assert_not_called()

    def test_ref_movement_never_falls_back_to_pull_merge(self):
        self.git.return_value = PULL.merge.encode()
        for proposal in (False, True):
            with self.assertRaisesRegex(DataError, "merge moved"):
                preflight.inspect_queue(self.github, PULL.number, QUEUE_SHA, 11, proposed_parts=proposal)
        self.capture.assert_not_called()

    def test_changed_ci_after_capture_invalidates_queue_receipt(self):
        def change_check(*args, **kwargs):
            self.github.responses[_check_path(203)]["conclusion"] = "failure"
            return self.capture.return_value
        self.capture.side_effect = change_check
        with self.assertRaises(SnapshotError):
            preflight.inspect_queue(self.github, PULL.number, QUEUE_SHA, 11)


class QueueObservationTests(unittest.TestCase):
    def capture(self, responses=None, *, run_id=11, **later):
        return capture_queue_observation(FixtureGitHub(responses, **later), PULL, run_id, actions_app_id=APP)

    def test_retains_exact_ref_commit_runs_attempts_and_job_check_ids(self):
        github = FixtureGitHub()
        result = capture_queue_observation(github, PULL, 12, actions_app_id=APP)
        self.assertEqual((result["merge"], result["queue_ref"], result["observed_run_id"]), (QUEUE_SHA, REF, 12))
        self.assertEqual(result["repository_id"], REPOSITORY_ID)
        self.assertEqual(result["pull_number"], 17)
        domain = result["workflows"][DOMAIN_PATH]
        self.assertEqual((domain["id"], domain["run_attempt"], domain["check_suite_id"]), (11, 2, 1001))
        self.assertEqual(domain["jobs"]["Tests on windows-2025"], _expected_job(203, 203, 1001))
        self.assertEqual(domain["jobs"]["Release staging validation"], _expected_job(205, 205, 1001))
        self.assertEqual(result["workflows"][SCES_PATH]["jobs"], {
            "Evidence / SCES validation": _expected_job(301, 301, 1002),
        })
        self.assertEqual(github.calls, [SCES_RUN, REF_API, RUN_LIST, DOMAIN_JOBS,
                                        *(_check_path(number) for number in range(201, 206)),
                                        SCES_JOBS, _check_path(301), RUN_LIST, REF_API])
        self.assertIsInstance(dumps(result), str)

    def test_fetches_the_linked_named_check_even_off_the_first_100_commit_checks(self):
        responses = _responses()
        linked = 950001
        responses[DOMAIN_JOBS]["jobs"][0]["check_run_url"] = f"https://api.github.com{_check_path(linked)}"
        responses[_check_path(linked)] = {**responses.pop(_check_path(201)), "id": linked}
        decoy = responses[_check_path(991)]
        responses[CHECKS] = {"check_runs": [{**decoy, "id": number} for number in range(1000, 1100)],
                             "total_count": 101}
        github = FixtureGitHub(responses)
        result = capture_queue_observation(github, PULL, 12, actions_app_id=APP)
        self.assertEqual(result["workflows"][DOMAIN_PATH]["jobs"]["Registry validation"],
                         _expected_job(201, linked, 1001))
        self.assertNotIn(CHECKS, github.calls)
        self.assertIn(_check_path(linked), github.calls)

    def test_target_authentication_does_not_require_successful_ci(self):
        responses = _responses()
        responses[DOMAIN_RUN].update(status="completed", conclusion="failure")
        github = FixtureGitHub(responses)
        target = capture_queue_target(github, PULL, 11)
        self.assertEqual(target, {"merge": QUEUE_SHA, "queue_ref": REF, "workflow": DOMAIN_PATH,
                                  "workflow_id": 111, "observed_run_id": 11})
        self.assertEqual(github.calls, [DOMAIN_RUN, REF_API])
        with self.assertRaisesRegex(SnapshotError, "did not complete successfully"):
            self.capture(responses)
        identity = QueuePull(PULL.repository_id, PULL.number, PULL.base, PULL.head)
        self.assertEqual(capture_queue_target(FixtureGitHub(responses), identity, 11), target)
        github = FixtureGitHub()
        with self.assertRaisesRegex(SnapshotError, "validated pull-request snapshot"):
            capture_queue_observation(github, identity, 11, actions_app_id=APP)
        self.assertEqual(github.calls, [])

    def test_successful_group_cannot_reuse_the_admission_test_commit(self):
        # Keep the run, ref, jobs and checks mutually consistent.
        same_commit = replace(PULL, merge=QUEUE_SHA)
        for capture, options in ((capture_queue_target, {}), (capture_queue_observation, {"actions_app_id": APP})):
            with self.subTest(capture=capture.__name__):
                github = FixtureGitHub()
                with self.assertRaisesRegex(SnapshotError, "reuses the pull request test merge"):
                    capture(github, same_commit, 11, **options)
                self.assertEqual(github.calls, [DOMAIN_RUN])

    def test_rejects_bad_anchor(self):
        for changes in ({"id": 19}, {"event": "push"}, {"path": ".github/workflows/other.yml"},
                        {"path": DOMAIN_PATH + "@main"}, {"head_branch": BRANCH.replace("pr-17-", "pr-18-")},
                        {"head_branch": BRANCH.replace("/main/", "/branch/")}, {"head_branch": REF},
                        {"head_branch": BRANCH[:-1]}, {"head_sha": PULL.base}, {"head_sha": PULL.head},
                        {"head_sha": "f" * 39}, {"head_repository": {**REPOSITORY_DATA, "id": 13}},
                        {"repository": {**REPOSITORY_DATA, "full_name": "someone/license-index"}}):
            with self.subTest(changes=changes):
                responses = _responses()
                responses[DOMAIN_RUN].update(changes)
                with self.assertRaises(SnapshotError):
                    self.capture(responses)

    def test_rejects_missing_or_wrong_live_ref_and_end_of_collection_drift(self):
        responses = _responses()
        for ref in ({"ref": REF + "-different", "object": {"type": "commit", "sha": QUEUE_SHA}},
                    {"ref": REF, "object": {"type": "tag", "sha": QUEUE_SHA}},
                    {"ref": REF, "object": {"type": "commit", "sha": PULL.merge}}, {}):
            with self.subTest(ref=ref), self.assertRaises(SnapshotError):
                self.capture(later_ref=ref)
        responses[REF_API] = []
        with self.assertRaises(SnapshotError):
            self.capture(responses)

    def test_rejects_missing_incomplete_wrong_and_ambiguous_corresponding_runs(self):
        for changes in ({"head_sha": PULL.merge}, {"event": "pull_request"}, {"head_branch": "main"},
                        {"head_repository": None}, {"conclusion": "skipped"}, {"conclusion": "failure"},
                        {"status": "in_progress"}, {"path": SCES_PATH + "@main"}):
            with self.subTest(changes=changes), self.assertRaises(SnapshotError):
                responses = _responses()
                responses[RUN_LIST]["workflow_runs"][1].update(changes)
                self.capture(responses)
        responses = _responses()
        domain, sces = responses[RUN_LIST]["workflow_runs"]
        for listing in (_rows("workflow_runs", [domain]), {"workflow_runs": [domain, sces], "total_count": 102},
                        _rows("workflow_runs", [domain, sces, deepcopy(sces)]),
                        _rows("workflow_runs", [domain, sces, {**sces, "id": 912}])):
            with self.subTest(listing=listing), self.assertRaises(SnapshotError):
                responses[RUN_LIST] = listing
                self.capture(responses)

    def test_checks_newest_run_and_attempt_instead_of_older_success(self):
        responses = _responses()
        domain, sces = responses[RUN_LIST]["workflow_runs"]
        older = {**domain, "id": 13, "run_number": 6, "conclusion": "failure"}
        unrelated = {**domain, "id": 14, "path": ".github/workflows/other.yml"}
        responses[RUN_LIST] = _rows("workflow_runs", [unrelated, older, sces, domain])
        self.assertEqual(self.capture(responses)["workflows"][DOMAIN_PATH]["id"], 11)
        for conclusion in ("success", "failure", None):
            with self.subTest(conclusion=conclusion), self.assertRaises(SnapshotError):
                newer = {**older, "run_number": 8, "conclusion": conclusion}
                self.capture(responses, later_listing=_rows("workflow_runs", [domain, newer, sces]))
        responses[RUN_LIST] = _rows("workflow_runs", [domain, {**sces, "id": 15, "run_number": 8,
                                                              "conclusion": "failure"}, sces])
        with self.assertRaises(SnapshotError):
            self.capture(responses)

    def test_rejects_missing_failed_skipped_duplicate_and_wrong_attempt_jobs(self):
        for changes in ({"name": "Tests on macos-15"}, {"name": "Unexpected"}, {"id": 204},
                        {"conclusion": "skipped"}, {"conclusion": "failure"}, {"run_attempt": 1},
                        {"run_id": 12}, {"head_sha": PULL.merge}, {"head_branch": "main"}, {"workflow_name": "SCES"},
                        {"check_run_url": f"https://api.github.com/repos/other/repo/check-runs/201"}):
            with self.subTest(changes=changes), self.assertRaises(SnapshotError):
                responses = _responses()
                responses[DOMAIN_JOBS]["jobs"][0].update(changes)
                self.capture(responses)
        for missing in ("Release staging validation", "Tests on macos-15-intel"):
            responses = _responses()
            responses[DOMAIN_JOBS] = _rows("jobs", [job for job in responses[DOMAIN_JOBS]["jobs"]
                                                   if job["name"] != missing])
            with self.subTest(missing=missing), self.assertRaises(SnapshotError):
                self.capture(responses)

    def test_rejects_wrong_or_failed_linked_check_despite_other_contexts(self):
        for changes in ({"id": 801}, {"id": 201.0}, {"head_sha": PULL.merge}, {"app": {"id": 18}}, {"app": None},
                        {"app": {"id": float(APP)}}, {"check_suite": {"id": 1002}}, {"check_suite": {"id": 1001.0}},
                        {"conclusion": "skipped"}, {"conclusion": "failure"},
                        {"status": "in_progress"}, {"name": "Tests on ubuntu-24.04"}):
            with self.subTest(changes=changes), self.assertRaises(SnapshotError):
                responses = _responses()
                responses[_check_path(201)].update(changes)
                self.capture(responses)

    def test_rejects_a_check_run_linked_to_multiple_required_jobs(self):
        for job_path, index in ((DOMAIN_JOBS, 1), (SCES_JOBS, 0)):
            with self.subTest(job_path=job_path):
                responses = _responses()
                responses[job_path]["jobs"][index]["check_run_url"] = responses[DOMAIN_JOBS]["jobs"][0]["check_run_url"]
                with self.assertRaisesRegex(SnapshotError, "same check run to multiple required jobs"):
                    self.capture(responses)
