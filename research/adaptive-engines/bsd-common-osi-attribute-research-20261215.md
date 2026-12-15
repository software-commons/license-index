# OSI BSD 2-Clause and 3-Clause attribute research

Status: **provisional source research only**. The claims and mappings in this cohort have research verification but no independent review or supported disposition. They are not selected by the active 0.2.84 release.

## Research brief

- Task: find exact-edition source and binary redistribution facts for active canonical OSI BSD 2-Clause and BSD 3-Clause documentary candidates, without transferring terms from another BSD variant.
- Source commit: `ebe997dd52518401df409a6530caed53d16cefa1`; isolated branch `codex/bsd-common-gap-research-20261215`.
- Policy: SCES-1.0, commit `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`.
- Actual Codex thread: `01a27750-8219-7152-8d49-fcba5ffe1a92`. The host `CODEX_SESSION_ID` reused an earlier root thread, so the unique child thread ID is the research execution identifier.
- Predicates: `permission` term premises and `attribute-mapping` projections. Risks: normative semantics and documentary identity bridge. Discovery cutoff: 2026-12-15 UTC.
- Authority hypothesis: Open Source Initiative's own BSD 2-Clause and 3-Clause publication records. No inference from other BSD variants, SPDX text alone, or an adopted project copy.
- Intended result: narrowly scoped selected-license candidate facts only after a separate direct-source independent review. No compatibility, patent, trademark, enforceability, or project adoption finding.

## Direct source inspection

The OSI public pages were opened in web search. The governing API responses at [BSD 2-Clause](https://opensource.org/wp-json/wp/v2/license/373) and [BSD 3-Clause](https://opensource.org/wp-json/wp/v2/license/657) were directly fetched with `Invoke-WebRequest` in this execution. Original capture events are `exec_command:1063fa` at 2026-12-15T01:31:35Z and `exec_command:07446f` at 2026-12-15T01:31:48Z. Complete fresh files remain in the task workspace only, because the existing source registration asserts inspection rights but does not grant redistribution of its complete API response.

| Source | Fresh complete response | Retained 2026-11 complete response | Exact operative bounded passage |
| --- | --- | --- | --- |
| OSI BSD 2-Clause API | 4,998 bytes; SHA-256 `0972932428185a111651396e33aef28bc20d2a4f97528766944220f8cd5b6ba9` | `178d1dbf30e4bbebb8de28e9765b17d3d170f466e2c6b4e8e2d2407bdaa200c5` | bytes `[816,2088)`; SHA-256 `4f9511a56f6f3d11231cfe73d20a070eb4c801951d5c80c41fde333f7e58a117` |
| OSI BSD 3-Clause API | 5,285 bytes; SHA-256 `fb86d668744c02136d24ada4078f883490c18791694fdfde15f999de8160f32a` | `74659c27aa22c16454d05824bb71c1ad6644e61aa12fcf5975137e083f1d125f` | bytes `[893,2505)`; SHA-256 `bd8c7387499743e173b66191036716cc6aff8442612b9c648208e487e2c779c8` |

Both complete API response hashes differ from the retained source registrations. The **operative bounded passages** match the exact byte ranges and hashes cited by the selected 2-Clause and 3-Clause identity dependencies. The cause of full-response drift was not determined; the review must not attribute it to metadata alone without comparing the historical complete bytes. New exact-capture source records were added so the present acquisition receipts are truthful. The identity claim remains tied to the older registered response. Its use as context for the new term claims is an explicit, reviewable identity bridge based only on the identical operative passage.

Recomputed form-specific ranges within the fresh API response:

| Edition | Source notice condition | Binary notice condition | Additional third condition |
| --- | --- | --- | --- |
| BSD 2-Clause | `[968,1105)`, SHA `85cf5136081f4a0fcf268d471da6fa48cb0a70c488f9fa6c9dd804c64bbce00b` | `[1105,1321)`, SHA `29361d8fc855214c7f9c2196d8206cb9f134bf14eaf6de15ef84e00ad181f7b5` | None in the bounded OSI 2-Clause text |
| BSD 3-Clause | `[1080,1252)`, SHA `18f535296c428a2f9c817f5f9f323bfc41b9461ca475e44318547dc7d72878f7` | `[1252,1503)`, SHA `8df5930a1426b4836558c0831f47951c189f031b4b1741dd59c8ff4a845c630a` | `[1503,1738)`, SHA `a8386d75e9071cb6afd5ce85cc8f6f0a8ed73324c6b666c69779a2342ea19da1` |

The two OSI publication identities are active standalone candidates in the current canonical population: `6d40c30920c5434180c57b6427650087` (2-Clause) and `54669bcd564c48e2a4dbabb63ab115c5` (3-Clause). Each has selected identity and SPDX membership claims, but no selected normative term or normalized attribute fact. The source/binary grant and the corresponding numbered notice condition support form-specific conditional redistribution. The 3-Clause name-endorsement condition is retained in both 3-Clause term conditions; this research does not project a separate `promotional_name_use` fact.

## Negative knowledge and review challenges

- A published template does not establish that a particular software work adopted it. This is the largest applicability limit for both candidates.
- The source-form notice condition does not establish the binary delivery route, or vice versa.
- The 3-Clause name-endorsement condition is absent from the bounded 2-Clause publication. Its absence does not establish a general right to use names or trademarks for promotion under 2-Clause.
- Neither passage provides an express patent grant in the inspected text. Silence is not an explicit-absence claim.
- The claims do not establish commercial-use permission, compatibility with another license, legal enforceability, or compliance by any particular distributor.
- The current complete API response differs from the earlier registration. Independent review must re-fetch the exact current response, rehash its bounded passage, inspect the historical identity citation, challenge the identity bridge, and verify that fresh source and binary conditions were not conflated.

The provisional cohort contains four exact form-specific term premises and four derived attribute mappings. No disposition or publication selection is included. A different Codex execution must independently reacquire the OSI material and inspect each claim before any release may select it.
