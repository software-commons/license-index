# EPL 2.0 normalized-attribute gap: source-first research

Status: bounded research leads only. This note creates no SCES claim, independent review, disposition, or selected fact.

## Task and controlling identity

- Task: examine the active EPL 2.0 candidate's lack of normalized selection facts in the local 0.2.84 release at `ebe997dd52518401df409a6530caed53d16cefa1`.
- Pinned SCES-1.0: commit `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`.
- Research execution: actual Codex thread `01a2774d-7f85-7113-b917-80b90014533e`. The host `CODEX_SESSION_ID` was inherited from an earlier execution and is not used as this run's identity.
- Active entity: `ed95cce572984c37890bb865b3293f2c`, Eclipse Foundation authority, edition and revision `epl-20`. Its selected claims are instrument identity, SPDX 3.29.0 crosswalk, section 3.2(a) Secondary License conditions, and the right to copy the complete unchanged agreement. None projects a normalized selection attribute. EPL 1.0 is a distinct edition.
- Governing source: Eclipse Foundation, *Eclipse Public License - v 2.0*, [official English plaintext](https://www.eclipse.org/org/documents/epl-2.0/EPL-2.0.txt), registered as `epl-20-publisher-terms@1`. The official URL was directly opened through the web reader in this execution (`turn45view0`). A fresh `Invoke-WebRequest` completed on 2026-12-15 at 01:26:55 UTC (tool chunk `1e07fc`), yielding 14,198 bytes with SHA-256 `0becf16567beb77fa252b7664631dd177c8f9a1889e48995b45379c7130e5303`. The registered and retained `sces/artifacts/eclipse-public-licenses/epl-2.0.txt` bytes have the same length and digest. The first sandboxed shell fetch failed DNS lookup (tool chunk `db3e32`); the elevated fetch succeeded. No new source artifact is required in this branch.
- Source reuse: the registered source records section 7 permission to copy and distribute the complete unchanged agreement and reserves changes to the Agreement Steward. This note paraphrases only bounded propositions and does not create or alter license text.

## Exact inspected spans

Ranges are UTF-8 byte intervals `[start,end)` within the fresh 14,198-byte plaintext. Digests were recomputed from those bytes, not inferred from web snippets.

| Source provision | Range | Span SHA-256 | Bounded questionnaire lead |
| --- | ---: | --- | --- |
| Section 2(a), copyright grant | `[2683,3015)` | `67ce51e36e0ab39e9daf620999204fc5b27161e99f026c56f2dd9ae10ac44fb7` | `copyright_grant=conditional`; a contributor's grant concerns its Contribution and Derivative Works, subject to the agreement. This may support carefully scoped modification and distribution permissions when combined with section 3 conditions. |
| Section 2(b), patent grant | `[3015,3723)` | `7c5913b16bf2905e3bb2ed075276d192dcff6faff16d9ec76c1cc7453c74d7e4` | `patent_grant=conditional`; Licensed Patents are defined in section 1, combination coverage is time-bound, other combinations and hardware per se are excluded, and section 7 can terminate patent rights after specified litigation. |
| Section 3.1, distribution requirements | `[5066,6400)` | `9d4c316d885a060a688a02dc3bd14795a1c440bd59f5b70b7039017bae1b3e40` | `source_disclosure=require` only when a Contributor Distributes the Program; source availability, a how-to-obtain statement, and section 3.2 remain applicable. Section 3.1(b) imposes additional terms on a different distribution license. |
| Section 3.2, source and Secondary License routes | `[6400,6923)` | `82f7bfa47e60385bf84569bac09c04831329ed4f644be67f4be2f409ecdc1fbb` | `provide_license_text_with_copies=require` when the Program is Distributed as Source Code. A `redistribute_source=conditional` mapping would need the section 2(a) grant and the EPL/Secondary License alternatives, including the selected section 3.2(a) claim, rather than treating this requirement alone as a grant. |
| Section 3.3, retained notices | `[6923,7232)` | `24bd4d68438adb718a359b6e6fa9d9225e1f8ba8e76884e69d15a5f71070c83d` | `preserve_copyright_notice=require` when a Contributor Distributes a copy of the Program. Patent, trademark, attribution, disclaimer, and liability notices also have their own protected scope. |
| Section 5, warranty | `[9333,10099)` | `6d4914c9a101e4336b65ae3227b6966a2228046f935037b177da4b3f55c14d75` | A warranty-disclaimer lead is subject to express agreement provisions and applicable law; it is not an enforceability finding. |
| Section 6, liability | `[10099,10712)` | `ef5f1a95cd2f773a781ac6c9e5c18e79a4ba905cacfe281fb14a5e48109e2804` | A liability-limit lead is subject to express agreement provisions and applicable law; it is not a universal exclusion of liability. |

## Rejected shortcuts and review needs

1. Do not infer unconditional `commercial_use=permit` from section 4's statement of intended commercial use or from a grant concerning specified Contributions. Commercial distribution also brings a bounded indemnity mechanism, with exceptions and procedural conditions.
2. Do not treat section 3.2(a)'s Secondary License option as a blanket dual-license permission. It requires separate-file combination and an initial-contributor Exhibit A notice, alongside the section 3.2(b) copy duty and section 2(e) additional-grant boundary. The existing selected term captures its two triggers but does not establish a particular work's election.
3. Do not infer a general network-source-offer obligation from section 3.1. `Distribute` is defined by transfer of a copy; a hosted interaction without such transfer is a different fact pattern.
4. Do not flatten section 3.2 source distribution, section 3.1 any-form distribution, section 2 rights, and section 7 termination into one unscoped state. The separate patent-litigation trigger and reasonable-period breach cure also do not establish automatic reinstatement after termination.
5. Claim-level construction must bind the active EPL 2.0 entity, exact edition, contributor/recipient role, Program/Contribution/Derivative Works, activity, conditions, source representation and provenance, and precise source dependencies. A separate Codex execution must freshly reacquire the official text, recompute each used span, challenge Secondary License, Modified Works exclusions, commercial distribution, patent combinations, section 7 termination, and source/object/hosted boundaries. Only independently supported exact claims may enter a later publication.

The controlling source and selected identity support these narrow research leads. They do not establish work-specific coverage, compliance, enforceability, or compatibility.
