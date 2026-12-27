# Codex technical review issuer

The protected issuer captures the exact public pull-request candidate, runs a fresh Codex technical review, and posts the required GitHub App check when the review and evidence pass. GitHub enforces the production merge queue. Scientific selection and release authorization require separate decisions. [Current deployment](GOVERNANCE_REVIEW.md#current-deployment)

## Trust boundary

Deploy an independently reviewed copy on an issuer-controlled runner, outside the candidate repository checkout. Pin the issuer code, Python, Git, Codex CLI, reviewer configuration, and approved model. Set up a private, issuer-owned audit directory. Run the fresh Codex process under a dedicated unprivileged POSIX identity, with its own private home and separate Codex authentication. Verify that this identity cannot read the App signing key, issuer configuration or audit storage, installation credentials, or owner administration credentials. Keep the App signing key in organization-controlled custody. Keep short-lived installation tokens out of review inputs, shell arguments, environment variables, repository secrets exposed to PR jobs, and logs.

The issuer reads the fixed public repository and the open, non-draft PR targeting `main`. GitHub provides the base, head and test-merge commit. For a queued review, it also provides the merge-group workflow runs and a live queue ref. The issuer fetches the selected generated ref into a disposable bare repository with the credential helper and inherited Git configuration disabled. It verifies the fetched commit and ordered parents, reads its exact tree, and fingerprints the complete base-to-candidate binary patch. The issuer reviews those objects without checking out or executing proposed code.

GitHub stores checks against a commit SHA and can use head checks if the PR test merge has none. An already checked test merge could become another PR’s head. The candidate gate therefore relies on a mandatory merge queue. Admission reviews the PR test merge and writes an admission check to a single-parent head. Final review fetches the queue's distinct two-parent candidate and verifies that its ordered parents are the current PR base and head. GitHub could use the old result to admit a later PR that reuses a checked commit. Merging that PR requires a final review and CI on its distinct queue commit. A byte-identical regenerated queue commit retains the same GitHub status key.

For the final stage, the issuer requires successful genuine `merge_group` SCES and Domain runs, including all three platform jobs and their corresponding GitHub Actions check records, on that same candidate. The reviewer examines any workflow or validator changes in the exact diff. The issuer rechecks the queue, strict source-bound status rules, PR and queue evidence before issuance and successful completion. Changes to the base, head or queued commit require a new decision.

A new Codex process must return a structured decision after actual diff inspection. The issuer records the run identity, UTC interval, exact snapshot and patch SHA-256, and original trace digest. It verifies a fresh token bound to the verdict, a SHA-256 proof computed from the token and all captured bytes, and actual patch body or mode lines in successful command events. These are mechanical checks. The technical rationale and trusted review process establish the scope of the substantive review. The issuer accepts only the stream from its pinned launcher. A sufficient technical review covers the exact changes, including workflows, evidence controls, and the integrity of generated records. The issuer records bound findings and inconclusive decisions alongside the original trace and exits with a failure.

When reactivating an inactive publication, the issuer reads and checks each inherited qualification, claims payload, and withdrawal advisory within a per-release byte limit. It follows the exact qualification ancestry and stages only the predecessor at its tip. The staged evidence also has a byte limit. SCES requires a withdrawal advisory for every retained release while the publication is inactive. [Pinned SCES publication validator](https://github.com/software-commons/.github/blob/71bd4a3e651253ede1e4506e4db6781043ff4837/tools/sces/validate.py#L945-L956)

## Run before activation

Run this from the protected installation directory. Create the private audit directory before the first run.

```text
python -B -m tools.review_gate inspect 1 --state-dir /protected/codex-review-audit
python -B -m tools.review_gate review 1 --state-dir /protected/codex-review-audit --codex /protected/bin/codex --model APPROVED_MODEL
```

The first command captures the public Git objects and exact patch. The second exercises the reviewer on the local account. Add `--queue-admission` to exercise single-parent head validation. After GitHub produces a live merge-group run, use `--queue-run RUN_ID` to inspect the exact queued candidate and the GitHub CI records.

On the intended issuer host, exercise the protected runtime before App registration or live rule changes.

```text
python -B -m tools.review_gate review 1 --rehearsal-config /protected/config/rehearsal.json --queue-admission
```

Use the same `audit_dir`, `codex`, `codex_sha256`, `model`, `reviewer_uid`, `reviewer_gid`, and `reviewer_home` settings described below. The rehearsal configuration omits `app_id`. This runs the pinned Codex launcher under the dedicated reviewer account with the same staging permissions and network-disabled tool profile used for issuance. The audit record is marked as a rehearsal and the command neither reads a token nor writes a check. Verify the account, file access, and shell network boundaries with synthetic sentinels on the intended host. Inspect the effective model tool inventory with synthetic inputs and confirm it exposes only local inspection tools. The protected GitHub queue trial establishes live enforcement separately.

For issuance, run `python -B -m tools.review_gate review 1 --issuer-config /protected/config/review.json --queue-admission` and then a separate execution with `--queue-run RUN_ID` for the live group. Use an issuer-controlled POSIX account with authority to launch the process under the reviewer identity and assign the input group. Configure `app_id`, `audit_dir`, `codex`, `codex_sha256`, `model`, `reviewer_uid`, `reviewer_gid`, `reviewer_home`, and `commissioning_phase` in that private configuration. The reviewer UID, primary GID, and home must match a dedicated system account. The issuer launches Codex with a minimal environment and no supplemental groups. It stages the public inputs under the root-owned sticky temporary directory and grants the reviewer group read-only access. Use a pinned Codex CLI that supports scoped permissions profiles. Install the issuer-pinned, root-owned License model catalog outside the checkout. It preserves the approved direct shell model and disables its patch, experimental tools, and collaboration capabilities. The issuer checks the catalog digest and model before starting every protected review. On Linux, keep the required bubblewrap helper in a trusted system or issuer-controlled runtime path. The protected profile allows reads of minimal runtime paths, the exact pinned Codex executable, and that run's staged inputs. The executable remains visible when the Linux sandbox invokes it inside its namespace. The shell runs with network access disabled. The issuer also disables connected apps, plugins, web search, browser and computer use, image tools, subagents, goals, and interactive user-input tools for the protected launch. The trace validator rejects tool events outside the local inspection profile. Verify these boundaries on the actual host before commissioning.

Protected review stages a copy of the public SCES workflow and validator, SCES-1.0, and SCIRS-1.0 from an issuer-pinned policy bundle outside the checkout. The audit records the exact policy manifest, and the reviewer must prove inspection of the staged policy bytes separately from any selected SCES publication evidence.

A candidate that changes any coverage snapshot also supplies a protected read-only Git object archive. The operator builds it from the exact live head and trusted base and stores it as `HEAD.zip` beside `HEAD.json` in `/opt/software-commons-review/license-review-history-v1`. The private receipt identifies the repository, base, head, archive size, and SHA-256. The issuer binds its hash and ancestry, and the reviewer verifies the intermediate snapshot trees without checking out or executing their contents. The history proof is separate from the standards and publication evidence proofs.

The protected configuration selects one commissioning phase. Set `trial` for the isolated `codex-gate-trial` copy with Code Owner review disabled and zero ordinary approvals. Set `additive` on `main` while ruleset `27875276` requires Code Owner review and one ordinary approval. After authorized cutover, set `final` on `main` with numeric `authorized_cutover_ruleset` set to `27875276`, Code Owner review disabled, and zero ordinary approvals. The issuer binds the observed PR rule and phase to the review record and checks the same requirements again before posting and completing the check. Its owner GitHub CLI session uses read-only API calls for protection and target observations.

For changes to the protected workflow, evidence, tooling, or publication paths on `main`, receive separate owner authorization and pin the exact candidate SHA in the protected `authorized_control_merge` setting. Every `.gitattributes` file under `sces/` is protected because it can affect the bytes Git retains for evidence. Queue admission uses the test-merge SHA. Final review requires authorization for the live merge-group SHA. The issuer records the changed paths and supplied authorization in its audit and requires an exact match before reviewer launch or token access. Apply the trial's existing commissioning authorization to the isolated trial. This control authorization covers the reviewed change. Public dataset release requires the separate exact-artifact authorization.

The config and audit locations are outside Git working trees and owned by the issuer. Their ancestor directories must prevent another account from replacing the private files or directories. The issuer verifies the launcher path and hash before review. A protected credential provider streams a short-lived installation token on standard input. Before either updating a prior check or creating a new one, the issuer verifies that the token's complete repository listing contains exactly the expected repository name and numeric ID. A first issuance reads the token after a complete approval and fresh GitHub read. The issuer creates an in-progress check, verifies the App ID and target, and repeats the relevant checks before completing it successfully. The check and protected record distinguish admission from final review. [GitHub installation repository listing](https://docs.github.com/en/rest/apps/installations#list-repositories-accessible-to-the-app-installation)

Use the same protected audit directory for all issuers writing a given repository and check context so they share the writer lock. Before repeating a review on the same commit, the issuer reads the complete history for the exact App, context, and applicable head or merge-group commit. It preserves the prior check receipts, changes each completed passing check to failure, and confirms that no passing check remains before launching the isolated reviewer. GitHub treats `success`, `neutral`, and `skipped` as passing. A new review approval requires `success`. The isolated reviewer has no access to the installation token. [GitHub required check conclusions](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks) · [GitHub check-run updates](https://docs.github.com/en/rest/checks/runs#update-a-check-run)

The issuer authenticates the current pull, review phase, ordered Git parents, and scoped App before supersession. It enumerates all matching check suites and all check runs in each suite. It retires prior passing checks once the exact target and any supplied Git pins are authenticated. That happens before the issuer evaluates eligibility for a new approval, including GitHub mergeability, live branch rules, CI, evidence, and owner authorization. If Git can no longer prove a supplied pin, the issuer rejects the operation. To revoke an older approval independently, run the protected review command for the same phase with `--revoke-only --expected-merge EXACT_SHA`. Supply the test merge SHA for admission or the live merge-group SHA for final review. The issuer records the authenticated target, prior checks, and completed revocations in its protected audit directory. A fresh protected review and the applicable checks are required for a new approval.

## Standing commissioning authorization

On 2026-11-23, the Software Commons owner authorized the remaining commissioning and backlog integration for `software-commons/language-index` and `software-commons/license-index`. The scope covers protected-control and revised-candidate reviews, verified governance activation, protected merges, and cleanup of integrated or superseded work after its ancestry and evidence have been verified. The authorization ends when both commissioning and integration backlogs are cleared or the owner revokes it. [Signed owner decision](https://github.com/software-commons/language-index/blob/f65bd87528d82d78a38e6a06c39cd67c2b7c8107/docs/standing-commissioning-authorization.json)

During this authorization, the issuer operator may pin each exact current test-merge or live merge-group SHA under `authorized_control_merge` for a pull request listed in the signed grant. Configure `authorized_control_record` and `owner_grant_state` as absolute paths to private issuer-controlled files. The record binds the repository, pull request number, phase, head, base, diff, protected paths, and applicable evidence to the signed owner grant. The issuer checks the authenticated GitHub owner, grant signature, and active grant state before launching review and again before issuing the check. Changes to the grant document are protected control changes. Each SHA still requires its own independent technical review, applicable SCES scientific verification, and required CI. Dataset publication requires its own exact-artifact authorization.

For the separately authorized License Index validation performance work after bulk integration, the issuer also accepts the exact grant scope `license-index-validation-performance`. This grant can name only `software-commons/license-index` and ruleset `27875276`; its only actions are `review-protected-controls` and `merge-through-protected-queue`. It must enumerate the authorized pull request numbers. The same verified owner web-flow commit, protected state, exact candidate record, App review, merge-group CI, and separate publication decision remain mandatory. The legacy commissioning grant retains its original scope and checks.

The separate scope `license-index-v1-integration` covers only License Index [PR #159](https://github.com/software-commons/license-index/pull/159) under ruleset 27875276. It requires an active, GitHub-verified owner grant for protected-control review, revised-candidate review and protected queue integration. It cannot authorize issuer activation, any other repository or pull request, or publication. Each phase still requires its own exact protected record, successful CI and independent decision. The historical validation-performance grant alone cannot authorize the combined product change.

The issuer verifies the signed grant at `refs/heads/codex-owner/license-index-v1-integration-159` in `software-commons/language-index` against the protected owner record. A moved or missing ref blocks either review phase.

## Replaying the retained cutoff

Use the published SCES v1.0.1 checkout at `71bd4a3e651253ede1e4506e4db6781043ff4837` for current validation. When the incoming history includes the December 22 retained cutoff, place the original SCES checkout at `ab26f278422772f2d9e5d4dd016407d14372a710` beside it in a directory named `policy-sces-v1.0`. Both Domain validation jobs prepare these inputs. Pass the current checkout to `--policy` as usual.

Only commit `f1d8a62a9bc1201303b8ceb335fcb17737690802` on predecessor `654fbf12327d39c0380b8696a60a60b5d41539a5` uses the old validator. Replay checks the original 0.2.71 report and single claims file at the recorded commit time. A missing or changed bundle stops verification. Current sessions and new selections always use the adopted policy.

Count independently reviewed claims using the coverage code at each cutoff. For the retained snapshot, 9,359 latest dispositions carry the review label. Six were superseded, one was refuted and seven had overlapping research and review runs. The supported independent count is 9,345. Of these, the historical release selected 2,019.

## Owner activation

1. Register a private Software Commons GitHub App, install it on the owner-authorized Index repositories, and configure the isolated runner and signing-key custody. Mint each License Index issuance token with only License Index's repository ID in `repository_ids`. Grant repository Checks and Commit statuses write for the App check and its expected-source ruleset binding. Grant the default Metadata read permission. The App needs no code-write, administration, release, merge, or bypass authorization. [GitHub App registration](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app), [repository-scoped tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app), [expected check source](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets#require-status-checks-to-pass-before-merging).
2. Test an equivalent protected trial while the existing requirements on `main` stay active. Configure a mandatory queue with Merge and checks required for every entry. Set build concurrency and the minimum and maximum merge-group sizes to one. Bind all required contexts to their exact numeric App IDs. Retain required pull requests, the strict CI settings, deletion and force-push protection. The issuer requires explicit empty bypass lists for all active rulesets using an owner session. GitHub limits who can see bypass actors in the API. [Branch rules API](https://docs.github.com/en/rest/repos/rules), [merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue).
3. Show that head checks permit admission only and that GitHub requires the final App and CI successes on the exact group commit. Exercise missing, failed, fabricated, stale and wrong-source decisions. Cover a changed head, a changed base already contained in the head, retargeting, a removed or replaced queue ref, and reuse of a checked merge object as another PR’s head. Test unauthorized direct updates. Verify the integrated tree against the reviewed group. Confirm that the first queued commit triggers both workflow callers while the initial `main` lacks those files. [GitHub check placement](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks), [merge-group trigger](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#merge_group).
4. Record the live trial and issuer review. Activate the exact equivalent controls before replacing approving-review and code-owner requirements. Preserve mandatory pull requests, required SCES and registry validation, cross-platform checks, and protections against deletion, force-push and bypass. Keep a separate release-authorization decision.

### Repository-local trial

For a trial in this repository, prepare a separate, independently reviewed issuer copy pinned to `codex-gate-trial` and the `Software Commons / Codex technical review trial` check. Export the exact Git commit with replacement refs disabled and verify the archived file bytes. Prepare the production copy from the reviewed commit with its `main` and production context pins. Test branch, queue ref, context and App identity rejection in each copy.

Bind each ruleset to the matching numeric App ID. A trial with separate App identities uses distinct signing keys, installation-token providers, configurations and audit directories. Repository-scoped installation tokens can issue checks on more than one branch, so compare both installed identities and both ruleset bindings using the owner's view.

Seed the protected trial target from the production base before the workflow callers were introduced. Include the reviewed SCES and Domain workflow files in the first trial candidate and observe both checks on its pull-request and merge-group commits. Keep the trial observations separate from the owner's read of the active rules on `main`.

From the reviewed trial issuer copy, run `python -B -m tools.review_commission --gh-owner --pull 1 --commissioning-phase trial` to diagnose the current PR head and test merge. For trial admission, add `--app-id ID --admission-sha256 ADMISSION_DIGEST` to verify the decision on the PR head. Before issuing either trial decision the issuer records the owner-visible installation, permission and branch controls in `trial-controls.json`. It rechecks these observations before completing the check and requires the same controls for both decisions. GitHub may omit App visibility. An unreported value does not prove privacy or full installation scope. The publisher separately checks the actual token's repository scope. For production, select phase `additive` or `final` and include `--authorized-cutover-ruleset 27875276` for final observations. For the mandatory queue, add `--app-id ID --queue-run RUN_ID --admission-sha256 ADMISSION_DIGEST --decision-sha256 FINAL_DIGEST`. This observes both distinct App decisions and the CI results on the head and exact live queued candidate. To check the installation token's observed repository scope, add `--installation-token-stdin` and stream the short-lived token from the protected provider. GitHub may merge immediately after the final check succeeds. Preserve the issuer's pre-completion observations and check receipt, then compare the landed tree, PR timeline and GitHub check IDs with the retained records if the live ref has disappeared. The owner report and live enforcement trial remain separate commissioning records.

### Bounded capture for an isolated trial

For approval, an independently reviewed trial installation must add
`"trial_capture": "bounded-stream-v1"` to its protected issuer configuration.
This requires the trial branch and check pins above and
`"commissioning_phase": "trial"`. The production branch rejects the option.
The setting is unavailable in a rehearsal configuration. The public
`--stream-selection` flag remains restricted to inspection and rehearsal.

To prepare an offline copy from a complete, independently collected Git
repository, run the trusted tool from a separate reviewed checkout.
Supply an existing private output directory on a filesystem supporting
hard links on POSIX, or exclusive rename on Windows. Bind all three Git
IDs to the observed pull request before running the command.

    python -I -B tools/prepare_review_history.py REPOSITORY OUTPUT BASE_SHA HEAD_SHA HEAD_TREE_SHA

The tool checks the base ancestry, head tree, new snapshot origins and
every reachable object. It rereads the ZIP and verifies the object graph
before making `HEAD_SHA.zip` and then `HEAD_SHA.json` available. Existing
outputs are never replaced. Use a private, single-writer output directory.
A receipt collision leaves the verified ZIP in place. Discard unreceipted
outputs and check the receipt digest before consumption. Every new commit
must retain every parent snapshot with the same bytes and mode, including
across merges and later reversions. It rejects shallow input, edited or deleted
snapshots, inventories over 500,000 objects, individual objects over
256 MiB, expanded Git contents over 8 GiB and archives over 512 MiB.
Commit and tree objects are limited to 16 MiB each and 512 MiB combined,
including at most 64 MiB of commits. Graph traversal and snapshot expansion
also have independent work limits. Snapshot expansion across cached trees
allows 100,000 paths and 16 MiB of JSON-escaped path data in total, counting
directories and repeated prefixes. The format rejects submodule entries
anywhere in reachable history because it cannot verify external objects. Archive reproduction requires the same
Git object order and compatible compression settings and versions.
A local receipt provides no authentication. Use the protected collection
and independent review process for any installation. Do not run candidate
code as part of that process or place these outputs in a public checkout.

For coverage changes, a non-issuing `--stream-selection` inspection or
protected rehearsal requires a complete history archive up to 512 MiB.
Even without an issuer configuration, streamed inspection of a snapshot
change needs access to the protected archive and its matching receipt.
Use the offline preflight for local sizing without protected inputs.
The issuer verifies the protected receipt, ancestry identifiers, length and
digest before exposing a read-only temporary copy. Staging and proof
calculation recheck the bytes. Allow space for both the private spool and
the reviewer's staged copy. The reviewer must still verify Git ancestry
and the coverage inputs. Default production and `bounded-stream-v1` retain the
16 MiB history limit.

A separately reviewed isolated trial can opt into `"trial_capture":
"bounded-stream-history-v1"` in its protected configuration. This permits
the same 512 MiB history spool during trial admission and merge-group
review. Both phases require the existing trial branch, check and policy
pins. The admission binds the capture mode and history digest. Switching
modes requires a fresh admission, even when the patch is unchanged.
History proof, exact base and head checks, protected archive custody and
independent review still apply. This setting cannot enable production
issuance. No installation is activated by the repository change.

### Verifying large evidence selections

For up to 16,384 selected files, retain the individual SCES proof lines.
Above this limit, hash the same ordered lines with SHA-256, including one
ASCII LF after each line. Emit `sces-root-v1 FILECOUNT BATCHCOUNT HEXDIGEST`
with single spaces, decimal counts and lowercase hex. The issuer rebuilds
every nonce-bound batch from the exact bytes and checks the entire line
against output from a successful inspection command. Policy, history,
operation and qualification proofs remain separate. This verifies input
coverage. The reviewer must also evaluate the content and release lineage.

### Repeating the isolated trial with the proposed reviewer

The root-owned installation at `/opt/software-commons-review/trial-170-r2/tools`
selects a single historical fixture. Its allowed head is
[`be1ccccd`](https://github.com/software-commons/license-index/commit/be1ccccd77a163dbb3daec0000793ca2929f3762)
over [`c0d7e62a`](https://github.com/software-commons/license-index/commit/c0d7e62a206c8e6a90933d01c0b5aa06cfa393af).
Use the trial setting `bounded-stream-history-v1`, rule 30011200, the
independent trial check and a separate `audit/trial-170-r2` directory.
The installation reads the historical SCES 1.0 selection and five jobs
from that fixture. The separate release staging job remains mandatory
for main. Reject a different fixture, check, App or production setting.

Compare all installed Python sources, the reader manifest and the public
policy manifest byte for byte between roles. The v3 policy manifest binds
the two SCES revisions, SCIRS 2.0, the action review protocol, validator,
schemas and interpreter. Retain separate deployment hashes because the
audit directory and capture role differ. A `commissioning_capture` exercises
the operator, frozen history and evidence proofs on the isolated target.
Require independent verification of the trial admission and queue receipts,
stale-target refusal and signed landing before production activation.
Keep production suspended during the trial. Preserve those receipts after
retiring the trial branch.

### Production capture

The separate production setting `"production_capture": "bounded-production-history-v1"`
requires final commissioning on License Index main under ruleset 27875276,
App 5893334 and installation 185134053. Never combine it with trial settings.
Only activate a reviewed issuer build after verifying private App visibility,
selected repositories, target-only token scope, mandatory CI, protected
control authorization and isolated failure tests. Pin the same build and
configuration for admission and merge-group review. A change requires a
new admission. Use the bounded stream limits below and a 512 MiB history
spool. No diagnostic selection override or fallback is allowed. Both phases
retain independent review and exact evidence proofs. Shared audit field
names with a trial prefix describe the retained controls and admission
index. The production capture field distinguishes the authorization scope.
Use `review_commission --production-stream` with the protected head admission
digest and a target-only token. Supply the independent queue decision digest
and run ID for the second observation. A matching observation cannot establish
live enforcement. Confirm private visibility and the exact selected repositories
in the administrator interface when GitHub omits visibility.

Both production phases require the complete frozen history archive even
when the patch changes no coverage snapshots. An absent history digest
cannot bind admission to the queue. Retain the checked job and check-run
IDs, conclusions, App, suite, commit and workflow attempt for each job.
The inspection capture alone has no authority. Compare its candidate,
parents and tree against GitHub and the authenticated control record.

The independent assessment binds the exact commissioning record through
`qualification_sha256`. Store those bytes as `qualification-<digest>.json`
under the protected audit root. Before launching the reviewer, the
protected parent must supply a `confirm_operation` callable. Only answer
its new challenge after inspecting the private, active installation and
both selected repositories in the authenticated administrator interface.
Use the actual beginning of that observation in UTC seconds. Never
reuse a response. Require separate observations before review, check
creation and completion. After each blocking confirmation, recheck the
live pull, queue identity where applicable, workflow attempts, jobs,
queue parameters and authority before dispatch. Reconcile any interrupted
write against its journal before retrying. No token or key belongs in the
operator reply.
The protected provider must validate the returned credential and supply
its value and verified scope separately. The only allowed repository is
License Index with metadata read and checks write. Reconcile previous
production checks in a separate operation before requesting admission.
Bind the assessment deadline, installation and target in the commissioning
record. Require both the original test merge and the exact protected
selection, patch, frozen history and handoff in both phases.
This profile is restricted to the two signed grants for PR 159.
New grants require their own independent review.

The isolated reviewer receives `admission-ci.json`, `capture.json`,
`trial-controls.json`, `qualification.json` and `operation.json` in
addition to history, policy, patch and evidence. The operation records
the live signed grant checks and a target-specific operator exchange.
Require separate nonce-bound proofs for the live files, commissioning
and operator record. The verdict must bind both additional digests.
Verify the independent decision and both write receipts after the fact.
An admission cannot certify a future merge group or a later write.

Keep the issuer audit directory fixed. A private operator-owned
`production-stream.json` must bind a new activation ID, the current
independent review digest and the SHA-256 of the canonical encoded
`production_build` result. The operator retains the authentic independent
approval as `review-<digest>.json` in the same protected directory.
The issuer verifies the review digest, repository, capture mode, execution
identifier, approval and exact build identity. The operator is responsible
for authenticating that review, the deployment environment and the App
observation. A hash alone cannot establish independence. Include the exact installation and private repository
scope observation, timestamped in UTC epoch seconds. The observation
expires after 24 hours. Changing any receipt field invalidates admission.
Do not issue while the installation is changing or if any independent
prerequisite is missing. Retain the reviewed build, complete receipt,
operator evidence and controller configuration outside the checkout.

For App 5893334, a protected write records its target, phase and decision
digest before contacting GitHub. A retirement records the digest of the
complete set of prior checks. The audit retains each request digest and
returned check identity. The writer removes `write-unresolved.json` only
after persisting the verified outcome. A suspended rollback uses a separate
`rollback-unresolved.json` marker and cannot clear the original incident.

If either marker survives, stop normal scheduling. Use its target SHA to
enumerate every App suite and matching check run, including pending checks,
even for closed pulls and vanished queue references. Compare each request,
response, decision, admission index and issued receipt with GitHub. A missing
response or an empty listing cannot establish that a write failed. Keep
issuance suspended while any result remains ambiguous. Under the exclusive
writer lock, the authenticated operator must retain the incident record,
remote observations and resolution before archiving the marker outside the
active marker paths. Never remove a marker merely to retry.

For rollback, stop scheduling reviews and create `issuance-suspended` in
the protected audit directory. Wait for the serialized writer to exit.
Inventory head and queue targets from the audit and reconcile them with
the live checks. Run protected revocation for each exact target, including
in-progress checks. If any target cannot be confirmed, keep issuance
suspended until the installation operator reconciles the outstanding checks.
Verify that no passing or pending check remains. Retain all admission
records for audit. Mark the deployment inactive and permanently
retain a private `retired-<activation_id>` marker in the same audit directory.
An API request already in flight may finish after suspension. Record any
unresolved targets, including disappeared queue refs, and keep the suspension
marker until every outstanding write and target is reconciled. Never restart an older
binary that ignores the suspension marker. Restore a reviewed build only
after reconciliation, with a fresh activation ID and fresh admissions.
Removing the capture option with an existing deployment receipt fails closed.

The trial records the exact pull-request workflows, attempts, job IDs and
linked GitHub Actions checks in `admission-ci.json`. The digest is part of
the admission and queue review scope. Both reviews require the same base,
head, source branch and successful checks. A changed attempt requires fresh
admission. The final review also checks the separate merge-group jobs.
Revocation remains available without a passing workflow.

These checks do not commission an installation. Before activating a trial,
verify the workflow pins, installation identity, permissions, repository
scope and branch rules independently. An inspection has no authority to
issue a check or enter the merge queue.

For admission, supply `--queue-admission --expected-head HEAD_SHA --expected-merge TEST_MERGE_SHA`.
For the separate merge-group review, supply
`--queue-run RUN_ID --expected-merge QUEUE_SHA`. Use the normal protected
issuer configuration, isolated reviewer, policy and history inputs, and
repository-scoped token provider in each phase. Every target requires a
fresh review. A prior passing check is retired under the usual procedure.
A subsequent queue capture uses a fresh directory and must produce the
same tree as the revocation observation.

Keep the same private issuer state for both phases. Before completing the
pending check, the issuer saves a private index of at most 16 KiB linking
the check ID to the full audit decision. Final review streams the decision
to verify its digest. It requires one successful admission in the history
and the same current check under the commissioning freshness rules.
The App, pull, head, base, test merge, commissioning approval, evidence
policy and reviewer policy must still match. The final review also requires
the same Git tree, patch digest, protected paths, selected evidence digest
and coverage history digest (including whether history was supplied).
A changed input or a legacy index without these bindings requires fresh
admission. The queue reviewer uses a distinct execution. The issuer
rechecks the admission before publishing. Missing records require fresh
admission. Revocation remains available independently.

Selection processing shares a 4 GiB allowance across graph reads and claim
reconstruction, with a cooperative 900 second deadline checked during
processing and before return. Single-file claim payloads have a 128 MiB
ceiling as both active releases and predecessors. Multipart releases retain
the 96 MiB part limit. Reserved SCES directory roots cannot be blobs.

The active review deadline is the earliest UTC revalidation date among
the selected claims, supporting premises, supporting sources and their
upstream sources. Both capture paths check it. A streamed active receipt
records it as `selection.revalidation_due`. Context links and withdrawn
archives do not set a live deadline. The issuer rechecks the deadline
before review, after verifying the target and immediately before each
approval write. The exact instant is inclusive. If it passes while a
check is pending, stop and reconcile the pending check. A completed check
does not extend the evidence lifetime.

The installed policy must verify the publication state. Diagnostic proposal
overrides are prohibited for issuance. The historical active-only trial
did not commission changes to the withdrawal path. Qualify the revised
issuer separately before deploying it.

For withdrawal, authenticate the selected base and its exact report,
require retained release bytes and complete advisory coverage, and check
the affected references. Hand off the base selection under its review
alias, new advisories, affected claim records and corresponding archived
bundles. A verified inactive state has no selected claims or frozen
selection. A later inactive change must preserve the advised archive.
For reactivation, require the new selection to identify the unique
withdrawn tip for its dataset, include that tip's evidence and verify
the full active graph against the frozen source. Each transition requires
fresh admission and separate final review bound to the exact candidate.

A failed capture stops the trial. There is no automatic
fallback. The per-tree inventory limit is 64 MiB, the patch limit is
640 MiB, the object stream limit is 2 GiB and the selected handoff limit
is 300,000 files and 1 GiB. Additional graph, proof and runtime limits
still apply. The combined historical and successor patch exceeds 512 MiB.
The 640 MiB ceiling applies only to that stream class. Every byte of the
base-to-candidate patch still enters the review and its digest. The
history archive retains its separate 512 MiB ceiling. Provide private temporary storage for the verified spool and
the individual reviewer files.

The receipt records the original issuer's size checks for comparison.
It carries no approval. The trial binding includes the capture mode and
receipt digest, and the reviewer must still supply the exact inspection
proofs and an independent verdict. Retain both trial decisions and the
live enforcement evidence required above. Passing fixture tests confers
no deployment, production or publication authority.

### Isolated queue trial on 2026-12-20 UTC

[PR #156](https://github.com/software-commons/license-index/pull/156) exercised
the positive path on `trial/queue-stream-427`. The isolated issuer used the
reviewed export from `105dc465e984cd1c57586ffef2900e21988d0643` with trial
branch, App, check name, ruleset and historical workflow pins. The historical
Domain workflow runs release staging inside Registry validation. Its job
inventory applies only to workflow tree `5d8ad5bbbb5d8c486c95a5f3c172881f5af10fa5`.

| Observation | GitHub evidence |
| --- | --- |
| Head admission | [Check 156079276755](https://github.com/software-commons/license-index/runs/156079276755) on `a45d2ba1b77f294e021e613148780b3128545846` |
| Queue CI | [Domain](https://github.com/software-commons/license-index/actions/runs/50582954312) and [SCES](https://github.com/software-commons/license-index/actions/runs/50582954652) |
| Final review | [Check 156082768575](https://github.com/software-commons/license-index/runs/156082768575) on `0c54380e71436b1e5a99676a7b2bd72541cbda20` |
| Landed commit | [Queue commit](https://github.com/software-commons/license-index/commit/0c54380e71436b1e5a99676a7b2bd72541cbda20) at 05:03:50 UTC, tree `c3290378e352de6779a095220ec8ee4e44a8640a` |

The protected receipts recorded distinct executions and decision digests.
The final decision referenced the admission execution. Both recorded the
same base, head, tree, patch, SCES evidence, review history, admission CI,
trial controls and review policy. GitHub landed the exact queue commit with
base `271578957d321eb310b0ec1f7bc00a00486ff5ac` and the reviewed head as its ordered parents.

This result covers one successful isolated merge. The token scope check
confirmed License Index only. The API omitted App visibility and the full
installation repository list. Those settings still require owner verification.
The trial does not establish negative enforcement cases, production capacity
for a consolidated evidence migration, or authorization to change production
controls or publish a release.
