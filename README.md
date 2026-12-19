# Software Commons License Index

Find software licenses and exceptions by identifier or name, retrieve exact pinned text, install selected license documents, and inspect the sources behind plain-language explanations.

The development catalog accounts for all 740 licenses and 86 exceptions listed in pinned SPDX 3.29.0. Canonical admissions and publication require SCES qualification. Current profiles and comparisons are provisional educational research.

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
.\license-index.cmd compare MIT Apache-2.0 --json
.\license-index.cmd expression "GPL-2.0-only WITH Classpath-exception-2.0"
.\license-index.cmd sources MIT --json
.\license-index.cmd coverage --json
.\license-index.cmd choose --policy "D:\Path\To\Pinned\SCES"
.\license-index.cmd choose --topics-first --policy "D:\Path\To\Pinned\SCES"
.\license-index.cmd generate --policy "D:\Path\To\Pinned\SCES" --json
```

MIT requires a verified pinned SPDX text input and explicit holder and year when writing. Supply the extracted archive directory with `--artifact-root`, or use `--fetch` to retrieve the exact pinned file. Bundled texts work offline. Select `--force` to replace an existing regular target intentionally. On Linux and macOS, a successful replacement preserves the previous file at the reported path.

See [CLI and offline data](docs/CLI.md), [scope and identity](docs/SCOPE.md), [maintenance](docs/MAINTENANCE.md), [source assessment](research/sources/predecessor-assessment.md), [research status](docs/RESEARCH_STATUS.md), and [publication controls](docs/PUBLICATION.md). The repository adopts [SCES-1.0](https://github.com/software-commons/.github/blob/ab26f278422772f2d9e5d4dd016407d14372a710/docs/standards/EVIDENCE_STANDARD.md) and [SCIRS-1.0](https://github.com/software-commons/.github/blob/f23ffb93c5ad8d6b96d8652186ba20befee3bca8/docs/standards/INDEX_REPOSITORY_STANDARD.md).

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

During Generate, type `check package` to see the choices required by a
package available in your selected scope. Review the list before typing
`apply checked`. Type `extensions` to list optional combinations for this
scope. Each listed command previews one combination. If you previously
skipped a choice needed for an addition, append `--revisit-skips` to that
command. Review the proposed answers and any declarations you will need
to confirm again. You can still answer each question individually.

For a saved draft, list additions and preview one without changing the file.
Replace the IDs with a listed rule and its exact ordered extension IDs.

```text
license-index generate --policy PATH --resume draft.json --extensions --json
license-index generate --policy PATH --resume draft.json --check-extension RULE_ID EXTRA_ID --revisit-skips --compare-profile MIT --json
```

Use `compare MIT` to check your draft against MIT.
After `check package`, type `compare-checked MIT` or
`compare-checked MIT commercial_use` to compare the proposed choices
without changing your draft.
Type `compare-legal MIT commercial_use` to read any linked draft clause
beside available publisher wording. For a saved draft, use
`generate --resume draft.json --policy PATH --compare-profile MIT --compare-attribute commercial_use --legal`.
An empty column explains which evidence is unavailable.
If the rendered grant includes a permission you skipped, Compare shows
it separately from your answers. Use `compare MIT hosted_service_use`
to inspect that permission when the grant includes it. Type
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
even if you skipped that question in Generate.

When one edition ranks first, Choose uses Compare to show which answers
separate it from the next alternatives. A ranking can still leave evidence
gaps that prevent a recommendation.

When a listed candidate asks the recipient to choose another license, Choose
shows the documented procedure and its evidence alongside the candidate.
That notice supplies no permission and does not break a tie.

If several licenses tie, type `compare tied` during Choose. When the example
shows a scoped preference, type `consider tied ATTRIBUTE` to review the terms
and projected ranking. Confirm only if the preference and scope match your
project. Use `choose --policy PATH --resume saved.json --consider tied ATTRIBUTE`
to preview the same choice without changing a saved interview.

In a saved Choose interview, preview how a conditional answer would change
the ranking with `choose --policy PATH --resume saved.json --consider ID NUMBER`.
Use the number from the current assessment or `add-N` from a tie comparison.
To preview multiple revisions for different answers, use a comma-separated
list such as `--consider ID 1,3`. Accept each change separately in the interview.
The preview leaves the interview unchanged.

Compare, Choose and Generate share [versioned questions and evidence gates](docs/ADAPTIVE_LICENSING.md). Current qualified term coverage is incomplete, so selection may report unresolved alternatives and generation may report that a requested clause is unavailable. An unqualified profile is never treated as an authoritative answer.
