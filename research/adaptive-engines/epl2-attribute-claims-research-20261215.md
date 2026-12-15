# EPL 2.0 five-attribute claim research

Status: provisional source-verified research only. There is no independent review, disposition, selected claim, or 0.2.85 publication in this branch. The earlier [source-first note](epl2-gap-source-research-20261215.md) records discovery and rejected broader inferences.

## Execution and source

- Actual Codex research thread: `01a2774d-7f85-7113-b917-80b90014533e`, started 2026-12-15 01:24:57 UTC from the retained session metadata. The inherited `CODEX_SESSION_ID` belongs to another run and was not used.
- Exact controlling source: Eclipse Foundation, [EPL 2.0 English plaintext](https://www.eclipse.org/org/documents/epl-2.0/EPL-2.0.txt), registered `epl-20-publisher-terms@1`. Fresh acquisition call `call_57a6a7f595d041c38eebc3b7f9c5c0cb` completed at 01:26:55 UTC, 14,198 bytes SHA-256 `0becf16567beb77fa252b7664631dd177c8f9a1889e48995b45379c7130e5303`, exactly matching the retained artifact. Safe receipt: `sces/artifacts/epl2-attribute-research-20261215/source-receipts.jsonl`.
- Active subject only: `e-ed95cce572984c37890bb865b3293f2c`, Eclipse authority, edition/revision `epl-20`. The separate EPL 1.0 instrument is not a member of these claims. The method artifact is `sces/artifacts/epl2-attribute-research-20261215/method.json`.
- Pinned SCES-1.0 bundle: `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce` at `ab26f278422772f2d9e5d4dd016407d14372a710`.

## Claim pairs and exact primary citations

All IDs below are revision 1. Each normative term has a source dependency, a research verification, and a separate derived mapping with a premise dependency and research verification. The binding value uses `software-commons/attribute-binding-v1`; the mapped state retains exact activity, material, edition, and conditions.

| Normative term ID (prefix `epl-20-`) | UTF-8 source range and SHA-256 | Proposed mapping and state |
| --- | --- | --- |
| `section-2-a-contribution-copyright-grant` | `[2683,3015)` `67ce51e36e0ab39e9daf620999204fc5b27161e99f026c56f2dd9ae10ac44fb7` | `copyright_grant=conditional` for each Contributor's own Contribution and such Derivative Works, subject to the Agreement. |
| `section-2-b-contribution-patent-grant` | `[3015,3723)` `7c5913b16bf2905e3bb2ed075276d192dcff6faff16d9ec76c1cc7453c74d7e4` | `patent_grant=conditional` for Licensed Patents, contribution/combination limits, and section 7 termination trigger. |
| `section-3-1-a-program-source-availability` | `[5066,5501)` `56c4b46255ba8bc33c2e39155b4d5be7297078f77f84d0821339031c8a77ebd7` | `source_disclosure=require` only on Contributor distribution of the Program, with section 3.2 and 3.1(b) kept separate. |
| `section-3-2-b-source-agreement-copy` | `[6842,6923)` `ab810f0519c69aed2cf11dec69d296340f99cf1371b8449816c7acb9183b9dfd` | `provide_license_text_with_copies=require` on Source Code distribution, including the bounded Secondary License route. |
| `section-3-3-distributed-program-notices` | `[6923,7232)` `24bd4d68438adb718a359b6e6fa9d9225e1f8ba8e76884e69d15a5f71070c83d` | `preserve_copyright_notice=require` for existing notices in a distributed Program copy; other notice types remain separately described. |

Additional exact context dependencies prevent the claims from resting on an uncited definition or adjacent section: Licensed Patents `[968,1147)` SHA `e2abee987ace400f8b66145e97777e183e20f76139fa330c8f3f9bfdad3cc21c`; section 7 patent-litigation trigger `[11071,11444)` SHA `ab4ad273626e7e002df0bf3c57f4c6aebbf983dcff758061a99d22a082d8f179`; Distribute definition `[2153,2275)` SHA `ca14d87523c755fce3864f04d5d7ae8fb07d7c427b2544cb1e0b4e47534f0238`; section 3.1(b) different-license conditions `[5501,6400)` SHA `599c82af95fb5d06a79c5058a2c6af3a6748b19b2be91e50925ac0797c48f9d4`; section 3.2(a) source/Secondary License alternatives `[6400,6842)` SHA `c7b34ee093d96fc9f2841a944c7d08c765b28ecded962660d9f290b72d525298`.

## Boundaries and next gate

- The section 2 grants concern each Contributor's specified rights, not a verified work election, third-party patent clearance, or unconditional commercial permission.
- The section 3.1 duty requires copy distribution under the source's definition. Mere hosted interaction does not establish the trigger. A different distribution license has additional section 3.1(b) conditions.
- Section 3.2(a)'s Secondary License option requires the separate-file combination and initial-contributor Exhibit A notice. It does not erase the section 3.2(b) Agreement-copy duty or imply a blanket dual-license election.
- Sections 5 and 6 contain warranty and liability provisions, but this cohort does not project them. Their exceptions and applicability require a separate claim-level assessment. Section 4 commercial indemnity, section 7 cure and patent termination, and any work-specific legal result are likewise not broadly mapped.
- A separate independent Codex execution must reacquire the exact Eclipse plaintext, recompute all cited spans, inspect each claim and dependency, challenge definitions, Secondary License alternatives, object/source distribution, hosted interaction, patent combinations and litigation, and material contrary interpretations. Only independently supported dispositions and a later pinned release may select these records.

## Executed checks and limits

- The pinned SCES contract schema passed for all new record shapes. A 40-file fixture containing exactly the 10 claims, 15 dependencies, 10 research verifications, adoption pin, registered source, and digest-bound artifacts passed the pinned `Registry` constructor's record validation (`PINNED REGISTRY TARGETED PASS 10 15 10`). This exercised the exact source-span hashes, reference graph, run identity, acquisition receipts, assessments, and record schemas.
- An explicitly **unqualified** in-memory consumer projection against the actual 0.2.84 catalog kept 542 candidates and produced only five scoped EPL 2.0 facts: conditional `copyright_grant` and `patent_grant`, and required `source_disclosure`, `provide_license_text_with_copies`, and `preserve_copyright_notice`. This is a software preflight, not evidence qualification.
- The full-repository `Registry` scan was attempted twice. The first was interrupted after the context-citation gap was found; the second was terminated by the host after about nine minutes with exit `-1` and no policy error text. The targeted pinned fixture is the completed structural result. A later integrated release still requires full pinned validation and independent review before selecting any claim.
