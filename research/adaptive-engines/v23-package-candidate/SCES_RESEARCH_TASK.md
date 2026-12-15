# SCES research task: complete v23 package candidate

| Field | Entry |
| --- | --- |
| Task ID and decision informed | `original-minimal-v23-package`: whether three frozen units can form a coherent, deterministically generated `LICENSE` for one named offeror's entire listed files. |
| Repository and dataset | `software-commons/license-index`; provisional adaptive clause library only. |
| SCES revision, policy Git SHA, bundle SHA-256 | SCES-1.0; `ab26f278422772f2d9e5d4dd016407d14372a710`; `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`. SCIRS-1.0 at `f23ffb93c5ad8d6b96d8652186ba20befee3bca8`. |
| Subjects, predicates, scope | Three v23 clause entities and one profile entity; `clause-identity`, `clause-meaning`, `clause-reuse`, `clause-composition`, `composition-profile-identity`, `rule-composition`. Scope is exact text and record bytes, one offeror's controlled copyright in entire listed files in one identified release, and copyright use and distribution with the stated notices. |
| Discovery cutoff | 2026-12-14 local retained materials; no general external originality or legal-effect conclusion. |
| Authority and retrieval | Exact archive at Git `86bbdfe22fa2ed3c5a71bec7fdbd3d396e7b5c48`, `sces/artifacts/original-minimal-v23/`; current production contract in this branch; owner's rights proposal in task workspace. Reinspect original controlled custody and any new rights decision in a separate acquisition run before selection. |
| Exclusions and reuse limits | No third-party file interests, later contributions, patent/trademark grant, broader license compatibility, jurisdictional effect, or enforceability. Owner declaration and text grant cover stated interests only. External `independent-rights-clearance` remains unresolved. |
| Preservation and receipts | Preserve frozen UTF-8 source bytes and candidate records. This brief and test outputs are research work product, not SCES acquisition receipts or claim verification records. Formal research must capture tool-derived per-source receipts with execution IDs. |
| Adverse cases | Mixed-authority file, unlisted file, changed listed file in compiled distribution, missing `LICENSE` or coverage, stale release ID, path traversal, absolute path, duplicate/unsorted paths, newline injection, unrelated patent/trademark rights, unsupported answer combination. |
| Reproduction | Recompute three exact text SHA-256s, candidate record fingerprints and rule digest. Run targeted synthetic five-file preview and pinned schema checks. |
| Independent review | Separate fresh Codex execution after candidate freeze; no review outcome asserted here. |
| Unknowns and revalidation | External bounded rights decision; actual offeror authority and full file inventory for each real release; precise per-decision meaning bindings; exact profile scope; any changed text, contracts, or contrary rights evidence. |

`independent-rights-clearance` names this candidate's project risk gate. It is
not an SCES-1.0 predicate or a categorical-proof requirement in the pinned
standard. SCES still requires exact-scope admissible evidence, a separate
independent review, explicit uncertainty, and selected claims before production.
The owner's provenance declaration and bounded searches support only their
recorded scope; they do not automatically satisfy the project's residual-risk
decision for commercial composition.

## Candidate disposition

The files in `records/` and `rules/` are **unselected proposals**. Their archived qualification references do not bind the changed coverage record, and the candidate rule reference has no claim record. None is in the production catalog. The synthetic test proves only deterministic construction of one package shape and rejection of malformed path rows.

The complete v23 package is a single `LICENSE` with the grant, risk paragraph, and populated coverage statement in that order. The grant itself requires every distribution to carry that `LICENSE` and coverage statement, plus a changed-file notice for every changed listed file, including compiled output. The generator cannot verify a future recipient's distribution conduct. Before a ready draft, the caller must assert one named offeror's authority for all contents of every listed entire file and a precise release snapshot. The token grammar is intentionally narrow: coverage paths reject case-insensitive duplicates and parent collisions, Windows device names, and trailing dots. Names or paths outside it are unsupported pending a separately reviewed template or structured renderer.

Meaning claims must bind each grant decision individually: use, commercial use and redistribution, modification, sharing modifications, source and binary redistribution, copyright grant, coverage delivery, and license delivery. The risk unit needs separate warranty and liability meaning findings. The coverage unit needs an affirmative coverage-statement meaning finding. All three need separately supported exact-byte reuse and composition findings; the whole profile needs identity, order, co-delivery, no patent/trademark assertion, omission handling, and deterministic package mapping findings. A rule alone cannot establish actual software rights or external wording rights.

The candidate also includes an unselected risk rule for the bounded grant. It reports that offeror copyright authority, third-party contributions, and release inventory completeness have not been verified. Its claim reference is a research target only; the synthetic preview does not qualify the rule for production.

The successor adds an unselected `require_attestation` rule. The caller must confirm the named offeror's authority for every entire listed file and the completeness of the exact release inventory before the synthetic package includes a `LICENSE`; declining or omitting confirmation withholds it. Changing a decision, variable, or coverage row clears a prior confirmation. The assertion is preserved in `license.json` and the authority risk remains in `review.json`. This is a caller statement, not an independent ownership check or wording-rights clearance. The rule requires its own exact `rule-composition` claim, profile identity, independent review, and selected production gate.

## Direct local checks in this candidate execution

On 2026-12-14, direct byte comparison against the archived worktree at `86bbdfe22fa2ed3c5a71bec7fdbd3d396e7b5c48` matched the candidate `text` fields byte for byte: grant `b344df7f3def1c53d6da4660b5cde19fad249a9d26843b656887337ba549ffa4`, risk `185fd1246bcb4f7fe1b278f6a5568305c8c3fc1962cec58a2a3449d92d546521`, and coverage template `23270894a44f88501c1fba4fe7942a4be2861611c64cb1b0b0beca6e1cc4aa91`. This command result is a local research check; it is not a pinned SCES source-verification record with an acquisition receipt.

`python -B -m unittest discover -s tests -p test_v23_package_candidate.py` passed 2 tests. `python -B -m unittest discover -s tests -p test_generation_engine.py` passed 86 tests. The synthetic package test invokes the versioned generated-package schema validator through `GenerationSession.package()` and checks exact five-member ZIP contents. It does not meet the production selected-claim, actual offeror authority, external wording-rights, or independent-review gates.

## Subsequent package-profile candidate

The later `original-minimal-v23-whole-package` research rule proposes an exact ordered set of grant, risk, and coverage clause IDs. The consumer now supports a `package_profile` rule kind: if a proposed composition touches any member, it withholds the package unless the complete ordered set is rendered in an applicable qualified scope. The rule digest includes the exact member list, and a selected `rule-composition` claim would have to bind it. This does not select or qualify the candidate rule. The earlier independent technical review predates this successor and does not approve it. A fresh independent execution must challenge the rule, partial-answer cases, scope bypasses, selected-claim binding, and whether the resulting package accurately expresses every permitted answer combination. External wording rights and actual offeror authority remain separate unresolved gates.
