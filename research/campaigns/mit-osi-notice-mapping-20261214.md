# MIT OSI notice mapping research brief

Status: research only; no independent review or publication selection.

| Field | Scope |
| --- | --- |
| Task ID | `mit-osi-preserve-notice-mapping-20261214` |
| Repository and dataset | `software-commons/license-index`, active source commit `f1005adc6c593f7a977cc34a178b3490fc4a0e65` and release `adaptive-qualification-0-2-80` |
| Policy | SCES-1.0 at `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`; SCIRS-1.0 at `f23ffb93c5ad8d6b96d8652186ba20befee3bca8` |
| Candidates | OSI MIT reference entity `e-06d8684d0aea42dc8c2e8cb2a5596a91`; a new derived `attribute-mapping` for `preserve_copyright_notice` from selected `mit-osi-covered-work-redistribution-notice@2`, and a successor `use_software` mapping revision from selected `mit-osi-reference-grant-scope@2` |
| Exact scopes | `osi-mit-reference-form`; software and associated documentation covered by the grant; the notice mapping is limited to redistributing a covered copy or substantial portion, and the use mapping to exercising the reference-form permissions; canonical entity revision `osi-record-395-2026-11-24T10:18:15Z` |
| Cutoff and authority | 2026-12-14; OSI record 395 governing reference form at `https://opensource.org/wp-json/wp/v2/license/395` |
| Method | Reopen the OSI API through `tools.capture_source`; retain full response privately and a digest-bound observation; extract the operative notice and grant clauses, inspect both selected premises and the exact entity identity, and bind premise and source dependencies. The use mapping successor corrects the missing canonical `scope.revision` in existing selected mapping `@2` without changing its value or conditions. |
| Exclusions | No conclusion that a particular work is under this form, that every excerpt is substantial, that retaining copyright alone satisfies all conditions, or that a separate license-text redistribution right exists. No patent, trademark, compatibility, or legal-enforceability conclusion. |
| Challenges | Verify that the copyright and permission notices travel together; avoid broadening the redistribution trigger; distinguish the OSI reference form from applied work grants and its current API metadata from the premise's prior source capture. |
| Outputs | Two candidate claim records, exact premise and publisher-context dependencies, derivation method, native capture trace, research verifications, and provisional dispositions. Separate fresh-context independent review remains required. |
| Revalidation | OSI text or metadata change, selected premise or canonical identity change, attribute vocabulary or consumer projection change. |

The initial OSI retrievals at 19:52:54Z and 19:54:38Z were exploratory source checks before this written brief. Their observations remain in private custody. The claim-level research acquisition must occur after this brief, and the record will not imply that the brief preceded those exploratory checks.

The use-mapping correction was added to the brief after the 19:56:14Z notice-specific acquisition. A separate grant-specific research acquisition follows this amendment; neither research record will claim the earlier receipt was made under the later scope.

## Research outcome

The discovery question was bounded to the selected OSI MIT reference-form premises and the same publisher's current record 395. No alternate MIT instrument or applied-work grant was used. The cutoff was 2026-12-14. A broader contradiction survey and the consumer's independent semantics check remain for the later reviewer.

The formal native acquisitions occurred at 19:56:14Z and 19:57:39Z in Codex execution `01a27192-8184-7093-a2d0-b73a36022e5a`. Both returned the complete 4,456-byte OSI JSON response with SHA-256 `b67e5882b04bbc343a9a2ec2fd9b8d04731086d9f63243ce130e238b1a1d03c2`, matching registered source `mit-osi-reference-record-395-terms@3`. The grant passage is bytes `[620,1065)` with SHA-256 `ff20a6f6f4b2b5623e4b459139648327641ae96681e0b74614393026728b2185`; the notice clause is bytes `[1075,1201)` with SHA-256 `70760316a66259dc346c891a2b9645566853bbdd1020a703d49b7e9ac47f98d5`. Full response bytes and observations are retained in private local custody. The safe trace in `sces/artifacts/attribute-mapping-mit-notice-20261214/source-receipts.jsonl` links the actual tool call IDs and observation hashes.

The notice mapping maps only the selected `mit-osi-covered-work-redistribution-notice@2` duty to `preserve_copyright_notice=require`, limited to redistribution of a covered copy or substantial portion and with the permission-notice duty retained as a limitation. The use successor `@3` copies `@2`'s structured value and conditions byte-for-byte and adds the canonical `scope.revision` required to bind the OSI entity; `@2` remains selected in 0.2.80. The selected premises cite the older OSI response, whereas source `@3` has changed metadata and matching operative terms. No premise or source record was changed.

Both candidates have research-only source-verified dispositions. An in-memory, unqualified projection replacing use mapping `@2` with `@3` and adding the notice mapping produced `use_software=permit` and `preserve_copyright_notice=require` for this MIT entity. That test did not modify selection or release files. Independent review, exact replacement selection, pinned qualification, and a checked consumer projection remain necessary.
