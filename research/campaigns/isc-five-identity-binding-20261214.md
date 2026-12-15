# ISC normalized claim revision binding research brief

Status: research only; no independent review, selection, or publication change.

| Field | Scope |
| --- | --- |
| Task ID and decision | `isc-five-identity-binding-20261214`; assess whether five selected ISC normalized claims can receive exact canonical revision bindings without changing their semantics |
| Repository and dataset | `software-commons/license-index`, source commit `f1005adc6c593f7a977cc34a178b3490fc4a0e65`, active release `adaptive-qualification-0-2-80` |
| Policy | SCES-1.0 at `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`; SCIRS-1.0 at `f23ffb93c5ad8d6b96d8652186ba20befee3bca8` |
| Candidate | Entity `e-805b3e0d1c624f0b8d7067ede5cd7896`; successor normalized claims for `commercial_use`, `copyright_grant`, `modify_software`, `share_modifications`, and `use_software` |
| Predicate and scope | Derived `condition` or `permission` as in existing selected revisions; `isc-publisher-reference-and-or` edition, covered software, `use-copy-modify-and-or-distribute` activity, and canonical digest revision `sha256:04614458f85b33964830d3d4eeed3cb220c8aa00d2af86675abb3a5b3da5ac55` |
| Authority and discovery cutoff | Internet Systems Consortium publisher page `https://www.isc.org/licenses/`; 2026-12-14. The exact selected grant premise and registered publisher source are the research starting point; alternative ISC wordings are excluded. |
| Acquisition and preservation | Reopen the publisher page with native `tools.capture_source`, retain complete response and observation in private task custody, verify the hash against registered source `isc-reference-covered-software-terms@1`, and record precise clause ranges and digests. If the live page changed, assess whether the registered edition remains directly inspectable before constructing successors. |
| Conditions and limits | Retain every selected claim's current structured value, conditions, limitations, modality, and exact question. No claim that a particular work adopted the reference terms, that another ISC wording is equivalent, or that patent, compatibility, or enforceability follows. Preserve notice condition and and/or wording. |
| Challenges and reproduction | Distinguish commercial purpose and fee permission from an unconditional work-specific finding; test modification and sharing against the grant wording, and `copyright_grant` against its broader notice condition. Recompute claim hashes and an in-memory consumer projection without changing the selected release. |
| Expected outputs | Successor claim revisions, exact premise/source dependencies, derivation method, native receipt trace, research verifications and source-verified dispositions only if source evidence supports them. Separate fresh-context independent review is required. |
| Revalidation | ISC page or reference text correction, premise or canonical identity change, source-custody mismatch, vocabulary/mapping semantics change. |

The formal research phase began after this brief was written at 2026-12-14T20:38:57Z. Earlier repository and policy reads were preparation and are not claimed as source acquisition.

## Research outcome

The official ISC page returned the registered 21,234-byte response with SHA-256 `04614458f85b33964830d3d4eeed3cb220c8aa00d2af86675abb3a5b3da5ac55`. A first native acquisition at 20:39:28Z established the full-byte match. A second, pinned acquisition at 20:39:57Z used tool event `exec-7d946a80-1091-4881-b696-32b63d024c3b`; its observation SHA-256 is `34182122f23b30e43b147669fa2d293d0666e326aaba26995aaef249b3df6e8a`. The software grant occupies UTF-8 bytes `[14288,14497)`, SHA-256 `3d3776f107fcfe9be9d32b85bbb5db2d88320043b3bc52ba288bf55b20ea9233`. The preceding sentence grants reuse of the *License text* and was excluded from software mapping support. Complete page bytes and both native observations are retained in private task custody; the public JSONL trace has only the pinned receipt fields.

The research execution is the child turn `01a27646-aa88-7c03-a5e0-967e2103a7a1`, begun 20:37:52Z. Its session log associates the pinned capture event with that turn. Each of the five successor claims retains its selected predecessor's exact value, conditions, limitations, statement, predicate and modality; it adds the canonical digest to `scope.revision` and points to the new method. The same selected `isc-reference-software-grant@1` premise and registered source `isc-reference-covered-software-terms@1` remain the dependencies. These successor revisions have research-only source-verified dispositions. No independent reviewer has approved them, and 0.2.80 selection is unchanged.
