# AGPLv3 absence citation correction: independent check

This local review concerns commit `d3f100999630cf9b9af1cbe7e201f5b602273502` and only the two unpublished revision-1 publisher-source dependencies for commercial revenue threshold and governing-law express absence. It is not a new rights determination, disposition, selection, or release qualification.

## Authority and byte check

- SCES-1.0 policy Git revision: `ab26f278422772f2d9e5d4dd016407d14372a710`; pinned bundle digest: `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`. The local policy bundle returned this digest. Its `tools/sces/validate.py` and `evidence/v1/contracts.schema.json` blobs match the pinned revision (`01a2d6877ebda7e9874fa428932f6e5b1fff244e` and `0d0461114852fced7b77057791aa94cb960a676c`).
- Registered source: `gnu-agpl-v3-publisher-terms--1`, FSF plaintext at <https://ftp.gnu.org/pub/gnu/Licenses/agpl-3.0.txt>. I reopened that official source in this execution on 2026-12-15. Its web rendering identifies the 19 November 2007 edition and displays 585 lines. This web inspection does not independently prove the remote byte digest.
- Retained artifact: `sces/artifacts/gnu-agpl-v3/agpl-3.0.txt`, 34,523 bytes; independently calculated SHA-256 `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0`. Thus the digest of `[0,34523)` equals the source artifact and both new citation digests.

## Dependency and chronology check

Both corrected dependency files retain the same revision-1 claim and source references, relation, locator, and conditional modality. Each now has `citation.start: 0`, `citation.end: 34523`, and the exact retained-byte SHA-256. The correction commit changes no claim, source, verification, or disposition record. The research execution completed at `2026-12-15T03:25:23Z`; the separate independent-review execution started at `03:30:17Z` and completed at `03:34:40Z`; both dispositions were recorded at `03:34:40Z`. The preexisting review acquisition receipt names the same publisher source and retained digest. This correction adds the machine-checkable citation span to those existing bindings; it does not create a new verification result.

The narrow negative readings remain supported by inspection of the exact edition: the preamble and sections 4, 6, and 10 discuss charges or commercial conduct without a recipient-revenue threshold; section 17 refers to local law for the warranty/liability provisions without naming a governing jurisdiction. Section 7 and the application guidance leave work-specific additions and adoption outside this finding. Neither absence claim decides a particular user's rights, duties, enforceability, or applicable law. These are bounds on the existing claims, not new claims.

## Targeted validation

I invoked the pinned `Registry` constructor, which calls `validate_records`, against this isolated checkout with repository `software-commons/license-index` and current UTC time. The policy bundle check completed and printed `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`. The record scan did not return within approximately four minutes, and I interrupted it. Therefore `Registry.validate_records` **did not reach completion** in this review, and there is **no next exact validator failure** from this bounded run. No publication or full history validation was attempted. The release candidate writer must provide the definitive record-validation gate.
