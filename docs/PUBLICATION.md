# Publication control

Canonical publication uses the exact selected SCES artifacts and an authorized release decision on a protected source revision. Every additional consumer format needs a reviewed claim-to-output mapping. The index includes no workflow with repository write permissions to publish releases.

## Offline validation

From a complete checkout, run the following with the protected base commit,
the pinned policy directory, the retained SPDX archive and the retained
publisher rights directory.

When the validation range includes the retained 0.2.71 snapshot, place
the original SCES checkout in `policy-sces-v1.0` beside the current
policy directory. Pass the current policy directory to `--policy`. See
[Replaying the retained cutoff](CODEX_GATE.md#replaying-the-retained-cutoff)
for both commit pins and the exact historical boundary.

    python -I -B tools/run_isolated.py index validate --schema --base BASE_SHA --policy POLICY_DIR --spdx-archive SPDX_FILE --rights-root RIGHTS_DIR --parallel-sces

The optional `--parallel-sces` overlaps active and historical evidence
validation. Both checks must succeed. Use it when there is enough memory
for two validators. Omit it to run them sequentially. Only historical
snapshots with the exact same SPDX manifest can use the current local
archive. A different manifest needs its own replay to establish that
snapshot as an SPDX baseline. Local verification does not refresh
publisher evidence or replace required hosted checks.

## Candidate release

1. Freeze a source commit containing the exact registry entities, source revisions, claims, dependency links, acquisition evidence, and verification records used in the release.
2. Verify the two distinct Codex executions and directly inspect their source acquisition records. Resolve blocking adversarial findings before selection.
3. Write the publication selection and run the pinned SCES builder and validator. Record an immutable coverage snapshot using the checked selection counts and the exact prior assessment reference. Validate the registry and reproduce the consumer output.
4. Open a governed release pull request. Require SCES and registry validation and the commissioned Codex admission and final merge-group decisions. Preserve the frozen source commit in the integrated Git history through the protected merge queue.
5. Stage from the integrated publication commit on the protected default branch. Verify protection for the intended versioned release tag and obtain the separate owner decision before publishing the exact checked assets.

The repository keeps evidence and domain gate configuration, review requirements, and publication records on protected paths. Administrator changes to the controls remain governance decisions and require a recorded rationale.

The production ruleset requires pull requests, the source-pinned Actions checks **Evidence / SCES validation** and **Registry validation**, and the **Software Commons / Codex technical review** check pinned to organization App `5893334`. It uses a singleton merge queue, blocks non-fast-forward updates and deletion, and has no bypass actors. Registry validation requires passing jobs on Windows, Ubuntu, and macOS. [Production ruleset](https://github.com/software-commons/license-index/rules/27875276)

The isolated issuer requires an exact-merge protected-control authorization for changes to protected paths. Its technical decisions govern integration. The owner separately authorizes the exact dataset and artifacts before publication. [Codex review governance decision](GOVERNANCE_REVIEW.md) · [Profile qualification](PROFILE_QUALIFICATION.md)

The local qualified export assembles the exact SCES claims and the entity records from the frozen source commit. The validator compares the name, kind and state against the identity claim and verifies the exact claim, predicate, and applicable revision for each alias, external identity and relationship. Any public consumer artifact must be mapped and approved in its release decision, including its exact SHA-256. The development JSON and ZIP carry their discovery status and are excluded from canonical publication.

Use `license-index coverage --policy PATH` to check the pinned policy and any active release. It reports zero selected claims if the registry has no active release. `license-index export --qualified --policy PATH` requires an active, validated release. A checkout with active publication also requires the pinned policy for discovery export and offline ZIP creation. The extracted ZIP reports the archived selection counts as unverified snapshot observations alongside its own discovery coverage.

## Stage the exact release candidate

Create the output directories first and choose unused filenames. Staging
checks the requested paths before qualification, including both ZIP paths
and the separate request for a reproduction run. This check reserves no
files. Each write still refuses to replace an output that appeared later.

Replica staging runs the pinned qualification once and collects the committed
bytes twice. Both ZIPs and the separate reproduction request must be staged
within the earliest revalidation deadline of the selected claims and their
supporting evidence. If staging stops after writing one replica, discard the
incomplete run. Revalidate the evidence and start a fresh run in new output
directories. No validation receipt carries over to another run.

Staging uses the [same policy checkouts](#offline-validation) as offline validation.

From a trusted checkout of the checked publication commit, run `python -I -B tools/run_isolated.py stage_release /path/to/new-candidate.zip --policy /path/to/pinned-policy --base TRUSTED_PREDECESSOR_SHA`. Substitute paths appropriate to the operating system. Keep the archive and the captured staging request outside the checkout's `sces`, `registry`, `research`, and `legal-texts` directories. Staging and the pinned validator read the recorded Git objects and parent links with local replacements and grafts disabled. The command requires the evidence and registry data used in validation to match the commit. It stages only the exact SCES payload and qualification report, the pinned SCES schema and their checksums. Discovery records, extra entity projections, raw source captures and verification traces stay outside the ZIP.

Registry CI exercises staging against the trusted predecessor. With an active selection it builds the SCES archive, the development ZIP and the [code-free knowledge package](KNOWLEDGE.md) twice. It compares the exact bytes, verifies the staged archive and pinned schema digest, and validates the extracted development ZIP offline. Both knowledge replicas must pass the organization's operation cases and active SCES binding checks. Without a selection it checks that qualified staging refuses to produce an archive. The workflow writes its test artifacts to a temporary directory. Production staging and owner authorization follow integration on the protected branch.

The existing SCES staging request covers the original SCES payload and report only. Before authorizing any additional knowledge package, freeze its exact ZIP and document digests, attachment hashes, rules, schema, case results and interpreter revision. Require a separate operation review, a protected decision and a trusted receipt under the [action evidence supplement](https://github.com/software-commons/.github/blob/352adb420c9ab828152de38b939b110aaab925ad/docs/standards/ACTION_EVIDENCE_1.md). Record a withdrawal or expiry in the external trust inventory. Preserve old reader pins for replay. An SCES authorization cannot be transferred to application code or to a changed package.

The request binds the earliest supporting UTC timestamp as `evidence_deadline`. The owner must approve and publish by that instant. Verify the local ZIP with the authenticated decision immediately before publication. If the deadline passes, stop and requalify with a new request and decision. Complete the anonymous verification by the same deadline. The verifier checks publication and attachment times and records the UTC observation after matching the notes, tag target and archive twice around the download. Retain the exact result and its independently authenticated digest with the decision. Historical replay compares that timely observation with the retained request, decision and local ZIP using the integrity-only check. A later view of mutable notes cannot establish timely delivery. A local integrity-only check grants no authority.

Preserve the exact UTF-8 output as `REQUEST.json` using byte-preserving redirection, such as native command redirection in PowerShell 7.4 or later. It binds the publication candidate commit, trusted history base, frozen source commit, dataset and policy versions, exact asset hashes and the archive digest. It carries no approval. A second build from the same inputs and the pinned policy produces identical ZIP bytes without fetching sources. Compare the hash and use the pinned `sces-contracts.schema.json` definitions for the payload claim, dependency and qualification structures.

Use a ZIP filename that starts with an ASCII letter or digit and contains only ASCII letters, digits, periods, underscores and hyphens before the ZIP suffix. GitHub can rename uploaded assets with other characters. Release assets must be under 2 GiB. [GitHub asset naming](https://docs.github.com/en/rest/releases/assets#upload-a-release-asset), [GitHub release limits](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases#storage-and-bandwidth-quotas).

Use the request generated from the final integrated commit for authorization. If a previously staged candidate integrates to a different commit, restage at the integrated commit and compare the payload and report digests. The frozen source commit identifies the earlier evidence snapshot. SCES validates that it remains in the integrated commit’s ancestry.

## Authorize and verify publication

Verify the protected default branch and versioned release tag controls using the owner’s view, including any bypass actors. Retain the authenticated decision and protection observations with the exact authorization record. Store the authorization separately from the release archive and the commit it approves. Ask the owner to communicate the exact authorization file’s SHA-256 through the authenticated decision channel so an operator can verify the binding independently.

Record those approved values in the following UTF-8 JSON format as `AUTHORIZATION.json`. Use a UTC timestamp such as `YYYY-MM-DDTHH:MM:SSZ` for `approved_at`.

```json
{
  "version": 1,
  "decision": "authorize-publication",
  "repository": "software-commons/license-index",
  "principal": "AUTHENTICATED_OWNER_IDENTIFIER",
  "approved_at": "APPROVAL_TIMESTAMP_IN_UTC",
  "request_sha256": "APPROVED_REQUEST_SHA256",
  "publication_commit": "INTEGRATED_COMMIT_SHA",
  "tag": "APPROVED_VERSIONED_TAG",
  "notes": {"name": "APPROVED_RELEASE_TITLE", "body": "APPROVED_RELEASE_BODY"},
  "data_license": "APPROVED_DATA_LICENSE",
  "scope": "APPROVED_DATASET_SCOPE_AND_LIMITATIONS"
}
```

The verifier checks the supplied decision digest and its bindings to the exact request, integrated commit, release tag and notes. Authenticating the principal and confirming the body communicates the approved scope and license require the retained owner decision. Attach the exact staged ZIP as the dataset attachment, using its filename as its displayed label or leaving the label blank. The machine-readable qualification report is inside that ZIP and at the same SCES path in the tagged source. GitHub also supplies source archives for the tag.

Verify the staged bytes with the owner decision immediately before attaching them. This step and public verification both require network access. They recheck that the protected default branch still points to the exact staged commit, including its active selection, report and advisories. Stop if the branch moves, becomes unprotected or cannot be verified. Restage the current active revision and obtain a matching decision after a change. Retain the observed commit and verification time. Only the local integrity check with a request digest works offline. After publication, verify the public asset and tag without credentials.

```text
python -I -B tools/run_isolated.py verify_release REQUEST.json --authorization AUTHORIZATION.json --authorization-sha256 AUTHORIZATION_DIGEST --zip CANDIDATE.zip
python -I -B tools/run_isolated.py verify_release REQUEST.json --authorization AUTHORIZATION.json --authorization-sha256 AUTHORIZATION_DIGEST
```

Preserve the exact GitHub title and body, including whitespace, in `notes`. The verifier matches the published notes, resolves the public tag to the integrated commit, checks the downloaded ZIP and each asset digest, and compares the report’s claim list and policy result. For an integrity-only check, use `--request-sha256 REQUEST_DIGEST` with `--zip CANDIDATE.zip`, or with `--tag TAG --notes-sha256 NOTES_DIGEST`. Calculate the notes digest from `tools.records.encode({"name": title, "body": body})`.

Research-only notes and candidate catalogs carry provisional status. Empty registries and incomplete qualification provide no release. Follow SCES advisory and supersession procedures if an existing release loses active status.

## Withdraw a release

When no qualified successor is available, inventory every retained qualification against the trusted predecessor. Preserve existing advisories. In one protected change add an advisory for **each** unadvised report and remove `sces/publication.json`. Each advisory must bind the exact report path and SHA-256, identify affected claim revisions and state the actual reason and recording time. In the historical 51-report RC1 tree at `99ef059ae2386b04b1a03aecea61007ea4bcc51a`, 49 reports already have advisories. The outstanding releases are `bulk-protected-integration-0-2-71` and `adaptive-license-index-0-2-107-rc1`. Recompute the set for the revision under review.

Keep all archived reports, payload parts, records, artifacts, canonical entities and licensing files byte-exact. Retain the connected chain through its last active report. The entity and licensing trees must also match the frozen source of that tip. Record a new coverage snapshot with its exact first-parent predecessor, preserve all older snapshots and select the new snapshot in the current ledger. Run the pinned policy and domain checks. Verify that `index coverage --policy POLICY` reports zero selected claims and preserves recorded research counts. Qualified export, live generation and release staging must be unavailable. Only the exact validated inactive refusal satisfies the staging check. A broken policy, missing advisory or changed archive is an error.

Use the [protected review procedure](CODEX_GATE.md) for each transition. Confirm that the installed issuer has independently qualified support for that transition before relying on it. Correct the affected downstream publication surfaces under their separate authority. To resume, prepare a new release identity with a `previous_report` link to the exact path and digest of the last withdrawn qualification. Keep its advisory and all earlier history. Revalidate the frozen source, current evidence, selected claims, coverage and deterministic artifacts against the inactive predecessor. Obtain fresh admission and final group review. A withdrawal or reactivation grants no publication authority.

## Licensing

Apache-2.0 governs the index's original tooling and documentation. Record the provenance and applicable terms of upstream material before retaining or redistributing it. State the data license and scope in each versioned release.

## Replaying the two development candidates

The protected predecessor for both RC1 and RC2 is `654fbf12327d39c0380b8696a60a60b5d41539a5` (0.2.71). RC1 was proposed at `cf2cad8cfe21b9ff182a0cdb89753b3092c153df`. RC2 was proposed at `2c799de14a0f19098ea72118cd0a7e56c116f852`. Neither proposal could adopt the other without a protected landing. SCES admits only the inherited reports and the proposed active release.

Historical replay validates RC1 before RC2. For these exact objects it verifies the unchanged protected inventory, the two multipart additions in their own commits and the unchanged RC1 inventory at the RC2 source. Both proposals must pass the pinned validator against 0.2.71 at their respective historical timestamps. Live use still requires current evidence. Any change to a commit identity, source parent, protected baseline or inventory invalidates this reconstruction. Once an edition lands, its successors must preserve it.
