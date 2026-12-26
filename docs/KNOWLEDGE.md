# Reading and reviewing the licensing dataset

## Editions and ownership

| Input | Frozen identity |
| --- | --- |
| Contract, SCIRS-2.0 and action review | [Organization 352adb42](https://github.com/software-commons/.github/tree/352adb420c9ab828152de38b939b110aaab925ad/docs) |
| Current SCES reader | [71bd4a3e](https://github.com/software-commons/.github/tree/71bd4a3e651253ede1e4506e4db6781043ff4837), bundle `94833c2d5ffff7f2d9b3ba99dd74f2573e115f54491b04530429e21a433b200d` |
| Common interpreter | [1.1.1 at a86b40ce](https://github.com/software-commons/commons-engine/tree/a86b40ced8a6c064b47033a14bcfcbd16f16a35f) |
| Domain adapter | `software-commons-license-index 1.0.0.dev1`, Python 3.11+ |
| Proposed selection | `0.2.107-rc1`, source `95f35b16457f7a526da9a2d4df0488fc74ceeaa2`, report SHA-256 `3ea279eda5b881c62fa635fb786fb3fd4c7f195c50b55e20d6d0f401366bbc20` |
| Common schema and rules | `software-commons/license-observations` 1.0.0 and [operations 1.0.0](../tools/operations-v1.json) |
| Interpretation policy | [Version 1](../tools/interpretation-v1.json), SHA-256 `014d527ff34e77fa7130fa56bc0849e18240c8f771064f71348e9aed5326a9c7` |
| Expected common cases | [28 cases](../knowledge/cases.json), canonical SHA-256 `29713d0614625f126ec09ee019d4bdfbda5fe729ef70966bdede17c9a076f571` |

The original SCIRS and SCES adoptions remain part of their respective histories. The interpretation contract adds typed operations, independent packaging and evidence-bound results. It leaves frozen claims and the selected SCES format intact. The installer and interpreter can evolve separately from the knowledge edition. A software or rule change needs fresh checks even when its data is unchanged.

## What an offline reader receives

Choose the verification appropriate to the question. For a frozen edition, compare the software and ZIP checksums with an independent trusted inventory. Supply the expected canonical document digest from that inventory. A digest supplied only by the archive cannot establish its origin.

```python
from license_index.product import open_product

reader, files, document = open_product("knowledge.zip", sha256=expected_document_sha256)
result = reader.run("lookup", id="MIT")
```

The adapter checks the common view and reconstructs the scoped observations from the attached claims and reviewed mappings, including for unpinned packages. It validates the accompanying discovery and clause records in an isolated directory. This detects a changed state even if someone recalculates the projection and all sibling checksums. The standalone Commons Engine reader checks the common contract and attachment integrity. It cannot independently verify an Index's specific claim semantics. Neither reader can grant approval to a development package.

Treat an exception link as a pointer to an identity. A target can have several crosswalks, including separate `-only` and `-or-later` identifiers. Check the exact base license expression, activity and conditions in the supporting evidence before applying an exception. Sharing an identifier or alias does not transfer scope.

Start with `knowledge.json` in the ZIP. It names every attachment by relative path and SHA-256, declares required capabilities and supplies schema, operation definitions, coverage limits, records and evidence. Use `Engine.open_product` for checked bytes. Consume the canonical IDs in `records` as opaque strings. Resolve a unique crosswalk or label when available. Ambiguous or unknown identities fail. Preserve the identities, per-operation digest, input digest, cited entries, explicit unknowns and status returned with each answer.

`selection/qualification.json` is a copy of the selection report. It lists exact claim IDs and revisions. Join an evidence entry's `sces:claim/ID` and revision to `licensing/selected-claims-v1.json` and the corresponding SCES source records at the frozen source. Consult the verification, conditions, permitted representation, scopes and dependencies before use. The complete qualification ledger stays in Git. The common view summarizes the observations in `licensing/qualified-snapshot-v1.json`. Its manifest binds the original definitions, clauses, mappings, claims and entities. Discovery leads in `catalog.json` remain provisional.

### Evidence needed for a finding

The selected snapshot contains 17,962 findings. Of these, 61 directly identify the assessed question and 17,901 require a separate reviewed attribute mapping. The latter cite both the original term and the mapping that establishes the question and state. A reviewed mapping must depend on the correct source. The same evidence appears in assessment coverage and open-question summaries. The question vocabulary itself is frozen source policy. The separately recorded choice notice stays in the scoped snapshot.

Follow the claim premise edges transitively through the selected inventory. Fourteen distinct premise references, each identified by ID and revision, fall outside the selection. These entries use `premise:ID@REVISION` as a local key and `provisional` as their status in this projection. They point to the exact SCES records for independent review and add no selected facts. Read source citations, contexts, counterevidence and other edge roles from the attached claims. They retain their original roles. The reader refuses cycles, a single closure over 4,096 references or a combined inventory over two million references.

When a selected binding is invalidated, withdraw the affected package and its receipt. Rebuild from a new authorized selection. Local tests mark a source, mapping or outside premise as withdrawn or conflicting and verify that the affected result loses its definite value. The first development projection omitted the mapping references from the common view. Its two affected lookup expectations were recomputed from original records. Never rely on that development view to confer authority.

## Operation review record

Each row uses the universe, reader and source above. Input names refer to strings. The machine-readable definitions specify output types and human explanations. The case file records positive, negative, boundary and conflicting inputs for each operation. A conflict case tests a distinction that could otherwise be conflated, such as a license and an exception. It does not assert a new factual dispute.

| Operation | Input and result | Evidence, scope and challenge |
| --- | --- | --- |
| `lookup` | `id` returns a record | Identity, crosswalk and alias claims plus each observation. Check exact and historical identifiers. A null state remains open. |
| `search` | `query` returns IDs | Literal case-folded search of identity fields and aliases. Preserve multiple matches, empty requests and no-match results. No conclusion about equivalence. |
| `classify` | `id`, `kind`, `lifecycle` return a Boolean | Both fields must match the selected identity. A catalog lifecycle describes that record alone. Test clauses and exceptions against license inputs. |
| `filter` | `kind`, `lifecycle` return matched, excluded and unresolved IDs | Apply both identity predicates to every record. Account for nonmatches, empty groups and profile records. |
| `compare` | `left`, `right` return field values and equality | Compare metadata, assessment lists and normalized states with the evidence of both sides. An open value gives null equality. Test identical IDs, distinct editions and different entity types. |
| `exception-base` | `id` returns documented targets | Follow selected `exception-for` relations and cite the relationship and target identity. No edge supplies no inference about applicability. No external target is silently joined. |
| `has-assessment` | `id`, `attribute` return a Boolean | Test coverage of this exact question. An explicitly unresolved assessment counts as recorded. False is lack of a recorded assessment, never a denial of rights. |

The 28 expectations were derived from the prior checked identity and observation exports, without using interpreter responses as the oracle. The shared validator repeats each case with reversed input-key order, checks its output or canonical digest and verifies selected evidence references. It also checks the copy of the report against the active selection. The tests in [test_product.py](../tests/test_product.py) cover incomplete attachments, selection revisions, development policy separation, loss of uncertainty and relabelled data with recomputed hashes.

**Review state.** The expected cases and their meaning require independent review of the exact protected candidate. This record does not attest that review, issue a receipt or confer publication authority. A withdrawn or expired selection cannot be reused. Retain run IDs, actual output digests and decisions separately for each reviewed build. See [release controls](PUBLICATION.md).

## Domain extensions and evolution

The common state vector includes all recorded states for each question. A missing or unresolved assessment has a null vector. `assessed` distinguishes the two. `not_addressed` and `explicit_absence` remain distinct. These labels omit applicability terms. Only the scoped adapter may interpret material, activity, conditions and multiple findings for a detailed comparison. A matching label alone says nothing about scope, wording or compatibility.

The reviewed adapter uses [licensing questions](../licensing/attributes/v1.json), [mappings](../licensing/attribute-bindings/v1.json), [clause records](../licensing/clauses/v1.json) and the versioned implementation policy. The policy identifies contexts, question weights, predicate classes, ranking tiers and recommendation gates. These are implementation decisions. They cannot establish factual permission. The adapter checks its policy digest before applying it. The engine handles activation graphs, comparison, generic ordering, conditions, prerequisites and substitution. The Index retains scope evaluation, matching a finding to a decision, and checking wording authority. The application owns prompts, revisions, interactions, formatting, exports and installation.

A compatible record, binding, question or clause enters through the ordinary research and freeze procedure. For a common operation, publish a new rules edition and reviewed cases. A change to the meaning of a field or an unsupported operator requires negotiation, a new compatible reader and a new review. Bind any future external edge to its dataset, edition, digest and target. The current projection accepts local edges only. Never convert evidence statuses, release authority or clause permissions on the basis of a local checksum.

Reproduce a past result with the original reader, schema, rules, source, release selection, approved evidence boundary and inputs. Keep an immutable copy of the data package. When that copy is unavailable, reconstruct it at the frozen exporter revision and verify its digest. See [historical replay](CODEX_GATE.md#replaying-the-retained-cutoff). A reloaded observation never revives a past recommendation or authority to install a draft.
