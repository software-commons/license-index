# SCES research task: PolyForm Perimeter 1.0.1 attribute mappings

**Task:** `polyform-perimeter-two-20261214`
**Phase:** source-first research only; no independent review, selection, or publication
**Prepared:** 2026-12-14T22:05:36Z, after preliminary source reconnaissance and before the formal acquisition and claim verification below
**Starting tree:** `43c183f0de276e84d406497126dda780b2da090b`
**Policy:** SCES-1.0 at `ab26f278422772f2d9e5d4dd016407d14372a710`; bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`

## Exact question and intended outputs

The active canonical license entity `a0541aa0ad5040c9ac58d292cf1f56f3` is PolyForm Perimeter License 1.0.1. The selected term claims `polyform-perimeter-qualified-competition-scope@1` and `polyform-perimeter-recipient-notice-obligation@1` have no selected shared-question tags. Assess whether each can support a separate, narrow `attribute-mapping` claim without changing its edition, material, activity, conditions, or legal meaning.

Proposed mapping targets are `provide_competing_product` for the Noncompete and Competition clauses, and `carry_notice_attributions` only for the subset of licensor-supplied `Required Notice:` lines that actually express attribution. The Notices clause permits giving the complete terms **or their URL**. It does not require a physical copy of the complete terms in every case, so `provide_license_text_with_copies` is outside this task. It also does not establish the content of a particular work's Required Notice lines.

Intended files are two candidate derived claim records, exact premise and source dependencies, a bounded mapping method, source-first verification records and source-verified dispositions. They remain unselected pending a later fresh-context independent Codex review and protected release qualification.

## Source and authority plan

Directly reopen the exact 4,529-byte publisher original preserved as `sces/artifacts/polyform-retained-publisher-source/perimeter-1-0-1.txt`, registered by `polyform-perimeter-site@2` from the PolyForm Project's pinned source commit `b83a2abe911a36ab1c249d0d73cf6432d9d8e2fa`. Recompute its SHA-256 and the Notices and Noncompete/Competition excerpt digests. Also inspect the current publisher edition page at https://polyformproject.org/licenses/perimeter/1.0.1 as an authority and change check; the HTML view is not substituted for the preserved original bytes. Inspect the selected term claims, their original dependencies, the canonical identity `polyform-perimeter-publisher-identity@5`, and the exact question wording in `licensing/attributes/v1.json`.

The publisher text governs its own exact license edition. The existing selected term claims are qualified premises, not mappings. A comparison with other PolyForm mappings may identify possible encoding conventions but cannot establish Perimeter semantics.

## Method, adversarial checks, and limits

Produce one `software-commons/attribute-binding-v1` value per premise. Preserve the premise reference, exact canonical content digest, edition, material, activity, and all premise conditions. Preserve `conditional` for the competition restriction and use `require` for the required Notices obligation, with explicit recipient and actual-line conditions. Check whether a product can compete without the marketing example; whether the question wrongly implies that all competing uses are forbidden; whether a URL alternative defeats a full-text requirement; whether `Required Notice:` lines can be non-attribution; and whether any actual software lacks such lines. Preserve fair-use and statutory-rights caveats. Do not claim project-specific coverage, compliance, enforceability, compatibility, OSI recognition, or text reuse rights.

Discovery cutoff for this research execution is 2026-12-14T22:05:36Z. The formal source inspection and six-dimension dependency assessments follow this brief. Revalidation is due if the publisher text, exact selected premise, canonical identity, question wording, or counterevidence changes. The publisher source is retained for citation and fingerprinting only; no clause text is being republished in a generated license.

## Research result and limits

The formal child-turn inspection `exec-c39e8c0b-de4b-46ea-8867-834217e3246a` at 2026-12-14T22:09:24Z reopened the registered retained publisher original, rather than retrieving the pinned raw URL over the network. Its full 4,529-byte SHA-256 is `5c7a5ccd847fcc285dda039e511ba013693fe979dfc5faee47f6fb59c7add337`. The Notices passage `[984,1339)` has SHA-256 `55fcb55d4a52452475e6afe93cf8c9fd6cb28ef08a369a88fc85e9a6c3ffb736`; Noncompete and Competition `[1714,2321)` has SHA-256 `0687d1249bde50ecb2db5b8e32f3a6d9cb24a7acfeaa346341654ca47a5302ac`. This event is bound to Codex child execution `01a2759c-6349-7a02-826c-44412d5f53ea` in the receipt trace; the original event and response remain in private Codex session custody at `C:\Users\timdi\.codex\sessions\2026\12\14\rollout-2026-12-14T11-31-53-01a2759c-6349-7a02-826c-44412d5f53ea.jsonl` (event lines 1303–1304). The current publisher HTML edition page was checked separately, but no current `.txt` download is asserted.

The resulting unselected candidates are `polyform-perimeter-qualified-competition-scope-provide-competing-product-attribute-mapping@1` (`conditional`) and `polyform-perimeter-recipient-notice-obligation-carry-notice-attributions-attribute-mapping@1` (`require` with actual-line conditions). Each has an exact selected premise and publisher context dependency, six-dimension research assessment, and source-verified disposition. The notice mapping is a subset: all licensor-supplied Required Notice lines still travel under the source term, and the terms-or-URL alternative remains. A licensor may supply no attribution line for a particular work, or lines whose content is unknown here.

The focused check at `focused_check.py` uses the pinned policy manifest and SCES JSON schema; it verifies canonical records, source ranges, exact method and claim hashes, and the acquisition-to-trace relationship. This is a research check, not independent review or full release qualification. A later reviewer must independently reacquire the source, challenge both mapped semantics, reproduce consumer projection with the exact active inventory, and verify original Codex event/session receipts before selecting either claim.
