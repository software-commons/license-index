"""Read-only comparison of GitHub review-gate commissioning observations."""

from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
import os
import re
import subprocess
import sys

from .records import encode
from .review_gate import ACTIONS_APP_ID, APP_TOKEN, CHECK_NAME, CI_CONTEXTS, require_queue_rules
from .review_protection import PHASES, ApprovalRule, commissioning_policy, observed_approval
from .review_queue import capture_admission_observation, capture_queue_observation
from .review_snapshot import (
    BASE_REF, REPOSITORY, REPOSITORY_ID, GitHub, SnapshotError, complete_rows, token_is_target_only,
)

ORGANIZATION = REPOSITORY.split("/", 1)[0]
APP_PERMISSIONS = {"checks": "write", "statuses": "write", "metadata": "read"}
LATEST_CHECKS = "/check-runs?filter=latest&per_page=100"
MAX_AGE = timedelta(days=7)
DECISION_SHA = re.compile(r"[0-9a-f]{64}")
APP_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class OwnerGitHub(GitHub):
    """Use the host's existing GitHub CLI identity for GET requests only."""

    def _get_json(self, path):
        command = [
            "gh", "api", "--hostname", "github.com", "--method", "GET",
            "-H", "Cache-Control: no-cache", path.lstrip("/"),
        ]
        try:
            response = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={**os.environ, "GH_PROMPT_DISABLED": "1"}, timeout=30, check=False,
            )
            if response.returncode == 0:
                return json.loads(response.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        raise SnapshotError(f"GitHub CLI could not supply owner-readable commissioning data for {path}")


def read_protection(github, sources, *, rules=None):
    repo_path = f"/repos/{REPOSITORY}"
    if rules is None:
        rules = github._get_json(f"{repo_path}/rules/branches/{BASE_REF}?per_page=100")
    if not isinstance(rules, list) or len(rules) >= 100 or not all(isinstance(rule, dict) for rule in rules):
        raise SnapshotError("The applied branch rules could not be read completely")
    identifiers = {rule.get("ruleset_id") for rule in rules}
    if any(type(value) is not int or value <= 0 for value in identifiers):
        raise SnapshotError("An applied branch rule lacks a ruleset ID")
    sets = {value: github._get_json(f"{repo_path}/rulesets/{value}") for value in sorted(identifiers)}

    seal = all(
        isinstance(item, dict) and item.get("id") == key and item.get("enforcement") == "active"
        and item.get("target") == "branch" and item.get("bypass_actors") == []
        for key, item in sets.items()
    ) and bool(sets)
    types = {rule.get("type") for rule in rules}
    approval = observed_approval(rules)
    configured_sources = {}
    for name, integration in sources.items():
        matches = [
            (check.get("integration_id"), policy.get("strict_required_status_checks_policy"),
             policy.get("do_not_enforce_on_create"))
            for rule in rules
            if rule.get("type") == "required_status_checks"
            for policy in [rule.get("parameters") or {}]
            for check in (policy.get("required_status_checks") or [])
            if check.get("context") == name
        ]
        configured_sources[name] = {
            "expected_app_id": integration,
            "observed_app_ids": [match[0] for match in matches],
            "strict_source_bound": len(matches) == 1 and integration is not None and all(
                type(app) is int and app == integration and strict is True and waive is False
                for app, strict, waive in matches
            ),
        }
    return {
        "ruleset_ids": sorted(identifiers),
        "merge_queues": [{"ruleset_id": rule.get("ruleset_id"),
                          "parameters": deepcopy(rule.get("parameters"))}
                         for rule in rules if rule.get("type") == "merge_queue"],
        "active_rulesets_explicitly_without_bypass": seal,
        "pull_request_required": "pull_request" in types,
        "deletion_blocked": "deletion" in types,
        "force_push_blocked": "non_fast_forward" in types,
        "approval": asdict(approval) if approval is not None else None,
        "contexts": configured_sources,
    }


def read_installation(github, scope_github, app_id, owner_session):
    permissions = APP_PERMISSIONS.copy()
    result = {
        "requested_app_id": app_id,
        "expected_repository_permissions": permissions,
        "organization_installation_count": None,
        "installation_id": None,
        "configuration_matches": False,
        "app_visibility": "not-observed",
        "token_scope": "not-observed",
        "token_scope_proves_app_identity": False,
        "full_installation_repository_selection_proven": False,
        "problems": [],
    }
    problems = result["problems"]
    if not owner_session:
        problems.append("Owner-readable organization installation data is required")
        return result
    installations = complete_rows(github._get_json(f"/orgs/{ORGANIZATION}/installations?per_page=100"), "installations")
    result["organization_installation_count"] = len(installations)
    if app_id is None:
        problems.append("The expected Codex review App ID has not been configured")
        return result
    candidates = [install for install in installations if install.get("app_id") == app_id]
    if len(candidates) != 1:
        problems.append("Exactly one installation of the expected App must exist in the organization")
        return result
    install, = candidates
    result["installation_id"] = install.get("id")
    if ((install.get("account") or {}).get("login") != ORGANIZATION or install.get("target_type") != "Organization"
            or type(install.get("id")) is not int or install["id"] < 1):
        problems.append("The installation target is not the Software Commons organization")
    if install.get("repository_selection") != "selected":
        problems.append("The App installation must use selected repositories")
    if "suspended_at" not in install or install["suspended_at"] is not None:
        problems.append("The App installation is suspended or its active state is unavailable")
    if install.get("permissions") != permissions:
        problems.append("The installation permissions differ from the approved minimal permissions")
    slug = install.get("app_slug")
    if not isinstance(slug, str) or not APP_SLUG.fullmatch(slug):
        problems.append("GitHub supplied no verifiable App slug")
    else:
        app = github._get_json(f"/apps/{slug}")
        if (not isinstance(app, dict) or app.get("id") != app_id
                or (app.get("owner") or {}).get("login") != ORGANIZATION):
            problems.append("GitHub did not confirm ownership of the App by Software Commons")
        else:
            visibility = app.get("public")
            result["app_visibility"] = {True: "public", False: "private"}.get(visibility, "unreported")
            if visibility is True:
                problems.append("The expected App is configured as public")
    result["configuration_matches"] = not problems
    if scope_github is None:
        problems.append("The installation token's repository scope has not been observed")
    else:
        if token_is_target_only(scope_github, REPOSITORY_ID, REPOSITORY):
            result["token_scope"] = "target-only"
        else:
            result["token_scope"] = "mismatch"
            problems.append("The installation token did not list only License Index")
    return result


def completed_at(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def observe_check(rows, classic, commit, name, app_id, now, *, decision=None, decision_required=False):
    checks = [check for check in rows if check.get("name") == name]
    matching = [check for check in checks if check.get("head_sha") == commit
                and type(app_id) is int and app_id > 0
                and type((check.get("app") or {}).get("id")) is int
                and (check.get("app") or {}).get("id") == app_id
                and type(check.get("id")) is int and check["id"] > 0]
    observation = {
        "classification": "missing",
        "check_run_ids": [check.get("id") for check in checks],
        "other_source_runs_present": bool(len(checks) > len(matching)),
        "classic_status_present": any(str(item.get("context", "")).casefold() == name.casefold() for item in classic),
    }
    if not matching:
        if checks:
            observation["classification"] = "wrong-source-or-commit"
        return observation
    if len(matching) != 1:
        observation["classification"] = "ambiguous"
        return observation
    check, = matching
    stamp = completed_at(check.get("completed_at"))
    if check.get("status") != "completed":
        classification = "pending"
    elif check.get("conclusion") != "success":
        classification = "not-successful"
    elif stamp is None or stamp > now or now - stamp > MAX_AGE:
        classification = "stale-or-invalid-time"
    elif decision_required and decision is None:
        classification = "decision-digest-unchecked"
    elif decision is not None and check.get("external_id") != decision:
        classification = "wrong-decision"
    elif observation["classic_status_present"]:
        classification = "matching-check-with-classic-status"
    else:
        classification = "matching-success"
    observation.update(classification=classification, completed_at=check.get("completed_at"), id=check.get("id"))
    return observation


def current_checks(github, commit):
    path = f"/repos/{REPOSITORY}/commits/{commit}"
    runs = complete_rows(github._get_json(path + LATEST_CHECKS), "check_runs")
    statuses = complete_rows(github._get_json(path + "/status?per_page=100"), "statuses")
    return runs, statuses


def read_checks(github, snapshot, sources, now, decision, *, admission=None, queue=None):
    results = {}
    targets = {"head": (snapshot.head, admission), "test_merge": (snapshot.merge, None if queue else decision)}
    if queue:
        targets["queue"] = (queue["merge"], decision)
    for name, (commit, digest) in targets.items():
        runs, statuses = current_checks(github, commit)
        results[name] = {
            "commit": commit,
            "contexts": {
                context: observe_check(
                    runs, statuses, commit, context, app, now,
                    decision=digest if context == CHECK_NAME else None, decision_required=context == CHECK_NAME,
                )
                for context, app in sources.items()
            },
        }
    return results


def require_trial_ci(github, head, admission_ci, queue, *, checks=None):
    """Require the exact Actions jobs to be the current, unambiguous required checks."""
    targets = [("head", head, admission_ci)]
    if queue is not None:
        targets.append(("queue", queue["merge"], queue))
    for target, commit, evidence in targets:
        if checks is None:
            require_current_jobs(target, commit, evidence, *current_checks(github, commit))
        else:
            _require_job_ids(target, evidence, checks[target]["contexts"])


def require_current_jobs(target, commit, evidence, runs, statuses):
    """Use the same latest check and status responses as the decision being verified."""
    now = datetime.now(timezone.utc)
    contexts = {name: observe_check(runs, statuses, commit, name, ACTIONS_APP_ID, now)
                for name in CI_CONTEXTS}
    _require_job_ids(target, evidence, contexts)


def _require_job_ids(target, evidence, contexts):
    for name in CI_CONTEXTS:
        ids = [workflow["jobs"][name]["check_run_id"] for workflow in evidence["workflows"].values()
               if name in workflow["jobs"]]
        current = contexts[name]
        if (len(ids) != 1 or type(ids[0]) is not int or ids[0] <= 0
                or current["classification"] != "matching-success"
                or current["other_source_runs_present"] or current["check_run_ids"] != ids):
            raise SnapshotError(f"Required {target} CI does not match the exact current job: {name}")


def control_findings(controls, policy):
    findings = [
        *[f"Branch control unconfirmed: {name}" for name, confirmed in controls.items()
          if type(confirmed) is bool and not confirmed],
        *[f"Exact strict ruleset binding unconfirmed: {name}" for name, context in controls["contexts"].items()
          if not context["strict_source_bound"]],
    ]
    approval = controls["approval"]
    if approval is None or not policy.matches(ApprovalRule(**approval)):
        findings.append(f"Code Owner and ordinary approval requirements do not match commissioning phase {policy.phase}")
    return findings


def trial_controls(github, app_id, policy):
    """Owner-readable prerequisites only. The publisher checks the actual token separately."""
    sources = {**dict.fromkeys(CI_CONTEXTS, ACTIONS_APP_ID), CHECK_NAME: app_id}
    controls = read_protection(github, sources)
    findings = control_findings(controls, policy)
    if findings:
        raise SnapshotError("; ".join(findings))
    installation = read_installation(github, None, app_id, True)
    if installation["configuration_matches"] is not True:
        raise SnapshotError("Trial App installation configuration could not be confirmed")
    return {"protection": controls, "installation": {key: installation[key] for key in (
        "requested_app_id", "installation_id", "expected_repository_permissions", "app_visibility")}}


def preflight(github, *, pull, app_id=None, decision=None, owner_session=False, scope_github=None,
              queue_run=None, admission=None, now=None, phase, authorized_cutover_ruleset=None, production_stream=False):
    if app_id is not None and (type(app_id) is not int or app_id <= 0 or app_id == ACTIONS_APP_ID):
        raise SnapshotError("Supply the numeric ID of a dedicated App, separate from GitHub Actions")
    if decision is not None and not DECISION_SHA.fullmatch(decision):
        raise SnapshotError("Supply the lowercase SHA-256 of the protected review decision")
    if queue_run is not None and (app_id is None or admission is None or decision is None or decision == admission
                                  or not DECISION_SHA.fullmatch(admission)):
        raise SnapshotError("Queue commissioning requires an App ID and distinct admission and final decision SHA-256 values")
    if production_stream and not (
            phase == "final" and BASE_REF == "main" and REPOSITORY == "software-commons/license-index"
            and app_id == 5893334 and authorized_cutover_ruleset == 27875276
            and owner_session and scope_github is not None and admission is not None
            and CHECK_NAME == "Software Commons / Codex technical review"):
        raise SnapshotError("Production observation requires the exact protected deployment and admission")
    trial_head = (phase == "trial" or production_stream) and queue_run is None
    if admission is not None and queue_run is None and (
            not trial_head or app_id is None or decision is not None or not DECISION_SHA.fullmatch(admission)):
        raise SnapshotError("Head-only commissioning requires a trial App and a single admission digest")
    if trial_head and decision is not None:
        raise SnapshotError("Use the admission digest for an isolated trial head")
    now = now or datetime.now(timezone.utc)
    snapshot = github.get_pull(pull)
    policy = commissioning_policy(REPOSITORY, BASE_REF, phase, authorized_cutover_ruleset)
    sources = {**dict.fromkeys(CI_CONTEXTS, ACTIONS_APP_ID), CHECK_NAME: app_id}
    controls = read_protection(github, sources)
    install = read_installation(github, scope_github, app_id, owner_session)
    queue = None
    if queue_run is not None:
        require_queue_rules(github, app_id, policy=policy)
        queue = capture_queue_observation(github, snapshot, queue_run, actions_app_id=ACTIONS_APP_ID)
    trial_ci = trial_tree = None
    if (phase == "trial" or production_stream) and app_id is not None:
        from .preflight_review_pull import inspect_pull, inspect_queue
        if not queue:
            require_queue_rules(github, app_id, policy=policy)
        trial_ci = capture_admission_observation(github, snapshot, actions_app_id=ACTIONS_APP_ID)
        if queue:
            receipt = inspect_queue(github, pull, queue["merge"], queue_run)
            if receipt["queue"] != queue or receipt["pull"] != asdict(snapshot):
                raise SnapshotError("Trial queue capture differs from the commissioned target")
        else:
            receipt = inspect_pull(github, pull, snapshot.merge)
            if receipt["snapshot"] != asdict(snapshot):
                raise SnapshotError("Trial pull capture differs from the commissioned target")
        if production_stream:
            from .qualification import POLICY_DIGEST
            from .review_evidence import POLICY_DIGEST as installed
            if (install["installation_id"] != 185134053 or receipt["selection"]["proposed_parts"] is not False
                    or receipt["selection"]["policy_sha256"] != installed or installed != POLICY_DIGEST):
                raise SnapshotError("Production installation or selection policy mismatch")
        trial_tree = receipt["tree"]
    checks = read_checks(github, snapshot, sources, now, decision, admission=admission, queue=queue)
    if github.get_pull(pull) != snapshot:
        raise SnapshotError("The GitHub review target changed during commissioning")
    if read_protection(github, sources) != controls:
        raise SnapshotError("The live branch rules changed during commissioning")
    if trial_ci is not None:
        if capture_admission_observation(github, snapshot, actions_app_id=ACTIONS_APP_ID) != trial_ci:
            raise SnapshotError("Trial admission workflows changed during commissioning")
        if not queue:
            require_queue_rules(github, app_id, policy=policy)
    if queue_run is not None:
        current = capture_queue_observation(github, snapshot, queue_run, actions_app_id=ACTIONS_APP_ID)
        if current != queue:
            raise SnapshotError("The merge queue candidate or workflow changed during commissioning")
        # Enforce the queue policy independently of the observed control snapshot.
        require_queue_rules(github, app_id, policy=policy)

    if trial_ci is not None:
        require_trial_ci(github, snapshot.head, trial_ci, queue, checks=checks)
    findings = [*control_findings(controls, policy), *install["problems"]]
    if production_stream and read_installation(github, scope_github, app_id, owner_session) != install:
        raise SnapshotError("Production installation changed during commissioning")
    if queue or trial_head:
        for check_target in (("head", "queue") if queue else ("head",)):
            for context, check in checks[check_target]["contexts"].items():
                if context == CHECK_NAME and (
                        check["other_source_runs_present"] or len(check["check_run_ids"]) != 1
                        or check["classic_status_present"]):
                    findings.append(f"Ambiguous {check_target} review source")
                if check["classification"] != "matching-success":
                    findings.append(f"Required {check_target} check {context}: {check['classification']}")
    else:
        for context in CI_CONTEXTS:
            merged = checks["test_merge"]["contexts"][context]
            if merged["classification"] != "matching-success":
                head = checks["head"]["contexts"][context]["classification"]
                findings.append(
                    f"Expected CI result unconfirmed on test merge: {context} ({merged['classification']}; head: {head})"
                )
        review = checks["test_merge"]["contexts"][CHECK_NAME]["classification"]
        if review != "matching-success":
            findings.append(f"Exact review check on test merge: {review}")
        head_review = checks["head"]["contexts"][CHECK_NAME]
        if head_review["check_run_ids"] or head_review["classic_status_present"]:
            findings.append("A review check or same-name status exists on the raw PR head")
    return {
        "repository": REPOSITORY,
        "base_ref": BASE_REF,
        "observed_at": now.isoformat(),
        "snapshot": asdict(snapshot),
        "mode": "mandatory-merge-queue" if queue else "production-head" if production_stream else "trial-head" if trial_head else "test-merge-diagnostic",
        "trial_head_ci": trial_ci,
        "trial_candidate_tree": trial_tree,
        "commissioning_phase": phase,
        "queue_ci": queue,
        "status": "blocked" if findings else "matching-observations",
        "live_branch_enforcement_proven": False,
        "approval_cutover_authorized": False,
        "owner_verifications_remaining": [
            "Confirm private App visibility in GitHub settings if the API did not report it",
            "Confirm the full installation repository selection in GitHub settings",
            "Verify live branch enforcement on positive and negative cases before replacing any protection",
        ],
        "protection": controls,
        "app_installation": install,
        "checks": checks,
        "findings": findings,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pull", type=int, default=1)
    parser.add_argument("--commissioning-phase", required=True, choices=PHASES)
    parser.add_argument("--authorized-cutover-ruleset", type=int, help="Owner-authorized production ruleset for final observations")
    parser.add_argument("--app-id", type=int, help="Expected dedicated GitHub App ID")
    parser.add_argument("--decision-sha256", help="SHA-256 of the protected review decision")
    parser.add_argument("--queue-run", type=int, help="GitHub Actions run ID on the live merge group")
    parser.add_argument("--admission-sha256", help="Protected admission digest for a trial head or final queue run")
    parser.add_argument("--production-stream", action="store_true",
                        help="Observe final License Index streaming admission or queue checks")
    parser.add_argument("--gh-owner", action="store_true", help="Use the existing organization owner GitHub CLI session")
    parser.add_argument("--installation-token-stdin", action="store_true",
                        help="Read a short-lived installation token over standard input for repository-scope inspection")
    args = parser.parse_args(argv)
    try:
        scope = None
        if args.installation_token_stdin:
            if args.app_id is None or not args.gh_owner:
                parser.error("installation token inspection also requires --app-id and --gh-owner")
            token = sys.stdin.readline(4096).strip()
            if not APP_TOKEN.fullmatch(token):
                raise SnapshotError("Expected a GitHub App installation token")
            scope = GitHub(bearer=token)
        result = preflight(OwnerGitHub() if args.gh_owner else GitHub(), pull=args.pull, app_id=args.app_id,
                           decision=args.decision_sha256, owner_session=args.gh_owner, scope_github=scope,
                           queue_run=args.queue_run, admission=args.admission_sha256, phase=args.commissioning_phase,
                           authorized_cutover_ruleset=args.authorized_cutover_ruleset,
                           production_stream=args.production_stream)
        sys.stdout.buffer.write(encode(result))
        return 0 if result["status"] == "matching-observations" else 1
    except (OSError, SnapshotError, TypeError, ValueError, KeyError, AttributeError) as error:
        parser.exit(1, f"review commissioning: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
