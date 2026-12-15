# GNU GPL version 3: complete attribute research assessment

Status: provisional research, **not** a selected profile, new SCES claim, legal-equivalence finding, or qualification release. This assesses every one of the 33 shared questions together. `selected` below means the fact is already in local release 0.2.85; `candidate` means the cited source route warrants exact-scope claim research and independent review; `unresolved` supplies no Choose answer.

## Source and boundary

- Subject: active canonical GPL version 3 entity `e-f6c5ffa485db43d9ad2d2898bf30b86f`, exact FSF 29 June 2007 documentary edition, `GPL-3.0-only` expression. A particular program's notice, an `or-later` election, added section 7 terms, other software, actual compliance, and law-dependent effect are outside this assessment.
- Pinned policy: SCES-1.0 commit `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`. The publisher source record is `gnu-gpl-3-0-fsf-publisher-reference@3`.
- In this execution the [complete FSF plaintext](https://ftp.gnu.org/pub/gnu/Licenses/gpl-3.0.txt) was opened through the web reader at `turn110view0`, with followups `turn111view0`–`turn112view1`, on 2026-12-15 around 08:29–08:30 UTC. This is a controlled direct inspection, not a new raw-byte acquisition. The retained local source `sces/artifacts/gnu-agpl-v3/gpl-3.0-counterpart.txt` is 35,149 bytes and its SHA-256 was recomputed as `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`; this matches the registered source's captured digest. No claim of byte equality between today's web rendering and that retained file is made. The source's opening notice permits verbatim copies of the license document and forbids changing it; this packet only identifies section routes and does not reproduce the document.
- The source was read as governing license text, with §0 definitions controlling `propagate` and `convey`. Network interaction without copy transfer is not `convey`; §§4–6 apply different duties to different conveyance routes. The preamble and end-of-document application instructions are context, not substitutes for operative terms.

## All 33 cells

| Attribute | Assessment | Source route and limit |
| --- | --- | --- |
| `use_software` | selected `permit` | §2, unmodified Program; `gnu-gpl-3-0-run-unmodified-program@1`. |
| `commercial_use` | candidate `permit` | §2 permits running the unmodified Program without a field-of-use limit; only running under the exact work notice, not commercial conveyance or third-party contents. |
| `commercial_revenue_threshold` | unresolved | §4 allows charging for a conveyed copy, but does not set a recipient revenue threshold; silence is not a practical permission finding. |
| `commercial_redistribution` | unresolved | §§4 and 6 allow charging for particular conveyance routes; a software product may contain other works and obligations, so the whole question is not established. |
| `competing_product_use` | unresolved | §2's running permission lacks a competition category; product and other-work scope remain unknown. |
| `provide_competing_product` | unresolved | §§4–6 govern particular conveyance routes; a competing product's composition is unverified. |
| `modify_software` | candidate `permit` | §2 permits making and running private modifications while the license remains in force; conveying them changes the conditions. |
| `share_modifications` | selected `conditional` | §5 modified-source conveyance; `gnu-gpl-3-0-modified-source-conveyance@1`. |
| `redistribute_source` | selected `conditional` | §4 verbatim source conveyance; `gnu-gpl-3-0-verbatim-source-conveyance@1`. |
| `redistribute_binary` | candidate `conditional` | §6 permits object-code conveyance only with Corresponding Source through an applicable route; User Product Installation Information may also apply. |
| `provide_coverage_statement` | unresolved | §4 notices do not identify an exact original offeror and the complete covered-file portion required by the shared question. |
| `provide_license_text_with_copies` | selected `conditional` | §4 source-copy route; `gnu-gpl-3-0-verbatim-source-license-copy-obligation-provide-license-text-with-copies-normalized-attribute@1`. |
| `pass_on_original_offer_notice` | unresolved | §4 notice retention overlaps part of this question but does not establish its full original-offer-and-coverage scope. |
| `source_disclosure` | selected `require` | §6(a) physical object-code route; `gnu-gpl-3-0-physical-object-code-source-option@1`. Other §6 routes remain separate. |
| `reciprocity_file` | candidate `require` | §5(c) whole covered work includes its modified covered files when that conveyance route applies; separate independent aggregate parts remain outside it. |
| `reciprocity_work` | selected `require` | §5(c) modified-source whole-work route; `gnu-gpl-3-0-modified-source-whole-work-license@1`. |
| `preserve_copyright_notice` | candidate `require` | §4 requires appropriate copyright notice on verbatim source copies; §§5–6 inherit applicable §4 terms. Actual work notices are unverified. |
| `give_attribution` | unresolved | §7(b) permits an added author-attribution term for authorized added material; no general author-credit duty follows for the base text. |
| `carry_notice_attributions` | candidate `conditional` | §7(b) may require preservation of specified author attributions only where an authorized additional term actually applies. |
| `mark_changes` | candidate `require` | §5(a) requires prominent modification notice and date for conveyed modified source; private changes do not trigger it. |
| `copyright_grant` | unresolved | The shared question combines copying, modification, and distribution. §§0, 2, 4–6, and 10 use distinct routes; no single unconditioned answer follows. |
| `patent_grant` | selected `conditional` | §11 contributor-essential-claims scope; `gnu-gpl-3-0-contributor-patent-normalized-attribute@1`. |
| `trademark_use` | unresolved | §7(e) permits an added disclaimer of trademark rights; neither a general trademark grant nor a prohibition follows. |
| `promotional_name_use` | unresolved | §7(d) permits an added publicity-name limit for authorized material; no default general name right follows. |
| `hosted_service_use` | candidate `conditional` | §0 distinguishes network interaction from conveyance and §2 covers running; a particular hosted deployment, modifications, and combined AGPL work need separate facts. |
| `network_source_offer` | unresolved | GPLv3 §13 applies AGPLv3's network obligation to a qualifying combined work; the GPLv3 part alone does not establish a general remote-source offer. |
| `ai_training` | unresolved | The text does not expressly address model training; software and separately protected contents are combined in the shared question. |
| `warranty_disclaimer` | candidate `conditional` | §15 disclaims warranty subject to applicable law and different written terms; §7(a) allows differing terms for authorized added material. |
| `liability_limit` | candidate `conditional` | §§16–17 limit liability subject to applicable law, written agreement, and interpretation; §7(a) allows differing terms for authorized added material. |
| `termination_for_breach` | candidate `conditional` | §8 terminates rights for attempted propagation or modification outside the license; cessation, cure, and downstream licenses qualify the effect. |
| `reinstatement_after_cure` | candidate `conditional` | §8 distinguishes provisional reinstatement, 60-day silence, and first-notice 30-day cure; each needs its own condition. |
| `governing_law` | unresolved | §§15–17 refer to applicable law and local effect but do not select a governing jurisdiction. |
| `special_exception` | candidate `conditional` | §13 permits a GPLv3/AGPLv3 combined work with each part under its own terms; §7 separately governs added permissions. No general cross-license compatibility follows. |

## Disposition and next gate

The matrix has **7 already selected cells, 13 candidate routes, and 13 unresolved cells**. It is a whole-profile research unit, but **not a complete decision-grade profile**. Exact candidate claims need scope-specific text spans and fresh research verification; the frozen exact packet must then receive a separate independent execution that reopens the publisher source and challenges §6 alternatives, §7 added terms, §13 combination, and the broad shared questions. Do not select the unresolved cells or run a new release writer for this matrix. A release is justified only when the resulting cohort closes a decision-grade profile or a production clause obligation with its interactions. This packet does not establish adoption by a particular program, compatibility outside §13, enforceability, or text-reuse permission for custom composition.
