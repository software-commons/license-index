# Compare, Choose and Generate licenses

Use `license-index compare` to inspect two editions directly, `license-index choose`
to narrow a set of candidates, or `license-index generate` to explore a custom
draft. With a pinned policy checkout, all three use the same selected evidence
and versioned questions. Without it, an adaptive offline bundle shows archived
observations. In a source checkout, only Compare offers a provisional fallback.
Missing evidence leaves the practical effect unresolved.

A live session using pinned evidence checks the earliest revalidation deadline
across selected claims, supporting premises and their upstream sources.
After that deadline, reload a current validated
selection before requesting a recommendation, comparison or draft. Choose
and Compare check again before returning results, including the last
interview or pair in a batch. Generate
also checks after rendering and before installing an archive. Draft comparisons
and Choose reviews recheck the selection and the wording permissions before
returning their results. A saved
session cannot extend the deadline.

## Compare two editions

Read a difference in recorded conditions in the context of the activity.
For example, two editions can both require passing on a list of conditions
while one list includes an extra condition. That alone cannot establish
a separate restriction on commercial use. Follow the named `--attribute`
link to inspect both sides. A broad unresolved answer can still contain
a specific duty, such as a notice required when shipping modified source.
The overview can show that narrower finding alongside its trigger.

If the overview flags review or coverage caveats, use `--detailed` to
read the limits attached to each finding. A note written while a claim
was awaiting review can survive selection. Check the qualification report
for the selected release before drawing conclusions about its review status.
This warning is separate from license terms about provisional reinstatement.

The full JSON report groups notice-dependent version options by topic
in `version_comparisons` when evidence is available. Each side links to
the claims in its `version_elections` records. Use `--attribute` with a
topic ID to inspect that same finding in isolation. A one-sided record
leaves the other edition unresolved. Version options never change a
Choose score or override the notice on a particular copy.

When comparing a draft with an edition, Generate lists activity and
version topics that have evidence only for the edition. Inspect any
listed ID with `--compare-attribute ID` for the exact finding, conditions,
limits and references. In the full JSON comparison, `context_comparisons`
and `version_comparisons` use the same classifications as Compare. An
empty left side means the draft has no assessed finding for that topic.
It says nothing about whether the draft adds or removes a right.

For a generated draft, inspect one topic at a time with
`generate --resume draft.json --policy PATH --compare-profile Apache-2.0 --compare-attribute commercial_use --legal`
or type `compare-legal Apache-2.0 commercial_use` during generation.
Append `--json` to the command for `profile_comparison.legal.draft` and
`profile_comparison.legal.edition`. Passage ranges use UTF-8 byte offsets
with the end excluded. The terminal wraps text to fit the columns.
The draft column uses the actual rendered clauses and stays empty for
intent-only decisions and topics without a linked clause. The edition
column uses the same local rights and source checks as standalone Compare.
Neither a missing passage nor similar wording establishes equivalent rights.

When comparing two remaining editions, Choose lists a paired review for
each eligible mandatory permission. A full comparison returns these in
`paired_grant_reviews`. Use `--attribute` to focus on one answer and
its `paired_grant_review`. Choose offers
`check grant between FIRST SECOND on ATTRIBUTE` when each edition has
one independently actionable grant for the same mandatory answer and
the claims are distinct. Review each edition separately. Enter leaves
the grant open. Typing `reject grant` excludes that edition for this
answer. To review three or more editions in order, use
`check grant among FIRST SECOND THIRD [MORE ...] on ATTRIBUTE`.
You can also select several numbers from searches on the same requirement.
For example, after `check grant leaders on use_software periods`, type
`check grant leaders on use_software review 3 1` to inspect offers 3 and 1
in that order. Use the same filter (all candidates or leaders) and repeat
the search after any answer changes. Numbers follow the current ranking.
Read each edition and its full terms before deciding.
Choose applies decisions together after the last prompt and checks that
only rejected editions leave the remaining set. If a response is malformed,
the review discards any pending rejections from that group. Repeated editions (including
aliases) or shared claims cannot be reviewed together. Leaving a grant
open does not establish suitability.
If the grants are ambiguous, inspect the individual terms instead.

When more than two combinations of finding labels and condition wording
occur in the selected scope, Choose reports how many the examples leave out.
It suggests another focused comparison using the largest remaining group.
In Choose JSON, `top_evidence_ids` lists the entire leading group, even when
the displayed examples are truncated. An empty list means there is no leader.
For each requirement or preference with a conditional outcome among the
leaders, `conditional_review_counts` shows how many of those conditional editions
need each missing scope detail, contain conditional terms or have a possible
conflict with a mandatory answer. Each count includes an edition at most once
per topic. Counts can overlap. Use the topic and scope details to inspect the
relevant terms before revising an answer. These counts do not affect ranking.
For each tie comparison, `wording_groups` gives one representative edition ID,
the full `edition_ids` list and the edition count for each group, ordered by
decreasing size. The remaining leaders appear in `uncompared_leader_ids`.
Those editions can have different scopes or insufficient evidence for this
comparison. They remain eligible for inspection with `compare ID ID`. The grouping
ignores condition order and recognizes substitutions of edition names and
identifiers. It does not assess exceptions, establish legal equivalence,
or affect the recommendation. Inspect each edition's evidence separately.

`compare requirement` (or `--compare-requirement` on a saved interview)
focuses on a mandatory answer evaluated as conditional for every tied
leader. You can still inspect those conditions when evidence is missing
on another answer. The comparison leaves that uncertainty and the ranking
unchanged. Add `--attribute ID` to either form to select
a specific mandatory answer. If no contrast qualifies for that answer,
Choose reports this without switching to another topic. Choose compares two examples with different
recorded states, permission and restriction predicates, or conditions
within one scope. With `different_source_predicates`, the two examples
have the same conditional state. Compare the statements and exceptions
before deciding whether their effects actually differ. The scope count can be
smaller than the tie. The JSON field `conditional_requirement_comparison`
offers this second example when the primary contrast concerns an unanswered
question. A skipped preference cannot supply the mandatory answer. Changing
your answers recomputes both examples. Neither comparison changes the ranking.

When Choose suggests an unanswered conditional preference in `compare tied`,
the counts describe that one answer across all current leaders, before
reranking. A single matching edition can reflect the exact wording of its
conditions. Other editions may need additional evidence or a different scope.
Use `consider ID add-N` to inspect the terms and preview the full ranking.
The JSON field `tie_diagnosis.conditional_questions[].tied_outcomes` separates
conditional, unknown and inapplicable outcomes. Zero counts are omitted.

    license-index compare MIT Apache-2.0
    license-index compare MIT Apache-2.0 --detailed --policy PATH
    license-index compare GPL-2.0-only GPL-3.0-only --topics --policy PATH
    license-index compare GPL-2.0-only GPL-3.0-only --find-topic install --policy PATH
    license-index compare MIT Apache-2.0 --legal
    license-index compare MIT Apache-2.0 --json
    license-index compare MIT Apache-2.0 --attribute patent_grant
    license-index choose --policy PATH --resume session.json --compare MIT Apache-2.0
    license-index choose --policy PATH --resume session.json --compare MIT Apache-2.0 --attribute commercial_use

To compare multiple pairs using one evidence snapshot, run
`license-index compare MIT Apache-2.0 --also MIT BSD-2-Clause --policy PATH --json`.
Repeat `--also FIRST SECOND` for each additional pair. The command
validates the policy once per invocation and applies the same options to
every pair. JSON uses `license-comparisons-v1` with an ordered `pairs`
array of ordinary `license-comparison-v1` results. A failed pair stops
the command before it emits any comparisons. Without `--also` the original
single-pair and registry comparison formats are unchanged.

When both inputs resolve to one edition, the default keeps any exact-version
warning and shows a shared choice notice once. Use `--detailed` for the
version options and their evidence. Distinct identifiers can carry different
version or exception choices even when they share a registry record.

Use `--topics` to find questions left out of the short comparison.
`--find-topic TEXT` searches the available question wording, IDs and
reviewed conditional subjects, ignoring case. For example, search for
`--find-topic "conditional permission"` to see which edition has that
finding. The label describes the source predicate. Check the cited
conditions before relying on it. A generic conditional finding alone
does not establish permission or a restriction. JSON topic entries include
`conditional_subjects` by side when available. Follow an installation result with
`--attribute installation-information` on the same pair. Topic availability
depends on the loaded profiles. An empty search does not establish that the
licenses agree. The index includes unresolved and one-sided evidence and
omits matching findings and edition-label changes. With `--json`, the
filtered `topic_index` accompanies the full comparison and evidence.
Use `--attribute`, `--legal` or `--detailed` separately from the index.

Use `check conflict` during Choose, including after the last distinguishing
question, to inspect a possible conflict with a mandatory answer. Choose
previews one confirmation at a time in candidate ranking order. It offers
a term only if that confirmation would rule out the edition after checking
all other findings on the same question. The JSON result includes the first
such option in `first_conflict_check` when available.

Use `check grant` to review a permission whose rejection would rule out an
edition. An offer can appear here even when it meets your needs. For example,
a one-week evaluation grant might cover a short trial but fall short of a
two-year deployment. Inspect the exact terms, scope and evidence. Type `reject grant`
only if you find that offer insufficient. A rejection records your judgment
and leaves the legal effect of silence open. Press Enter to leave it undecided.
Use `check grant 2` to skip to the next offer or `check grant for MIT` to
focus on one edition. When the result has an uncertain candidate and a leading
group, `first_grant_check` contains the first available such review. Other
offers can still be inspected through the edition's full review.

Type `check grant topics` or `check conflict topics` to see only mandatory
requirements with available checks. The list shows the number of distinct
editions and terms for each question. It orders questions by the number
of editions covered, breaking ties in favor of fewer terms. Reading the
list leaves your answers unchanged. An edition may appear under multiple
requirements. These counts cannot predict how many editions you will exclude.

Choose highlights numbered time periods in up to three leading editions'
grant statements or conditions. In the topics-first interview, you may
see examples about using the software before the scope checklist. This
lets you inspect a possible trial limit before skipping unresolved details.
Choose also shows time examples at the end of the interview and skips
unchanged examples on the first review menu. Use the displayed
command (for example, `check grant leaders 2`) to read the complete offer
before deciding. The numbers follow the current ranking and can change
after edits. A deadline for reporting need not limit use. Press Enter to
leave an offer open. Use `check grant leaders periods` to search further.

When no further question separates the candidates, Choose lists the
mandatory permissions you can review at the top rank. Each question
shows its recorded scope count and a command. When several offers
share a scope, the menu also shows the total number of offers for
that question. Use `review examples`
to inspect one edition per scope when separate decisions are possible.
Otherwise `scopes` lists the checks for individual inspection. A shared
scope does not imply identical terms. Rejecting an example never rejects
a whole group. Leaving a review open preserves uncertainty.

If one permission could rule out a license, review that question first.
For example, suppose you want to allow research modifications but cannot
accept a grant that also covers a vendor's paid consulting work. If the
menu offers a grouped review for modifications, enter

    check grant leaders on modify_software review examples

Read the exact grant, scope, conditions and limitations for each example.
Reject an offer only when you can establish that it falls short of your
needs or grants more than you accept. Type `reject grants` followed by the
displayed numbers separated by spaces, or press Enter to leave all open.
The command returns to the interview after this topic. Check the remaining
requirements separately. The modification grant alone cannot establish
that a license fits the project.

You can run this check at the scope checklist or after leaving details
uncertain. A rejection can remove the only edition behind a scope question.
In that case Choose no longer needs to ask it. If you already skipped the
question, your session retains that choice.

The menu counts the examples currently available for grouped review.
If one permission matters most, use its individual topic command first.
Rejecting a grant can change the leaders and the remaining examples.
Use `check grant leaders review examples` to step through the available
grouped reviews, once per topic. Each screen shows one example per scope.
When some offers are hidden, the screen shows how many offers you saw
out of the total. It separately counts unshown offers whose conditions,
finding text or limitations differ from their scope example. One offer
can contribute to all three counts. Matching wording alone does not
settle applicability. Return to the interview and use the
displayed `scopes` command for current numbers before checking other offers.
If your conditions match the previous topic exactly, Choose points this
out. Type `limits` at the guided prompt to see your requirements again
without recording a decision. Check each offer separately.
Press Enter to leave those grants open or type `stop` to return to the
interview. Rejections take effect after each topic. Choose refreshes the
leading editions and numbers before showing the next topic. Earlier
decisions remain in effect if you stop or enter an invalid response.
Use the individual checks for offers outside these examples.

Use `check grant leaders topics` or `check conflict leaders topics` to count
only checks for the current top rank. For example, `check grant leaders on use_software`
opens the first such permission. An empty list can mean there is no leader or
no decisive single term. A leading candidate may still have unresolved conditions.
At the end of the interview, type `menu` to repeat the review options after
browsing. Choose refreshes them when your answers change. Check the new
ranks and numbers before deciding.

Append `find TEXT` instead of a number to search the findings, conditions and
limitations of those checks. For example, try `check grant leaders on use_software find days`
or `check conflict find distribution`. The phrase search ignores case and
extra whitespace. Each page shows up to eight matching commands with the original
check numbers and claim references. It does not search the user's answers,
infer applicability or establish that an unmentioned restriction is absent.

Insert `page N` immediately before `find`, `periods` or `scope` to see
later matches. For example, `check grant leaders on modify_software page 2 find modify`
keeps the check numbers from the complete list. Follow the next-page command
shown after each group. Repeat the search after revising answers.

Use `check grant leaders on modify_software scopes` to see the first
check in each recorded scope alongside its number and edition. The preview
shows that edition's statement or, if absent, its first condition.
Other editions in the group can have different terms. Open the numbered
checks to read their full conditions and evidence before deciding.

For a single prompt across several scope examples, use
`check grant leaders on modify_software review examples`. Choose shows
the full terms for the first check in each scope, using the original check
numbers. If checks 3 and 12 are both displayed and each conflicts with your
needs, type `reject grants 3 12`. Only those editions are excluded. Press
Enter to leave all examples open. Other grants in each scope remain
unevaluated by this command. Use individual checks for ambiguous offers.

Use `check grant leaders on modify_software scope private` to search the
recorded scope values separately from the statement, conditions and limits.
Spaces can stand for hyphens and underscores. Read the exact scope label
and open the numbered check before deciding whether it applies. A scope
match alone cannot exclude an edition.

For example, `check grant for MIT topics` lists requirements for that edition.
Use `check grant for MIT on commercial_use` to inspect its first available
commercial-use offer. To inspect the second such offer across all remaining
editions, use `check grant on commercial_use 2`. The same filters work with
`check conflict`. Numbering is local to the filters.

For a shortlist, use `check conflict for MIT` or replace MIT with an
unambiguous identifier or canonical ID. Use `check conflict for MIT 2`
to see the second check for that edition alone.

Read the exact scope, conditions and evidence before deciding. Press Enter
to leave the term open. Use `check conflict 2`, `check conflict 3` and so on
to inspect later possibilities. Numbering starts at one and can change
after any answer or revision. Confirmations apply to the specific claim
revision wherever it occurs. They never follow from ranking, a tie or a
textual omission alone. Use `review CANONICAL_ID` for other checks, including
permissions that may be too narrow for your needs.

You can also type `compare FIRST SECOND` during Choose. After a substantive
answer, a full comparison of two remaining editions explains which ranks higher
on your answers and why, or reports a tie. JSON includes `answer_ranking`
with the edition ID in `ahead` and the first deciding factor in `ranking_basis`.
Both are null for a tie. This ordering applies only to the pair. Equal scores
do not imply equivalent terms. Type `compare tied`
to inspect the current example pair of tied leaders without changing
your answers. A single leading candidate can still have unresolved
competitors. In that case use two explicit identifiers. The interview
keeps your answers and normally checks that neither edition was excluded.

When a comparison lists optional checks, type a displayed `review` command
in Choose to inspect the exact term before deciding. An attribute filter
limits these checks to that topic. JSON `review_options` associates each
available check with an edition, attribute, kind and claim revisions.
These checks concern your answers. Both licenses can need the same check,
even when the comparison suppresses a shared characteristic.

To check an exclusion without revising your answers, type
`compare --include-excluded FIRST SECOND [ATTRIBUTE]` or run

    license-index choose --policy PATH --resume session.json --compare MIT Apache-2.0 --include-excluded

The eligibility section considers all mandatory answers, even when the
comparison focuses on a different attribute. It lists each conflict and
the claim references behind it. A grant you explicitly rejected reflects
your decision about acceptable terms. It does not establish whether that
grant applies to your work. The JSON `eligibility.left` and
`eligibility.right` objects give each edition's tier and
`mandatory_conflicts`, including any `rejected_grants`. Inspecting a
license never restores it or changes your answers.

If both named editions are tied for the lead, Choose explains that exact
pair in the order you entered it. The JSON `tie_diagnosis.reasons` groups
the relevant questions by cause. The comparison leaves the ranking unchanged.
Comparisons identify active mandatory answers and preferences separately.
Comparing two names for the same edition does not decide which version
options a project offers. When two distinct registered identifiers
resolve to one edition, JSON includes `identifier_notice` alongside
`same_edition`. Check each side's `compared_as` and the project's actual
notice before relying on a version or exception choice.

To inspect a specific question during Choose, type
`compare FIRST SECOND commercial_use`. The focused view includes the
evidence even if the records match. Each active requirement or preference
shows the answer, the outcome for each edition and the reason for that
outcome. The JSON fields `requirement`, `left_evaluation` and
`right_evaluation` describe this personal assessment separately from
the comparison of the underlying records. A changed outcome on an active
requirement takes priority in the overview. All active mandatory choices
still determine which editions remain eligible.

You can focus on an activity or version choice as well. Look for the
`--attribute` suggestions in the detailed report for the two editions.
For example, if the report lists `patent-litigation-termination`, run

    license-index compare MIT Apache-2.0 --attribute patent-litigation-termination --legal --policy PATH

Or type `compare MIT Apache-2.0 patent-litigation-termination` during
Choose. The standard view shows conditions, limitations, scope and source
locators. The legal view shows permitted excerpts when the exact text
and range can be verified. Use the displayed `--attribute` identifier to
reopen one question. When several topics cite the same bytes, the side-by-side
view prints the passage once per edition and keeps each topic's own references.
The command rejects a topic absent from both
profiles. A one-sided assessment leaves the other side open. A version
choice still depends on the notice applicable to the actual project.
The overview groups links by notice question and names the edition assessed
for each link. Two separate links under one question do not establish that
the options correspond. An exact `-only` selection stays fixed. For example,
when listed, use `--attribute unnumbered-version-choice` to check the terms
that apply if a project notice specifies no version number.

For these unscored topics, JSON identifies the requested ID in
`focused_context`, the classification and claim references in
`context_comparisons`, and the evidence in each side's `context_terms`
or `version_elections`. The scored `rows` array is empty. This inspection
does not add an answer, change a ranking or expand the qualified catalog.

With `--policy`, Compare uses the same selected terms and applicability
rules as Choose. An offline snapshot supplies unverified observations.
Without either input the command preserves provisional registry profiles
and their source locators. The original multi-entry comparison remains
available for three or more identifiers.

The concise view omits matching findings and shows up to three main topics.
When license delivery is shown, it can include related findings about
marking changed files and keeping upstream notices. Follow the displayed
`--attribute` references before applying those findings to a release.

For binary distribution, check which delivery route you plan to use.
When the selected edition records contain these topics, inspect
`written-source-offer` for the recipients and duration of your own offer,
or `forward-source-offer` for passing along an offer you received.
Use `physical-object-code-source-option` to inspect the conditions for
accompanying a physical product with source. This is one delivery route.
A missing finding for the other edition leaves that route unresolved.
Use `source-contents` for what to include, `source-format` for access
requirements and `installation-information` for installing modified builds.
Use `noncompliance-reinstatement` to review the consequences of a violation
and any deadlines. Compare `peer-source-directions` with
`incidental-peer-receipt` to distinguish sending from receiving. Use
`acceptance-and-sublicensing` to inspect how recipients get rights, and
`technological-measures` to check any terms about technical protections.
These findings do not change the score of a license. A missing assessment
leaves the question open.

For example, if `--detailed` lists the following topics, use the same ID
with `compare --attribute`, during Choose, or with Generate's
`--compare-attribute`.

| Decision | Topic to inspect |
| --- | --- |
| Give a copy to a service provider | `running-and-contractors` |
| Package independent components together | `whole-work-and-aggregation` |
| Find the permission request procedure for incorporating code under different distribution terms | `incorporation-permission-request` |
| Set a price for copies or paid services | `copy-fees-and-recipients` |
| Ship unchanged source | `verbatim-copy-notices` |
| Modify files or ship an interactive interface | `modified-interface-notices` |
| Evaluate country-specific terms | `geographical-distribution-limit` |
| Check an express patent grant or a separate commitment | `patent-acts`, `patent-arrangement-scope` |
| When may you use a name or mark in a notice or product? | `brand-rights` |
| Who is responsible if you offer support or a warranty? | `support-responsibility` |
| Can you distribute under another license or a later version? | `secondary-and-later-versions` |
| What must you do if a legal order prevents compliance? | `legal-impediments` |
| Where can a license dispute be heard and under which law? | `litigation-forum` |
| Can you change the license document itself and how is it interpreted? | `license-document` |
| Check sale and downstream rights | `reuse-and-sale` |
| Promote a derived product by name | `promotional-names` |
| Add conditions to your contributions | `supplementary-terms` |
| Link or replace a library | `combined-work-terms`, `library-relinking` |
| Distribute headers or a modified library | `library-header-material`, `library-input-dependency`, `side-by-side-libraries` |
| Check which versions a library notice offers | `library-version-choice` |

For `--attribute combined-work-terms`, an edition that lacks an express
special linking route can still have conditions on conveying a whole work.
The focused report shows these separately in `related_context_terms` when
one matching assessment covers the same source, edition and material.
Read its limits for independent works and arrangements with contractors.
The extra context does not change the comparison classification or Choose
ranking. Generate uses the same context for the existing edition only.
In a focused legal comparison, read the separate whole-work row alongside
the linking finding. Its citations support the general conditions and cannot
determine whether a particular link is covered. In `--legal --json`,
Compare puts this row in `related_context_legal`. A side marked `not_linked`
has no separate term linked to this finding. Its legal effect remains open.
Generate includes the existing edition's references in `related_edition_legal`.

Each topic describes a specific activity. A finding about the text of a
license does not determine which edition applies to your project.

Long overviews direct you to complete activity findings with `--attribute`.
Compare considers the length of both statements before expanding a
secondary question. A shorter entry gives the comparison classification
and the exact option to inspect both sides. When the evidence statuses
differ, it also identifies which edition has each status. Open that topic
to check the conditions and scope before applying a finding. A question
alone does not establish a difference. Explicit Choose answers retain priority.

In a source checkout, supply the pinned policy to inspect selected activity
findings. Use `--topics` with the same policy and pair to find available IDs.
For example, use `license-index compare MIT BSD-2-Clause --attribute reuse-and-sale --policy PATH`
to inspect the language about sale and downstream rights when those findings
are available. If both editions have paired reuse, warranty and liability
assessments, the overview can group them with notice and promotion terms.
When a reuse term and a selected copyright permission refer to the same
edition and source revision, the overview can also show a condition
recorded as a limitation of that permission. Follow `--attribute copyright_grant`
to inspect its separate scope. This does not change the comparison classification.
Matching descriptions appear once in the overview. Open the linked topics
for the individual evidence and limitations. A missing endorsement condition
does not grant permission to promote a product by name.

For example, run `license-index compare GPL-2.0-only GPL-3.0-only --attribute supplementary-terms --policy PATH`
with the selected evidence available. When a verified GPL combination term
references AGPLv3 and its network offer is available, the focused and detailed
views show that evidence under its own edition. JSON keeps it in
`related_evidence` outside the two profiles. It does not change the comparison
classification or Choose scores.

When both editions have a notice summary, Compare groups the distribution
instructions and keeps individual notice questions available in the
detailed view. Explicit Choose requirements keep their own evidence.
For patents, check the acts covered and the litigation triggers separately.
When a comparison covers many distribution decisions, the overview puts
shipping, modification and patent terms first. Under “Other decisions”,
use the indicated `--attribute` option with the same editions to inspect
the full findings, conditions, exceptions and citations for that question.
“Unassessed” means the comparison lacks a finding for that edition.
An omission finding identifies something the reviewed text leaves
unspecified within its scope. Neither establishes permission.
For warranty and damages questions, distinguish the default protections
from extra obligations a distributor can accept. Where an activity is
available, follow its `--attribute` link for exact conditions and limits.
An assessment that gives more detail for one edition does not establish
that the other lacks that limitation. For downloads, Compare distinguishes
sending object code to peers from incidental receipt when the supporting
findings are available.
The detailed view includes evidence gaps and conditions. The JSON
`license-comparison-v1` rows preserve both sides, including matching
findings, so a consumer can audit what was suppressed. Each attribute
has a classification and a relevance label. The `edition_label_only` classification
means the recorded findings differ only by the name or identifier of
the edition. It leaves legal equivalence open. A difference in scope does
not prove opposite terms in the same situation. An omission describes
the text searched and leaves other rights open. Equivalence of recorded
findings does not establish legal equivalence of the instruments.

In a detailed comparison, a marker such as `[Q1]` refers to the exact
condition or limit listed at the end of that report. It applies at
each marked finding. The numbers are local to the report. Use the claim
identifier and revision to cite evidence across reports. Focused
`--attribute` views keep the complete conditions inline.

Use `compare GPL-2.0-only GPL-3.0-only --detailed` to inspect the
notice conditions for choosing later editions. The examples describe
separate grants with a later-version option. Check the notice on the
actual work before applying them. Missing or unnumbered notices, proxy
authorization and cross-version compatibility can require separate evidence.
Use `--legal` to inspect available source passages alongside each other.
When a provision refers to a third edition, look for its separate
evidence below the two columns. For example, the GPL 3 supplementary
terms can point to AGPL 3 network terms. With `--attribute network_source_offer`,
follow the GPL 3 or LGPL 3 reference to both parts of AGPL 3 section 13.
Check when the remote-user offer applies and which incorporated GPL source
it covers. A reference alone does not trigger the offer.
The optional `related_legal` array in `--legal --json`
links these sources to the referring claims. If verified local text
is unavailable, the references remain visible without excerpts.

Compare, Choose profile inspection and Generate's existing-license comparison
share `version_elections` and `context_terms` on each applicable edition.
For example, a source delivery method can have conditions that do not
fit a single catalog answer. Detailed comparison groups those findings
by topic with their conditions and evidence. A finding on one side
leaves the other side unresolved unless it has its own evidence.
The optional JSON array `context_comparisons` links each topic to both
sets of claim references. A missing side yields `insufficient_evidence`.
Two textual omissions remain `unresolved`. An express provision compared
with an omission yields `textual_treatment`. For example, check whether
the definition of control includes exactly half the outstanding shares
and whether other control tests apply. A missing definition does not
decide how the license applies to a particular organization.
The optional `version_election_legal` and `context_legal` sections carry
legal references outside the attribute rows. Where the selected evidence
supports it, the overview links network source offers to copy transfer
and combination terms, change notices to their date requirements, and
file-level licensing to the treatment of larger works and executables.
Each related finding has its own reference. It can clarify a narrower
case while the broader question remains unresolved. The side-by-side legal view
aligns additional terms by topic, skips supported equivalent findings and
marks an unassessed side as unknown. Only citations for the same topic
can supply its excerpts. Full export or archive replay rebuilds this context from
the claims, their support edges and matching entity revisions. A standalone
v1 snapshot cannot supply it. Archive observations remain unverified.
These records never contribute a score, exclude a candidate, change the
attribute count or select a clause. Focused text views omit this context.

The legal view reads locally packaged publisher text through the existing
registry checks. Selected citations must match the source byte range
and digest. For provisional profiles, a numbered section locator can
display the containing section when its boundaries are identifiable.
Offsets are zero-based with an exclusive end. Use `--legal --json` for
exact bytes encoded as UTF-8 text, document digests and rights references.
When no passage can be verified, follow the listed source references.
Each side's `excerpt_status` distinguishes a verified passage from a
missing source reference, missing packaged text, ambiguous identifier,
unsupported representation or unavailable verified range. For admitted
publisher Markdown, only explicit source citations with matching byte
ranges and digests can supply excerpts. Whole-document citations remain
references. A missing excerpt says nothing about whether a term applies.
The legal view labels passages with `P` and references with `R`. A later
topic may point to an earlier label on the same side. Labels are local to
one comparison. Use `--attribute` to read a topic in isolation or
`--legal --json` to retain the complete evidence for every topic.

Compare and Choose check whether a condition changes only by naming
the edition. A publisher label qualifies for this check when the finding
records the same edition in both its scope and applicability. Only complete
labels match. Extra words, version suffixes and additional conditions
remain significant. A difference in the evidence statements or their
limitations can still appear in the detailed report. Matching condition
wording alone does not establish legal equivalence.

When several candidates share the highest rank, Choose reports the
reasons for one example pair under `tie_diagnosis`. It separates missing
evidence and open questions from topics you skipped, differences outside
the active interview and matching findings on your answers. Wording or
scope differences can call for finer questions. Different states at the
same rank warrant a review of scoring. Neither observation on its own
establishes a ranking bug. These diagnostics never select a winner.

The candidate list identifies which mandatory answers still lack evidence.
For example, a conditional restriction alone cannot establish the permission
you requested. In candidate JSON, `mandatory_gaps` lists affected attributes
and distinguishes `restriction_only`, `permission_only`, `absence_only`, `unknown` and
`inapplicable`. The field is omitted when there are no such gaps.
The original evaluations stay in `outcomes`. Inspect the edition with
`--assess` and the same answers before drawing a conclusion.
When you focus on a single attribute, Choose keeps the reason for that
topic even if no follow-up can resolve it. For example, matching evidence
on a mandatory requirement can leave a tie intact. A basic question with
the same outcomes on both sides appears under `question_limits` instead
of being suggested as a way to break the tie.

For active unanswered questions, `tie_diagnosis.question_previews` shows
which basic preference answers produce different evaluations for the
two candidates. Each answer's `tied_outcomes` counts its evaluations across
all current leaders, including those outside the displayed list. These counts
describe that one question. Other editions can still take the lead when
you answer it. Type `ask ATTRIBUTE` to open a suggested question.
`question_limits` identifies questions where basic
answers match or more evidence or scope is needed. `unscored_context`
identifies differences outside the scored catalog.

When the basic answers do not distinguish a pair, Choose also checks
whether the editions have findings about the same activity and material.
The example pair favors different evaluations on existing answers, then
an unanswered question that exposes a conflict. Questions that need no
additional context compete alongside questions with a shared scope.
For equally strong contrasts, fewer required scope fields take priority.
This changes which pair you see without changing any scores.

Use `compare tied` to inspect the example. For a question showing an exact
scope, type `consider tied ATTRIBUTE` to inspect both editions, the proposed
preference, scope and projected ranking. For example, if the current example
suggests `reciprocity_work`, type `consider tied reciprocity_work`.
Only confirm when all scope values fit your work. The choice applies to all
editions as a preference. It does not accept any extra conditions.
Press Enter to decline. With a saved interview, `--consider tied ATTRIBUTE`
previews the same proposal without applying it. A new answer can change the
example pair, so the command checks the current comparison each time.

If an `ask ATTRIBUTE` suggestion
appears, read the scope and both findings before opening the question.
For example, if the terms of a modified work matter to you, type
`ask reciprocity_work`. Choose `preference explicit_absence` only if you
want the provision left out. Answer the applicability questions for your
actual work. You can also use `context ATTRIBUTE DIMENSION VALUE` for
each applicable dimension shown. Skip a scope you cannot confirm.

In JSON, `tie_diagnosis.scoped_questions` gives the answer, context,
both evaluations and `tied_outcomes` across the original tied group.
Counts describe a hypothetical preference before reranking. A conflict
can leave every other edition conditional, unknown or outside scope.
None of those outcomes demonstrates that the provision is absent.

Each scoped question also includes a `projected_result`. Choose applies
that preference and its displayed context in a temporary session and
reranks the full inventory, including editions outside the original tie.
The preview shows how many editions would remain and whether one would
lead. A single leader can still have unresolved competitors. Only a
supported recommendation sets `recommended_id`. Viewing the preview
leaves your interview unchanged.

If a specific set of conditions distinguishes the two evaluations,
`conditional_questions` offers an additional preference. Use the
displayed `consider CANONICAL_ID add-N` command to inspect both findings
and the exact proposed conditions. Confirm only if the wording and scope
reflect your preference for every candidate. Declining leaves the session
unchanged. The proposal never replaces an earlier answer. Matching one
edition's wording does not prove another edition fails your requirement.

When an exact conditional answer would give the two editions different
outcomes on one question, `tie_diagnosis.conditional_previews` lists the
proposed answer, its evidence reference and both hypothetical evaluations.
Choose and `compare tied` show up to one example per side. Type `consider CANONICAL_ID NUMBER`
in the same interview to review its full scope and terms. Decline to
keep your current answer. An accepted change applies to every candidate.
An unresolved result for another edition leaves that question open.
Before either form of `consider` asks for confirmation, Choose counts
how many currently remaining editions support the proposed answer,
conflict with it, remain conditional, lack evidence or fall outside scope.
The counts cover that one answer before any additional confirmations.
Choose then previews the overall result with your other answers and no
further confirmations. It includes previously excluded editions that
would return after the revision. A single highest rank can still leave
too much uncertainty for a recommendation. The machine method
`preview_conditional_action` returns these counts and the provisional
recommendation ID in `projected_result`. The interview stays unchanged
until you accept.

An earlier confirmation that a conflicting term applies covers the answer
you gave at the time. You can still inspect a different conditional
requirement. The preview names the claim revisions whose confirmations
would be cleared and shows how many excluded editions would return
without fresh confirmations. The JSON proposal lists those references
in `clears_confirmations`. Previewing leaves all confirmations in place.

For these replacements, type `replace` to adopt the proposed answer
and review opposing terms again. A blank reply or `yes` at the replacement
prompt keeps the original answer. Only confirm a conflict again if it
applies to the new conditions. The resulting ranking can differ from the
preview when you do so.

For a read-only preview from a saved interview, run
`license-index choose --policy PATH --resume saved.json --consider CANONICAL_ID NUMBER --json`.
Use the current revision number from `--assess` or the `add-N` shown for a tied pair.
Numbers can change after a revision. Omit `--json` for a readable summary.
The command exits without prompting or writing a session.

For a single number or a comma-separated group, the preview also explains
which other answers still lack support for that edition. See
`projected_gaps` in JSON for the requested state, strength, reason and
evidence for each such answer. An empty evidence list means there is no
finding for that attribute. An empty gap object for one edition does not
resolve uncertainty about other editions.

Use `consider remaining terms` or `--consider remaining terms --json` to
search every surviving edition in evidence order. This search requires
one unambiguous proposal per open answer and retains each condition you
entered verbatim. It cannot verify that additional terms suit your use.
Check `would_clear` for the prior applicability decisions that accepting
each revision would remove across the inventory. Preview the numbered
changes before reconsidering any requirement. The search itself changes
no answers, confirms no terms and makes no recommendation.

Type `consider leaders terms` to search the current leading group for
editions offering exactly one supported conditional revision for each
open answer. The search skips conflicts, ambiguous alternatives and
revisions that would erase a prior confirmation. It displays up to three
examples in ranking order. Get the full list in `individual_options` with
`license-index choose --policy PATH --resume saved.json --consider leaders terms --json`.
Each revision would change your requirement across the inventory. The
search checks each change separately. Use the displayed preview command
to check combined effects, and keep your original requirements whenever
the proposed conditions do not suit your project.

If you requested a prohibition or the absence of an express provision,
`assess` can offer a narrower version under the edition's exact conditions.
The answer keeps its original state (`prohibit` or `explicit_absence`).
A match requires the corresponding restriction or explicit absence finding,
the recorded conditions and the applicable scope. Silence leaves the
question open. A request for absent wording does not establish permission.
Changing your requirement can invalidate earlier confirmations. Inspect
the listed claims before typing `replace`. Any new conflict confirmation
must cover the revised conditions.

To see how several revisions interact, select their current numbers from
one assessment. For example, if options 1 and 3 concern different answers,
type `consider CANONICAL_ID 1,3` or use
`choose --policy PATH --resume saved.json --consider CANONICAL_ID 1,3 --json`.
The preview shows the exact terms, scope and evidence for each proposal,
the edition's projected assessment and the overall ranking. Each proposed
revision keeps its original strength and applies across all editions.
The preview identifies up to five editions that would return or be excluded
and shows which mandatory answers changed their eligibility. In JSON,
`projected_result.eligibility_changes` lists every such edition with its
projected tier and the previous and projected outcomes for each decisive
answer. A restored edition can still have unresolved requirements.
`projected_result.demonstrated_leaders` lists the best supported matches
under the proposed answers. Check `recommended_id` separately because
unresolved alternatives can prevent a unique recommendation.
The preview rejects competing alternatives for one answer, changes to the
active questions and `add-N` preferences. It cannot accept a group of terms.
To review the proposed changes one by one during an interview, type
`consider CANONICAL_ID 1,3 individually`. Choose follows the exact terms,
scope and claim as numbers change, recomputing the impact before each
decision. Enter keeps your answer. Each accepted revision applies immediately,
even if the review stops early. The review stops if the edition is excluded
or a remaining proposal disappears or becomes ambiguous.
The session API provides the same preview
through `preview_conditional_revisions(candidate_id, [1, 3])`.

When comparing tied leaders, Choose supplies the combined command for
each edition with several revisions if each affected answer has only one
proposal and the active questions stay unchanged. Inspect the terms and
scope separately for each edition. JSON lists these commands' revision
numbers under `tie_diagnosis.combined_previews`.

The preview's `joint_outcomes` counts each currently eligible edition once.
An edition can support all revised answers, conflict with at least one,
or have open findings without a conflict. These counts cover only the
proposed changes. The overall ranking also considers unchanged answers
and any editions that return to consideration.

During Generate, type `compare MIT` or run
`license-index generate --policy PATH --resume draft.json --compare-profile MIT --json`
for a saved Generate session. If you have a list of answer actions instead,
replace `--resume draft.json` with `--answers draft-answers.json`.
For a full text report use `--compare-profile MIT --detailed` without
`--json`, or type `compare-detailed MIT`. This includes the rendered
units and recorded edition activities. The default overview groups
confirmed private evaluation and internal use choices with the relevant
edition evidence when the three rendered units, byte ranges, package
digest, decisions and comparison topics support it. In that overview,
read the opening grant paragraph for the offeror's delivery duty.
Check the existing license's copy notices separately. Use `--detailed`
to inspect all three confirmations alongside the rendered terms.
Missing inputs retain the general report. The digest check concerns the rendered
bytes only. It does not establish the rights to use the text, its
legal effect or qualification for release.
To inspect one active decision, type `compare MIT redistribute_binary` or
add `--compare-attribute redistribute_binary` to the command. The filter
affects the comparison rows only. The full draft, its hash, grant effects
and evidence stay intact.

For a rendered draft, check the offer details at the top of the comparison.
These fields come from the actual draft, including any recipient or workflow
identifiers used in its wording. They describe the draft alone. The terminal
shows up to three covered paths and the total count. Check the complete list
in `LICENSE` or the comparison's JSON `rendered_fields.COVERED_ROWS` when
present. An earlier answer that no longer supplies wording disappears here.

The full terminal comparison includes distribution duties linked to
rendered clauses when the selected evidence supports that view. Check each
listed topic with `--compare-attribute` to inspect the draft wording,
edition findings, conditions and scope. A recorded duty in both texts
can have different triggers. A question left open by one text does not
establish a waiver. JSON retains the underlying decisions and findings.

When a rendered restriction is linked to a selected permission in the
existing edition, the overview shows the corresponding draft clause once
with its location in the UTF-8 LICENSE file. Read its exceptions before
acting on a decision label. For example, an internal-use draft can allow
employees to exchange copies under specified conditions while restricting
distribution outside the organization. An unknown comparison leaves the
application of the existing terms to the draft's circumstances open.

When comparing a draft with GPL 3 or LGPL 3, use
`--compare-attribute network_source_offer` to follow the existing
edition's reference to AGPL 3. Add `--legal` to inspect available passages.
Check the trigger and the scope of the source offer separately. These
references do not establish that the generated draft has the same obligations.
JSON keeps third-edition evidence under `related_evidence` and its passage
results under `related_legal`, separate from the draft and the selected edition.

For an unassessed change-notice topic, try `--compare-attribute mark_changes`.
Generate locates lines containing “changed-file notice” or “notice identifying
that file as changed” in fixed clauses without variables. Inspect each match
in context. A hit establishes only that wording is present. A miss cannot
establish that the draft lacks a notice duty. JSON keeps these
`draft_wording_matches` on the unassessed row with the clause ID, version,
SHA-256 of the line and zero-based UTF-8 offsets into LICENSE (end excluded).
They remain separate from qualified passages in legal mode.

The same navigation works for `patent_grant`, `trademark_use` and
`promotional_name_use` when the draft effect is unassessed. The search
matches whole words for patent and trademark (including plurals, trade
mark and trade-mark), “marks for promotion” and “name” or “names”
followed by “for promotion” or “or marks for promotion”. It skips clauses
with variables so author-entered values cannot supply a match. Read each
line in its surrounding clause. A word may occur in an exception, a denial
or an unrelated provision. A match cannot supply a decision or populate
an otherwise empty verified draft passage.

For a rendered draft requiring source delivery or copyright notice
preservation, focus on `source_disclosure` or `preserve_copyright_notice`.
With selected evidence the opening summary separates your choice from
the edition's findings. Check the conditions below before relying on a
particular delivery method or notice placement. Where present,
`related_edition_topics` lists other supported filters for the existing
edition only. For copyright notices, `related_notice_attributes` points
to separate distribution questions with recorded findings. These links
make no finding about the draft. When available, `related_edition_evidence`
includes the edition's separate findings on modified copies and interface
notices, or on physical delivery and remote source offers. Each retains its
own conditions and limitations. These findings do not enter the comparison
of the requested draft provision or change its rendered wording.
In focused legal mode, `related_edition_legal` keeps those edition citations
separate from the draft clause. Only verified ranges from admitted publisher
texts appear as excerpts. Repeated passages share a label in terminal output.
The draft's treatment of these additional conditions remains unassessed.

A focused Compare, Choose or Generate result can list
`other_source_records` when another active license record has selected
evidence for the same attribute with the same source digest. Inspect the
linked canonical ID separately. One source can contain multiple notices
or support different scopes. A shared digest establishes neither alias
identity nor matching terms. Links never change scores or supply missing
evidence for the selected record.

The same filter accepts a recorded activity or version choice from the
existing edition. For example, when the selected evidence includes that
topic, type `compare Apache-2.0 contribution-terms`. The draft has no
independently assessed counterpart on these topics. The result preserves
the existing edition's conditions and limitations and reports
`draft_topic_status` as `unassessed`. In `context_comparisons`, the
draft is on the left and the existing edition on the right. This leaves
any practical gain or loss open even after the draft renders.

The comparison uses Choose's assessment of the existing edition against
each explicit decision. For incomplete drafts `comparison_basis` is
`intent_only`. With a rendered draft, inspect the text hash, matching
clause IDs and additional effects of the grant alongside the comparison.
For a rendered draft, `draft_confirmations` preserves the questions you
confirmed, the hashes of their rules and answer basis, and the rule evidence
references. For example, a general source sharing requirement may have
a specific delivery method. Confirmations record your choices and assertions.
They do not establish that the existing license imposes identical conditions.
A focused view includes only confirmations linked to the requested topic.
A focused comparison shows the wording of each linked clause, including
any fields you supplied. A clause may express more than one decision.
In JSON, each `draft_evidence` entry includes `rendered_text` and
`license_utf8_range`. To verify the passage, read `LICENSE` as bytes,
take the slice from `start` (zero-based) up to but excluding `end`, and
compare its SHA-256 with `rendered_sha256`. The terminal escapes control
characters. The byte offsets refer to the file inside the ZIP.
When the rendered grant includes a permission you did not separately
request, `additional_permissions` compares that permission against the
existing edition. Its `effect_ids` link to the composition claims in
`inherent_effects`. Its `rendered_clauses` link to the hashed draft evidence.
For example, use `compare MIT hosted_service_use` to check a hosted use
covered by a broader grant. The comparison leaves skipped answers intact.
An explicit permission appears once in `decisions`. An intent-only draft
has no additional rendered permissions.

When a draft has been rendered, `other_edition_terms` lists topics with a
recorded permission, duty, prohibition or conditional term in the existing
edition outside those comparison rows. For example, if you skipped source
delivery, try `compare GPL-3.0-only source_disclosure` to inspect the
existing edition's findings, conditions, limits and references. Each such
topic is marked `unassessed_draft_effect`. This does not mean the draft
removes the duty or that the existing term applies to your project.

Each decision includes a general `comparison` and a `draft_scope_comparison`
using the exact context of the draft. For example, a general match may
remain unknown for a specified jurisdiction. Inspect `unmatched_draft_dimensions`
for labels that differ or lack evidence. Draft scope accepts free text, so
different labels may overlap. Supplying context does not confirm prerequisites.

For decisions and additional rendered permissions, the optional JSON fields
`possible_conflict` and `grant_evidence_gap` carry the same warnings as Choose
for the general comparison. For example, `restriction_only` means there is
no corresponding grant in the assessed findings. The separate fields
`draft_scope_possible_conflict` and `draft_scope_grant_evidence_gap` appear
only when the comparison in draft scope produces those warnings. Missing
warnings do not establish a match. Use `--compare-attribute ID` to inspect
the reasons when both comparisons are unknown for different reasons.

For open questions, `edition_scope_previews` tests your requested term in
each recorded scope of the existing edition. Each preview evaluates all
findings for the question and lists conditions still to check. For example,
a permission supported for teaching may leave a research draft unresolved.
The preview does not change the draft, confirm that teaching covers research,
or establish the effect of the proposed wording.

`edition_conditional_terms` shows when the existing license could satisfy
a narrower choice under its stated conditions. Compare tests the same
direction of permission or duty against the entire edition using Choose's
conditional revision checks. A listed alternative does not confirm that
you meet its conditions or authorize a change to the generated license.

Run `license-index choose --policy PATH --profile-coverage` without interview
answers to see which topics have evidence. Add `--json` for the snapshot
revision, qualification labels and counts in `by_attribute`. The same
counts are available from `KnowledgeSnapshot.profile_coverage()`.

For each attribute, add these six counts to recover the active license count.

- `substantive` includes a recorded permission, prohibition, requirement,
  conditional finding or explicit absence. A restriction alone does not
  establish permission.
- `not_addressed_only` counts textual silence.
- `unresolved_only` counts assessments with an open conclusion.
- `inapplicable_only` counts findings outside the assessed scope.
- `mixed_gaps` combines multiple states from the preceding three categories
  in one cell without a substantive finding.
- `missing` means the edition has no finding on the topic.

Within the substantive count, `with_conditions` means at least one
substantive finding has conditions or a conditional state. `with_other_states`
means a gap accompanies the substantive finding. These subsets can overlap.
Inspect `--profile CANONICAL_ID --attribute ID` for applicability and sources.

Both `benchmark_choice` and `benchmark_compare` report `profile_coverage`
across all active licenses, even when the interview benchmark targets a
subset. Each license and attribute counts once. Several findings about
different activities can populate one cell. If their states differ, the
cell counts as `mixed`. The `findings` total counts each projected finding,
including those supplied directly by a selected claim. Counting mapping
records alone can therefore overstate or understate coverage.

In JSON, `licenses_by_substantive_topics` groups editions by how many topics
have at least one substantive finding. A key of `"12"` means exactly twelve
topics, even if a topic has several findings. Only observed counts appear.
The groups sum to the active license count. The separate
`licenses_with_gaps` counts each edition once per type of gap, including
gaps alongside substantive findings. These counts can overlap. An edition
can have a term on every topic and still leave a particular use unresolved.

A profile with all cells present may still contain `unresolved` findings
or `not_addressed` observations about textual silence. Neither establishes
a right or a prohibition. Check the conditions and scope before deciding
whether the evidence answers your question.

The Compare benchmark reports `pairs_by_classification` for the number
of unordered pairs with at least one attribute in each class. A pair may
appear in several classes. Each row of `classifications_by_attribute`
counts the checked pairs exactly once. These counts exclude self checks
and contextual topics outside the attribute inventory. They measure
structural coverage and cannot establish independent legal accuracy.

To run Choose scenarios and the full Compare population together, use
`python -m tools.benchmark_choice --policy PATH --scenarios cases.json --compare-population`.
The command loads and validates one selection for this invocation. Each
benchmark starts its own sessions. The output contains `choose`, `compare`
and `shared_load_seconds`. The last field covers the entire load, including
validation and projection. Both results must agree on revision, qualification
and profile coverage. If validation expires before output, discard the run
and obtain a current selection. No verification receipt is saved for reuse.

From a development checkout run `python -m tools.benchmark_compare --policy PATH`
to check every unordered active pair in both orders. For an extracted
bundle, use `--root BUNDLE` without a policy and treat the result as an
archive observation. The check counts every attribute, compares both
directions and rejects equivalence based on unresolved or absent evidence.
It also checks the displayed cells against the original candidate facts,
including the evidence, conditions and scope. This catches a consistent
swap of the two editions even when reversing the command looks correct.
The benchmark checks each pair's classification against its source
findings as well. A missing side requires an insufficient-evidence result.
If both sides have findings, an unresolved or inapplicable term keeps the
result unresolved. Silence cannot establish a permission or restriction.
Equivalent findings must agree on their states, predicates, applicable
contexts, conditions, statements and limits, including repeated findings.
An unconditional difference requires one finding per side, different
states, matching scopes and no conditions. A conditional difference
requires the same scope and at least one conditional state or recorded
condition. These checks catch overstatements even if both directions
return the same incorrect classification.
The separate `self_comparisons` count covers each active edition compared
with itself. A grant for one activity and silence about another must not
produce a difference between identical profiles. The missing answer stays
unresolved. These checks do not increase the unordered pair count.
It does not score legal accuracy.

For a profile-only edit, append `--affected CANONICAL_ID` to the benchmark
command once per changed license. This development check exercises both
orders of every pair touching those IDs or profiles that currently refer
to them, plus every self-comparison. The report includes those referring
profiles in `affected_ids` and counts the remaining `unchecked_pairs`.
Run the full check without this option after a reference is removed or
redirected, after changes to shared comparison logic and for final acceptance.

### Sharing evidence for independent review

In a development checkout, `tools.benchmark_compare.pack_explanations`
accepts a dictionary of named selected reports and the verified selection
report SHA-256. It stores repeated findings once across Compare pairs,
Choose profile inspections and Generate comparisons. Each reference binds
the edition, candidate, topic, evidence role, knowledge revision, selection
and complete finding. The surrounding reports retain their own ordering,
cross-edition links, conditions, answers and conclusions.

Keep a separate trusted mapping from each case name to the SHA-256 of
its original canonical JSON. Encode it as UTF-8 with sorted object keys,
no extra whitespace, no ASCII escaping and no nonfinite numbers. Call
`restore_explanations(packet, selection_sha256, expected_reports)` with
that mapping to reconstruct the reports and verify all bindings before
review. The packet reserves single-key objects named `$finding`.

Review each composition, its material omissions and its conclusions in
context. A successful round trip establishes only that the reports survived
transport. It grants no reuse rights, independent verdict or release approval.

## Commands

From a source checkout with an active SCES publication, supply the exact pinned policy checkout:

```text
license-index choose --policy PATH_TO_SCES_POLICY
license-index generate --policy PATH_TO_SCES_POLICY
```

When a release freezes all three licensing catalogs, its offline ZIP contains a deterministic projection made after pinned policy validation. The 0.2.107-rc1 candidate covers 543 editions across 33 questions. Some answers remain conditional or unresolved. See [research status](RESEARCH_STATUS.md) for the candidate scope and [historical coverage](#historical-coverage-of-the-02106-selection) for the earlier 0.2.106 counts.

A sibling manifest checks archive bytes but cannot authenticate the archive: someone can edit the projection and recompute that manifest. Without `--policy`, `choose` treats its facts as **unverified archive observations** and cannot make a qualified recommendation. `generate` can preview an unqualified specification, but production clause text requires `--policy` with the pinned SCES checkout. The ZIP remains a development distribution unless separately published under the repository's release process.

A saved Choose interview may contain decisions about the applicability of
specific qualified claims. The offline ZIP cannot replay these confirmations.
Keep the original answers and use the matching qualified checkout with
`--policy` to replay them. You can start a separate interview in the ZIP
to explore the observations without those decisions. Its candidate list
can differ because the confirmations no longer apply.

When an assessment leaves use, commercial use or sharing modifications
unresolved, check `related_questions` in JSON or the profile commands in
the assessment. These links appear only for partial findings with related
evidence from the same edition and source. Check each separate scope.
For example, terms about distributing copies do not settle every way of
sharing changes. Following a link does not change your answers or scores.

When Choose ends with a tie, `done` summarizes the displayed examples.
When a single unresolved edition ranks ahead of alternatives, the summary
shows its per-answer findings and compares the alternatives. If two
findings disagree, read each one's conditions and limitations. One
finding can support your answer while another conflicts with it, leaving
the combined result unknown. A missing finding also leaves the question
open. A higher rank does not establish that the edition meets your requirements.
Type `done detailed` to include the displayed examples’ full evaluations and evidence. To inspect a specific edition, use `assess CANONICAL_ID` during the interview or `--assess CANONICAL_ID` with the same saved session.

Both commands accept `--json` for machine output. Without `--answers`, JSON returns current state and the next question without prompting. `--answers FILE` replays a JSON action list; `--answers -` reads it from standard input. Interactive `choose` asks one question at a time and reports the candidate count after every answer. Its prompt accepts a numbered choice, `revise ATTRIBUTE STATE [mandatory|preference]`, `context ATTRIBUTE DIMENSION VALUE`, `remove ATTRIBUTE`, or `done`; revision remains available after the last useful question. For each substantive choice it asks whether the answer is mandatory. When selected evidence requires a particular activity, material, or exact license expression, `choose` follows up in plain language. Answering "I'm not sure" leaves that applicability unresolved. A machine action can supply the same decision as `{"action":"applicability","attribute_id":"patent_grant","dimension":"activity","value":"use-contributor-version"}`; repeating the action revises it. For a conditional answer, the interactive CLI lists complete condition sets found in the remaining facts and labels their qualification; choose a set number, enter semicolon-separated conditions, or leave them undecided. On a new answer, a displayed label such as `scope 2.1` selects both condition set 2 and its first listed situation. Choose it only when every displayed detail applies. The set number alone leaves scope questions open. JSON clients can supply the corresponding `conditions` and `context` together. Revise a scope dimension separately with `context ATTRIBUTE DIMENSION VALUE`. The versioned question graph supports at most 64 activation levels and rejects deeper catalogs with an explicit error before interactive traversal. Applicability choices keep literal evidence values distinct from the actions “a different situation” and “I'm not sure,” even when a literal is named `other` or `unsure`. Interactive `generate` chooses an available qualified clause scope when clauses exist, then establishes whether each category matters and asks relevant details. `--context '{"material":"...","activity":"..."}'` supplies an exact scope for generation replay; mismatched scope leaves a provision unsupported. A dependent answer whose prerequisite changed must be revised or removed; `revise QUESTION STATE` and `remove QUESTION` remain available after the last useful question. `done` previews the current package.

When Choose asks which situation applies, a number answers just the detail
on screen. A line such as `scope 2  {"activity": "run", "material": "binary"}`
offers a shortcut. Type `scope 2` only if **every** detail fits. For example,
if you run source code instead, choose the activity alone and answer the
material question separately. Choose offers the unsuffixed shortcut only
when all eligible findings for that option agree on the same details.
When an activity has several recorded scopes, each combination has a
separate number. For example, a menu might show

    1. Copy
       scope 1.1  {"activity": "copy", "material": "binary"}
       scope 1.2  {"activity": "copy", "material": "source"}

Enter `scope 1.2` to choose both copying and source material. Enter `1`
to choose copying alone. Choose rejects `scope 1` here because it is
ambiguous. You can still choose a different situation or say you are unsure.

For more than ten scope values, Choose shows ten at a time. Use `/next`
and `/prev` to turn pages. Try `/find AFL-3.0` to look up an identifier,
or search by license name, edition or the detail itself. Use `/all` to clear
the filter. The original numbers stay fixed. Search only changes the display.
Choosing a different situation rejects all options for that detail, including
hidden pages. If you cannot tell which applies, choose “I'm not sure”.
Applications can call `session.scope_sources(attribute_id, dimension)` to
inspect the eligible editions behind each value for the current answer.

JSON clients can display the optional `scope_choices` map for single
combinations and `scope_alternatives` for lists of exact combinations
under each option. Each combination comes from one eligible finding.
After the user confirms an exact combination, send a `revise`
action for that attribute with its existing state and the chosen map entry
as `context`. The shortcut preserves the requirement strength and conditions.
It supplies no evidence of permission and applies only to that answer.

If you need a license to forbid an activity, Choose can ask about a grant
that expressly permits it under conditions. For example, redistribution
with a notice can conflict with a requirement to forbid redistribution.
When answering a new question, Choose offers opposing terms only for
editions still in contention. Editing an earlier answer can restore an
edition. Use `check conflict` to inspect open terms after a revision.
The interview never treats an unasked confirmation as accepted. Replaying
explicit decisions from an answers file retains them even for excluded editions.

When more than five terms could apply, filter by license name or identifier.
To review exact editions together, enter `review FIRST_ID SECOND_ID` at
the filter prompt using distinct canonical IDs. You can also give one ID.
If each edition has one term, Choose shows each in the order entered
and asks for a separate decision. Enter leaves that term open. Multiple
terms for an edition still require choosing term numbers. An unknown or
duplicate ID leaves the whole group open.
Read the finding and its limitations for the edition you intend to use.
Check the exact edition, activity, material and every condition before
confirming. Enter `0` if you are unsure. A different scope, a missing
finding or a conditional term without an identified grant cannot establish
this conflict. Revising the answer clears the confirmation.

When Choose leaves several contenders, copy two canonical IDs from the result. Compare the exact editions in the same knowledge release, then inspect the claims for one question.

    license-index choose --policy PATH --profile FIRST_ID --attribute redistribute_binary
    license-index choose --policy PATH --profile FIRST_ID --against SECOND_ID
    license-index choose --policy PATH --profile FIRST_ID --against SECOND_ID --attribute redistribute_binary

The overview compares recorded states, then the contexts attached to those states, then conditions, statements and limits. The name-only label means that splitting the compared wording at each exact candidate name leaves identical fragments. Both original wordings remain available. A different context can change which distribution route a finding concerns. A wording difference alone may have no practical effect. A matching pattern leaves differences in statements, limitations and legal effect open. An evidence gap means one side lacks a selected fact. When both sides lack one, the row says so. Neither result answers the question.

Add --json to retrieve the complete observations, including both sets of claim references. The API is SelectionSession.compare_profiles(first_id, second_id, attribute_id=None). This inventory uses the current snapshot and leaves answers and rankings unchanged. It does not test compatibility. Without a verified policy, offline archive observations remain unverified.

With one profile, `--attribute ID` shows every recorded finding for that
question, including scope, conditions, evidence references and limits.
The JSON result includes the original `cell` with its edition and knowledge
revision. A missing finding leaves the question open.

`license-index choose --policy PATH --profile CANONICAL_ID --json` returns all current vocabulary cells for one exact active license, including selected fact references, required context dimensions, and cells with no selected fact. It counts substantive findings separately from bounded textual omissions and missing facts; a substantive finding can still require work-specific context. This is a knowledge coverage view: a scoped fact is not a general answer, and a missing fact is not permission or prohibition. The same view is available through `SelectionSession.inspect_profile` without duplicating the licensing dataset.

### Retrieve a candidate's text

Choose includes `text_options` in a single profile, the candidate examined
with `--assess`, a unique recommendation and the `leading_match` described
below. Generate includes the same
information in `profile_comparison` when you use `--compare-profile`.
Applications can call `catalog.text_options(profile["identifiers"])`.
These options come from the local catalog. Inspect the edition, notices
and source before adopting any text. An SPDX identifier alone cannot
establish that a file matches the evaluated edition or a custom draft.

When one edition ranks first, Choose compares it with up to three remaining
alternatives. The first ranking difference is the first score component
that separates the editions. The short explanation shows up to three
answers with different outcomes or potential conflict warnings per pair.
The JSON field `ranking_comparisons` includes all such answers, their
classification, strength, evaluations and claim references. Find the
corresponding scopes, conditions and limitations under each candidate's
`evaluations` in `best_supported`, or run the displayed detailed comparison.
The ranking uses the interview answers. Standalone Compare shows the
underlying terms without assuming those answers. A single highest rank can
still leave the recommendation open.

Whenever substantive answers leave uncertain candidates, including a tie,
`open_findings` groups open comparisons by attribute and strength. Within
each attribute, `reasons` counts each uncertain edition with that answer
open once. It separates conditional answers, outside scope, no finding,
textual silence, unresolved findings and other uncertainty such as
conflicting observations. Each reason includes an example ID for
`assess CANONICAL_ID`. For a conditional answer, check both the applicable
scope and the exact terms before considering any revision. Textual silence
cannot establish permission or prohibition.

When one edition leads on demonstrated matches but other candidates still
have open questions, inspect `leading_match` in the JSON result.
The terminal shows the leading edition's mandatory matches first, followed
by preferences, including conflicts. Shared conditions and limitations
appear once with the affected attribute IDs. In `ranking_comparisons`,
`left_claims` and `right_claims` identify findings considered for each answer.
The separate `left_outside_scope_claims` and `right_outside_scope_claims`
lists appear when the evaluation ruled out findings for another context.
The complete per-finding evaluations remain in the candidate records.
`recommended` stays empty and `unique` stays false. `uncertainty_review`
counts conditional, unknown and out-of-scope outcomes across every
uncertain alternative, including editions beyond the displayed list.
One edition can have several open answers. `only_open_answer` counts
editions with just that one comparison outstanding. Other answers can
still include preference conflicts. Counts describe evidence gaps and
do not predict what resolving them would establish.

The CLI shows up to three questions, prioritizing mandatory answers, then
questions that are the only open comparison for the most editions. Use the
displayed comparison command to inspect the leading edition alongside an
example. This review leaves rankings, answers and candidate counts unchanged.

Each option gives the representation, source, expected SHA-256 and
whether the bytes are bundled. Bundled text passes the publisher and
file checks before it is offered. For other entries, point the command
at an extracted SPDX data archive or explicitly use `--fetch` to retrieve
the pinned text over HTTPS. Listing options never downloads files.

    license-index text MIT --artifact-root PATH
    license-index add MIT --artifact-root PATH --holder "Example Author" --year 2026 --dry-run

A null `install_recipe` means this catalog does not offer installation.
An LGPLv3 supplement requires `--gplv3-text PATH` to check an existing
GPLv3 companion. Inspect the preview before removing `--dry-run`.
An empty options list can mean no exact SPDX crosswalk, unavailable
publisher bytes, or a failed check. No alternative text is substituted.

Some editions have a publisher reference without an SPDX identifier.
Look for `publisher_sources` beside `text_options`. Each reference includes
the publisher URL, expected SHA-256, crosswalk claim and discovery ID.
Use `license-index sources DISCOVERY_ID` to inspect the discovery record.
Check the downloaded file against the digest before relying on it.
Publisher references neither install files nor grant permission to reuse
the wording. References from offline archives remain unverified observations.

Example machine input for selection:

```json
{
  "answers": [
    {"attribute_id": "commercial_use", "state": "permit", "strength": "mandatory"},
    {"attribute_id": "patent_grant", "state": "permit", "strength": "preference"},
    {"attribute_id": "ai_training", "state": "no_preference"},
    {"action": "revise", "attribute_id": "patent_grant", "state": "no_preference"}
  ]
}
```

For machine input to Generate, use `question_id` and `decision`.
The older `attribute_id` spelling and the `state` or `value` decision fields
remain available. If you supply multiple spellings, their JSON values
must agree. A `remove` action takes the question ID without a decision
or parameters. Contradictory actions fail before installation.

Example machine input for generation:

```json
{
  "answers": [
    {"question_id": "category:usage", "decision": "specify"},
    {"question_id": "use_software", "decision": "permit"},
    {"question_id": "category:commercial", "decision": "no_preference"},
    {"question_id": "category:warranty", "decision": "explicit_absence"}
  ]
}
```

This historical `choose` example comes from 0.2.84. It shows why an interview without answers cannot establish a unique recommendation.

```text
$ license-index choose --policy PATH_TO_SCES_POLICY
Knowledge release: adaptive-qualification-0-2-84
Candidates remaining: 542 of 542
Evidence: 0 demonstrated, 0 conditional, 0 unresolved, 542 unassessed, 0 excluded
No licensing requirement or preference has been recorded.
No unique recommendation is justified by the selected evidence.
The question vocabulary is frozen in the source release but has no separately selected SCES qualification.
```

The generator starts with a broad category question and moves into its details only when selected:

```text
$ license-index generate --policy PATH_TO_SCES_POLICY
Do you want to set terms for how people may use the software?
  1. Yes, ask me about this
  2. No preference; skip details
  3. Deliberately omit provisions in this category
Choice or value (or done):
1
Should recipients be allowed to run and use the software?
  1. Allow this
  2. Do not allow this
  3. Set conditions for this
  4. No preference; skip
```

The 0.2.107-rc1 candidate contains 25 clauses and 34 composition rules.
Availability depends on your answers, the exact scope of each clause and
which clauses can appear together. Generate identifies requests it cannot
express as `unsupported`. A saved specification alone gives nobody permission
to use the software.

For comparison, the earlier 0.2.94 catalog contained three original-minimal
v23 clauses and four composition rules. That package required one offeror,
whole files held by the owner, a populated coverage statement, caller
attestation and a matching qualified context.

Use `license-index generate --policy PATH --answers decisions.json --json` to preview every package member. A ready draft can be installed as one deterministic ZIP with `--write --output PACKAGE.zip` (default `license-index-package.zip`) or `--write --archive PACKAGE.zip`. The ZIP contains all five files and is published through the existing protected atomic file writer. An existing output requires explicit `--force` and follows the platform-specific replacement safeguards described in [CLI.md](CLI.md). Directory publication is refused because a portable directory rename cannot bind the verified source object against substitution. An incomplete or unsupported package cannot be written.

When Choose cannot make a unique recommendation, the comparison shows mandatory and preference matches, preference conflicts, and which answers still depend on conditions or missing evidence. JSON field `top_evidence_tie_count` counts every candidate at the best evidence rank before truncating the display. Zero means there is no substantive answer or no eligible candidate. One means a single candidate leads on recorded evidence. Other candidates can still have unknown terms, so check `recommended` and `unique` before relying on the result.

Within the same evidence tier, Choose first compares how many mandatory
answers have support. Only then does it compare supported preferences,
preference conflicts and unresolved answers. Among conditional peers,
possible conflicts with mandatory answers break any remaining tie.
A conditional leader still needs review. Changing the importance of an
answer can change the order without excluding any edition.

### Review the minimal grant before installation

Read the complete LICENSE in the package preview. The original minimal v23
grant requires the license and coverage statement with each distribution,
including changed versions. Keep the original release coverage identifiable.
Identify each changed listed file as changed, even when distributing compiled
output. This duty identifies the file. It does not require an edit history.

The offeror supplies coverage for entire listed files in one release. Confirm
authority over those files and check the complete inventory before attesting.
Check who originally held the rights and who holds them today. Naming the
offeror in the coverage statement cannot verify ownership. For every copy
that can be shared separately, check that the recipient can read the
statement and identify the release and covered files. Include the first
copy, repeated deliveries to the same person, and compiled copies.
The grant excludes unlisted files, third-party material and later contributions
by others. It grants no patent or trademark rights. Paying for a copy or service
does not expand those rights. Review these terms even if you skipped a related
question.

For a single covered file, enter its path relative to the release root.
For several files, type the following on one line at the coverage prompt.

    :files ["src/helpers.py", "src/main.py"]

Use forward slashes and unique paths in sorted order. Each name may
contain ASCII letters, digits, dots, underscores and hyphens. Avoid
trailing dots, reserved device names, empty segments and `.` or `..`
segments. Paths must remain distinct when case is ignored. A listed file
cannot also be a parent directory. A numbered path error counts from
one in the submitted list. Validation checks the names against the
selected clause's limits. You must still check that the files exist in
your release and that the list covers the intended work.

Check the named offeror, release and numbered list before confirming.
To replace the whole list during the session, enter a revision such as

    revise variable:COVERED_ROWS :files ["src/main.py", "tests/test_main.py"]

A revision invalidates previous confirmations. In a JSON answers file, use
a single string with an escaped newline between paths for
`variable:COVERED_ROWS`. The `:files` prefix belongs only to the interactive
prompt.

### Confirm an edition-specific conflict

When a mandatory answer faces a potentially opposing term, Choose can flag
the term before you confirm its scope. For example, a restriction on
commercial use might apply only to a particular activity. Read the cited
conditions before deciding whether they apply. A warning leaves that
candidate under consideration for this answer. Other requirements can
still exclude it.

To work through one edition, type `review CANONICAL_ID`. The menu lists
possible conflicts first, followed by permissions you may want to check.
Enter numbers such as `1,3` or `all` to inspect the topics in menu order.
Press Enter at the menu to cancel or at a decision to leave it open.
For a single term, the decision follows its evidence directly. For
multiple terms, select term numbers or enter `0` to skip that topic.
Selecting topics never confirms applicability or rejects a grant. Each
decision takes effect as you make it. Review stops when the edition is
excluded. If a later entry is invalid, earlier decisions remain in place.

If you skipped a long list of opposing terms, type `assess CANONICAL_ID`
after answering. Use the exact ID from `candidates`. The assessment lists
pending reviews for that edition. For example, if the assessment offers
`review CANONICAL_ID source_disclosure`, use that command with the same
ID to revisit just the source disclosure terms. Choose shows the evidence
and asks which terms apply. Enter `0` to leave them open. Confirming a
term preserves earlier confirmations for other editions on this answer.
Revising the answer itself clears those confirmations.

If you chose mandatory `permit`, check whether the recorded offer covers
the use you need. For example, a short evaluation offer may be insufficient
for ongoing production. Use `assess CANONICAL_ID` and, when offered,
`review CANONICAL_ID use_software grant`. Check the purpose, duration,
scope and evidence. Type the term number and `reject grant` to record
that you find this particular offer insufficient. Leave it open if unsure.
Choose does not infer a prohibition or decide whether the terms apply.
Another potentially applicable finding can keep the result unresolved.
Choose explains this after you reject a grant. Check each finding's
activity and material before narrowing the scope. For example, running
an unchanged program and making a modified version for internal use
can be separate findings. A decision on one leaves the other open.

When comparing remaining candidates, look for “Grant you rejected” and
the claim revision and scope beside it. Even if both candidates remain
unresolved, you can see which offer you declined. In comparison JSON,
`left_evaluation` and `right_evaluation` include `rejected_grants` only
for matching decisions on that side. These are your judgments about an
offer. The evidence classification stays independent of those judgments.

For opposing terms you marked applicable, each side's
`applicability_confirmations` lists only that edition's matching claim
references, your conditions and scope, and the individual finding's outcome.
Check `matches_confirmation` and the overall answer outcome. Another finding
may leave the answer unresolved even when one term conflicts. With
`--include-excluded`, `confirmed_claims` identifies the confirmed terms
behind a mandatory conflict even when you focus on a different question.

If another finding could apply, use `assess CANONICAL_ID` to preview
available scopes. A preview marked `clears_term_decisions` shows what
would happen after changing scope. Making that change clears every
confirmation and rejection for the answer across all editions. Review
the relevant terms again after setting the new scope.
For this plain permission request the JSON review has
`"requested_conditions": []`. Include that empty list in the rejection.

If you require a conditional permission, you may also care about what the
license allows outside your intended use. For example, you might want a
trial but reject an offer that also permits routine production. A conditional
answer alone does not tell Choose to reject other permissions.

After `assess CANONICAL_ID`, look for a command such as
`review CANONICAL_ID commercial_use grant`. It displays the exact permission,
its evidence and scope, and your own conditions. Type the term number and
then `reject grant` only if including that permission is itself unacceptable.
Press Enter at the final prompt to leave it open. A different description,
missing evidence or silence does not establish that the term exceeds your
limits. This decision records your objection without asserting that the
grant applies to your project. Other findings can still leave the overall
assessment unresolved.

In JSON, `grant_reviews` is separate from applicability checks. To reject a
grant, use the exact `claim`, `context` and `conditions` from its term, add
`"reject_grant": true`, and copy `requested_conditions` from the review.
Supply that object in `applicability_confirmation` on the same mandatory
permission answer. Keep any earlier decisions in the array. Do not add
`confirmed` or `overlap`. Revising the answer clears these decisions unless
you explicitly resubmit valid records. When you pass the saved result to
Generate with `--from-choose`, its selection review lists `rejected_grants`
on the relevant decisions. The accompanying `rejected_grant_evidence`
identifies each matching edition and its exact findings, scope,
conditions, limits and sources. The Choose outcome applies to that
answer. Another finding can keep the edition under consideration.
Compare the declined offer with the linked passages in `LICENSE`,
including permissions granted by broader clauses. An unlinked answer
leaves the effect open. A rejection never inserts a restriction into
a new draft.

For terms you marked applicable, `selection_review` preserves the original
`applicability_confirmations`, including any conditional overlap.
`opposing_term_evidence` shows the existing edition, claim, conditions,
scope, limits and Choose outcome. Check the outcome even when you confirmed
a term. A scope mismatch or another finding can leave the edition unresolved.
Generate never applies that decision to the draft or supplies a draft answer.

The JSON assessment exposes `pending_term_reviews` with the requested
state, each opposing claim and its scope, and any overlap to check against
your own conditions. This list records no consent. Use the confirmation
format below only after checking the exact circumstances. A term that
conflicts with your existing scope is omitted from the review list.

If a provision must be absent, Choose can show a term that applies only
in a particular situation. For example, you might need to distribute
compiled software without a source disclosure duty. Check the edition,
material and distribution route before confirming that the cited term
applies. Leave it unconfirmed if the route is uncertain. An unresolved
finding cannot establish that a duty is present or absent.

For a mandatory duty, Choose may show a finding that the duty is expressly absent.
Confirm only when the particular edition, activity, material and every listed condition
apply to the work. You can filter long lists by license name, skip confirmation or revise
the answer. Confirmation binds one exact claim revision. Revising clears it unless you
confirm again. Mere silence, archived observations and unresolved findings cannot be
confirmed as an explicit absence. A confirmed conflict can exclude the edition unless
another potentially applicable finding leaves the outcome unresolved.

To review several opposing terms for the same question, enter their displayed
numbers separated by commas, such as `2, 4, 6`. Choose shows each selected
term again and asks separately whether it applies. Press Enter to leave
that term unconfirmed. Other terms you explicitly confirm remain recorded.
Revising the answer clears all its prior confirmations.

A mandatory `permit` answer for `patent_grant` or `trademark_use` asks
for an express grant. Choose can flag a documented `explicit_absence`
for review (`missing_express_grant`). Confirm the exact edition, activity
and conditions only when they apply. An applicable omission can rule
out that edition for your wording requirement. It establishes no legal
prohibition. Unresolved evidence, preferences and conditional requests
cannot trigger this exclusion.

For machine input, `applicability_confirmation` accepts one confirmation
object or a nonempty array of them. Each must identify a distinct claim
revision and include its own conditions, context and explicit confirmation.
Choose checks each against the corresponding finding. A confirmation for
one edition cannot resolve another edition's conditions.

For a mandatory prohibition, you may object to a license containing a
particular grant even if you have no plans to exercise it. For example,
you may want to rule out a license that allows redistribution with notice
even when you have no current distribution plans. Select the exact grant
and type `reject grant` at the applicability prompt. This records a
selection criterion without asserting that anyone meets the conditions.
For machine input use `"reject_grant": true` in place of `"confirmed": true`
in that entry, retaining the exact claim revision, ordered conditions and
scope. The two choices are mutually exclusive. Revising the answer clears
this decision. Missing evidence cannot establish that a grant is absent.

For a mandatory conditional choice, first describe when you need the
permission or duty. Suppose you need to supply copies to customers and a
term prohibits distribution during an evaluation period. Confirm the
overlap only if you need to supply those copies during that period and
every listed condition applies. Press Enter if unsure. A condition on
another activity cannot settle this question.

For that answer, each confirmation must also include an `overlap` object.
Its `state` is `permit` for a grant question or `require` for a duty.
Its `conditions` array repeats your exact requested conditions in order.
The confirmation's outer `conditions` array still describes the cited
term. Choose rejects a stale overlap after the requested conditions change.
No overlap can be confirmed for an unspecified condition or a question
with no established grant or duty direction.

### Find existing terms while drafting

Generate checks the selected clause sequence before asking for text fields
such as the offeror name and covered files. If a required unit is missing,
review the linked choices first. When several qualified sequences would
work, the field prompt describes one sequence at a time. Generate keeps
valid supplied values where possible and then favors fewer missing fields.
An incomplete sequence cannot produce a license.

Generate searches the active license profiles for the same recorded choices as your draft.
For example, after allowing commercial use and modification, inspect an edition where both
questions have a single finding with the same label. Results are alphabetical. A tied
position conveys no preference. The terminal shows up to five entries. JSON includes all
entries under `comparison_candidates.profiles` when the search finds any.
When a draft scope label differs from an edition finding or has no corresponding
value, the list flags the affected dimensions. In JSON, `unmatched_draft_dimensions`
maps each affected choice to those dimensions. Different labels can overlap, so
the edition remains available for inspection. Matching labels alone cannot
confirm that a provision applies.

Preview the evidence before installing anything.

    license-index generate --policy PATH --answers draft-answers.json --compare-profile CANONICAL_ID --json

Check the listed scope dimensions and conditions. Matching labels do not resolve
differences in triggers, coverage, context, other obligations or unanswered questions.
The search skips missing or multiple findings for any requested decision. It also skips
the search entirely when no substantive choice has been made, a condition is
pending or a decision has parameters. A conditional finding may describe a
restriction. Check the source predicate and the terms when comparing an individual
profile. An empty search leaves compatibility undetermined.
Offline observations remain unverified. The search cannot authorize text reuse.
Only a separately qualified equivalence record can produce an existing alternative
in the package. Search results never change draft contents or the archive digest.

When such an alternative applies, interactive preview and the final report
identify the existing edition, its equivalence claim and the SHA-256 of
the exact UTF-8 `LICENSE` bytes. Review those bytes before deciding whether
to adopt the existing instrument. The ZIP digest identifies the entire
package and differs from the license text digest. Recheck the preview
after revisions because an alternative may no longer apply.

### Search for individual terms in a draft

Suppose you permit software use and want commercial use limited to teams of
a particular size. To explore the software use grant on its own, type
`terms use_software` during the interview. Type `terms 2 use_software` for
the second page. You can supply several attribute IDs to check them together.

To search a saved draft, first [save the interview](#save-an-unfinished-draft-and-resume-later)
as `draft-1.json` under the same knowledge release.

    license-index generate --policy PATH --resume draft-1.json --find-terms use_software --json

Once a draft renders, `terms` and `--find-terms` also accept permissions
included by the grant even if you skipped their questions. For example,
if the grant includes commercial use, try `terms commercial_use`.
The search checks the `permit` label only. In `term_search.additional_permissions`,
`searched` tells you which included permissions were checked and `effect_ids`
links each to its disclosure in `review.json`. These permissions remain
separate from your answers. An unfinished draft supplies no such labels.

The default `profiles` search still filters by your explicit choices. After
rendering, `comparison_candidates.additional_permissions` lists extra grants
and each profile's `included_permission_labels` checks them separately. For
example, an edition can share your general use label and have a different
commercial use label. Check that edition with `compare CANONICAL_ID` to see
the evidence and conditions. Even identical labels can cover different uses.
When no edition matches, `comparison_gaps.additional_permissions` keeps the
extra grants visible without counting them as requests.

When no profile matches, use `profiles` to inspect coverage. The JSON
`comparison_gaps` report separates conditions requiring direct review
from labels that can be counted. An empty focused search includes the
same breakdown in `term_search.search_gaps` for the requested terms.
Each active edition counts once per label. Multiple findings, missing
evidence, unresolved findings and textual silence are separate from a
different recorded label. If individually observed labels have no joint
match, `unmatched_combination` identifies one group where removing any
single label restores at least one result for that group. This describes
the inventory only. Your choices and generated files remain unchanged.

When a search is empty, Generate suggests groups of labels you can check
together. Run a displayed `terms` command in the interview or use
`--find-terms` with the same attribute names on a saved draft. Each group
contains as many of the requested labels as can occur together without
losing every result. Several different groups may exist, including smaller
ones that cover a choice missing from a larger group.

The terminal shows up to three searches. JSON lists all of them under
`inspection_subsets` in the gap report. Each entry gives the `attributes`
to inspect, the number of active `editions` returned and the choices
`outside_subset` within this search. Review any draft choices already
outside the search too. The order reflects group size and attribute names.
It does not rank licenses or indicate which requirements to drop.

The separate `term_search` report lists only active editions with a single
matching finding for each requested label. Read `outside_search` before
comparing an edition. In this example the commercial condition remains in
the draft and has not been checked against any edition. A listed license
could conflict with it. Use `compare CANONICAL_ID` to inspect all current
choices alongside the recorded evidence for that edition.

Choose only active, explicit decisions without parameters or conditional
labels for this search. The results cannot establish equivalence or
authorize new wording. Searching leaves the generated package unchanged.

### Revise a conditional choice

Type `revise ATTRIBUTE conditional` to browse terms again. Enter a displayed
scope label such as `scope 1.2` to supply the conditions and fill in missing
details of your situation together. A set number alone keeps your previous
scope. A blank response keeps any earlier conditions. If a scope would
replace an existing detail or a rejected option, first use
`context ATTRIBUTE DIMENSION VALUE` to correct that detail.

### Review restrictions alongside related duties

If you prohibit hosted use and request a network source offer, Generate
asks which operators could host the software and when they should provide
source. Check both answers. For example, enter
`revise hosted_service_use conditional` if some operators should be allowed
to host, then specify the intended condition. Keep both answers if they
describe different people and seek review of that distinction.

Similar questions cover commercial distribution, access to source for
binary recipients, and duties concerning changed files or combined works.
If you allow training while barring ordinary use, decide whether the
trainer can run the program or only process its contents. If you allow
distribution but bar sharing changes, specify which copies may circulate.
When promotion rules differ, distinguish the original software from a
derived product and identify whose names or marks may appear. The draft review
lists the affected question IDs under `procedural-uncertainty`. These prompts
leave your answers intact and grant no approval to combine clauses. A
warning disappears when its triggering choices no longer apply.

### Reconsider conflicting requirements

If no candidate remains, Choose previews each single change to
`no_preference` that would bring candidates back. For example,
`revise commercial_use no_preference` skips the commercial-use decision.
Review which saved answers would become inactive or return before typing
the command. You can keep your requirements and type `generate` instead.

The result's `revision_options` lists the attribute, proposed state,
resulting candidate count and any deactivated or reactivated answers.
Counts include candidates with unresolved evidence. A preview leaves your
answers unchanged. An empty list can mean that no single skip is enough.

### Move from Choose to Generate

If the remaining licenses conflict with your requirements or the evidence
leaves them unresolved, type `generate` at a Choose question or at the final
revision prompt. This starts an interactive draft preview with the same
catalog. It cannot install files. Generate reminds you of your earlier choices
before the relevant categories and questions. Decide each draft term separately.

To review the same intentions later, save the regular Choose JSON result and
pass it separately from your draft answers.

    license-index choose --policy PATH --answers requirements.json --json > choices.json
    license-index generate --policy PATH --from-choose choices.json
    license-index generate --policy PATH --from-choose choices.json --answers draft-answers.json --json

Preview several independent alternatives in one verification run.

    license-index generate --policy PATH --answers first.json --also-answers second.json --json

For a batch, the CLI reads and parses the answer files before validating
the evidence. A missing file or malformed JSON stops the batch at that
input. Checks against the selected knowledge still run after validation.

Repeat `--also-answers FILE` for more alternatives. Each entry of `drafts`
matches an individual preview in input order. All use the same verified
snapshot, initial scope and any saved Choose answers or comparison options.
Each draft starts fresh, including its confirmations. Standard input can
supply only one file. A failed draft or expired selection prevents the
whole batch from returning results. Before returning previews, Generate
rechecks wording authorization for every rendered draft. If authorization
expires or is withdrawn while later drafts are processed, the batch
identifies the affected draft and returns no previews. Catalog queries
cover alternatives across the library, so any newly unavailable wording
invalidates those queries. Save, resume and installation require
a separate single-draft command. Verification is never cached across runs.

Combine `--from-choose choices.json` with `--compare-profile MIT` to see
how MIT meets your active requirements and preferences, including topics
the draft leaves open. In JSON, `profile_comparison.choose_evaluations`
pairs each substantive answer with the edition's outcome, rationale and
supporting findings. Use `--compare-attribute` to narrow the comparison.
A grant rejection or confirmation in Choose applies only to the evidence
you reviewed. It cannot settle whether draft wording works in that scope.
The edition may match your Choose answer while its applicability in the
exact draft scope remains unknown.

With `--from-choose choices.json`, type `packages` or `extensions` to check
all available options in the current scope against your mandatory answers.
For JSON, add `--from-choose choices.json` to a `--packages` or `--extensions`
query. Each entry includes `package_selection_review`. An extension lists
only its added decisions, but its review includes the required core clauses.
A missing link means the package has no recorded decision for that request.
Matching labels still require you to inspect the conditions and wording.
Both lists include a shared `package_coverage` summary across all cores
and extensions in the selected context. Look at `unlinked_in_scope` for
mandatory topics missing everywhere. If that list is empty but
`mandatory_count` is positive and `jointly_linked` is empty, the options
cover the topics separately and no single sequence covers them together.
Each jointly linked sequence lists differing labels and conditions to
check. For each topic in `check_conditions`, `conditional_decisions`
shows the requested state and the decisions proposed by each linked clause.
For example, if you requested commercial use only for internal operations,
check whether a proposed permission extends to paid services. Read the
actual conditions before deciding. When the proposed decisions trigger confirmations in this scope,
`confirmation_ids` point to the questions and supporting claims in
`confirmation_previews`. Check limits on purpose, recipients and duration
even when the labels match. The preview uses only proposed explicit
decisions. Included permissions do not count as answers. When a package
includes uses through a broader grant, its decision preview explains each
use and cites the composition claim before you apply any changes. JSON
clients can inspect `permission_effects` for the explanation, linked
permissions, claim revision and separate answer, if any. Additional
answers can change the checks and every required confirmation still has
to be made for the actual draft.
A link alone does not mean the draft satisfies the request or can
be applied to your current answers. These lists leave both sessions unchanged.

Before applying a package, use `check package RULE_ID`, `check extension`
or `check switch` with your Choose session loaded. Generate checks the
whole proposed sequence, including permissions embedded in a grant.
If you request a network source offer while restricting source distribution
or the sharing of modified versions, Generate asks who could supply the
source and which version users should receive. Review both decisions.
The warning leaves your choices unchanged and does not authorize a transfer.

If you prohibit both source and binary distribution, Generate also asks
which transfers could trigger your distribution duties. It checks copyright
notices, author credit, supplied attribution notices, change notices and
same-license terms for changed files. Review any exception that would
allow a transfer. These questions appear in the draft risk review and
leave the decisions in your hands.

For JSON, combine `--from-choose` and `--context` or `--resume` with
`--check-package`, `--check-extension` or `--check-switch`.
`package_selection_review.mandatory` links active mandatory requests
to proposed clause IDs. When active preferences exist, the preview lists
them separately under `package_selection_review.preferences`, including
preferences with no linked clause. They do not affect mandatory coverage.
A matching label still requires a scope check when you supplied applicability
details or left a scope choice unresolved in Choose.
For each request, the preview also identifies
grants rejected in Choose and terms previously confirmed as applicable.
Look up the corresponding evidence in `rejected_grant_evidence` and
`opposing_term_evidence` when present. These decisions concern existing
editions only. Check whether the proposed wording would repeat an
unwanted permission even when the answer labels agree.
Check conditional requests separately. A missing
decision leaves the question open. The preview neither applies decisions
nor confirms any terms.

During interactive generation from Choose, enter `review choose` to list
active requests. For a rendered draft, check the offer details against
the original request. These are the same draft fields shown by
`compare`, including the covered file count when present.
Use `review choose use_software` to inspect the original
request, current draft choice and linked wording for that topic. The view
includes applicable confirmation reminders, clause hashes and byte ranges
when text exists. A clause can address multiple topics. Check `preview`
for other duties and exceptions before relying on any passage. Reviewing
a topic leaves the draft and pending question unchanged.

The saved result must match the loaded knowledge revision. Generate validates
the choices again and ignores saved rankings. The `selection_review` report
lists mandatory requests first, followed by preferences. It shows the original
conditions and context, draft decisions and parameters. An `open` row has no
operative draft choice. `same_label` and `different_label` compare only the
decision labels. Check scope, obligations and the actual text separately.
`selection_review.mandatory_review` groups active mandatory attribute IDs
by what to check. A withheld draft has no text to review. In a rendered
draft, an intentional omission is distinct from missing evidence links.
If a mandatory requirement is explicitly omitted, or a requested omission
becomes a requirement, `selection_review.opposing_omissions` lists the
attribute and both decisions. The alert compares instructions only.
Inspect the conditions and wording before adopting the draft.
Check differing grants, conditions and decisions against the individual
rows. Even `inspect_wording` only points to evidence for your review.
It does not certify that the draft satisfies your requirement.
For `check_decision_conditions`, compare the requested circumstances with
the draft parameters, linked wording and any relevant entries in
`draft_confirmations`. Each confirmation records the author's answer
against a specific rule and decision basis. These answers do not verify
the legal effect of the draft. A conditional request and a permit label
can still describe overlapping circumstances.

Inactive answers are listed separately and no-preference responses are skipped
in the request list. Once text exists, check `selection_review.additional_terms`
for clauses and included permissions outside those requests. Each entry
distinguishes an unanswered Choose question from an inactive answer or an
explicit lack of preference. An included permission can appear even when
you skipped its category in Generate. Follow `rendered_clauses` for such a
permission and `decision_clauses` for an explicit choice. Both point to
the same `draft_evidence` inventory. These links describe recorded effects
and do not establish the legal effect of unassessed wording.
The review never supplies draft answers, scope, variables or declarations.
It stays outside the generated ZIP.

For each explicit draft decision, follow `decision_clauses` to the
matching entries in `draft_evidence`. These links use the same attribute
and decision mappings as `--compare-profile`. The terminal identifies
each linked passage by clause version, digest and byte range in the
accompanying `LICENSE`.
When generation withholds the text, the review compares intentions only.

In a generated profile comparison, `existing_license_check` tests the
whole draft even when you focus on one attribute. An `exact_match`
requires one mapping for the compared edition to match the specification,
rendered LICENSE bytes and scope together.
When clauses use variables, the specification digest also binds the
`applied_variables` map from provenance. A mapping that omits those values
cannot match even when its text digest agrees. Unused variables stay out
of the check. Each check names its evidence
and any mismatches. `no_exact_match` means every mapping failed at least
one check. `no_mapping` means the library has no equivalence record for
that edition. `intent_only` means there is no rendered text to test.
None of these outcomes establishes broader legal equivalence. Synthetic
test results are explicitly marked.

A draft choice can remain `open` even when a broader rendered grant
includes that use. For example, compare a Choose requirement against
hosted use with a draft that skips the hosting question. If the selected
grant includes hosting, the review shows that permission alongside the
earlier request. Check the scope and wording before adopting the draft.
The review does not change either interview or decide legal compatibility.

In JSON, `permission_review` compares the rendered permission label with the
Choose request. It reports `different_label`, `same_label` or
`review_conditions`. Follow `rendered_clauses` to `draft_evidence` for the
wording, qualification references, digest and UTF-8 byte range in `LICENSE`.
The review includes each linked clause once. Withheld drafts have no
rendered permissions or linked text.

Applications using the same snapshot can call
`generation_session.review_selection(selection_session)`. For saved JSON,
first call `SelectionSession.from_saved(snapshot, saved_result)`.

### Connect an exception to an earlier choice

When you request an exception, Generate asks which restriction it changes.
The question's `exception_targets` lists active prohibitions, conditions and
duties. For example, if you prohibited commercial use, enter
`attribute:commercial_use` to link that decision. Specify when the exception
applies in the separate scope question.

    {"question_id":"parameter:special_exception:affected_restriction","value":"attribute:commercial_use"}

The draft records an active link in
`license.json` under `relationships.exception_targets.special_exception`.
If you change the target to an unconditional permission, skip its category
or remove it, Generate keeps the original request and asks you to review
the link before it can issue a draft. Check the scope again after changing
the target. You can also describe a restriction in your own words. The
prefix `attribute:` is reserved for references. Free text remains unlinked
and appears as a review concern. Neither approach supplies qualified wording
or determines the exception's legal effect.

### Correct the scope of a draft

Type `scope` at any Generate prompt after initial scope selection to see the
current values and review the available wording. Choose zero to keep the
current scope. You can also supply the entire replacement directly, for
example `scope {"material":"software","activity":"use"}`. Type `apply` to
accept the proposed replacement. Any other response cancels it.

A changed scope keeps category choices, attribute decisions and their
parameters. It clears clause text fields and declarations because their
meaning can change with the scope. Generate checks the new combination
and asks for any fields and confirmations it needs again. If a required
detail lacks qualified wording, keep the requirement and review the gap.

Immediately after changing scope, use `packages` to check the new core options.
When Generate can replay an exact sequence, it may offer a joint `check`
command. Copy the whole command, including its `--review` suffix. Choose
`packages` again after any edit. The suffix binds the proposal to the
current draft and ordered package. A manual `check` without it only
previews your answer changes. Inspect every change before typing
`apply checked`. A change to
`no_preference` withdraws an instruction and can make dependent questions
inactive. The menu shows affected answers and any required confirmations.
If a grant includes a use you prohibited, the proposal must identify
the change to permission. Keep your existing answers if the proposed
package loses an important requirement. Review explicit omissions, conditions and supplied
details individually. A new scope requires fresh text fields and confirmations.

Applications can call `GenerationSession.revise_context(context)`. The
update includes `cleared_answers` and the next question. An unsupported
question can identify required details in `missing_context`, conflicting
scope values in `mismatched_context`, and
requested dimensions outside the available evidence in `unassessed_context`.
For replay, insert the following action at the point of the change.
It replaces the full context, including values supplied by `--context`.

    {"action":"revise_context","context":{"material":"software","activity":"use"}}

### Compare draft choices with an existing license

While answering Generate questions, type `profiles` to see up to five editions
whose recorded labels match your choices. Use `profiles 2` for the next page.
Type `compare CANONICAL_ID` to inspect any active license, even if the search
has no suggestions. Both commands leave the question and answers unchanged.
After revising an answer, run either command again to see the updated comparison.
Prefix literal answers that resemble commands with `value `, as in `value profiles`.

Applications can call `GenerationSession.comparison_candidates()` and
`GenerationSession.compare_profile(candidate_id)` on a session created with a
knowledge snapshot. The first returns `None` when there are no suggestions.
For a saved answer file, use the edition's canonical ID as follows.

    license-index generate --policy PATH --answers draft-answers.json --compare-profile CANONICAL_ID --json

The optional `profile_comparison` shows each explicit decision and its parameters beside every recorded finding for that question, including the applicable scope, limitations and evidence references. It retains conflicting observations separately and shows gaps even when the draft is incomplete or unsupported. The candidate totals describe the entire license profile.

Once the draft renders, use `--compare-attribute ID` to inspect any topic,
including a skipped question. The report separates your `decisions` and
`additional_permissions` in the rendered grant from two kinds of existing
license evidence. `other_edition_terms` includes a permission, obligation,
restriction or conditional finding. `other_edition_observations` covers
the remaining topics, including unresolved findings, bounded absences,
textual omissions and missing evidence. Both leave the effect of the draft
unassessed. A skipped question cannot establish that a draft removes a duty.

Choosing **No preference** skips the category. Deliberately omitting a category
compares every attribute in it, including follow-ups that would otherwise be
inactive. Each affected comparison row names the `omitted_category`. For example,
omitting termination also asks the search to check reinstatement after cure.
Each affected attribute needs a single recorded `explicit_absence` finding to
appear in the discovery results. Missing evidence and textual silence cannot
satisfy that request. The specification retains the original category decision.

Matching labels alone establish neither legal equivalence nor authorization to copy wording. Review the material, activity and conditions for each finding. The comparison does not alter the draft, its ZIP digest, or the qualified alternatives in the package. Offline observations carry the archive's verification limits.

### Reviewing changes to a draft

The interview can present categories in a different order from the saved
specification. The CLI and API serialize them in the same order for the
same knowledge revision and decisions. This keeps the ZIP digest and the
existing-license comparison stable when you resume with different prompts.
If you previewed a draft with an earlier CLI, preview it again before
installing. A changed digest still prevents installation.

Generate shows a warning when a decision introduces a new risk or changes the meaning of an existing warning. For example, omitting reinstatement and then omitting the entire termination category call for different reviews. Repeating the same choice leaves the current warning in the review without announcing it again. Asking to name a governing jurisdiction prompts a review of its potential effects for the offeror and recipients elsewhere. That prompt records uncertainty and supplies no conclusion about enforceability.

### Deliberate omissions

Choose **No preference** to leave a question open. Choose **Omit** only if the draft must leave the provision out. Omitting a category constrains all its questions, including skipped follow-ups. The specification retains the category choice without inventing individual answers.

A clause can carry additional duties in its text. A missing attribute in its catalog entry gives no assurance that a duty is absent. Generate therefore requires a matching qualified `explicit_absence` expression in the applicable composition for each intentional omission. The current v23 catalog has none. For example, the grant includes a changed-file notice, so asking to omit change notices must withhold the draft. Check `review.json` under `unsupported_provisions` and the next question's `question_ids` to locate choices for revision. Keep the specification if those choices are essential. A skip is appropriate only if the provision can be left open.

Generate checks omission requests immediately against wording available
for the chosen scope and current reuse rights. A category warning lists
the uncovered attribute IDs. A warning can disappear when you revise a
choice. The final composition still has to satisfy all choices together.

## Compare tied editions

When several licenses share the highest evidence rank, Choose checks
the whole tied group for a difference you can inspect. For example,
two editions may record different conditions for commercial use even
when neither has a confirmed advantage for your project. Follow the
displayed `--profile`, `--against` and `--attribute` command to see both
findings and their supporting records.

When you ask for permission and the only potentially applicable findings
are conditional restrictions, Choose marks the evaluation with
`grant_evidence_gap: "restriction_only"`. Check for a grant covering your
use. Confirming the scope of a restriction alone cannot supply that grant.
For a mandatory permission, the edition stays in consideration in the
unresolved tier unless another requirement excludes it. The individual
restriction remains conditional. A preference alone does not trigger this
change of tier. The result field `mandatory_grant_gaps` counts remaining
editions with this gap per required permission, including editions outside
the displayed examples. One edition can appear under several permissions.

When you require a prohibition, a permission that might apply still
needs review. If the only relevant findings are permissions, Choose
reports `restriction_evidence_gap: "permission_only"` and counts affected
editions in `mandatory_restriction_gaps`. A possible conflict keeps the
edition open until its scope and conditions are established. An applicable
conflict with a mandatory answer excludes the edition.

When you require a duty and the only relevant evidence records a scoped
omission, Choose reports `duty_evidence_gap: "absence_only"`. For example,
you may require a source offer to remote users of a modified server. If
the only finding says the text contains no such duty in a particular
scope, its applicability can be conditional while the candidate remains
unresolved. Check whether that scope covers your use. Confirming an
applicable omission can exclude the candidate for this requirement.
The omission alone says nothing about permission to run the server.
`mandatory_duty_gaps` counts remaining editions with this gap by attribute.

For each edition, `mandatory_gap_count` counts mandatory answers with
unknown or inapplicable evidence or one of these three evidence gaps.
Each answer counts once. Among provisional candidates with the same
mandatory coverage status and number of supported requirements, fewer
such gaps rank ahead of more gaps. A higher rank still leaves missing
evidence unresolved.

When two unresolved leaders both have a grant you can review on the
same requirement, `unresolved_grant_pair` lists their IDs and the available
questions. During the interview, Choose suggests the simplest shared
check first, using catalog order for equally complex questions. The guided
examples use the same priority for topics with distinct reviewable scopes.
Type `check grant between FIRST SECOND on ATTRIBUTE` with the displayed IDs
and question to inspect both grants even when their scopes coincide. Compare the scope, purpose and time limits.
Reject a grant only if it fails your requirement. Press Enter to leave
it open. Even after rejecting one grant, check the remaining edition's
evidence gaps before adopting it.

The optional JSON field `tie_comparison` includes the question, required
context, counts by recorded label and two examples. On answered questions,
each example includes its `answer_outcome`. When a difference in outcomes
drives the choice of question, the examples show that difference even if
only one edition has a supported match. If every substantive active answer
is conditional for every leader, `all_conditional_leaders` lists the affected
attribute IDs and edition count, including leaders beyond the displayed ten.
Compare
`compared_count` with `top_evidence_tie_count`. The counts cover only
editions with a single substantive finding in that context. For example,
a source-only finding can distinguish two editions even when one also has
a binary-only finding. The stated context must rule out every other finding
for that edition, including unresolved ones. A preview for source distribution
leaves the broader comparison and binary distribution question open. Choose skips
inactive questions, no-preference answers and findings that are unknown
or inapplicable for your answer. A wording difference may reflect how the
evidence was recorded. It never changes the ranking or proves that one
edition fits better. If no such comparison is available, the tie remains.

## Browse every remaining edition

Type `candidates` at a Choose question to see five editions at a time.
Type `candidates Apache` to start with a search. Use `/next`, `/back`,
`/find TEXT` or `/all` in the list. Enter a displayed number to inspect
that edition's evidence. Press Enter to return to the quiz. Searching
and inspecting leave your answers and the full candidate count unchanged.

    license-index choose --policy PATH --answers choices.json --candidates --json
    license-index choose --policy PATH --answers choices.json --candidates Apache
    license-index choose --policy PATH --answers choices.json --find-evidence evaluation --attribute use_software

During Choose, use `evidence TEXT` or `evidence on ATTRIBUTE TEXT`.
This searches the statements, conditions and limitations of remaining
attribute findings, ignoring case and repeated whitespace. Use `/find`
to narrow the matched editions by name or ID. The search preserves the
full population's ranks and cannot exclude a license. A word may occur
in an exception or an unresolved finding. A missing word does not show
that an activity is unrestricted. The display shows up to three matching
findings per edition, prioritizing answered topics. Use `--find-evidence`
with `--json` for every matching fact, including its scope and sources.
The zero-based positions in `matched_fields` identify matching conditions
and limitations. A statement has position zero.

An edition can carry a documentary invitation to choose another license.
When the selected evidence supports that reading, `choice_notice` gives
the statement, scope, conditions, limitations, claim and source citation.
Read the separate license terms before relying on a choice. The invitation
alone grants no points in ranking and never removes an edition. Missing
notice evidence does not establish that an edition supplies standalone
terms. Offline copies retain the archive's unverified status.

The optional search text matches names, editions, canonical IDs and
recorded identifiers. Omit `--answers` to browse the initial population.
The JSON result includes `candidate_count` before search, `match_count`
after search and every matching edition in `candidates`. Each entry
reports the evidence tier and per-question outcomes for active choices
other than skips. Use `--assess CANONICAL_ID` with the same answers to
inspect the underlying claims and scope. For unanswered requirements,
inapplicable findings and gaps in grant evidence, the text assessment
includes available mapping explanations and source locations with their
evidence roles. Textual silence cannot settle whether a use is allowed.

The application equivalent is `SelectionSession.browse_candidates(query)`.
Ranks use the full remaining population. For example, if two editions
tie for first, the next ranks third even if it is the only search result.
Rank is null until you give a substantive answer. A high rank can still
leave mandatory questions unresolved. Only the separate recommendation
result evaluates whether a unique choice is justified.

When two conditional editions have the same match and conflict counts,
Choose lists the edition with fewer possible conflicts with mandatory
answers first. For example, an edition may prohibit a required activity
in a particular situation. The result lists the affected questions in
`possible_conflicts` and flags each affected evaluation with
`possible_conflict`. Check the evidence before confirming applicability.
The warning alone cannot eliminate a candidate. Missing or out-of-scope
findings leave the edition in the unresolved tier, where these warnings
do not break ties. Even a single first-place edition can have zero
confirmed matches.

## Check one edition against your answers

Enter `assess CANONICAL_ID` at a Choose question to inspect any active
license, including an excluded edition or one outside the displayed leaders.
The assessment shows the population count, your active choices, the evidence
for each outcome and related questions that your answers unlocked but left
unanswered. It does not change the selection. To review a saved answer list,
run the same assessment from the command line.

    license-index choose --policy PATH --answers choices.json --assess CANONICAL_ID --json

To evaluate alternative sets of requirements in one offline invocation, use

    license-index choose --policy PATH --answers internal.json --also-answers public.json --json

For a batch, the CLI reads and parses the answer files before validating
the evidence. A missing file or malformed JSON stops the batch at that
input. Checks against the selected knowledge still run after validation.

Each `--also-answers FILE` adds an independent interview using the same
validated snapshot and inspection options. The `interviews` array preserves
input order, starting with `--answers`. Each element has the same structure as
its single command. Answers, confirmations and scope decisions start fresh
for each file. Only one file can use standard input. Saving or resuming a
shared session is unavailable in this mode. An invalid interview fails the
command without printing partial results. The next command validates again.

Repeat `--assess FIRST_ID --assess SECOND_ID` to inspect a shortlist
against the same answers after a single validation. Each numbered column
follows command order. An asterisk marks a permission you can review
if the grant might be broader than intended. Equal outcomes can arise
from different terms. Read the individual findings before deciding.
JSON includes shared progress once, `assessment_rows` for substantive
active answers and `assessments` for the complete per-edition details.
An `unknown (partial answer)` cell includes a finding that addresses only
part of the question. Its JSON outcome stays `unknown` with
`partial_coverage: true`. Check the finding and its limits below the table.
An unmarked unknown can have other causes, including insufficient evidence.
An unknown answer can also show a possible conflict. If one finding
opposes a mandatory answer but another leaves the result unresolved,
Choose flags the conflict and keeps the edition under consideration.
To find editions with one remaining mandatory evidence gap, look for
`single_partial_gap_ids` under `open_findings` in the Choose JSON result.
This list is present only when that gap includes an unresolved partial
finding. A missing finding or silence alone does not qualify. A second
mandatory gap, including evidence only in the opposite direction,
keeps the edition off this list. Other answers can still be conditional,
carry possible conflicts or leave preferences unresolved. Use `--assess ID`
with the same interview to check the scope and limits before deciding.
The list does not change any rank or establish suitability.
The table flags a possible conflict with a mandatory answer
(`possible_conflict: true`). Check the conditions before ruling out the edition.
For a requested permission, “only restrictions recorded” means the applicable
findings describe conditional restrictions (`grant_evidence_gap: "restriction_only"`).
They establish neither a grant nor a blanket ban.
For a requested duty, “only a scoped omission recorded” means the
applicability of the omission is still open. Inspect the claim and its
conditions before deciding whether it conflicts with your requirement.
A single `--assess` retains its original output.

For an open answer, `scope_previews` shows what would happen to that
answer on this edition if you supplied the missing details of a finding.
Choose checks all findings for that attribute together. A condition can
remain unresolved even with every detail supplied. Each option is a
separate hypothetical situation. The preview leaves your answers intact
and skips answers with prior confirmations or rejected scope values.
If an option describes your situation, enter each listed detail using
`context ATTRIBUTE DIMENSION VALUE`. The new details apply to all editions.

When you are willing to change a requirement, use the numbered
`consider CANONICAL_ID NUMBER` command shown by an assessment. Check the
current answer, proposed replacement, exact scope and conditions. Press
Enter to keep your answer. An explicit yes replaces that answer across
the catalog and preserves its mandatory or preference strength. Review
any potentially opposing terms separately. A match means the edition
includes the requested conditional term. It does not establish that your
project satisfies its conditions.

Machine clients can inspect `conditional_revisions` and submit the chosen
`action` as a revision after the user agrees. Each proposal is evaluated
against all findings for that attribute on the edition. Choose omits
alternatives that reverse a grant or duty, withdraw a scope rejection or
confirmation, or change which existing answers are active.

For example, allowing binary redistribution can open the question of
whether recipients must provide source. If the assessment lists that
question, type `ask source_disclosure` at the next choice prompt. Choose
checks the prerequisites, offers the normal options and resumes adaptive
questioning after the answer. Use `revise` for a question already answered.
Choosing no preference leaves it out of the open questions.

An open question is a prompt for review. Its findings do not count as
conflicts or matches until you state a requirement or preference. The JSON
fields `candidate` and `unanswered_followups` accompany normal session
progress. For the full inventory independent of your answers, use `--profile`.

## Reuse a project description in Choose

For a conditional answer in your own words, enter
`mandatory conditional text weekly local use for two years` at the use
question. Replace `mandatory` with `preference` for a preference. This
skips the set menu. Separate multiple conditions with semicolons.
Numbers here are literal text. Choose records the requirement and keeps
the usual term checks. It cannot infer from free text whether a trial
covers that duration. Use `check grant leaders periods` to inspect time
wording and leave uncertain offers open.

When another question accepts a conditional answer, type `/conditions` to
inspect the exact text of active earlier answers. For example, enter
`mandatory conditional from use_software` to reuse the conditions you
already gave for use. Choose asks about applicability separately. The new
answer copies only the condition text, including all items in the set.
It retains no earlier scope, confirmations, grant rejections or strength.
When the long conditions exactly match your previous copy, Choose
names the source instead of repeating the text. Use `/conditions` at a
conditional question to reread it. Grant reviews still show the full request.
Changing either answer later leaves the other unchanged.

## Browse conditions in Choose

After choosing a conditional answer, inspect up to eight entries at a time.
Use `/next` and `/back` to page or `/find notice` to search the wording.
You can also search by license name, identifier, canonical ID, scope value
or source predicate. Search also covers the finding statement, which may
contain a threshold or exception absent from the condition list. Type the
`/inspect N` command beside an edition on the current page to preview the
answer for that edition, including other findings on the question, claim
references, scope and limits. Inspection numbers change with the page.
This preview assumes the listed scope and leaves your answers untouched.
Use `/all` to clear a search. These controls affect
only the menu. They do not change the licenses under consideration.

Use `/supported` to narrow the current search to findings that support
the conditional permission or duty with the exact terms and scope shown.
For warranty disclaimers and liability limits, an exact conditional match
can also establish that the requested wording category is present. This
requires a reviewed finding marked `require` for that specific provision.
It leaves enforceability and the outcome of a particular dispute open.
Choosing `require` without accepting the recorded conditions still leaves
a conditional finding open.
Choose checks the edition's other findings on the same question, including
unresolved evidence. A numbered set alone does not add the displayed scope.
Use the scope label only when it fits your situation. This filter does not
establish project compliance or support for other answers. It applies to
this menu only and is unavailable for archived observations. Use `/all`
to clear both filters and see restrictions and unresolved matches again.

If you already have a reference edition in mind, enter `/pin TEXT` with
its name or canonical ID. Choose repeats that search in later condition
menus, including revisions, and displays the active pin. Use `/find TEXT`
for a one-time search or `/all` to remove the pin. No term is selected
automatically. The pin expires when you leave the interactive session.

Set numbers stay the same while browsing. Enter a displayed number for the
terms alone or a displayed label such as `scope 12.1` for the terms and
that exact scope. A revision keeps the earlier scope. Enter `/literal 12`
for a numeric condition, or `/literal /next` to use a command as text.
Review the source descriptions before answering. A condition attached to
a restriction is not evidence of a grant. Inspect the exact license profile
for the complete findings, including any limitations.

An absent provision can conflict with a request for express patent or
trademark wording. It leaves practical permission and prohibition open.
When an absence finding itself depends on conditions, review its scope
and conditions before drawing a conclusion about the wording.

## How scope affects question order

Choose estimates which questions could distinguish the remaining editions.
For a candidate with a single scoped finding, it compares that finding only
with others requiring the same exact context. A permission and a prohibition
can separate candidates after confirmation. Different sets of conditions
can distinguish an exact match from a choice that still needs review.
The estimate discounts each extra scope dimension and the condition prompt.
It uses the strongest single split because the user can select only one
situation per answer. With multiple findings, a scoped term can contribute
to a split only when its context rules out every sibling. Choose evaluates
the full set when you answer.

For a general question, Choose evaluates each distinct set of conditions
recorded for the edition against all its findings. Other sets give that
edition the same result as leaving the conditions unspecified. Choose
reuses that result when scoring the question. An unknown outcome on
either side cannot establish a difference for that option.

When several answers still need scope details, Choose starts with those
that can be refined without clearing a prior applicability confirmation.
It prioritizes questions where the same situation could produce a conflict
for one edition and support or conditional support for another. Within
that group, mandatory requirements come first. The estimate favors larger
splits that require fewer remaining details. Equal scores retain interview
order.

Before asking about an answer with a prior confirmation, Choose identifies
the affected claims. Selecting a scope or a different situation clears the
confirmations for that answer. A previously excluded license may return,
even if another license drops out and the count stays the same. Choose
“I'm not sure” for a new detail or use `skip scope` when offered to keep
those confirmations. In JSON, the question lists `clears_confirmations`
and the exact `preserve_confirmations_option` token when this applies.

This estimate affects question order only. It cannot supply a scope, confirm
conditions, or exclude a license. Different condition sets alone do not
establish a conflict.

## Reproduce the Choose comparison

Run from the repository root with the adopted policy checkout. The command
validates the selection before timing the questionnaire. The seven IDs below
are test inputs. You can substitute any distinct active license IDs.

    python -m tools.benchmark_choice --policy PATH 6d40c30920c5434180c57b6427650087 54669bcd564c48e2a4dbabb63ab115c5 1714ff59fbf8472db36867fe95786a84 ed95cce572984c37890bb865b3293f2c 776a6840a9d64289bc4b401c9f312d5f 06d8684d0aea42dc8c2e8cb2a5596a91 b5637aa8d18240e887bd6455580309b6

Add `--topics-first` to the candidate-ID benchmark to include
`fixed_shared` and `shared` alongside the ordinary and combined runs.
The benchmark replays each interview's exact contexts. It uses an
offered group only when every listed answer has that recorded context.
It checks the final saved inputs, candidate assessments and recommendation
against individual entry in the same question order.

`answer_prompts` counts answer entries, including separate strength and
condition prompts. `shared_groups` counts accepted group offers.
These scripted counts assume
the desired menu entry is known. They exclude paging, search, edits and
the final exit command. Compare `shared` with `combined` for the incremental
effect of grouping. Both can use numbered scope alternatives. A shorter
checklist alone does not demonstrate a shorter interview.

When no question separates the remaining editions, Choose lists optional
requirements. Use `ask ATTRIBUTE` to check one or `done` to finish. For
example, a prohibition can rule out every edition even when they all grant
the same permission. JSON clients can read `optional_requirements` when
`complete` is true. Skipping an unanswered scope dimension preserves
existing confirmations. Withdrawing a selected scope requires fresh confirmation.

To compare interviews using your own scenarios, run
`python -m tools.benchmark_choice --policy PATH --scenarios cases.json`.
The file maps scenario names to lists of Choose answers, for example

    {"binary": [{"attribute_id": "redistribute_binary", "state": "permit", "strength": "mandatory"}]}

Scenario reports count each submitted confirmation or grant rejection
in `term_decisions`. The `grant_rejections` count is a subset.
`prompts_plus_term_decisions` adds those decisions to `answer_prompts`
once. It excludes time spent reading terms and optional reviews that
leave answers unchanged. When supplying reference verdicts, inspect
`leading_by_reference_verdict` for reviewed editions in the highest
evidence group, including ties. A leader can still be uncertain.
Unreviewed editions remain in the ranking and have no reference verdict.
Check `leader_coverage` even when there are no recommendations outside
the reference set. Each leading edition counts once per scenario, including
every member of a tie. Only nonempty groups enter `cases_with_leaders`
and only groups with a reference verdict for every leader enter
`fully_reviewed_cases`. Use each run's `unreviewed_leader_ids` to identify
missing reviews. Coverage alone says nothing about the verdicts' accuracy.

Both orders use no preference for unspecified choices and unsure for
unanswered scope prompts. Counts include scope prompts. The benchmark
does not manually open optional questions. Check `unasked_requirements`
even when rankings match. Each trace reports candidate counts before and
after each answer. Matching rankings alone cannot establish accuracy.

Add `--ask-mandatory` to measure a third, `assisted` interview alongside
the unchanged fixed and adaptive runs. When automatic questions end, the
simulated user opens the first displayed optional topic with a mandatory
scenario answer. Each `ask` command costs one extra prompt. The interview
then recalculates eligibility and resumes automatic questions if available.
The trace marks these requests with `manual_request`. A requirement missing
from the menu stays unasked. Compare `manual_requests`, `answer_prompts`
and `unasked_requirements` before crediting a shorter interview.

`mean_exclusion_prompt` gives the average prompt number at which an edition
was eliminated. Each elimination counts once, even when one answer excludes
several editions. `last_exclusion_prompt` reports the latest such prompt
in any scenario. Both are null when no candidate was eliminated. These
figures measure how soon the list narrows. Check the reference verdicts
separately to see whether the exclusions were justified.

Use `median_answer_prompts` and `worst_answer_prompts` for the number of
scripted inputs. The original `median` and `worst` count individual
questions, including those handled together. A scripted answer supplies
strength, conditions and context together. A person may need more prompts.
`eliminated_per_answer_prompt` counts every exclusion, while
`prompts_with_exclusions` counts a batch of exclusions once. A prompt
without exclusions can change preferences or record uncertainty.

Read `recommended_by_reference_verdict` separately from the leader counts.
Only a single recommendation with a reference verdict contributes to that
table. Check `recommendations_outside_reference` and
`cases_without_recommendation` before interpreting an empty table.

If you want to finish the questions before checking individual terms,
type `defer terms` at a question, at the term-number prompt or in a large
term filter. This leaves the current term menu unanswered and pauses
automatic checks on new answers for the rest of this interview. It does
not change prior confirmations, reject grants or remove editions. You can
still inspect open checks with `check conflict topics` and review individual
editions. Explicit revisions can ask for confirmation. Type `resume terms`
at a question to restore automatic checks for future answers. This prompt
setting is local to the interview and is never saved as a license decision.

To mark several questions as **no preference**, type `skip topics` during
Choose. Read the numbered questions and enter numbers such as `2 4 5`.
Enter `except 2 4` to keep questions 2 and 4 open and mark no preference
for the rest of the displayed list. Enter `all` for every question on
that list or press Enter to cancel. Newly activated follow-ups stay open.
Only open questions that accept no preference appear. Your earlier answers
stay in place. You can revise each choice separately. For machine input use

    {"action":"skip_topics","attributes":["patent_grant","trademark_use"]}

The action fails as a unit if any topic is unavailable or already answered.
Use the scenario benchmark's `--group-topics` option to model selecting
three or more unspecified topics together. The benchmark charges two inputs
per menu in `answer_prompts` and counts each selected question in `questions`.
It does not measure reading time or assume fewer questions were considered.

If you know the licensing terms you need but are still deciding how to
deploy the software, start with `choose --topics-first` or type
`defer scope` during Choose. Answer the distinguishing licensing
questions first. Type `review scope` to return to the outstanding
details at any point. Choose rebuilds the scope options from the
remaining candidates. Typing `done` leaves pending details unanswered.
The prompt order lasts for this interview only. Saved sessions preserve
your answers and any explicit skips.

At the first scope checklist, two unresolved leaders may have a grant
you can review for the same mandatory permission. Choose then names both
editions and shows a command to inspect their offers before you decide
which scope details to skip. When the two grants share a scope, the
command names both editions so you can still inspect each grant.
Reject a grant only if it fails your requirement. Leaving both open
preserves your answers and does not confirm either grant.

When the main questions run out, Choose lists unanswered scope details by
requirement and strength. If every listed detail is unknown, type
`unsure listed` to record just those skips. This preserves your selected
values and any earlier rejection of specific options. The affected
findings remain uncertain. If you can answer even one of these questions,
answer the first displayed question directly. This resumes individual
questions without a separate command. You can still type `review scope`.

When two or more open answers share a complete recorded scope, the
checklist offers `apply scope N`. Read the dimensions and the list of
answer IDs beside that number. Use the shortcut only when the scope
describes your situation for **all** of them. Choose preserves each
answer's strength and conditions. This does not confirm any legal
prerequisite. Topics with existing scope choices, skips, rejected values
or confirmations stay separate. Other details can still need an answer.

In JSON mode, pass an entire current `shared_scopes` entry as `group`
in an `apply_shared_scope` action alongside the preceding answers.
Changing the listed answers or editing the dimensions invalidates the
offer. Use individual applicability actions for a different situation.

With `--topics-first --json`, `next_question` returns the first pending
scope question when the main questions run out. At that point
`complete` remains false. The scenario benchmark accepts the same flag
and follows through the scope questions in both orders.
`last_requirement_prompt` counts input prompts through the last stated
requirement or preference. It is null if a substantive choice was missed
or none was requested. Check `cases_with_all_requirements` alongside
`median_last_requirement_prompt`. This measures how early the interview
captures the stated choices. Scope follow-ups still count in the total.

Machine clients can return the exact `scope_checklist` array in the
`groups` field of a `leave_scope_uncertain` action. Replay against the
same answers. Empty, changed or partial lists are rejected. To simulate
this choice, run the benchmark with `--topics-first --group-unsure`.
One checklist counts as one answer prompt. Each listed topic counts
toward the question total and its dimensions are recorded in the trace.
Prompt counts do not measure the time needed to read the list.

If several scope details are unknown, type `skip scope` when offered.
Choose leaves only the listed dimensions for the current answer uncertain.
You can still supply a value later with `context ATTRIBUTE DIMENSION VALUE`.
Machine clients can copy the exact `skippable_dimensions` array from the
current prompt into an action such as
`{"action":"skip_scope","attribute_id":"use_software","dimensions":["activity","material"]}`.
Choose rejects stale or partial lists. To measure this explicit shortcut
in both interview orders, add `--group-unsure` to the scenario benchmark.

For independently reviewed scenarios, keep the verdicts separate from
the answers and add `--references verdicts.json`. Use every scenario name
exactly once and include only the editions actually reviewed. For example,
the following illustrates the format with a hypothetical verdict.

    {"binary": {"6d40c30920c5434180c57b6427650087": "conditional"}}

The benchmark compares each supplied verdict (`suitable`, `conditional`,
`uncertain` or `conflict`) with the edition's observed tier after each
interview. Inspect `tiers_by_reference_verdict` for missed conflicts and
unexpected exclusions. Each comparison includes the observed outcomes
by attribute and whether Choose recommended the edition. Retain the
review evidence separately. The tool cannot verify the independence
of supplied judgments or infer verdicts for unreviewed candidates.

The table records a local replay of the frozen 0.2.106 selection after its
qualification. The tool scripts preferences from each target's own facts.
It chooses the first usable claim by ID and leaves unknowns open. The fixed
run asks applicable questions in catalog order. The adaptive run follows
Choose. For each order, a second run accepts a complete scope from the
condition menu or an applicability question only when it matches the
separate answers exactly. Each replay must preserve the result and every
candidate evaluation.

Both orders gave the same counts for each target. Answer prompts include
the follow-up decisions about conditions and whether an answer is mandatory.
The counts exclude navigation, corrections and the final exit command.

| Target | Separate questions | Combined questions | Separate answer prompts | Combined answer prompts |
| --- | ---: | ---: | ---: | ---: |
| BSD 2-Clause | 93 | 65 | 131 | 103 |
| BSD 3-Clause | 95 | 65 | 135 | 105 |
| AGPL 3.0 | 129 | 41 | 175 | 87 |
| EPL 2.0 | 89 | 45 | 122 | 78 |
| PolyForm Noncommercial 1.0.0 | 89 | 49 | 118 | 78 |
| MIT | 65 | 32 | 91 | 58 |
| Apache 2.0 | 75 | 45 | 100 | 70 |
| **Median** | 89 | 45 | 122 | 78 |
| **Worst** | 129 | 65 | 175 | 105 |
| **Total** | 635 | 342 | 872 | 579 |

Question ordering alone saved no prompts in these preference-only cases.
Explicit combined scopes saved 293 of 635 questions (46.1%) and 293 of
872 answer prompts (33.6%). All seven targets finished with
`unresolved_or_tied`. Preferences left all 543 licenses eligible throughout
each run. They can change rankings without eliminating a candidate.
The trace records counts before and after every question and rejects any
repeated question ID without a revision. These cases measure effort.
They cannot establish recommendation accuracy or legal suitability.

You can also type `preference permit` or `mandatory 1` at a question about
a license attribute. Check what option 1 means for that question first.
Giving the strength on the same line skips only the mandatory yes/no prompt.
Choose still asks for conditions and any applicable conflict confirmation.
Use the ordinary menu for scope and leave the strength off `no_preference`.

The table assumes separate strength prompts. The combined traces contain
137 strength prompts and 100 condition prompts. Entering every preference
on the same line would reduce the 579 answer prompts to 442. This estimate
does not measure typing time or the effort of reviewing the terms.

Navigation adds work. In a separate check of the 100 condition prompts
from these seven traces, 91 target entries lay beyond the first eight
entries. Searching by the known target ID put the relevant entry first
in all 100 menus. One pin per session would add seven commands. This
estimate assumes the user knows which edition to inspect and does not
measure the effort of discovering a suitable edition.

## Shared vocabulary and evidence semantics

Use the `textual-omission` predicate for a bounded finding that an examined
edition supplies no operative rule for the specific material and action in the
question. Record the exact scope, related provisions and reason they do not
apply. This normative finding requires targeted review and can support only
`not_addressed`. For example, a database notice duty and an exclusion of
software used to operate the database do not establish a notice exemption
for sharing that software. Choose keeps the answer unknown for both permission
and prohibition requests. A missing assessment has no finding at all.

Choose, Compare and Generate distinguish the document inspected from
the activity being assessed. For example, a publisher HTML page and a
bounded notice in a project file can both describe commercial use.
When the source revision and provenance carry the same SHA-256 digest,
recognized publisher formats, exact project files and bounded notice
ranges identify the evidence. They remain in the claim scope without
requiring the developer to choose a document format. This also covers
records that use `revision` in place of `source-revision` for that digest.
Some publishers identify a release with an edition number, date or
record identifier. For these records the loader checks the canonical
identity, and Choose recognizes the document format only with a named
authority and edition, a revision token and a SHA-256 provenance digest.
Different content digests cannot substitute for a publisher token.
An explicit applicability requirement still controls. For example,
source-form distribution can never be assumed to cover a binary.
Explicit representation answers and rejections from saved interviews
are retained. Conditions, attribution and edition-specific limits still
require separate review.

The Index records its documentary lifecycle decision in
`index-lifecycle-decision`. When a selected claim supplies this field,
the loader checks it against the canonical entity’s identity scope.
A missing or different identity value prevents projection of that claim.
Choose retains the matching value in evidence without asking developers
to identify an internal registry decision. Explicit applicability constraints
and earlier answers or rejections still apply.

A selected `partial-coverage` fact maps to `unresolved` when the governing text addresses only part of a compound question. The ISC profile uses this for six questions, including notice delivery and AI training. Selection retains the candidate and displays the uncovered scope instead of inferring a grant from narrower license text.

The selected BSD-2-Clause and BSD-3-Clause documentary profiles each cover all 33 questions. Their license-text-with-copies cells remain unresolved because the notices require specific components on source and binary redistribution without expressly requiring the entire grant text with every copy. The BSD-3-Clause profile also preserves its separate restriction on using holder or contributor names for endorsement or promotion.

`licensing/attributes/v1.json` defines 33 plain-language attributes in 14 categories, each with options, complexity cost, consequences, activation conditions, and optional parameter rules. It defines questions, not facts about licenses. A new attribute can be added in this file without changing the selection or generation algorithms. Category gates in generation use the same definitions and skip detail when the user has no preference.

Qualified attribute facts retain `permit`, `prohibit`, `require`, `conditional`, `explicit_absence`, `not_addressed`, `unresolved`, and `inapplicable` as distinct states. User answers also support `no_preference`. Selection distinguishes mandatory requirements from ordinary preferences. Conditional claims keep their source scope, applicability, and conditions. An exact requested-condition match identifies the license term; it does not establish that any particular work meets the condition. An explicitly supplied edition or representation must match the selected fact. A selected claim only proves what its exact statement supports. Serialized offline observations receive archive-specific evaluation wording. Selection requires a validated qualified export snapshot before reporting selected recommendations. Generation labels bare definitions and manually constructed snapshots unverified. Selected fact and question mappings are detached from mutable input records when a session starts.

The production loader consumes a pinned-policy-validated `qualified_export`. It projects an attribute only when a selected SCES claim explicitly tags `scope.licensing-attribute` with a defined ID and carries the versioned `software-commons/license-attribute-v1` value, or when an exact selected term claim is bound by a separately selected, affirmative SCES `attribute-mapping` claim. The mapping claim must carry the exact versioned `software-commons/attribute-binding-v1` output and cite the source claim as a dependency; a self-declared review string is insufficient. Each selected mapping supplies its own binding without editing the shared legacy `licensing/attribute-bindings/v1.json` header. Each projected fact retains the source term predicate and every selected dependency's owning claim, relation, basis, and citation. A conditional restriction cannot count as demonstrated support for a matching conditional permission merely because the condition words match. The catalog header names its frozen reference revision; selected claims and the projected snapshot are bound separately to the active knowledge release. Offline bundles bind the exact catalog bytes, selected claims, and projected snapshot together. Existing prose profiles, discovery candidates, and unreviewed mappings cannot supply production facts. Each candidate lacking a relevant fact remains in the unresolved tier; mandatory conflicts exclude only candidates with affirmative contrary evidence. Unknowns can prevent a unique recommendation, even when a best supported candidate exists.

The active canonical population is every entity whose kind is `license` and state is `active`. Exceptions, retired or historical entities, and discovery-only records do not enter the standalone candidate set. The question scorer estimates distinctions among remaining known states, discounts known-versus-unknown comparisons, and applies a complexity cost. Questions with no distinction stop. Revisions recompute all tiers and scores from the original immutable snapshot. Ties and uncertainty are reported rather than resolved by alphabetical order.
For questions within five percent of the highest population score,
Choose first favors the simplest questions. If several remain and only
a subset of editions share the lead, it favors questions that can
distinguish those leaders under a common scope. The comparison uses the
same scoped split estimate as the population score. No scope is selected
for the user. This changes the interview order only. All eligible
editions remain in contention.

Facts requiring an unstated applicability context do not count as known states when scoring a generic question. Their selected scope can still justify an attribute question, followed by activity and material questions derived from the exact fact. A generic answer leaves those candidates conditional until exact applicability is established. The machine interface accepts explicit answer context and applicability actions; an added dimension absent from a selected claim remains unknown rather than gaining support by silence. Documentary expression and edition metadata are checked against canonical identity during knowledge projection. If a selected fact also names an expression in its explicit applicability, the user's answer must confirm that exact expression before the fact can count as a supported match; an unsure answer leaves it conditional. A claim whose edition or authority differs from the canonical entity is rejected before it enters selection. Source revision tokens that use different schemes still require claim-level provenance review.

The scorer gives a small weight to the fraction of remaining candidates with scoped evidence. Adding coverage therefore keeps or increases that part of the score. Two scoped findings contribute a separate distinction only when a common situation and answer can separate them. Neither weight qualifies a finding or changes a candidate's eligibility.

An existing-license result includes exact identity, edition, selected claim statements and limitations, evidence tiers, remaining alternatives, and commands for qualified lookup, comparison, text retrieval, and installation preview. Use `compare --policy PATH` to compare selected evidence from the same pinned checkout. Without a policy, Compare uses the packaged snapshot when present and otherwise labels provisional research. Check the evidence status before relying on an observation.

An additional fact state, `not_addressed`, records a bounded finding that an exact publication does not expressly address a topic. It never establishes practical permission or prohibition and supplies no decision support to adaptive question scoring. It is distinct from a user's `explicit_absence` choice to omit a provision and from an unassessed or unresolved source. Profile inspection counts these assessed omissions separately from missing facts.

## Generation model

Before each attribute choice, Generate identifies the answers for which the active catalog has wording in the current scope. A clause can express several decisions together. The hint checks scope and current reuse eligibility, but the draft still depends on matching the other decisions, details, and composition rules. You can record an unsupported preference and inspect the incomplete specification. The hint never selects an answer.

Generate shows the question ID and accepted state names alongside the numbered choices. It displays a reason when another answer requires a follow-up, and consequences when the question vocabulary qualifies them. A mistyped choice or invalid value leaves the current question open. For example, use `revise commercial_use no_preference` to change a previous decision or `remove commercial_use` to revisit it. Removing a declaration leaves its requirement outstanding. A rejected answer in a JSON action file still stops the command.

Type `package` at a Generate prompt to inspect all five files and any existing alternatives while keeping the current question open. Prefix a free-text answer with `value ` to enter a command literally. For example, `value package` enters `package`, and `value value package` enters `value package`. An incomplete preview has no installable ZIP.

Choose one ZIP destination with either `--output` or `--archive`. Supplying both
stops the command before the interview. Keep the destination separate from
the answers, saved Generate session and Choose result used as inputs.
Even `--force` refuses to replace those files.

A ready preview reports the ZIP SHA-256 digest (`archive_sha256` in JSON). To install exactly the reviewed bytes, repeat the same command with the same answers and add `--write --expect-sha256 DIGEST`. Replace DIGEST with the 64 lowercase hexadecimal characters from the preview. A mismatch stops the write even with `--force`. The digest checks byte equality. It does not authenticate the publisher or replace qualification checks.

In an interactive interview with a selected clause library, type
`packages` to inspect the core decisions for every available profile in the
current scope. This lists the questions, answers, consequences and any prior
choices to review. It leaves your answers and confirmations unchanged.
For scripted use, run `generate --policy PATH --json` without a context
to see `offered_contexts`. Python clients can call
`tools.generation_engine.offered_contexts(library)` and pass its result
to `scope_package_guidance(library, scopes)`. Each object is an exact starting scope from
the same list as the interactive menu. Choose one appropriate to your
work and supply it as JSON to `--context`. Some combinations require
further details. An empty list means no selected clause scopes are
available. Listing a scope does not select it or certify a draft.

The menu shows the package rule prompt for each complete core available
in that starting scope. JSON exposes the same prompts in
`scope_package_guidance`, with the exact context, rule ID, fingerprint
and qualification reference. A scope may need more details before a core
appears. The prompts help distinguish packages with similar decision
labels. They do not establish that a package meets your requirements.
When checking a package with a Choose session, review the displayed
conditions and context against the linked clause IDs before applying it.

Add `--packages` to `generate --policy PATH --json` with
`--context JSON` or `--resume FILE`. Replace `--packages` with
`--check-package RULE_ID` to obtain an ordered list of proposed actions.
Both queries are read-only. When proposed answers activate declarations,
`required_confirmations` lists the questions and supporting rule references.
These are prompts for later review. No declaration is accepted by inspecting
or applying a proposal. A preview still requires review of any unanswered
questions and declarations before a draft can be completed.

Type `check package` to preview the core choices for a package in the current
scope. If several profiles are available, select one with
`check package RULE_ID`. The preview shows the available qualified core
and optional templates in clause order, followed by category choices and
required answers. Read each decision within those terms. For example,
`permit` can be limited to particular recipients or purposes. Fields
remain unfilled and the preview records no confirmation. It flags permissions included in a broader
grant even when you skip their individual questions.
When a package adds a warranty disclaimer or liability limit without a
separate confirmation for that topic, the preview highlights what to
check before applying the choices. The same guidance appears in
`preview.risks` as `package-risk-allocation`. It does not determine
whether the terms are enforceable.

After a successful check, type `compare-checked MIT` to compare all proposed
choices against MIT, or `compare-checked MIT commercial_use` for one topic.
This uses a copy of the session without any confirmations. An unfinished
proposal compares intentions only. Ordinary `compare MIT` still uses the
current draft. If you edit the draft, run the check again before comparing
or applying its changes.

Read each proposal before using `apply checked`. You can continue the
ordinary interview instead. The package preview preserves existing
decisions, stops on conflicts and leaves optional extensions, text fields,
coverage details and declarations to you. Further checks can still prevent
generation. The equivalent API is
`GenerationSession.preview_package_decisions(rule_id=None)`.

Use `extensions` or `GenerationSession.package_extensions()` to discover
exact additions in the selected scope. An empty list means no additions
are available. Copy one listed command, `check extension RULE_ID EXTRA_ID
[EXTRA_ID ...]`, to preview that sequence including its core. The API
accepts the ordered extra IDs as `extensions=` in `preview_package_decisions`.
Two separate entries do not authorize their combination. The list checks
scope and reuse eligibility. Before showing the proposal, Generate checks
that the proposed and existing answers together select the exact sequence
requested. It can identify that sequence while required text fields are
still blank. A different combination requires its own preview.
Use `compare-checked MIT` before applying. Applying records answers only.
The final wording still goes through all composition and declaration checks.

To add a duty after completing the interview, copy its listed command and
append `--revisit-skips`, for example
`check extension RULE_ID EXTRA_ID --revisit-skips`. The API equivalent is
`preview_package_decisions(rule_id, extensions=[extra_id], revisit_skips=True)`.
This permits a preview to reopen a skipped category or replace a
no-preference answer needed for the addition. It cannot change a required
core answer, override a deliberate omission or restore unrelated inactive
answers. If your draft already has another duty, select the exact reviewed
combination that includes both. Review each replacement before using
`apply checked`. Applying the changes clears prior declarations. Check the
revised wording and answer the new confirmation questions before export.

### Replace or withdraw optional provisions

To replace one core with another, use `check switch OTHER_RULE_ID` or
`--check-switch OTHER_RULE_ID --json` with a policy and saved session.
The current plan must identify one exact package, with or without extensions. The
preview checks the proposed answers against the ordered target clauses
in the same scope. It lists outgoing expressions, including permissions
that were built into the old grant. A missing expression does not imply
the opposite legal effect. Review the replacement templates in
`member_clauses` order, even if some answers stay the same. They still
need variable values and applicable declarations before rendering.
Changing answers clears previous confirmations. Use `apply checked` only
after reviewing the changes, or keep the original draft by leaving the
preview unapplied.

If your draft already selects an optional combination, use
`check switch RULE_ID EXTRA_ID [EXTRA_ID ...]` to preview a different
combination under the same rule. Use `check switch RULE_ID` to go back
to the core wording. Use the exact identifiers and order from
`extensions`. When the new combination retains every current choice,
use `check extension` instead.

To change the core and optional terms together, use the destination
rule and its ordered extension IDs with `check switch`. Omitting the IDs
selects the destination core alone. The destination can express the same
choice with different conditions.

When a direct addition needs review, the package and extension menus
also check whether replacing the current wording would select the exact
requested sequence. If so, the JSON entry retains `next_step.status`
of `review` for the direct addition and includes `next_step.switch_preview`
with proposed answer changes, details and confirmations that would clear.
Run the suggested `check switch` command to inspect the full templates
before deciding. Listing options never applies the changes.

If the draft has no rendered text and no switch is available, a menu
entry can include `next_step.answer_review`. This identifies a single
active answer whose revision would select the listed clause sequence in
the planner. When several revisions are needed together,
`next_step.joint_answer_review.answers` lists each current and proposed
choice. The planner replays the whole set against the exact sequence.
Use `check QUESTION STATE QUESTION STATE` to preview two changes together.
The menu leaves conditions, parameters, explicit omissions and
declined declarations alone. A proposed `no_preference` would withdraw
your instruction and leaves the legal outcome unresolved. Keep the
specification if the change would give up a requirement. Use
`check QUESTION STATE` to inspect the impact. Rendering still requires
the remaining answers, applicable confirmations and qualification checks.

The switch proposes changing decisions unique to the outgoing optional
wording to `no_preference`. This withdraws your instruction. It does
not ask for a prohibition or an explicit omission. The preview can also
reopen skipped questions needed for the incoming wording. Check the
old and proposed answers, details that would be cleared, and declarations
requiring fresh review. An incompatible answer or a dependent choice
that would become inactive needs separate review.

You can use `compare-checked ID` before committing. Only `apply checked`
changes the interview. Confirm the revised terms before exporting.

### Inspect optional provisions from a saved draft

Use `draft.json` to explore additions. For the two switch examples, first
select a package with optional wording and save it as `with-options.json`.
Use the same core rule ID and choose a different listed combination that
drops at least one current option. Omit the extension IDs to drop all
optional wording. These commands require a catalog that offers the
corresponding package and combinations in your saved scope.

```text
license-index generate --policy PATH --resume draft.json --extensions --json
license-index generate --policy PATH --resume draft.json --check-extension RULE_ID EXTRA_ID --json
license-index generate --policy PATH --resume with-options.json --check-switch RULE_ID EXTRA_ID --json
license-index generate --policy PATH --resume with-options.json --check-switch RULE_ID --json
```

A switch returns the previous optional IDs in `preview.previous_extensions`
and the decisions it would withdraw in `preview.withdrawn_decisions`.
When the incoming extension replaces an explicit optional decision on
the same topic, inspect its old value in `preview.previous_decisions`
and its proposed value in the top-level `actions` array. Match the
`question_id` and read its `decision`. For example, replacing
a requirement with an explicit omission needs an exact available
sequence for the omission. A regular extension preview keeps the old
answer and asks you to review the conflict.
The ordered `actions` are hypothetical until you replay them. No file
is written by a switch query.

Use `--context` with an exact scope instead of `--resume` to explore a new
draft. The list shows the questions, decisions and included permissions
of each addition under `extensions`. It also reports the qualification of
the question vocabulary. A missing consequence means the catalog has no
eligible explanation for that choice. Each entry includes a `next_step`
based on the current answers. The status `current` identifies the exact
clause sequence already rendered. The status `preview` means you
can check this change directly. For `revisit_skips`, inspect `reopened`
before choosing whether to revisit those questions. Both show the
questions that would change and the confirmations that would be cleared.
For `review`, read the reason first. The choices may already be recorded
or need individual attention. Listing leaves the draft unchanged and
does not authorize a combination or confirm any declarations.

When a smaller option leaves out existing extension terms, the list
identifies them in `outside_extension`. Look for `combined_options` to
find a current or previewable sequence covering both sets of decision
labels under the same package rule. Review the exact wording before
accepting a change. Matching labels alone cannot establish equivalent
conditions, and two listed options cannot be freely combined.

Pass the listed `package_rule` followed by every ID from that entry's
`extensions` array in order. The second command checks the exact sequence
against your answers. Add `--revisit-skips` to consider reopening skipped
choices. Use `--compare-profile MIT` to compare the hypothetical decisions
with an edition, optionally focusing with `--compare-attribute ATTRIBUTE`.
Check the comparison basis before drawing conclusions about draft wording.

Both queries are read-only. The preview includes the proposed wording
templates, unresolved checks and the next question where applicable. If
you accept the proposed changes, extract the `actions` array in its original
order and supply it as `--answers` against the same starting draft. If you
provided additional actions for the preview, replay those first. Review
the result and complete the declarations before writing any package.
Neither command supplies confirmations, issues approval or installs files.

Use `check QUESTION STATE` to try an attribute or category change without
editing your draft. You can test several choices together, for example
`check redistribute_binary permit source_disclosure require`. Generate
tries the choices in order and shows the next question or unresolved
problem, risk notices and effects on earlier answers. You can also call
`GenerationSession.preview_revisions` with an ordered mapping of choices.
When Generate lists terms linked to an unsupported choice or a
required decision you skipped, type
`check linked` or call `GenerationSession.preview_linked_decisions()`.
For a skipped prerequisite or required answer, Generate offers this
shortcut only when the applicable wording identifies one shared choice.
For instance, a decision to share modifications can become inactive
after you skip the modification question. Check whether the proposed
permission restores your earlier answer. You can always revise the
dependent choice instead.
This previews the listed decisions together. It can reopen a category you
skipped or deliberately omitted. Review the choices it would replace,
any answers it would restore, and the next question before accepting.
The proposal cannot confirm authority or guarantee a complete draft.
The trial cannot supply declarations or write files. Review the listed
changes, then type `apply checked` to adopt the whole set in order.
Any intervening edit or failed check requires a fresh preview. Use
`revise` for a single edit. The Python method `GenerationSession.apply_revisions`
accepts the same ordered mapping and rolls back every choice if one fails.
Changes clear prior declarations. Review the draft and answer any new
declaration prompts before installation.

During the interactive questionnaire, type `preview` to read the current choices, missing decisions, and risk notices without installing anything. When the draft is ready, the preview includes the complete license. Read all the terms, including details within a clause that were not separate questions. Use `revise QUESTION STATE` or `remove QUESTION` to change an answer. An interactive `--write` session shows the draft and disclosures before the final `done` prompt. Incomplete drafts cannot be installed.

`licensing/clauses/v1.json` is the versioned clause catalog header; individual selected records supply reusable text and composition rules. Each operative clause needs an accepted active `clause` entity with a stable `clause_key`, an exact text digest, stable version, source, applicability, expressed decisions, dependencies and exclusions. Selected `clause-meaning`, `clause-reuse`, and `clause-composition` claims must share that entity's exact subject and bind the full clause record digest. The catalog's material and activity applicability must match the selected meaning claim's exact scope, and composition requires matching caller context; missing or conflicting context leaves the clause unsupported. Conditional reuse claims remain unsupported until their prerequisites can be checked during composition. A text redistribution finding alone does not qualify editing and assembly. Whole-catalog rules require an accepted `composition-profile` entity and its selected identity and `rule-composition` claims, scoped to the exact profile and rule versions and rule digest. A `package_profile` rule can bind an ordered clause set: if any member would be rendered, the complete exact set and order must be rendered in the same qualified scope or the package is withheld. Existing-license equivalences likewise require exact selected claims. Validated clause, rule, and equivalence records are detached from input data and frozen before a session can render them. The renderer has no free-form language model path and refuses unsupported decisions, unresolved placeholders, contradictory dependencies, and missing prerequisites.

A non-operative package form can use `supporting: true` with no expressed decision when an operative clause directly requires it. It needs one selected descriptive meaning claim for its actual text, plus exact selected reuse and composition claims. The supporting form cannot independently satisfy a questionnaire answer or appear without its operative parent. This lets a populated coverage statement accompany a grant without attributing the grant's delivery duty to the statement template.

A selected `require_attestation` composition rule can ask for a caller assertion after the proposed text and scope are complete. The answer is recorded in `license.json`; missing or declined confirmation withholds `LICENSE`. Any later decision, detail, or coverage change clears the assertion. Confirmation is a statement by the caller, not evidence that the tool verified ownership, contributor assignments, or the file inventory. The locally selected original-minimal v23 package uses this mechanism for its named offeror and exact release-root coverage list. Its three clause records, four composition rules, and bounded wording-risk decision passed local SCES qualification in 0.2.94. The caller's ownership assertion remains unverified by the tool, and this local result has not passed protected integration.

A clause that contains `{{VARIABLE}}` must declare a `variable_contracts` entry for every placeholder before it can be used in production. Version 1 supports a single `identifier-token` of at most the recorded length or an exact reviewed `enum` list. The contract is part of the clause record fingerprint bound by its selected composition claim. User-supplied values outside the recorded contract are rejected before package generation. An unsupported name or freeform sentence requires new clause meaning and composition qualification; it cannot be inserted through a placeholder. Synthetic fixtures receive a conservative token contract only for engine tests.

The generated `license.json`, `provenance.json`, and `review.json` members have versioned contracts in `schemas/domain/generated-license-{spec,provenance,review}-v1.schema.json`. Schema validation covers complete and incomplete package previews; it does not qualify the legal effect of a draft. Version 1 offline snapshot manifests require exact digests for the clause catalog and accepted entities even when both collections are empty.

The 0.2.94 study selected no existing-license equivalence record. For any
selection, each supported combination must pass review of its exact text,
reuse rights, interactions and source records. The v23 wording decision
uses the owner's bounded reasonable-search standard. Its findings retain
material uncertainty and apply only to the frozen text and intended uses.

### See linked terms before skipping a category

After you make a choice, Generate flags related terms as you reach their
categories and questions. For example, the selected minimal grant and its
risk provisions belong to the same package. After choosing a permission
in that grant, you can see the linked warranty and liability terms before
deciding whether to skip their category.

Generate checks the scope of every required clause before listing wording
as available. If a required clause needs a detail you skipped, review the
linked question. If the clause does not cover your circumstances, keep
your scope and save the specification for review. A different wording can
still be available if its own requirements fit. Generate never adds a
missing decision just because another clause requires it.

The optional `next_question.wording_links` entries identify each term and
the earlier choices in `linked_to`. Generate checks the wordings available
for each earlier choice in the current scope, including required clauses
and the core of each applicable package. It shows only terms shared by
all alternatives for that choice. The hints leave your answers unchanged.
You can still record a different preference even when the library cannot
produce a draft for it. A hint does not guarantee a complete package.

### Review permissions included in a broader grant

Check the selected clause version in the package provenance. When a reviewed
composition record links a broad permission to a narrower use, Generate explains
that effect in the summary and in the risk entries in `review.json`. Check the
linked composition claim before accepting the wording.

If you restrict or explicitly omit a narrower use, Generate checks for a
conflict with the broader grant. When every available wording for that grant
in your scope carries the same reviewed effect, Generate warns you when
the conflict first becomes apparent. You can revisit either choice or keep
recording your intentions without issuing a draft. The warning clears when
you resolve the conflict.

If you skip a category and another choice needs an explicit decision there,
Generate lists the shared terms of the available wording. For example,
you can type `revise category:commercial specify` to reopen commercial
questions. Skipping a category never authorizes an additional decision.
An optional clause or an effect already included in a broader grant does
not by itself require you to reopen the category.

For example, suppose a reviewed grant links commercial use and running the
listed software to hosted services and competing products. Release 0.2.106
selects grant version 0.1.0 and has no such permission links. In the example, if you
allow both broader uses, choosing **No preference** for hosting leaves the broad
grant intact. The recipient can still charge for a hosted service. Distribution
duties still apply when the recipient supplies copies. The package preserves
your choice and separately identifies what the clause permits.

If you want to prohibit hosting, select the restriction explicitly. This grant
cannot express it. Generate withholds the draft until the conflict is resolved
with eligible wording or you revise the decision. An unanswered question, a
request to leave the provision out and a skipped preference have distinct
effects. Skipping a narrower use cannot supply a required parent permission.

### Specify allowed combinations of clauses

When a required unit is missing, Generate lists the decisions to revisit in
`next_question.question_ids`. A skipped category appears under its category
ID. For example, if the package needs a warranty decision and you want to
consider one, enter `revise category:warranty specify` and review the question.
The `linked_decisions` entries describe the choices associated with the
missing wording. Generate keeps your answers unchanged until you revise them.
If you deliberately omit a category, `omission_conflicts` identifies terms
that every available wording for another choice includes in this scope.
The `linked_to` entries identify those choices. Review the omission and
the linked choices together. A conflict here describes the available
clause library and does not establish a legal prohibition.
If a combination of optional clauses lacks review, revisit those choices.
You can keep the specification without issuing a draft.

A `package_profile` rule lists the required clauses in `member_clause_ids`.
Several required clauses can express the same decision. In that case
Generate checks the complete required sequence even if one clause already
expresses every chosen decision. Each added unit must pass the same answer,
scope, dependency, variable and reuse checks. Any package rules triggered
by those units must also accept the exact sequence. This step never fills
in an optional extension.

To support extra duties, add `package_extensions` only after reviewing each
complete sequence. List the core and all additional clauses in rendering
order, sorted by order number and then by clause ID. Every sequence must
respect dependencies and exclusions. The composition fingerprint covers
the ordered alternatives. A change requires corresponding evidence and
a newly qualified record.

For example, if a package permits either a notice or a change log, review
each alternative with the core. A request for both duties needs a third
sequence containing both. Without it, Generate must withhold that combination.
Confirmations and the selected clause versions still apply to each draft.
Adding a sequence to the rule does not establish permission to reuse its text.

The versioned `licensing/clauses/v1.json` file is a stable header with empty operative arrays. Reusable clauses, composition rules, and exact equivalences live in individual canonical JSON files under `licensing/clauses/records/`, `licensing/clauses/rules/`, and `licensing/clauses/equivalences/`. `tools/clause_records.py` assembles them in path order; adding a record does not edit a shared array. Production validation checks the complete path set and each exact byte sequence against the qualified release's frozen `source_commit`. An offline bundle carries the same records and a digest binding the header plus ordered record paths and hashes, together with qualified clause and composition-profile entity rows as archive observations. The CLI does not promote them to production generation without pinned SCES validation. Version 1 offline manifests without exact clause and entity digests are rejected.

The checked distribution includes `licensing/qualified-snapshot-v1.json` and `licensing/qualified-snapshot-manifest-v1.json`. Their public contracts are `schemas/domain/licensing-snapshot-v1.schema.json` and `schemas/domain/licensing-snapshot-manifest-v1.schema.json`; release staging validates the generated records against both. The manifest binds distribution bytes for consistency but is not an independent signature or SCES qualification.

Question option notes describe the user's requested drafting choice or ask for a missing scope; they are not evidence of a legal effect. A legal-effect observation requires its own selected, scoped SCES evidence before the generator presents it as a fact. The plain-language summary labels these notes as drafting notes and identifies unsupported construction separately.

`GenerationSession` records category decisions, attribute decisions, parameters, definitions, and clause variables separately. Explicit omission is distinct from skip and unanswered. The package preview contains `LICENSE`, `license.json`, `summary.txt`, `provenance.json`, and `review.json`. `LICENSE` is absent while the session is incomplete or an operative decision cannot be expressed by selected reusable clauses. The risk report explains missing parameters, contradictions, unqualified combinations, and jurisdiction-dependent uncertainty. An exact selected equivalence may identify an existing license, but the generator never gives materially changed text an existing SPDX identifier or asserts OSI approval or enforceability.

The decision summary includes the full wording of each answered confirmation that still applies to the current draft. It distinguishes a confirmation from an inability to confirm. These are user responses. They do not verify ownership or compliance.

An attribute activated by a permitted parent activity also remains relevant when that activity is conditionally permitted. For example, a user may require source disclosure when allowing compiled-software redistribution under conditions. The specified conditions must still be recorded and supported by qualified construction rules before text can be generated.

The machine interfaces are `KnowledgeSnapshot`, `SelectionSession`, `ClauseLibrary`, and `GenerationSession` in `tools/licensing_framework.py`, `tools/selection_engine.py`, `tools/clause_library.py`, and `tools/generation_engine.py`. They are independent of terminal presentation, so another client can submit answers, revise them, inspect candidates or a specification, and retrieve a result without duplicating decision logic.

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

Run this check from the repository root. It reads the row above directly.

    python -m unittest discover -s tests -p test_generation_engine.py -k documented_question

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

## Measure gaps between license profiles and draft wording

Run the inventory against the pinned policy and an explicit Generate scope.
For the frozen 0.2.106 selection the full scope is shown below.

    python -m tools.generation_coverage --policy PATH --context '{"activity":"copyright-use-and-distribution-with-coverage-statement","material":"one-offeror-entire-file-release-with-complete-copyright-authority","representation":"controlled-git-source-candidate","rights-holder":"requesting-individual-owner-to-rights-held"}'

The report counts editions with each kind of `text_routes` entry.
`bundled` checks local text bytes. `spdx_descriptor` uses the expected
digest of a pinned SPDX representation. `publisher_reference` uses a
publisher crosswalk digest, which may refer to a web page. An edition
can have several routes. The separate `editions_with_equivalence_records`
count does not imply a match for the current draft or context.

For a ready draft on selected knowledge, Generate checks the complete
`LICENSE` digest against available edition-bound catalog representations
offline. The JSON field `existing_text_screen` reports the number of active
editions checked, editions without a route, routes checked and matching
digests with their crosswalk references. A publisher reference can identify
an entire web page. A digest match is a reason to inspect that edition.
Only qualified mappings can populate `existing_alternatives`. The screen
does not change the draft, its identifier or its ZIP.

When a rendered draft restricts sharing, commercial redistribution or
hosting, the terminal highlights the restriction if all selected findings
for that activity record permission in the existing edition's own scope.
Read the draft confirmations for internal handling exceptions. Use
`--compare-attribute redistribute_source` or another listed topic to
inspect the terms. A scope mismatch can change whether the contrast
applies to you. An absent highlight does not establish equivalence.

For a rendered draft, `generate --compare-profile ID` reports
`draft_text_checks` for edition-bound routes. The digest covers the
entire representation, including formatting and notices. Different
digests do not prove different permissions. Matching digests cannot
replace the specification, scope and qualification checks. No remote
text is downloaded by this comparison.

Compare the supplied context with `offered_scopes` before interpreting gaps.
Each active edition contributes one cell per question. The report separates
missing, unresolved, inapplicable, silent and multiple findings. For a single
substantive finding, `no_direct_option` means the question lacks that exact
state label. A parameterized question may still capture the intent.
`no_expression` means no currently reusable clause in this scope advertises
the pair. `label_only` calls for further investigation of the actual scope,
conditions and interactions. Look up the edition and attribute in Choose
to inspect the underlying claims.

The local 0.2.106 replay found 746 matching labels across 543 editions and
33 attributes. All 746 findings carried conditions. Another 4,567 cells
lacked matching expressions and 18 conditional exception findings had no
direct option. The largest wording gaps were conditional sharing of changes
(315 editions), source redistribution (296) and binary redistribution (291).
These counts overlap across editions. They measure research needs and cannot
establish how many licenses Generate can reproduce.

## Save a Choose interview and reconsider an answer

    license-index choose --policy PATH --save-session choices-1.json
    license-index choose --policy PATH --resume choices-1.json --save-session choices-2.json
    license-index choose --policy PATH --resume choices-2.json --candidates --json
    license-index generate --policy PATH --from-choose choices-2.json

Type `done` to save the current answers. If you type `generate` during the
interview, Choose saves the requested file before switching to draft mode.
Generate treats these choices as reminders and asks for its own decisions.
Use a new file in a private directory each time. The unencrypted file
includes priorities, scope choices, skipped scope questions and answers
that may become active again when a parent answer changes.

Resume checks the release and source commit and recalculates the candidates
using the currently loaded evidence. A saved file cannot qualify an offline
observation. Use `--answers` with `--resume` to apply further actions, or use
`--assess CANONICAL_ID` to review one edition. With `--resume`, one or more
`--assess` options display the saved interview's assessment immediately.
Use `--resume` alone to continue answering questions. Save separately from browsing
or assessing candidates. The file contains no recommendations or history.

## Save an unfinished draft and resume later

    license-index generate --policy PATH --save-session draft-1.json
    license-index generate --policy PATH --resume draft-1.json --save-session draft-2.json
    license-index generate --policy PATH --resume draft-2.json --json

Type `done` to finish the current interview and write the requested
session file. Saving happens at the end of the command. Use a new file
each time and keep it in a private directory. The JSON is unencrypted
and can include names, file paths, detailed conditions and suspended
answers that could return after revising a parent question.

Use the same knowledge release and qualification mode when resuming.
The session stores the current scope, category choices, answers and draft
fields. It omits deleted history and confirmations. Review restored
inputs before confirming again. The file cannot authorize a license.
Supply `--from-choose` again if you want the earlier comparison.

With `--resume`, `--answers` applies further actions to the restored inputs.
Use the interactive `scope` command or a `revise_context` action to change
the scope. Omit `--context` when resuming. Install a reviewed package in a
separate command without `--save-session`. A session file is separate from
the five package members.

Applications can store `session.checkpoint()` and restore it with
`GenerationSession.from_checkpoint(snapshot, library, saved, category_prompts=prompts)`.
Restoration checks input types, options and parameters against the loaded
catalog, recalculates active choices and starts a new revision history.

## Revisiting a draft decision

Generate asks you to resolve a matching contradiction before collecting
unrelated details. If you deliberately omitted a whole category, the prompt
points to that category. For example, `revise category:warranty specify`
opens the warranty questions. Your other decisions remain recorded.

If you skip a category after answering its questions, Generate tells you which
answers it set aside. Reopening the category restores applicable answers and
shows their decisions and saved details so you can revise or remove them.
A change in a prerequisite can also suspend or restore a dependent answer.
Interactive `--resume` displays active details such as a revenue amount
and measurement period. It lists suspended answers by ID only. Review
these values before confirming a draft, especially on a shared terminal.

In the JSON response, `answer_status.active` includes explicit skips as
`no_preference`. The `suspended` list identifies retained answers that do not
currently apply. The `unanswered` list contains every attribute without a
recorded answer, including questions that may never apply. Use `next_question`
to continue. These lists are session information outside the draft package.

In interactive Generate, answer a declaration when its prompt appears.
To change a previous declaration, use `remove attestation:RULE_ID` and
review the question again. The CLI binds each response to the displayed
draft and rejects attempts to answer a different declaration through `revise`.

When Generate renders a draft, `license.json` includes the template fields it
used under `rendered_fields`. For file-specific drafts, check the offeror,
release and exact list of files in `summary.txt` against the coverage statement.
Each recorded confirmation in a rendered draft includes its `basis_sha256`
for comparison with the prompt you reviewed. The digest covers all stored
answers, including choices that are inactive in the current scope. It also
binds the clause and rule revisions, qualification references, equivalence
records and selected claim and entity inventories. Reordering the same
inventory rows preserves the digest. Review the current prompt again if
the evidence changes or a saved confirmation predates this binding. Two
sessions can therefore produce identical `LICENSE` text and different
confirmation hashes in `license.json`. A previous ZIP approval cannot be
used for the revised package, even if its license text is identical.

Generate rebuilds the current package before writing the ZIP and checks
all five members against the preview. Checking the JSON schemas alone
cannot establish which declarations were required or whether an omitted
template field should have been present. A confirmation hash does not
authenticate the person who answered. To reproduce a package, restore
the same checkpoint against the same evidence and confirm the declarations
again. Use the previewed ZIP digest with `--expect-sha256` to check all
five files. Even without that option, Generate checks the package shown in
the current command against a fresh composition before writing. Use the
digest to bind a separate earlier preview as well.
Generate rechecks evidence and wording reuse deadlines after
staging the ZIP, before it publishes or replaces the destination.
If the session was revised during staging, Generate discards the staged
ZIP and leaves the destination unchanged. Preview the revised draft again.
The session API also rejects a comparison, term search or Choose review
if the draft revision changes while the operation runs. Repeat the request
against the updated draft, even if it has no rendered text yet.
The intent returned by `specification()` stays independent of rendering.
Parameters remain attached to individual decisions. Unused template values
are excluded from the delivered fields.

Category and attribute prompts expose `next_question.wording_options`. Each
attribute ID maps to the choices with reusable wording in the current scope.
An empty list means you can still record your preference for review. Category
inventories include dependent questions that your answers may later skip.
Refresh the prompt after changing scope. A listed choice can still require
other answers, details and a successful joint composition check.

When a selected clause also permits narrower uses, Generate shows those
effects before confirmation. Skipping a question does not exclude that use
from the broader grant. If an effect conflicts with your plans, revisit
the indicated category or question before confirming.

The prompt's `permission_effects` and the corresponding `grant-effect:`
entries in `review.json` identify the broader decisions and the separate
answer for each narrower use. An `individual_answer` of `no_preference`
means you skipped that detail. A null value means there was no individual
answer, for example because you skipped its category. The optional
`no_preference_attributes` list in `license.json` records active details
you explicitly skipped. Neither kind of omission counts as a request.

Before the first confirmation the interactive CLI shows the selected
templates in order when only declarations remain and reuse is current.
Type `preview` at a confirmation prompt to see them again. Check the full terms together,
including exceptions and any additional duties. Placeholders remain
unfilled. Check the field values shown at the prompt before answering.
Previewing templates records no declaration and creates no license or ZIP.
After confirming, use `preview` again to inspect the completed wording.

For replayable confirmations, read `next_question.basis_sha256` when the
question kind is `attestation`. Review the prompt and current choices.
Check `next_question.applied_variables` for the exact values used by the
selected templates, including any values derived from answer parameters.
The interactive prompt shows these fields before confirmation. A saved
value belonging only to an unused template does not appear in this list.
If `next_question.authority_notice` appears, display it before the original
confirmation. A private offer may name an individual rights holder while
the confirmation refers to two organizations. Check who holds the rights
and whether the offeror can grant them. Answer `cannot_confirm` if the
statement is inaccurate or uncertain. A new or changed warning invalidates
the earlier confirmation digest for that question.

If you can confirm, save that digest in the same answer object as the
`question_id` and `decision`. Pass it back unchanged on replay. Applications
can supply the same keyword to `GenerationSession.answer` or `revise`.
Generate rejects a supplied digest that no longer matches the knowledge
revision, rules, clause records, choices, variables or scope. Review the
updated question before answering again.

Omitting the digest treats the action as a fresh answer to the current
question. A matching digest cannot establish identity or ownership. Use
`--expect-sha256` separately to check the final ZIP against your preview.

Some wording covers several decisions together. If your answers do not fit,
Generate shows additional choices shared by all current clauses for the
specified decision and scope. Review any skipped category only if you want
those terms. The prompt leaves your answers unchanged. Other requirements
can still prevent a draft.

During the questionnaire and draft preview, a selected SCES rule shows its
claim ID and revision when available. An uncertain effect is a prompt to
consider legal review. Archive observations are labeled as unverified.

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

## Check the active selection and an extracted archive

From a full source checkout, run these consumer checks with the repository's
test dependencies installed. The scope tests use the active selection and
check the GPL expression and representation separately. They also distinguish
OpenLDAP notice duties for source and binary distribution. The active v23
test uses fictional release details, walks the questionnaire, installs the
five-file ZIP in a temporary directory and compares the license bytes with
the frozen grant, risk text and populated coverage template. It then changes
the file list and checks that the old confirmation fails. This exercise
does not establish ownership or authorize publication.

    python -B -m unittest discover -s tests -p test_selected_scope_integration.py
    python -B -m unittest discover -s tests -p test_active_licensing_projection.py
    python -B -m unittest discover -s tests -p test_v23_package_candidate.py
    python -B -m unittest discover -s tests -p test_cli.py

To check an existing offline distribution, extract it into a fresh directory
and run the following commands there. Use a new destination outside the
extracted tree. The rebundled ZIP retains the checked observations. It cannot
prove that the original selection passed protected review.

    python -I -B tools/run_isolated.py index --json validate --schema
    python -I -B tools/run_isolated.py index --json bundle PATH_TO_NEW_ZIP

Extract the new ZIP separately. In that directory, use an answers file
containing `[{"attribute_id":"use_software","state":"permit","strength":"mandatory"}]`.
Use a shell that writes UTF-8 JSON when redirecting the first result.

    python -I -B tools/run_isolated.py index --json choose --answers requirements.json > choices.json
    python -I -B tools/run_isolated.py index --json generate --from-choose choices.json

Check that Choose reports `archive-observation` and no recommendation.
Generate should show the open requirement in `selection_review` and leave
`package.LICENSE` null. These checks exercise offline behavior only.

## Check the evidence limits of your selection

Run `license-index choose --policy PATH --profile-coverage` for the current
inventory. A populated assessment can still leave the answer open.
Choose lists up to three editions with no decision-supporting findings
and includes the complete list in `decision_gap_candidates` in JSON.
During the interview, use `assess CANONICAL_ID` to check one of them.
Afterwards, run `license-index choose --policy PATH --profile CANONICAL_ID`
with the same policy checkout. If a choice notice invites a recipient
to select another license, check which terms were actually chosen before
relying on them. A notice alone cannot supply the missing decision.

### Historical coverage of the 0.2.106 selection

The local SCES 0.2.106 selection populates 12,796 of 17,919 possible cells across 396 of 543 active standalone licenses. Of these, 387 have findings for all 33 attributes. There are 374 with one assessment per question. Twelve distinguish source and binary notice duties. ZPL 2.1 also has separate assessments of changes and notice retention under different activity and material scopes. Of the 12,796 assessed cells, 3,285 have only unresolved findings and 4,165 record only textual omissions. Another 147 candidates have no selected facts. An assessment may record an absence, an unresolved question or a finding limited to a particular activity, material or route. A missing or scoped-out fact remains unknown to Choose and cannot eliminate a candidate. The source text for an indexed license also does not establish adoption by any particular work.

Choose progress and results report `candidates_without_decision_facts`. These active candidates have no selected fact capable of resolving any question, so they remain eligible under every answer in the pinned release and prevent a unique recommendation. The interactive command discloses that limit before asking questions and lets the user stop to inspect the available evidence.

The profile gap is substantive as well as procedural. Several questions combine distinct rights or materials (for example, copying, modification, and distribution in `copyright_grant`, and software versus contents in `ai_training`). A narrow source passage cannot answer the whole question. A complete document can support a bounded finding that a provision is absent, but that does not grant a right or prohibit an activity. Research should acquire each controlling edition once, assess its entire applicable question set, and seek independent review of the consolidated packet before another selection release. The selected 0.2.106 release retains the frozen 0.2.94 catalog. Generate checks the catalog revision against the binding header and checks the claims and eligible entities against the active release. When these revisions differ, `provenance.json` records both `catalog_revision` and `knowledge_revision`. A missing scope dimension can prevent composition even when all twelve v23 decisions match.

The selected GPLv3 and AGPLv3 `source_disclosure` mappings address the physical object-code route in Section 6(a). Section 6 also contains alternatives (b) through (e) and a conditional User Product Installation Information obligation. A paired whole-Section-6 successor awaits separate research and independent review; it is not selected knowledge. The earlier exact-question challenge also rejected an inference from unmodified running to broad commercial use and from whole-work copyleft to file-level reciprocity.

The [provisional research packet](../research/adaptive-engines/README.md) preserves the census, source challenges, and candidate clause work separately from production knowledge.
