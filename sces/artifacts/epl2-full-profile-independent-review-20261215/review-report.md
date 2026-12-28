# EPL 2.0 independent full-profile review

Review execution `01a277ac-7870-7c71-9cf8-0ff31f467b0c` (Codex Desktop 0.178.0-alpha.5 / GPT-6), independent of research execution `01a277a1-7ba0-78b3-9bbd-b1f0212f3cf5`. Research commit `c87eb7f57ddfb66a5c088976d3f6bcde800b3d55` was committed 2026-12-15 03:08:15 UTC; the review execution UUID begins 03:08:41 UTC. Integration base `ba392c15c90e16dab10b5703076ad210a62e46ef`. Research file and source receipt assert acquisition at 02:59:11 UTC, before that commit. The committed run trace confirms the asserted IDs and chronology at the metadata level; underlying private harness invocation history was unavailable to this reviewer, so that custody claim needs separate approver inspection before release.

The reviewer reopened the official Eclipse EPL-2.0 plaintext in the web reader (`turn72view0`) and fetched the complete publisher file through `Invoke-WebRequest` (`exec-1ab39a`) at 2026-12-15 03:10:18 UTC. The fresh file is 14,198 bytes, SHA-256 `0becf16567beb77fa252b7664631dd177c8f9a1889e48995b45379c7130e5303`, matching the registered edition and research capture. All new source-dependency byte spans and digests reproduced. Exact claim byte hashes and all 14 dependency inventories were independently recomputed in the reproduction artifact. Source is [Eclipse EPL-2.0 official plaintext](https://www.eclipse.org/org/documents/epl-2.0/EPL-2.0.txt).

The pinned SCES-1.0 policy is `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`. The Evidence Standard, Codex Research Protocol, task brief, and contracts were inspected through the retained pinned custody copy; adoption manifest and CI caller retain the same pin. Each of the 28 new verification and disposition records passed the pinned JSON contract schema. The broad historical preflight was stopped because it scanned unrelated registry history; no historical replay or release qualification is claimed.

## New record decisions

Five new terms are supported: §3.2(a) source licensing alternatives, §4 commercial distribution obligations, §5 no warranty, §6 liability disclaimer, and §7 material breach with pre-termination cure. Five new mappings are supported within their recorded conditions: `modify_software`, `carry_notice_attributions`, `warranty_disclaimer`, `liability_limit`, and `termination_for_breach`. Section 5/6 `require` states answer whether the draft includes those clauses; the express-term and applicable-law carveouts remain in their structured conditions, and no jurisdictional enforceability is inferred.

Four mappings fail on their current immutable revisions. `commercial_redistribution` cites §4 indemnity as its only premise, although §2(a) supplies the grant. `redistribute_source`, `redistribute_binary`, and `share_modifications` cite only §2(a), while their stated conditions add the material §3 source, binary, and distribution routes without exact premise edges. The grant supports distribution generally, but does not by itself support the mapped conditional state as constructed. A successor with composite grant and condition premises requires fresh research and independent review.

The targeted challenge tested §1 Contribution/Modified Works and copy-transfer definitions; §2(a) versus bounded patent rights in §2(b); §3.1 and §3.2 source and other-form distribution including Secondary License prerequisites and Exhibit A; §3.3 notice preservation; §4 commercial indemnity and IP exclusion; §§5–6 express and statutory carveouts; §7 patent-litigation termination, material cure, and silence on post-termination reinstatement. Hosted interaction, AI training, file and whole-work reciprocity, general use, special exceptions, and governing jurisdiction were not inferred from silence or contextual wording.

## All 33 exact questionnaire cells

| Attribute | Reviewed outcome | Exact question |
| --- | --- | --- |
| `use_software` | unresolved — unselected | Should recipients be allowed to run and use the software? |
| `commercial_use` | unresolved — unselected | Should recipients be allowed to use the software for commercial purposes? |
| `commercial_revenue_threshold` | bounded absence candidate — unselected | Should commercial permission depend on a recipient's revenue? |
| `commercial_redistribution` | review failed — missing material premise | Should recipients be allowed to redistribute the software in a commercial product? |
| `competing_product_use` | bounded absence candidate — unselected | Should recipients be allowed to use the software in a product that competes with yours? |
| `provide_competing_product` | bounded absence candidate — unselected | Should recipients be allowed to offer a product that competes with the covered software? |
| `modify_software` | new independent review — supported, bounded | Should recipients be allowed to change the software? |
| `share_modifications` | review failed — missing material premise | Should recipients be allowed to share their changed versions? |
| `redistribute_source` | review failed — missing material premise | Should recipients be allowed to share source code? |
| `redistribute_binary` | review failed — missing material premise | Should recipients be allowed to share compiled software? |
| `provide_coverage_statement` | bounded absence candidate — unselected | When offering software under this draft, should the offeror give recipients a readable statement naming the offeror and precisely identifying the covered portions? |
| `provide_license_text_with_copies` | prior independent review — bounded | When people share a copy, should they provide the complete license text with it? |
| `pass_on_original_offer_notice` | bounded absence candidate — unselected | When people share a copy, should they pass on the original notice identifying the licensor, the copyright holder if different, and which software or portions the license covers? |
| `source_disclosure` | prior independent review — bounded | When recipients share compiled software, should they have to make source code available? |
| `reciprocity_file` | unresolved — unselected | When changed files are shared, should those files remain under the same license? |
| `reciprocity_work` | unresolved — unselected | When a combined program is shared, should the whole combined program use the same license? |
| `preserve_copyright_notice` | prior independent review — bounded | Should people keep existing copyright notices when they share the software? |
| `give_attribution` | bounded absence candidate — unselected | Should people credit the original authors when they share the software? |
| `carry_notice_attributions` | new independent review — supported, bounded | Should distributors pass on applicable attribution notices supplied with the software? |
| `mark_changes` | bounded absence candidate — unselected | Should people identify the changes they made when sharing a modified version? |
| `copyright_grant` | prior independent review — bounded | Should the license expressly grant rights to copy, modify, and distribute the software? |
| `patent_grant` | prior independent review — bounded | Should contributors expressly grant patent rights needed to use their contributions? |
| `trademark_use` | bounded absence candidate — unselected | Should the license expressly allow use of names or trademarks to promote a derived product? |
| `promotional_name_use` | bounded absence candidate — unselected | Should recipients be allowed to use authors' or copyright holders' names to promote the software? |
| `hosted_service_use` | unresolved — unselected | Should recipients be allowed to run the software as a service for others? |
| `network_source_offer` | bounded absence candidate — unselected | Should operators offer source code to people who use a hosted version over a network? |
| `ai_training` | unresolved — unselected | Should recipients be allowed to use the software or its contents to train AI models? |
| `warranty_disclaimer` | new independent review — supported, bounded | Should the draft expressly say the software comes without warranties? |
| `liability_limit` | new independent review — supported, bounded | Should the draft expressly limit the licensor's liability for losses? |
| `termination_for_breach` | new independent review — supported, bounded | Should license rights end when a recipient breaks the terms? |
| `reinstatement_after_cure` | unresolved — unselected | Should rights return after the recipient fixes a violation? |
| `governing_law` | bounded absence candidate — unselected | Should the draft name a jurisdiction whose law governs disputes? |
| `special_exception` | unresolved — unselected | Should the draft add a specific exception to one of its restrictions? |

## Prospective in-memory consumer projection

Applying only reviewed supported mappings to this exact EPL-2.0 edition would yield 10 bounded facts: `carry_notice_attributions`, `copyright_grant`, `liability_limit`, `modify_software`, `patent_grant`, `preserve_copyright_notice`, `provide_license_text_with_copies`, `source_disclosure`, `termination_for_breach`, `warranty_disclaimer`. The five prior reviewed facts retain their original scope and were not re-reviewed here. Four research-only mappings fail review. Eleven bounded absence candidates and eight unresolved cells stay unselected. This projection is synthetic, not an executed publication selection or release. It makes no assertion about a particular work's adoption, license compatibility, legal enforceability, or license-text rights.

One complete web-reader opening and one successful complete shell fetch were made in this review. Research reports one successful shell fetch, one web-reader opening, and one failed sandbox DNS attempt. Review wall time is measured from execution UUID to final record creation; aggregate CPU time is unavailable from the harness. No release, push, or downstream adoption occurred.
