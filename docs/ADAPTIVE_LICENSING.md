# Maintaining adaptive license knowledge

The Index owns licensing facts, mappings, question definitions, scope, clause text and composition constraints. The [application guide](https://github.com/software-commons/license-tools/blob/main/docs/ADAPTIVE_LICENSING.md) covers comparison displays, interviews, revision, generation and installation. The original guide is preserved at [the migration baseline](https://github.com/software-commons/license-index/blob/3c6b6f3dabee56d0333a47b8e7c81a08fcd6d2cd/docs/ADAPTIVE_LICENSING.md). See the [data interface](KNOWLEDGE.md) for the common projection and its limits.

## Adding qualified knowledge

1. Admit a new canonical license through the repository's existing SCES and SCIRS process. It enters the selection population automatically if its entity kind is `license` and state is `active`.
2. For an existing attribute, research exact edition/material/activity terms. Inspect controlling sources, preserve actual acquisition events, challenge negative knowledge and applicability, and obtain a later fresh-context independent Codex review. Select the exact SCES claim. Use a reviewed normalized claim or select a separate derived `attribute-mapping` SCES claim with the source claim as a dependency. The selected mapping claim supplies the exact binding; no shared manifest or engine code change is needed.
3. For a new attribute, add a definition with plain-language options and complexity cost to `licensing/attributes/v1.json`, then qualify any factual mappings. Existing candidates remain unresolved for that attribute until mapped.
4. For a new clause, secure permission to compose and redistribute that exact text, qualify its intended meaning and reuse separately, define prerequisites and interactions, and review the composition rule. Add one canonical JSON record named for its ID under `licensing/clauses/records/`; put each independently qualified rule under `licensing/clauses/rules/`. The loader checks record bytes, names, selected claims, and frozen-source provenance. New records need no shared catalog-array or renderer change.
5. Freeze and validate the protected source revision, review the claim-to-output mapping as a consumer artifact, run repository and engine tests, and use the protected pull-request process. A public release needs a separate owner authorization.

### Try a new question without changing production knowledge

For a wording change that preserves the meaning and scope, edit the existing
question and review its mappings. Give a distinct decision its own stable ID.
For example, append this synthetic row to the `attributes` array of an
in-memory copy of `licensing/attributes/v1.json`.

```json
{
  "id": "example_archive",
  "category": "usage",
  "question": "May recipients keep an archival copy?",
  "complexity": 1,
  "options": ["permit", "prohibit", "no_preference"],
  "activate_when": {"use_software": ["permit"]}
}
```

The existing usage prompt covers the example. A new category also requires
a plain-language prompt in `categories`. Include `no_preference` in every
question and choose a complexity cost from 1 to 10. All `activate_when`
parents must match. If you add `activate_any`, at least one of those parents
must also match. A conditional grant can satisfy a permission prerequisite
for asking a follow-up. It does not settle the answer to that follow-up.

The License Tools integration suite checks this example in `test_documented_question_across_choose_compare_and_generate`. Keep the consumer example and this extension recipe aligned when changing the contract.

With only the parent permission recorded, Choose cannot recommend either
fixture for the new requirement. Compare reports insufficient evidence on
both sides. Generate can record the decision but must flag missing wording
and withhold the license. The check also supplies opposing synthetic answers
to verify that Choose can distinguish the fixtures once evidence is present.
Keep the example out of release data. Follow the qualification steps above
for actual mappings and reusable wording.

## Subsequent comprehensive generation qualification

The long-term coverage target is a dynamic questionnaire and qualified construction library able to express a materially equivalent draft for every applicable indexed license, as well as coherent user-directed variations and combinations. Indexed licenses set the minimum coverage target; research must also identify important software licensing considerations absent or underrepresented in that inventory. New choices belong in the shared versioned attribute and question vocabulary, with separately qualified clauses, definitions, dependencies, exclusions, and composition rules. The generator derives a specification from the user's intentions and must not substitute a predetermined template for that process.

Qualification of this target requires an independently reviewed per-license decision vector, exact scope and edition mapping, clause coverage, contradiction and interaction tests, generated-text comparison, and a recorded disposition for every unsupported or ambiguous provision. Measure both expressible decisions and safely constructible text; a questionnaire answer alone does not establish draft coverage. A supported semantic match is a claim about the mapped decisions and conditions within reviewed bounds. It is not, by itself, a claim of legal equivalence, enforceability, compatibility, SPDX recognition, or approval. Such external claims require their own evidence and qualification. The current versioned catalogs and data-driven sessions admit new attributes and clauses without changing the core questioning or composition algorithms, while incomplete evidence remains explicit.

## Release preflight

Before building a proposed selection, run
`python -m tools.preflight_release_inputs --catalog-only` from its checkout.
This compares the working clause records, rule profiles and existing-license
alternatives with the active registry and exact claim references in
`sces/publication.json`. It reports missing claim revisions together so you
can check the entire proposal before starting the full evidence replay.
Check the evidence behind each missing reference before changing the
selection. A listed reference alone establishes neither reuse rights nor
qualification. This mode does not read the claim bodies or check history.

From a full checkout with the working ledger present, run
`python -m tools.preflight_release_inputs --base BASE --head HEAD`.
Use a base before the first commit to inspect. The check compares each commit
selecting the current release with the working selection, report and claim files.
It checks the report's policy digest against the adoption manifest at the
frozen source. Numbered claim files require the pinned multipart
digest in both the working and historical checks. This diagnostic cannot
change the adopted policy.
It checks coverage against the working ledger, binds the claims to canonical
entity fields and validates frozen catalog bytes and references. An identity
or crosswalk claim with conditions cannot bind an unconditional field.
Generate checks any explicit clause ID and version or profile key and
version in both the registry identity scope and its selected identity
claim. A new version outside either scope needs updated identity evidence.
Compare a rule's profile version to the profile identity. The rule's own
version is independent and must match the selected rule qualification.
The check also compares the working adoption manifest byte for byte
with the selected source commit. A later selection can reuse an earlier catalog revision.

For a quick capacity check of a commit containing a publication selection file,
run `python -m tools.preflight_review_stream --inventory-only --candidate HEAD_SHA`.
The result measures the candidate's SCES listing against the local issuer limit.
If `records_alone_excess` is positive, even the record paths alone exceed that
limit. Splitting a release artifact cannot fix this. A successful exit means
the measurement completed. Inspect `excess` for the size result. This mode
does not read publication contents, reconstruct evidence or establish eligibility.

For large changes, run `python -m tools.preflight_review_stream --base BASE --candidate HEAD_SHA`
with two full local commit IDs. This reads committed SCES trees, verifies Git blob
identities and records chunk digests for inventories, objects and the patch.
Allow temporary disk space for Git objects and the patch together. Add `--check-selection` to
check an active single-file or multipart release, its reviews and its evidence
dependencies against the frozen source. Choose the immediate predecessor as
the base. Existing release files and advisories must remain byte-identical.
A successor links to the active report or, on reactivation, to the unique
withdrawn tip of its dataset. An inactive tree must retain a fully advised
archive. The diagnostic checks the affected records and payloads without
granting approval, replaying historical releases or changing the limits of
the installed issuer. See [withdrawal and reactivation](PUBLICATION.md#withdraw-a-release).

With selection checking enabled, the receipt includes the file count, byte
count and evidence digest under `handoff`. The limit is 300,000 selected files
and 1 GiB in total, counting identical files at different paths separately.
Within `open_capture`, trusted tooling can copy selected files under neutral
names and check the patch without loading the collection into memory. Each
transfer verifies the original digest, including when computing a proof.
Keep the private Git object mapping out of reviewer inputs. The mappings
and temporary files close when the context exits.

The diagnostic checks the combined file budget before reconstructing claims.
It hashes one dependency at a time and checks archived multipart claims in
order. It also rejects large patches when no eligible complete record can
fit alongside minimum trace framing and required proof lines. The actual
review must still fit the full trace and show a complete eligible record.

For an open, mergeable, non-draft PR targeting `main`, run
`python -m tools.preflight_review_pull --pull NUMBER --expected-merge MERGE_SHA`.
Supply GitHub's full test merge ID. This read-only check uses public GitHub
access and a temporary bare repository. It verifies the merge parents, records
protected paths and checks the current SCES selection. If the frozen source
is beyond the initial 16 levels of history, the inspector can deepen the
same ref to 128 and then 256 levels. It verifies the exact merge ID on
each fetch and requires the source to be an ancestor. A changed PR or missing ancestry
invalidates the inspection. The receipt confers no authority to approve,
publish or merge. The protected issuer retains its own capture limits.

Read `issuer_size_check_basis` and `issuer_size_checks` together. The
preflight uses the constants in the local copies of `review_evidence`
and `review_snapshot`. The deployed issuer can use a different revision
with different limits. Compare the measured `bytes` for the inventory,
patch and, when available, largest selected blob and complete evidence
handoff against the verified installation. Each `limit` and `excess`
describes only the local code. Passing size checks alone cannot establish
review eligibility or successful capture.

With selection inspection enabled, `registry_processing` compares the
cumulative record bytes against the local issuer budget. The four
`registry_charges` components count every candidate record path, frozen
record paths whose objects the candidate scan did not index, and the
selected record closure in each tree. The issuer charges the frozen
closure even for reused bytes. This measures processing, not disk usage
or network transfer. Remote fetch counts and timing remain untested.

The selection report also measures the issuer's separate base and candidate
history inventories and the frozen adoption, record and artifact inventory
in Git's NUL-delimited tree format. `selected_inputs` and
`largest_selected_input` cover the adoption manifest, selected records and artifacts.
These overlap the complete handoff totals. If either exceeds its limit,
splitting the release files alone cannot make the handoff fit. A zero
excess here proves only that this subset fits its own byte ceiling.

The offline preflight compares the complete record inventories, including
unselected records. When every path and verified Git object matches, the
same selection and timestamp yield the same graph. Otherwise it rebuilds
the frozen graph separately to catch missing reverse links. In both cases
it checks every selected input against the frozen tree and reports the
full issuer processing budget, including both closure charges.

During local preflight the active verification pass keeps the phase, execution
ID and conclusion for up to 100,000 verification records with execution IDs
of at most 256 characters. Summary validation reads other records from the
verified spool. Both paths check the ordered canonical summaries, including
each exact revision and record digest. The temporary fields are discarded
before the closure walk. They never carry over to another tree or run.

For a separate read-only rehearsal of multipart selection checks, use the
exact test merge.

    python -m tools.preflight_review_pull --pull NUMBER --expected-merge MERGE_SHA --proposed-parts

The same option works with the queue inspection below. It requires the
multipart digest in both the frozen adoption and the active qualification.
Normal inspection uses the installed policy, which already supports multipart
claims in this candidate. Neither mode retries under another policy.
The protected gate accepts no diagnostic override.

Before reading the full evidence inventory, selection preflight checks
the Git entry for `sces/adoption.json` against the selection's frozen
source. A clean merge can retain the policy digest while dropping a
predicate. If this check fails, inspect the difference before retrying.

    git diff SOURCE_COMMIT MERGE_COMMIT -- sces/adoption.json

Resolve any discrepancy through the reviewed evidence process. The
subsequent graph check still verifies the captured inputs and report.

For a live singleton merge group, supply the full queue commit ID and
a successful Domain or SCES Actions run for that group.

    python -m tools.preflight_review_pull --pull NUMBER --expected-merge QUEUE_SHA --queue-run RUN_ID

The inspector checks both workflows, their platform jobs and the associated
Actions checks before and after capture. It fetches the observed queue ref,
checks its ordered parents against the PR base and head, then reads the
selection and patch from that queue commit. The receipt keeps the PR test
merge under `pull`, the inspected queue commit under `snapshot` and the CI
observation under `queue`. If the group has left the queue or the checks
change, discard the inspection. An inspection cannot issue an App check,
add a PR to the queue or substitute for either independent review.

To retain the audit and exercise the gate itself, use an existing private
audit directory and the PR test merge ID for inspection or rehearsal.

```text
python -m tools.review_gate inspect NUMBER --state-dir AUDIT_DIR --stream-selection MERGE_SHA
python -m tools.review_gate review NUMBER --rehearsal-config CONFIG --stream-selection MERGE_SHA
```

The streamed test-merge path requires a single-parent PR head, as admission
does. It checks that before fetching more history or opening the evidence
spool. Both the test-merge and queue rehearsal paths verify the capture
receipt against the pinned snapshot, base and candidate, the patch length
and SHA-256, and the complete evidence handoff. A queue receipt also needs
the matching pull request and CI observation. A mismatched receipt stops
the rehearsal before the reviewer starts.

Before copying streamed inputs, the issuer estimates the space for each
evidence file, supplementary file, manifest, patch and verdict schema on
the staging volume. It checks available file slots when reported and
rounds each file up to the filesystem allocation unit where available.
On Windows it checks logical bytes only. The estimate does not reserve
space or account for directory overhead, quotas or concurrent writes.
Exclusive creation and exact write and digest checks still apply.

The second command requires the protected reviewer account and configuration.
The audit binds `capture.json` by SHA-256 alongside the exact patch, control paths
and selected evidence. Only the selected evidence gets neutral reviewer names.
The gate checks nonce-bound inspection proofs before closing the capture.
For a separate protected rehearsal on a live merge group, supply its
queue commit and a successful workflow run on that exact commit.

    python -m tools.review_gate review NUMBER --rehearsal-config CONFIG --queue-run RUN_ID --stream-selection QUEUE_SHA

Before retaining a streamed rehearsal decision, the gate fetches the exact
live Git ref again in a fresh directory and compares the tree with the
reviewed tree. For a test merge it also compares the single-parent head
tree from the original capture with a separate fetch of the live PR head.
The gate rechecks the pull request after these fetches, including for an
inconclusive decision. Local inspection alone does not perform this final
review step.

The queue rehearsal checks the pull request, queue ref, commit and CI
before capture, after capture and before saving the decision. A changed
observation invalidates the rehearsal. The audit retains the separate
test merge and queue commit IDs. Use the public queue inspector above
for a read-only inspection without a protected reviewer.

These streamed rehearsals use the installed policy. They cannot take an
issuer configuration, use an App token, issue checks, revoke decisions
or select the multipart proposal. They do not satisfy queue admission or
final merge requirements.

Use `--check-selection` to inspect the active selection against the
compiled policy. The [multipart policy](#multipart-consumer-rehearsal)
supports numbered claims by default in this candidate. A change to
the adoption manifest alone cannot enable this behavior in older readers.
The historical `--check-selection --proposed-parts` option remains a
diagnostic for a disposable repository. It requires the exact multipart
digest in the adoption manifest and the report. A successful rehearsal
cannot authorize a release.

The diagnostic rebuilds
each claim with its ordered dependencies from the evidence records and packs
whole rows into canonical JSON arrays of at most 96 MiB. It checks the resulting
file names and SHA-256 digests against both the report and the Git tree.
It also checks the predecessor's ordered claim identities and revisions
against its payload, including when a single-file release precedes the first
multipart release. For this check the reader holds one verified file in
bytes and decodes its rows in UTF-8 windows. A row larger than the window
can grow it up to the file size. Each row must match its canonical bytes,
including key order and escaping. The reader also checks array delimiters,
the final newline, part boundaries and the complete reference list before
accepting the predecessor. Readers that need the full inventory still
retain the decoded rows.
The receipt identifies the tested policy, mode and number of claim files.
Keep rehearsal commits out of publication and protected integration.

This diagnostic and `tools/preflight_complete_profile.py` can read
numbered claim files during local checks. Neither authorizes a release.
Profile projections remain synthetic. Run the pinned SCES checks and required
independent review before treating any change as qualified.

### Historical claim integrity before migration

Run `python -m tools.preflight_claim_history FULL_COMMIT_ID` from a repository
with complete local Git history. This read-only diagnostic visits every
retained release directory, including withdrawn releases. It verifies the
ordered claim references, canonical arrays, part boundaries and digests
against the report. Each report must match the policy digest in its own
source commit's `sces/adoption.json`. The diagnostic reads each distinct
adoption blob once and checks the digest again for every release using it.
It also checks whether the report's source commit
is reachable from the inspected tip. A source available only through a
different branch can disappear when that branch is retired.

For each selected claim, the diagnostic compares the complete claim and
ordered dependency list to the records at that release's frozen source.
The output separates direct counts (`claims`, `dependencies`) from
`reviewed_claims` and `reviewed_dependencies`, which include supporting
claims reached through support, premise and corroboration edges. A claim
reached twice counts once per release. The diagnostic checks the report's
coverage totals and compares each research and independent review summary
with the frozen verification record and the digest of the exact claim bytes.
It reuses decoded evidence by Git blob ID only during that invocation.
Every release still requires its own source tree, paths, claim bindings,
phase order and summary comparisons. This check cannot establish whether
the recorded reviews were independent or current at the time of publication.

It uses the pinned 96 MiB part limit even for earlier single files to
identify migration risks. A failure calls for inspection of the exact
history and original records. Preserve the archived bytes. A pass does
not establish historical ancestry at the original publication date,
review quality, current eligibility or approval to change the policy pin.

### Multipart consumer rehearsal

See the [published policy comparison](SCES_TRANSITION.md) for the reruns
of both public fixtures, paired retained-history results and separate
RC2 verification against the protected predecessor.

Software Commons published [sces-v1.0.1](https://github.com/software-commons/.github/tree/sces-v1.0.1)
at [71bd4a3e651253ede1e4506e4db6781043ff4837](https://github.com/software-commons/.github/commit/71bd4a3e651253ede1e4506e4db6781043ff4837).
Its bundle SHA-256 is `94833c2d5ffff7f2d9b3ba99dd74f2573e115f54491b04530429e21a433b200d`.
This matches the offline multipart preflight digest. The shared tag alone
does not change which policy License Index accepts.

Check `POLICY_REVISION_TAG`, `POLICY_COMMIT` and `POLICY_DIGEST` in
`tools/qualification.py` for the installed reader. Check the bundle against
`sces/adoption.json` and the commit against both CI workflows and `AGENTS.md`.
Run `python -B -m unittest discover -s tests -p test_qualification.py -k PolicyAlignmentTests`
to catch inconsistent pins. This check does not validate a selection.

The candidate reader pins `sces-v1.0.1`. Use the default checks for the
candidate. The `--proposed-parts` option is only for diagnostic rehearsals.
Protected adoption requires coordinated review of the five files above,
validation of the historical chain and a linked successor selection. Preserve
the original release artifacts. The [review gate](CODEX_GATE.md) has separate
capture and history limits.

For checks against the [earlier merged policy](https://github.com/software-commons/.github/commit/6180f6bd7c62f230df7fb224363606ca1dde4426)
and bundle `f15e6b4fc73b7436647fc7f224a9dfd816c316acb48ec9ef9fd0e38f7510725b`,
use License Index revision `5e46839c45640632b3acee9f11b651d96057592d`.
The [post-merge policy check](https://github.com/software-commons/.github/actions/runs/50863308076)
covers the shared validator. License Index adoption requires a separate
review of the coordinated pins and a linked successor selection.

Earlier offline preflight used `c9ffc65fca8950bebac74313ea0a6b75af2a0926`
and bundle `c51501970c8543aa098c9200f9754abbdea91b26bb5eb9da236481c717b24ada`.
The [hosted rehearsal and reproduction steps](https://github.com/software-commons/.github/blob/c9ffc65fca8950bebac74313ea0a6b75af2a0926/docs/decisions/SCES_CLAIM_PARTS_PROPOSAL.md#hosted-multipart-reproduction)
use the same policy files as the initial local check at
`59b4361ab8aa24bfe01413865dac5df5e2b7d94d`.
The validator checks that the prior publication is a regular Git
blob when present. The local artifact reader checks the report and claim
files separately and cannot establish history on its own.
Numbered artifacts from the superseded draft fail current preflight even
if their claim bytes are unchanged. Reproduce older experiments with their
original code and policy revisions. Historical rehearsals do not establish
production adoption or issuance authority.

The local migration check for policy commit
`bbb4e6292688390afcd4acf6e0e634244d327dc6` used the unchanged selection
from License Index commit `b40bf0013c802d49380c9fb2dd66bc58091d7363`.
The proposed policy digest was
`2a4572c033c4179e5e68b8bdac5c5a4639b024c2598a69b556f88d00937debcc`.
In a disposable repository, the validator checked history and built the
linked successor twice using Git object bytes for file access. The 27,562
claims reproduced the original payload SHA-256
`3e9687edce0fa571001150333d2bcbfbffedbd0f5e6196969cb393cefb97d69a`.
All 55,148 verification summaries matched. Only the release name,
predecessor, source commit, selection digest, inputs digest, policy digest
and artifact descriptors changed. The test did not exercise working-tree
path checks or hosted CI.

At working commit `b2e0b2a3683f1604ec7582971e6ea1b4adfd056f`, the
historical diagnostic above checked 85 releases, 192,301 claim rows and
353,458 direct dependency entries. Counts include repeated appearances
across releases. That commit retains the original 0.2.92 source as a
parent and leaves the previous tree unchanged.

The isolated trial used License Index inputs at
`d0026e9ac1176a86b11926f748d5d99de9709c24` and proposed policy digest
`07f6da9a55e8447d926128e548c0c5da6f98976169a6d146a7ec952abc7059af`.
It kept the 0.2.106 report as predecessor. The two proposed payloads measured
100,661,586 and 12,706,833 bytes. The four replacement publisher claims for
OGC 1.0 and DL-DE-ZERO 2.0 preserve the editorial caveat as a limitation.
The prior versions passed the policy check but failed the Index field binding.

After the proposed workflow time limit changed, a second isolated build
using policy commit `45c419b34c623916eb2d25ccfc9404b758142c89` produced
the same two claim files and 75,744 verification summaries. The reader
reconstructed the same selected claims and entities byte for byte. Only
the frozen source ID changed in the snapshot. The manifest changed that
ID and the corresponding snapshot digest. Both trials used a local Git
object reader. Neither established a hosted validation or adoption.

The consumer bound 37,860 trial claims to a registry of 797 entities and
produced 543 candidate profiles with 33 assessments each. Unresolved findings
still count as assessments. The trial retained three clauses and four
composition rules. The 135,868,710-byte offline claims export is a generated
bundle member and exceeds the Git host's single-file limit. Keep the export
out of the source tree. These results do not change the selected coverage below.

The staging and archive readers derive the expected file names from the
compiled policy pin and the file count. A report or staging request cannot
enable multipart support on its own. Under the multipart pin, each numbered file
retains its original bytes and its own checksum in the ZIP. The reader checks
the complete member set, report digests, partition boundaries and ordered
claim identities before returning any claims. The earlier `sces-v1.0` pin expects
`claims.json`.

An isolated test with the proposed pin produced two identical 141,696,066-byte
archives from the trial files. The verifier pinned at the time rejected the trial. Run
`python -m unittest discover -s tests -p test_stage_release.py` and
`python -m unittest discover -s tests -p test_verify_release.py` for synthetic
round trips and rejection cases. These tests do not authorize publication.

The review reader derives claim file names from the verified Git tree.
It includes every part when inspecting the active report, its predecessor,
a new withdrawal or the latest withdrawn report on reactivation. The
reader accepts the earlier policy digest only for an inherited single-file
report. An active successor must use the exact installed policy. The synthetic
transition test in `tests/test_review_evidence.py` exercises both layouts
with a reduced part size. The repository copy uses 4 MiB per blob and
16 MiB for staged evidence. Verify deployed limits separately. A successful local stream
check cannot substitute for that capture or its independent review.
