# Software Commons License Index

Find software licenses and exceptions by identifier or name, retrieve exact pinned text, install selected license documents, and inspect the sources behind plain-language explanations.

The development catalog accounts for all 740 licenses and 86 exceptions listed in pinned SPDX 3.29.0. The adaptive tools assess 543 license editions against 33 questions each. Some of those 17,919 assessments remain conditional or unresolved. See [research status](docs/RESEARCH_STATUS.md) for the scope of the candidate selection. A catalog entry alone establishes no permission.

## Choose, compare or generate a license

| What you want to do | Where to start |
| --- | --- |
| Find a license for a project | `license-index choose --policy PATH` asks about requirements and preferences. Inspect ties and unresolved conditions before choosing. |
| Check the differences between two licenses | `license-index compare MIT Apache-2.0` works independently. Add `--detailed` for conditions, `--legal` for permitted passages and references, or `--json` for structured results. |
| Explore custom terms | `license-index generate --policy PATH` previews the choices and identifies missing wording. Only a complete, qualified composition can be installed. |

For a source checkout, use the [pinned SCES revision](https://github.com/software-commons/.github/tree/71bd4a3e651253ede1e4506e4db6781043ff4837) (`sces-v1.0.1`).
Replace `PATH` with the root of that policy checkout. In the source tree,
Compare uses provisional descriptions by default. Add `--policy PATH` to compare
selected evidence. In an adaptive offline ZIP, omit `--policy` to inspect
recorded observations. Offline observations cannot support a verified
recommendation or authorize a custom license. See the
[adaptive licensing guide](docs/ADAPTIVE_LICENSING.md) for worked examples.

## Install and use

Use Python 3.11 or newer. Clone the repository at the revision you want or unpack the offline ZIP. Invoke `license-index.cmd` on Windows or `./license-index` on Linux and macOS. Adding the extracted folder to PATH makes the launcher available from another project. If an archive extractor removes executable permissions on Unix, run `chmod +x license-index`. The same interface is available from the repository root via `python -B -m tools.index`.

```powershell
.\license-index.cmd search Apache
.\license-index.cmd show GPL-2.0+
.\license-index.cmd text Apache-2.0
.\license-index.cmd add Apache-2.0 --output "D:\Projects\Example\LICENSE" --dry-run
.\license-index.cmd add MIT --artifact-root "D:\Inputs\license-list-data-31ba1a50" --holder "Example Software Inc." --year 2026
.\license-index.cmd explain GPL-3.0-only
.\license-index.cmd compare MIT Apache-2.0
.\license-index.cmd compare MIT Apache-2.0 --detailed
.\license-index.cmd compare MIT Apache-2.0 --legal
.\license-index.cmd compare MIT Apache-2.0 --attribute patent_grant
.\license-index.cmd compare MIT Apache-2.0 --topics
.\license-index.cmd compare GPL-2.0-only GPL-3.0-only --find-topic install
.\license-index.cmd compare MIT Apache-2.0 --json
.\license-index.cmd expression "GPL-2.0-only WITH Classpath-exception-2.0"
.\license-index.cmd sources MIT --json
.\license-index.cmd coverage --policy "D:\Path\To\Pinned\SCES" --json
.\license-index.cmd choose --policy "D:\Path\To\Pinned\SCES"
.\license-index.cmd choose --topics-first --policy "D:\Path\To\Pinned\SCES"
.\license-index.cmd generate --policy "D:\Path\To\Pinned\SCES" --json
```

For an offline ZIP, use `coverage --json` without a policy directory. Its counts describe the archived snapshot.

MIT requires a verified pinned SPDX text input and explicit holder and year when writing. Supply the extracted archive directory with `--artifact-root`, or use `--fetch` to retrieve the exact pinned file. Bundled texts work offline. Select `--force` to replace an existing regular target intentionally. On Linux and macOS, a successful replacement preserves the previous file at the reported path.

See [CLI and offline data](docs/CLI.md), [scope and identity](docs/SCOPE.md), [maintenance](docs/MAINTENANCE.md), [source assessment](research/sources/predecessor-assessment.md), [research status](docs/RESEARCH_STATUS.md), and [publication controls](docs/PUBLICATION.md). The repository adopts [SCES-1.0](https://github.com/software-commons/.github/blob/71bd4a3e651253ede1e4506e4db6781043ff4837/docs/standards/EVIDENCE_STANDARD.md) and [SCIRS-1.0](https://github.com/software-commons/.github/blob/f23ffb93c5ad8d6b96d8652186ba20befee3bca8/docs/standards/INDEX_REPOSITORY_STANDARD.md).

## Choose a license

Use `choose --policy PATH --profile-coverage` to see how many editions have
terms, silence or unresolved evidence on each topic. Add `--json` for
machine-readable counts. Inspect the exact edition before relying on a term.

To compare project requirements, run `choose --policy PATH --answers first.json
--also-answers second.json --json`. The two interviews share one validated
inventory. Each starts with its own answers. Repeat `--assess CANONICAL_ID`
to inspect a shortlist under both scenarios.

In Choose, type `check conflict` to inspect a term that would rule out
an edition if you confirm its scope and conditions. Press Enter if unsure.
Use `check conflict 2` for the next possibility or `check conflict for MIT` to focus on one edition.

For a shorter list, type `check grant topics` or `check conflict topics`.
To find wording across the remaining profiles, type `evidence evaluation`
or `evidence on use_software evaluation`. Matches can include exceptions
and unresolved findings. Searching never changes your answers or ranks.
To focus on the highest-ranked candidates, use `check grant leaders topics`
or `check conflict leaders topics`. The leaders can change after each answer.
Choose a requirement with a command such as `check grant on commercial_use`.
You can focus on one edition with `check grant for MIT on commercial_use`.
When a focused comparison offers two grants to review, use
`check grant between FIRST SECOND on ATTRIBUTE`. For three or more editions
with distinct reviewable grants, use `check grant among FIRST SECOND THIRD [MORE ...] on ATTRIBUTE`.
Press Enter to leave a grant open or type `reject grant` if it does not meet
your needs. Decisions apply together after the last prompt.
To see which activities and materials appear in a large tie, type
`check grant leaders on use_software scopes`. Each row lists the check
numbers for one recorded scope. For example, inspect check 3 with
`check grant leaders on use_software 3`. Shared scope labels can hide
different conditions. Read each offer and refresh the list after a decision.
The same index works with `check conflict`.
If you need ongoing use, try `check grant leaders on use_software periods`.
This shows excerpts with time units, trial periods or expiry wording from
the findings, conditions and limitations. Dates may concern other duties,
and some limits use different wording. The same filter works with
`check conflict`. For a particular phrase, use
`check grant leaders on use_software find days`.
Use the numbered commands shown to read the full terms. A text search never changes your answers.
For conditional leaders, Choose also highlights up to three editions whose
reviewable permissions mention numbered periods. Open the suggested check
to see the full wording. These examples never affect ranking, and an empty
search cannot establish unlimited use.
Numbers can change when you revise an answer. To reopen the same finding,
use `check grant on use_software claim ID@REVISION` with the reference shown
in the search results. Include `leaders` after `grant` to restrict the check
to current leaders. A stale reference never selects a different term.

Use `check grant` or `check grant for MIT` to see whether a recorded permission
covers the use you need. Press Enter to leave it open. Type `reject grant`
only if the offer falls short of your mandatory requirement.

In Choose, type `review CANONICAL_ID` to see possible conflicts and
grants for one edition. Select the topics you want to check. Each
decision requires a separate review of the exact terms. When Choose asks you
to filter a long list of terms, paste a canonical ID to see only that edition.
You can also search by part of a name, edition label or crosswalk identifier.

When a mandatory permission has limits, use `assess CANONICAL_ID` in
Choose to inspect the recorded grants. If offered, use
`review CANONICAL_ID commercial_use grant` to check whether an edition
allows a use you want to rule out. Only an explicit `reject grant`
records that objection.

## Compare licenses

Run `compare FIRST SECOND` without starting an interview. Use `--policy PATH`
in a source checkout to verify the selected evidence. Without a policy,
Compare reads offline observations when available or labels the registry
descriptions provisional. Use `--detailed` for differences and limitations,
`--legal` for available passages and source references, or `--json` for
structured evidence. Missing evidence leaves a question open.
In a long comparison, follow a topic link such as `--attribute mark_changes`
to read both findings, the circumstances they cover and their sources.

Use `compare MIT Apache-2.0 --also MIT BSD-2-Clause --policy PATH` to
check both pairs with one validation of the selected evidence. Repeat
`--also FIRST SECOND` for more pairs.

During Choose, type `compare --include-excluded FIRST SECOND` to see why
a license dropped out. This keeps the interview and ranking unchanged.

When both profiles have evidence on the same activity, Compare can show
how the wording differs for patent litigation, contributions and support
agreements. Check the conditions and exceptions before acting. These
details do not change Choose scores. The overview can defer secondary
questions to show both editions’ conditions and exceptions together,
for example when rights can resume after a violation. Use `--detailed` to find the topic
ID, then pass it to `--attribute` to inspect just that activity. A topic
can appear for only one edition. The other edition remains unresolved.

## Generate and compare a draft

During Generate, type `check package` to see the choices required by a
package available in your selected scope. Review the list before typing
`apply checked`. Type `extensions` to list optional combinations for this
scope. Each listed command previews one combination. If you previously
skipped a choice needed for an addition, append `--revisit-skips` to that
command. Review the proposed answers and any declarations you will need
to confirm again. You can still answer each question individually.

Use `check switch RULE_ID EXTRA_ID` to preview a replacement that drops
optional terms, or `check switch RULE_ID` to return to the core wording.
Check which answers would change to no preference and which skipped
choices would reopen. Type `compare-checked MIT` to inspect the proposal
before deciding whether to apply it.

To change packages, type `packages`, then `check switch OTHER_RULE_ID`.
This previews the new core alone, even if your current draft has additions.
To include optional terms in the same change, use `extensions` and append
the destination package’s exact ordered extension IDs to the command.
Review the replacement wording, changed permissions and duties, and
any terms the new package no longer addresses. Only `apply checked`
changes your answers. Confirm the new declarations before using the draft.

If a draft is blocked, look in `packages` or `extensions` for answers
to review. Use the suggested `check` command to preview the changes together.
Choosing `no_preference` withdraws an instruction. If the provision is
essential, keep your specification and leave the draft unrendered.

For a saved draft, list additions and preview one without changing the file.
Replace the IDs with a listed rule and its exact ordered extension IDs.
Use `--check-extension` to add wording. The `--check-switch` example
below returns to the same core after you have selected optional wording.
Save that combination as `with-options.json` before trying the switch.

```text
license-index generate --policy PATH --resume draft.json --extensions --json
license-index generate --policy PATH --resume with-options.json --check-switch RULE_ID --json
license-index generate --policy PATH --resume draft.json --check-extension RULE_ID EXTRA_ID --revisit-skips --compare-profile MIT --json
```

Use `compare MIT` to check your draft against MIT.
When the confirmed private draft and the edition have sufficient linked
evidence, the overview groups the terms by use, distribution, delivery
and risk. It distinguishes your choices from the rendered wording.
Use `compare-detailed MIT` or add `--detailed` to
`generate --resume draft.json --policy PATH --compare-profile MIT`
for the full report. Other drafts retain the full view by default.
JSON always includes the underlying comparison.
After `check package`, type `compare-checked MIT` or
`compare-checked MIT commercial_use` to compare the proposed choices
without changing your draft.
Type `compare-legal MIT commercial_use` to read any linked draft clause
beside available publisher wording. For a saved draft, use
`generate --resume draft.json --policy PATH --compare-profile MIT --compare-attribute commercial_use --legal`.
An empty column explains which evidence is unavailable.
Try `compare Apache-2.0 patent_grant` to inspect patent wording in a
rendered draft. When the draft has no qualified finding for that question,
Generate can point to matching lines in fixed clauses. These text matches
do not establish whether a right is granted or withheld.
If the rendered grant includes a permission you skipped, Compare shows
it separately from your answers. Use `compare MIT hosted_service_use`
to inspect that permission when the grant includes it. A focused
permission also shows prohibitions and conditional choices expressed in
the same rendered clause, with links to inspect each choice. Sharing a
clause alone does not establish how one term affects another. Type
`terms hosted_service_use competing_product_use` to find editions
with both permission labels when the draft grants both. Check each
edition's conditions before treating it as an alternative.
Focused comparisons show the linked wording and its UTF-8 byte range
in the generated `LICENSE`. For a rendered draft, you can also inspect
other terms of the existing license, for example with
`compare GPL-3.0-only source_disclosure`. If you skipped the topic,
the comparison leaves its effect on your draft open. For a rendered draft
you can focus on any topic, even when the existing license has only a
partial assessment or no recorded finding. With `generate --from-choose choices.json`,
check whether the rendered grant covers a use you wanted to restrict,
even if you skipped that question in Generate. Review mandatory requests
first. The overview flags missing wording, deliberate omissions and
different permissions. A separate list shows terms you did not request.

## Investigate ties and revise answers

When one edition ranks first, Choose uses Compare to show which answers
separate it from the next alternatives. A ranking can still leave evidence
gaps that prevent a recommendation. Among provisional candidates, Choose
checks coverage of mandatory requirements first. A missing preference
finding can leave an edition unresolved even when it meets all mandatory
requirements. It still ranks ahead of an edition that needs a mandatory
condition confirmed. JSON candidate records flag missing or out-of-scope
mandatory evidence with `mandatory_evidence_gap`.

Some claims retain a note that review and selection were pending when
the claim was written. Check the qualification of the release you loaded
for its review status. A release can include a reviewed finding that a
permission remains unresolved. The original limitations still apply.

When a listed candidate asks the recipient to choose another license, Choose
shows the documented procedure and its evidence alongside the candidate.
That notice supplies no permission and does not break a tie.

When two examples leave out other condition wording, Choose shows how
many combinations remain and suggests another comparison to inspect.
If your must-have terms still depend on conditions, type `compare requirement`
to see how two tied leaders address one of those terms. For a saved interview,
use `choose --policy PATH --resume saved.json --compare-requirement`.
To focus on shipping binaries, for example, add `--attribute redistribute_binary`
to either command. Choose looks for a contrasting pair on that requirement only.
This inspection preserves your answers and ranking.

To explore another distinction, type `compare tied` during Choose. When the example
shows a scoped preference, type `consider tied ATTRIBUTE` to review the terms
and projected ranking. Confirm only if the preference and scope match your
project. Use `choose --policy PATH --resume saved.json --consider tied ATTRIBUTE`
to preview the same choice without changing a saved interview.

In a saved Choose interview, preview how a conditional answer would change
the ranking with `choose --policy PATH --resume saved.json --consider ID NUMBER`.
Use the number from the current assessment or `add-N` from a tie comparison.
To preview multiple revisions for different answers, use a comma-separated
list such as `--consider ID 1,3`. In the interview, `consider ID 1,3 individually`
walks through those exact proposals even if their numbers change. Each
accepted replacement immediately changes that requirement for all editions.
The preview leaves the interview unchanged.

Compare, Choose and Generate share [versioned questions and evidence gates](docs/ADAPTIVE_LICENSING.md). Even with every question assessed, Choose can leave alternatives unresolved. Generate withholds a complete package if the available wording or composition rules cannot satisfy the required terms. An unqualified profile is never treated as an authoritative answer.
