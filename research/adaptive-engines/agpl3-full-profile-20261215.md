# GNU AGPLv3 full attribute profile: source-first research

Status: provisional research packet; no independent review, disposition, release selection, or work-specific compliance conclusion.

## Identity and acquisition

- Exact subject: FSF GNU AGPL version 3, 19 November 2007, `e-1714ff59fbf8472db36867fe95786a84`, edition `gnu-agpl-3.0`, revision `gnu-agpl-3.0-2007-11-19`, expression `AGPL-3.0-only`.
- Distinct active direct-source index identity `e-f8a1ebcea6a140c495e1031da3702588` is excluded from transfer. Equal text bytes do not merge entities.
- Governing source: https://ftp.gnu.org/pub/gnu/Licenses/agpl-3.0.txt (official FSF plaintext, 585 web-reader lines). One successful official web fetch/open, inspected through the end of the text (`turn62view0`, `turn63view0`). One shell download attempt failed at DNS (`No such host is known`); it produced no source bytes.
- Retained governing artifact: `sces/artifacts/gnu-agpl-v3/agpl-3.0.txt`, 34,523 bytes, SHA-256 `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0`. The web reader does not expose exact fetched bytes, so the retained hash is independently a repository artifact measurement, not a claim about fresh web transport bytes.
- Pinned SCES-1.0 policy commit `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`.

## Complete 33-cell matrix

| Attribute | Research classification | State | Exact basis or gap |
| --- | --- | --- | --- |
| `use_software` | existing-research-claim | — | gnu-agpl-3-0-run-unmodified-program-use-software-attribute-mapping@1 |
| `commercial_use` | provisional-supported | permit | §2 `gnu-agpl-v3-profile-commercial-use-attribute-mapping@1`; This covers running, not commercial conveyance or an independently defined product. |
| `commercial_revenue_threshold` | bounded-explicit-absence-candidate | — | No explicit revenue threshold; silence cannot prove bounded absence. |
| `commercial_redistribution` | unresolved | — | Charging for a verbatim source copy does not establish permission to redistribute software in a commercial product. |
| `competing_product_use` | unresolved | — | No competition-specific scope is defined. |
| `provide_competing_product` | unresolved | — | No competition-specific offering scope is defined. |
| `modify_software` | provisional-supported | permit | §2 `gnu-agpl-v3-profile-modify-software-attribute-mapping@1`; Conveying modified works invokes sections 4 and 5. |
| `share_modifications` | existing-research-claim | — | gnu-agpl-3-0-modified-source-conveyance-share-modifications-attribute-mapping@1 |
| `redistribute_source` | existing-research-claim | — | gnu-agpl-3-0-verbatim-source-conveyance-redistribute-source-attribute-mapping@1 |
| `redistribute_binary` | provisional-supported | conditional | §6 `gnu-agpl-v3-profile-redistribute-binary-attribute-mapping@1`; One of the five section 6 source-delivery routes must apply; User Product conditions may add duties. |
| `provide_coverage_statement` | bounded-explicit-absence-candidate | — | Section 4 notices do not identify offeror and precise covered portions as this question requires. |
| `provide_license_text_with_copies` | provisional-supported | require | §4 `gnu-agpl-v3-profile-provide-license-text-with-copies-attribute-mapping@1`; Modified source and object code inherit relevant section 4 duties via sections 5 and 6. |
| `pass_on_original_offer_notice` | bounded-explicit-absence-candidate | — | Section 4 copyright/license notices do not establish the full original-offeror and covered-portions duty. |
| `source_disclosure` | existing-research-claim | — | gnu-agpl-3-0-physical-object-code-source-option-source-disclosure-attribute-mapping@1 |
| `reciprocity_file` | provisional-supported | require | §5 `gnu-agpl-v3-profile-reciprocity-file-attribute-mapping@1`; Independent aggregate parts are excluded; actual file and combination boundaries need evidence. |
| `reciprocity_work` | existing-research-claim | — | gnu-agpl-3-0-modified-source-whole-work-license-reciprocity-work-attribute-mapping@1 |
| `preserve_copyright_notice` | provisional-supported | require | §4 `gnu-agpl-v3-profile-preserve-copyright-notice-attribute-mapping@1`; The exact notice of a particular work remains unverified. |
| `give_attribution` | unresolved | — | Section 7(b) allows additional attribution terms, but no default author-credit duty is shown. |
| `carry_notice_attributions` | provisional-supported | conditional | §7 `gnu-agpl-v3-profile-carry-notice-attributions-attribute-mapping@1`; Requires an authorized, actually applicable additional term; AGPLv3 alone does not impose general author credit. |
| `mark_changes` | provisional-supported | require | §5 `gnu-agpl-v3-profile-mark-changes-attribute-mapping@1`; Private changes without conveyance do not trigger section 5. |
| `copyright_grant` | unresolved | — | The question combines copy, modify, and distribute; no single narrow route establishes all three under one scope. |
| `patent_grant` | provisional-supported | permit | §11 `gnu-agpl-v3-profile-patent-grant-attribute-mapping@1`; Only contributor-controlled essential claims for the contributor version; further modifications may exceed the grant. |
| `trademark_use` | bounded-explicit-absence-candidate | — | Section 7(e) allows additional trademark disclaimers, but no general grant is shown. |
| `promotional_name_use` | bounded-explicit-absence-candidate | — | Section 7(d) allows an added publicity-name limit; the default rule is unresolved. |
| `hosted_service_use` | provisional-supported | conditional | §13 `gnu-agpl-v3-profile-hosted-service-use-attribute-mapping@1`; Running a service is not itself conveyance; unmodified and non-network versions differ. |
| `network_source_offer` | existing-selected-claim | — | gnu-agpl-v3-network-source-offer-normalized-attribute@1 |
| `ai_training` | unresolved | — | No training-specific treatment or bounded absence is established. |
| `warranty_disclaimer` | provisional-supported | conditional | §15 `gnu-agpl-v3-profile-warranty-disclaimer-attribute-mapping@1`; Section 7(a) may allow different terms for added material; actual adoption and applicable law matter. |
| `liability_limit` | provisional-supported | conditional | §16 `gnu-agpl-v3-profile-liability-limit-attribute-mapping@1`; Section 17 governs interpretation; section 7(a) may allow different terms for added material. |
| `termination_for_breach` | provisional-supported | conditional | §8 `gnu-agpl-v3-profile-termination-for-breach-attribute-mapping@1`; Cessation and cure can reinstate rights; downstream recipients retain their licenses. |
| `reinstatement_after_cure` | provisional-supported | conditional | §8 `gnu-agpl-v3-profile-reinstatement-after-cure-attribute-mapping@1`; The 60-day silence and first-notice 30-day cure routes have distinct conditions. |
| `governing_law` | bounded-explicit-absence-candidate | — | No express choice appears; silence is not an explicit-absence claim. |
| `special_exception` | provisional-supported | permit | §13 `gnu-agpl-v3-profile-special-exception-attribute-mapping@1`; Each part retains its license; this does not grant a general exception or other-edition compatibility. |

## Scope and evidence gates

The new records comprise 15 section-specific normative premises and 15 derived normalized attribute mappings. Each premise cites an exact byte span of the retained publisher text with its own SHA-256. The mappings retain `AGPL-3.0-only`, material, activity, and conditions. Six cells point to existing mappings: one selected network-source-offer claim and five pre-existing research claims awaiting independent review in this source commit. None is reauthored here. The remaining 12 cells have no affirmative answer. Six are bounded explicit-absence *candidates*, meaning the text can be inspected for a negative but silence currently gives no qualified negative claim.

Adverse cases for independent review: unmodified versus modified use; ordinary commercial running versus distribution in a commercial product; mere network interaction versus conveyance; section 5 aggregate; alternative section 6 source routes and User Product Installation Information; optional section 7 added terms; incorporated GPLv3 source and part-specific licensing in section 13; actual work notice and later-version election; composite copyright grant question.

The targeted pinned SCES contract check passed 60 new claim/dependency records. It also verified all 33 vocabulary IDs and allowed states and recomputed every governing-source span digest. This is a structural research check, not the historical 2,194-claim release replay or an independent review. The exact deterministic artifact builder took 133.5 ms wall and 125.0 ms process CPU on its measured run; the targeted contract check took 2.3356 s wall at the tool boundary. End-to-end human/model research CPU is not observable from this execution. Throughput: 33 classified cells, 15 new premise/mapping pairs, one successful official web fetch, and one failed shell fetch in one consolidated packet.

A prospective in-memory consumer projection of all 21 mapped cells passed: the exact FSF canonical candidate received 21 scoped facts, including the 15 new mappings, and the distinct direct-source candidate received zero. The result is retained as `sces/artifacts/agpl3-full-profile-20261215/projection.json`. This simulated a selected input set solely to test projection behavior; it is not a selected release or a production qualification.

## Research verification successor

All 30 new claims now have claim-specific SCES research verification records in execution `01a2778d-cd7e-7683-be96-eeba1ae6f7da` (Codex Desktop 0.178.0-alpha.5, `gpt-6-sol`), from 2026-12-15T02:35:11Z through 02:52:44Z. Each record binds the exact claim bytes, its own dependency assessment, and the shared SHA-256-bound receipt trace `sces/artifacts/agpl3-full-profile-20261215/01a2778d-cd7e-7683-be96-eeba1ae6f7da-source-receipts.jsonl`. The trace digest is `c99b5006e95de6261e5ae091e22b9ab7185ff524bc6d86ccf535e19db4a58f1a`. The receipt names the actual web inspection call and separate retained-artifact hash call from the recoverable session log; `acquisition-context.json` records both event times.

The receipt SHA-256 identifies the retained source artifact measured in the original research execution. The web reader did not expose raw HTTP transport bytes, so byte equality of a fresh network response is unverified. The failed shell DNS fetch produced no capture. A targeted pinned SCES contract/digest check passed all 30 research verifications and their claim hashes, dependency ownership, receipt equality, trace digest, and chronology. Independent review must assess whether this combined inspection route is admissible before any selection.

## Open gates

A fresh Codex execution must reacquire the official text, challenge the scoped interpretations and combined acquisition route, recompute citations and mappings, and record authentic independent acquisition receipts and review. Do not select the new records or treat the matrix as a product-qualified profile before those gates and the governed release qualification pass.
