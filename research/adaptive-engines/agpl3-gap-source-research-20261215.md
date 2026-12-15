# GNU AGPLv3 attribute gap: source-first research, 2026-12-15

Status: research lead, not a selected claim or independent SCES verification. This note does not qualify a publication or assert work-specific compliance.

## Task and scope

- Task: inspect missing normalized selection facts for the two active GNU AGPLv3-named candidates in the local 0.2.84 release.
- Source commit: `ebe997dd52518401df409a6530caed53d16cefa1` in the isolated research worktree.
- Policy: SCES-1.0 commit `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`.
- Research execution: actual Codex thread `01a27746-b4f9-7d91-a6ae-3a4325df6c7c`.
- Governing source: Free Software Foundation, *GNU Affero General Public License*, version 3, 19 November 2007, `https://ftp.gnu.org/pub/gnu/Licenses/agpl-3.0.txt`.
- Direct inspection: official URL opened with the web tool and freshly downloaded with `Invoke-WebRequest` at 2026-12-15T01:21:30Z, tool chunk `36f104`. Fresh file is 34,523 bytes, SHA-256 `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0`, matching registered source `gnu-agpl-v3-publisher-terms@1` and retained artifact `sces/artifacts/gnu-agpl-v3/agpl-3.0.txt`. The fresh copy is kept only in the task workspace, outside this commit.

## Distinct candidate identities

| Active entity | Indexed identity | Selected normalized facts | Research treatment |
| --- | --- | --- | --- |
| `1714ff59fbf8472db36867fe95786a84` | FSF `gnu-agpl-3.0`, revision `gnu-agpl-3.0-2007-11-19` | `network_source_offer` conditional, exact AGPL-3.0-only expression | Appropriate subject for new FSF-edition term and mapping research. |
| `f8a1ebcea6a140c495e1031da3702588` | `exact-source-representation`, `direct-source-agpl-3-0-0d96a4ff68ad`, redirected source-cohort lifecycle | None | Preserve as distinct. Equal document bytes alone do not qualify an instrument-identity merge or transfer the FSF edition's terms to this index identity. |

The selected `gnu-agpl-v3-network-source-offer-normalized-attribute@1` already captures Section 13's conditional remote-user source offer. The unselected `gnu-agpl-v3-section-13-remote-source-offer-network-source-offer-attribute-mapping@1` has no research verification or disposition, and selecting it as written would duplicate the existing question fact. It is not the next coverage target.

## Exact source spans and bounded leads

Offsets are UTF-8 byte ranges `[start,end)` in the complete fresh FSF plaintext. Recomputed digests match the retained bytes. These spans are research inputs, not new claim bindings.

| Section | Range | SHA-256 | Potential exact-edition questionnaire projection | Boundary to retain |
| --- | ---: | --- | --- | --- |
| 2 Basic Permissions | `[6957,8308)` | `3a4f4b37054b9e60ac35e2d4f6b3df71eb183f23c4138e4359e81e64673826b6` | `use_software=permit` only for running the unmodified Program while the license is in force. | The sentence does not establish an unconditional permission for every modified work, act, or version election. |
| 4 Verbatim Copies | `[9096,9717)` | `8da7b3b7b7732acefa905469f05d9939499cc926b89021cfcc96b516afc8fb5c` | `redistribute_source=conditional` for conveying the Program's source verbatim, with copyright, license, warranty, and copy-delivery duties. | Does not cover modified source, object code, or mere network interaction. |
| 5 Modified Source | `[9717,11593)` | `bde016e66aa44e1da903a06814e982ee0bc1e2fdd155885133f20cc30465fdd3` | `share_modifications=conditional`; a distinct `reciprocity_work=require` could express Section 5(c) for the whole modified work when conveyed. | Preserve Section 4 prerequisites, 5(a)-(d), separately obtained permissions, and the aggregate boundary. |
| 6 Non-Source Forms | `[11593,17060)` | `c96d64e94de8d1d3ebfe1880cdc17168b2f9bc818229e74873bf44c3d2ff4dd2` | A route-specific `source_disclosure=require` may be derived for Section 6(a) physical-product accompaniment. | Sections 6(b)-(e) are alternative delivery mechanisms; Section 6(a) cannot represent every object-code conveyance. |
| 13 Remote Interaction | `[28224,29402)` | `834a6e80febc77968e0edb867ae0cdcb96d45b96e48be9e7d5c7898ecbde2430` | Already selected as `network_source_offer=conditional` for modified network-interacting versions. | Not triggered by mere unmodified use; incorporated GPLv3 source has a separate combined-work boundary. |

## Proposed next research and review

1. Construct new exact FSF-edition term premises for the narrow Section 2, 4, 5, and Section 6(a) routes. Do not reuse the GPLv3 claim subject or infer identity merely because Section 4 wording shares its byte digest.
2. Derive separate attribute-mapping claims from those premises using `software-commons/attribute-binding-v1`; bind exact edition, activity, material, expression or authorized version choice, conditions, and source provenance. Keep `use_software`, `redistribute_source`, `share_modifications`, `reciprocity_work`, and route-specific `source_disclosure` distinct.
3. A separate Codex review must reacquire the FSF text, recompute each cited span and mapping, challenge Section 0 non-conveyance, unmodified versus modified versions, Sections 6(b)-(e), the Section 5 aggregate, Section 13 combination, and work-specific version election. Only then can a new disposition and selected release be considered.
4. Investigate the `exact-source-representation` candidate's redirected lifecycle and relation to the FSF edition independently before transferring any facts or excluding it from the canonical candidate population.

No SCES claim, dependency, verification, disposition, or publication was added by this note. The current evidence is adequate to define narrow research targets but not to bypass separate claim-level construction and independent review.
