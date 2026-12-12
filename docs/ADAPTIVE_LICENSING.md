# Adaptive license selection and draft generation

`license-index choose` and `license-index generate` share a versioned licensing vocabulary and the current pinned, qualified selection. A qualified clause catalog also retains the separate revision of the exact clause and composition knowledge it contains. Both can run without network access. They expose uncertainty explicitly; a missing attribute is neither permission nor prohibition.

## Commands

From a source checkout with an active SCES publication, supply the exact pinned policy checkout:

```text
license-index choose --policy PATH_TO_SCES_POLICY
license-index generate --policy PATH_TO_SCES_POLICY
```

The offline ZIP contains a deterministic projection made only after pinned policy validation. Its `choose` and `generate` commands read the archive's release and digest-bound snapshot without a policy checkout. The ZIP itself remains a development distribution unless separately published under the repository's release process.

Both commands accept `--json` for machine output. Without `--answers`, JSON returns current state and the next question without prompting. `--answers FILE` replays a JSON action list; `--answers -` reads it from standard input. Interactive `choose` asks one question at a time and reports the candidate count after every answer. Its prompt accepts a numbered choice, `revise ATTRIBUTE STATE [mandatory|preference]`, `remove ATTRIBUTE`, or `done`; revision remains available after the last useful question. For each substantive choice it asks whether the answer is mandatory. Interactive `generate` first establishes whether a category matters, then asks its relevant details and reports new contextual notifications. A dependent answer whose prerequisite changed must be revised or removed; `revise QUESTION STATE` and `remove QUESTION` remain available after the last useful question. `done` previews the current package.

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

An excerpt from the current qualified `choose` session illustrates the knowledge boundary:

```text
$ license-index choose --policy PATH_TO_SCES_POLICY
Knowledge release: adaptive-attribute-reference-0-2-74
Candidates remaining: 542 of 542
Evidence: 0 demonstrated, 0 conditional, 0 unresolved, 542 unassessed, 0 excluded
No licensing requirement or preference has been recorded.
No unique recommendation is justified by the selected evidence.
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

The qualified clause catalog supports one exact three-unit permissive draft when the full recorded answer and omission set matches its selected composition rule. Other operative combinations lead to an `unsupported` preview identifying the missing qualified clause or rule. No legal text is invented.

Use `license-index generate --policy PATH --answers decisions.json --json` to preview every package member. A ready draft can be installed in an existing directory with `--write --output DIR`. The five directory files are preflighted and each uses the existing protected writer; a failure after a successful earlier file can leave a partial package, which the error names. `--write --archive PATH.zip` writes one deterministic ZIP through the protected writer and provides a single-target atomic option. Existing files require explicit `--force`. An incomplete or unsupported package cannot be written.

## Shared vocabulary and evidence semantics

`licensing/attributes/v1.json` defines 32 plain-language attributes in 14 categories, each with options, complexity cost, consequences, conjunctive and either-route activation conditions, and optional parameter rules. It defines questions, not facts about licenses. A new attribute can be added in this file without changing the selection or generation algorithms. Category gates in generation use the same definitions and skip detail when the user has no preference. For a detailed question, activate_when requires every named parent state; activate_any requires at least one named parent state. Both rules can be combined. Unknown or cyclic parent IDs fail schema loading, and revising a parent recalculates which recorded answers remain active.

Qualified attribute facts retain `permit`, `prohibit`, `require`, `conditional`, `explicit_absence`, `unresolved`, and `inapplicable` as distinct states. User answers also support `no_preference`. Selection distinguishes mandatory requirements from ordinary preferences. Conditional claims keep their source scope, applicability, and conditions. An exact requested-condition match identifies the license term; it does not establish that any particular work meets the condition. An explicitly supplied edition or representation must match the selected fact. A selected claim only proves what its exact statement supports.

The production loader consumes a pinned-policy-validated `qualified_export`. It projects an attribute only when a selected SCES claim explicitly tags `scope.licensing-attribute` with a defined ID and carries the versioned `software-commons/license-attribute-v1` value, or when `licensing/attribute-bindings/v1.json` pairs an exact selected term claim with a separately selected, affirmative SCES `attribute-mapping` claim. The latter must carry the exact versioned `software-commons/attribute-binding-v1` output and cite the source claim as a dependency; a self-declared review string is insufficient. The binding manifest is pinned to the active knowledge release and its bytes are checked in offline bundles. Existing prose profiles, discovery candidates, and unreviewed mappings cannot supply production facts. Each candidate lacking a relevant fact remains in the unresolved tier; mandatory conflicts exclude only candidates with affirmative contrary evidence. Unknowns can prevent a unique recommendation, even when a best supported candidate exists.

The active canonical population is every entity whose kind is `license` and state is `active`. Exceptions, retired or historical entities, and discovery-only records do not enter the standalone candidate set. The question scorer estimates distinctions among remaining known states, discounts known-versus-unknown comparisons, and applies a complexity cost. Questions with no distinction stop. Revisions recompute all tiers and scores from the original immutable snapshot. Ties and uncertainty are reported rather than resolved by alphabetical order.
Scoped qualified facts can cause a question to be asked when they distinguish candidates, but a generic answer leaves those candidates conditional until exact applicability is established. The CLI flags such questions, and the machine interface accepts explicit answer context.

An existing-license result includes exact identity, edition, selected claim statements and limitations, evidence tiers, remaining alternatives, and commands for qualified lookup, comparison, text retrieval, and installation preview. `explain` and `compare` currently expose provisional research; their output is labeled as such and does not replace the selected evidence shown by `choose`.

## Generation model

`licensing/clauses/v1.json` is the versioned clause catalog. It contains three exact original clause units and one exact whole-license composition rule in this release. Each operative clause needs an accepted active `clause` entity with a stable `clause_key`, an exact text digest, stable version, source, applicability, expressed decisions, dependencies and exclusions. Selected `clause-meaning`, `clause-reuse`, and `clause-composition` claims must share that entity's exact subject and bind the full clause record digest. A text redistribution finding alone does not qualify editing and assembly. Whole-catalog rules require an accepted `composition-profile` entity and its selected identity and `rule-composition` claims, scoped to the exact profile and rule versions and rule digest. Existing-license equivalences likewise require exact selected claims. The renderer has no free-form language model path and refuses unsupported decisions, unresolved placeholders, contradictory dependencies, and missing prerequisites. Production text also requires a selected `allow-composition` rule for the exact operative decision set and exact deliberate attribute and category omissions. Skipped or unanswered choices cannot substitute for explicit omissions. That rule pins the ordered clause IDs, versions, text and record digests, and the unfilled whole-license template digest. A separately qualified clause cannot be silently assembled with another clause outside such a reviewed whole profile.

The 0.2.75 successor selects fourteen exact clause, rights-limited reuse, entity identity, and composition findings after fresh research, independent review, native receipt audit, and pinned SCES qualification. Its supported profile is a generated custom draft, not a recognized license or a claim of legal enforceability. The owner's downstream grant applies only to rights the owner holds; unresolved third-party rights remain a review concern. The earlier [clause predicate proposal](../research/adaptive-engines/clause-predicate-proposal.json) remains as the adoption history.

A nonempty production clause catalog must match the exact bytes at the qualified release's frozen `source_commit`. An offline bundle carries digest-bound clause catalog bytes and the eligible clause and composition-profile entity rows. Older offline manifests can load only an empty clause catalog.

The selected license-attribute snapshot and the clause catalog can originate at different qualified revisions. `GenerationSession` checks each catalog entry against the current selected claims and accepted entities, then records both revisions in its state and package provenance. A later knowledge release can retain an unchanged qualified clause catalog without changing its exact text or claim bindings.

`GenerationSession` records category decisions, attribute decisions, parameters, definitions, and clause variables separately. Explicit omission is distinct from skip and unanswered. The package preview contains `LICENSE`, `license.json`, `summary.txt`, `provenance.json`, and `review.json`. `LICENSE` is absent while the session is incomplete or an operative decision cannot be expressed by selected reusable clauses. The risk report explains missing parameters, contradictions, unqualified combinations, and jurisdiction-dependent uncertainty. An exact selected equivalence may identify an existing license, but the generator never gives materially changed text an existing SPDX identifier or asserts OSI approval or enforceability.

The machine interfaces are `KnowledgeSnapshot`, `SelectionSession`, `ClauseLibrary`, and `GenerationSession` in `tools/licensing_framework.py`, `tools/selection_engine.py`, `tools/clause_library.py`, and `tools/generation_engine.py`. They are independent of terminal presentation, so another client can submit answers, revise them, inspect candidates or a specification, and retrieve a result without duplicating decision logic.

## Adding qualified knowledge

1. Admit a new canonical license through the repository's existing SCES and SCIRS process. It enters the selection population automatically if its entity kind is `license` and state is `active`.
2. For an existing attribute, research exact edition/material/activity terms. Inspect controlling sources, preserve actual acquisition events, challenge negative knowledge and applicability, and obtain a later fresh-context independent Codex review. Select the exact SCES claim. Use a reviewed normalized claim or select a separate derived `attribute-mapping` SCES claim with the source claim as a dependency, then add its exact binding to `licensing/attribute-bindings/v1.json`; no engine code change is needed.
3. For a new attribute, add a definition with plain-language options and complexity cost to `licensing/attributes/v1.json`, then qualify any factual mappings. Existing candidates remain unresolved for that attribute until mapped.
4. For a new clause, secure permission to compose and redistribute that exact text, qualify its intended meaning and reuse separately, define prerequisites and interactions, review the composition rule, and add its digest-bound entry to `licensing/clauses/v1.json`. A new qualified clause needs no change to the renderer.
5. Freeze and validate the protected source revision, review the claim-to-output mapping as a consumer artifact, run repository and engine tests, and use the protected pull-request process. A public release needs a separate owner authorization.

## Current qualification boundary

This checkout's active publication has 542 active canonical licenses and 32 questions, or 17,344 possible license–attribute cells. Nine cells have selected, narrowly conditional normalized findings across GPLv3, OpenLDAP 2.8, AGPLv3, MPL 2.0, PolyForm Shield 1.0.0, CDDL 1.1, the exact captured ISC reference, LPPL 1.3c, and CDDL 1.0. The other 17,335 cells remain unresolved at the normalized layer; 533 licenses have no selected normalized attribute fact. A separately reviewed PolyForm Noncommercial published-text copyright grant remains unselected because its legacy subject is not a canonical registry identity; it does not qualify modular clauses. The [seven-claim research checkpoint](../research/adaptive-engines/unselected-seven-20261210.md) retains the preselection evidence boundary. Only 83 licenses have any selected term claim. A research census records 157 provisional candidate pairings across 35 entities, with the other 48 term-claim entities awaiting material-scope review. Those provisional leads are not production facts. The [CDDL 1.0 source-disclosure finding](../research/campaigns/foundational-three-v2-result-20261211.md) entered the selected 0.2.74 release after independent review and receipt audit; it remains limited to its exact Executable-form conditions. The 0.2.75 clause selection supports one complete generated draft at an exact answer vector and whole-text digest. Other requested combinations remain unsupported, and incomplete attribute knowledge can prevent a unique existing-license choice. Synthetic fixtures test algorithm behavior only and never enter production knowledge.

The [provisional research packet](../research/adaptive-engines/README.md) preserves the census, source challenges, and candidate clause work separately from production knowledge.
