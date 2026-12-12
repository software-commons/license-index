# Independent challenge: 30-attribute license census

**Review time:** 2026-12-10 19:24 UTC. **Outcome:** The census arithmetic and exact selected term-claim references recompute from the source registry. The six new mappings remain provisional. Two `share_modifications` pairings cannot be used under the vocabulary's present activation rule; the EPL and FSFULLR pairings also need narrower semantic review. This is a research challenge, **not** an SCES verification record or qualification disposition.

## Method and independent counts

I read `license-index/AGENTS.md`, then the Evidence Standard and Codex Research Protocol directly via `git show` at pinned `.github` commit `ab26f278422772f2d9e5d4dd016407d14372a710` (tool output `3.5s`, no capture ID supplied by the harness). The exact pinned `evidence/v1/policy.json` reports bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce` (`exec_command` chunk `d52a5c`), matching `sces/adoption.json`; `.github/workflows/sces-ci.yml` pins the same commit in both caller and `policy-ref` (`51de3b`).

Before reading `attribute-coverage-30.json` or its summary, I inspected the three selected source claim records and their cited dependencies (`b63349`, `529705`, `72560b`), independently read the retained Eclipse plaintext, and recomputed its section 3.2 and Exhibit A byte-range digests (`897c2e`). I then inspected Fedora's displayed notice specimens directly (`web.run:turn31view0`, lines 22–48). The registered Fedora `Special:Export` bytes could not be opened through `web.run` (`turn29view0`), and the `oldid=310966` link also failed (`turn32view0`). Fedora's displayed page is a cross-check, not a fresh acquisition of the exact registered export.

For the census, I independently parsed every `registry/entities/**/*.json`, each of the 2,019 selected exact claim revisions from `sces/publication.json`, and the 30 attribute definitions in `work/license-index/licensing/attributes/v1.json`. The reproducible checker is `work/research/independent_census_check.py`; it passed at `exec_command` chunk `038e60`. It compares the complete active-entity ID set, the attribute order, every row's term-claim count, and each of the 255 retained term claims' ID, revision, predicate, scope, and conditions against source. It also checks every candidate's selected claim, scope, conditions, limitations, and legal option against the source and vocabulary. This is a deterministic source-to-inventory check, not manual source review of all 542 licenses.

| Measure | Recomputed |
| --- | ---: |
| All accepted entities | 792 |
| Active canonical licenses | 542 |
| Selected SCES claim revisions | 2,019 |
| Active licenses with selected term predicates | 83 (255 claim revisions) |
| Attributes and license–attribute cells | 30 and 16,260 |
| Provisional candidate pairings | 157: 151 prior plus 6 new |
| Distinct candidate cells | 143 |
| Deferred material-scope entities | 48: 45 Creative Commons, 3 GFDL |
| Other buckets | 35 provisional candidate entities, 5 documentary-only, 454 without selected term predicates |

All 542 row IDs and their 30-character state strings are present. The reported cell counts recompute: `0=16,105`, `C=131`, `N=5`, `S=7`, `X=12`. Eight pairings carry `independent_semantic_support_only`, but they occupy seven cells because candidates can share a cell. The 12 `X` cells track old rejected projections separately from the 143 candidate cells. Zero is explicitly unresolved, not a negative license finding. The 48 material deferrals preserve 87 selected term claims; their source scopes refer to covered Creative Commons works/material or GFDL documents. Deferral of a software-specific questionnaire projection is reasonable, but it must remain a research choice rather than a claim that those instruments never govern software.

The inventory names frozen source commit `7ac62f4e75751d06e0f58e79c55f87c6349d154e`. The local source HEAD was `f4b8a836298e6a44fa060d7a6503b7d5b13c0507`; `git diff` found no changes under `registry/entities` or `sces/records/claim` between those revisions. `sces/publication.json` was added after the frozen commit, consistent with a post-freeze selection; the checker read the current exact selection and the frozen entity/claim content.

## Targeted challenge of six new pairings

| Selected claim and suggested pairing | Review finding |
| --- | --- |
| `epl-20-secondary-license-conditions@1` → `special_exception=permit` | The retained Eclipse file hash is `0becf16567beb77fa252b7664631dd177c8f9a1889e48995b45379c7130e5303`. Bytes `[6400,6923)` hash to `82f7bfa47e60385bf84569bac09c04831329ed4f644be67f4be2f409ecdc1fbb` and state the separate-file combination, initial Contributor Exhibit A notice, and section 3.2(b) agreement-copy condition. Exhibit A bytes `[13431,14198)` hash to `4b527f63d4169e31de3519deaf7e7404ce16c1de7c68a442ad8d452cffabf51c` and explicitly say that including the form alone is insufficient. The claim accurately limits this route, but `special_exception` asks whether a *draft* should add a specific exception to one of its restrictions. Treating an EPL 2.0 secondary-license route as that answer is not yet established. Keep this pairing provisional and review the vocabulary fit and section 2(e) boundary before any binding. |
| `fsful-configure-script-grant@1` → `modify_software=conditional` | Fedora's displayed notice grants copy, distribution and modification of **this configure script** (lines 25–31). The claim and inventory restrict it to a file actually governed by that notice. Plausible bounded research pairing, but the exact registered export bytes were unavailable to this execution. |
| Same FSFUL claim → `share_modifications=conditional` | The notice's grant includes distribution and modification of the governed configure script, so the bounded idea is plausible. However the vocabulary activates `share_modifications` only when `modify_software=permit`; the same proposed entry sets `modify_software=conditional`. The pairing is unreachable in that answer combination. Revise activation or the candidate interpretation before using it. |
| Same FSFUL claim → `copyright_grant=conditional` | The notice expressly grants copy, distribute, and modify for the governed script, matching the question's three activities within that file scope. Keep the exact-notice and exact-export limitations; no project-wide inference. |
| `fsfullr-copying-and-distribution-with-notice@1` → `share_modifications=conditional` | Fedora's displayed retention variant permits copy/distribution **with or without modifications** if the notice is preserved (lines 38–45). This can support sharing changed versions of that file in a bounded interpretation. Yet `share_modifications` requires `modify_software=permit`, for which this entry has no candidate. It is unreachable in the present questionnaire and should remain provisional. |
| Same FSFULLR claim → `redistribute_source=conditional` | The cited notice says “this file” and does not distinguish source code from compiled software. The source-specific interpretation is plausible for a source-form file, but the present claim does not independently establish that representation. Resolve the source-form bridge before a normalized binding; do not infer a binary distribution route. |

The FSFUL dependency `fsful-configure-script-grant-source-1@1` cites registered Fedora source `fedora-fsf-unlimited-license-export-reference@3`, bytes `[3997,4201)` and digest `656115c930c222bccc14a97043db942e19312d919a9f41b09d28d440b6ef9a1a`. The FSFULLR dependency `fsfullr-copying-and-distribution-with-notice-source-1@1` cites bytes `[5028,5276)` and digest `f58e48d4ad1ce2c3393c328c4134ad17e29001f41aae1a9cf483276e29705b38`. I read these exact dependency records but could not independently hash those two ranges because the registered export was not available here. The current Fedora page identifies revision `oldid=310966`; that does not prove byte identity with the registered `Special:Export` digest `996b4ba87c4123d548f12185c6df9849c65aabb0b78d9bc9222bcd4c6da474d7`.

## Disposition and limits

The machine census and summary are internally consistent on the tested counts, row population, selected term refs, and six new candidate refs. No selected normalized SCES attribute claim, verification record, or disposition was created or promoted by this review. The exact Fedora export needs reacquisition for a claim-level SCES review, and the activation and semantic issues above need resolution before a production attribute binding. I did not run the pinned SCES release validator because this research-only inventory is not a publication candidate and no production record was edited.
