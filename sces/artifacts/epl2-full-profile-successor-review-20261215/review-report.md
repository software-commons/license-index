# EPL 2.0 successor independent review

Execution `01a277b3-3250-70b0-9944-5e786a66cb72` (Codex Desktop 0.178.0-alpha.5, GPT-6) reviewed the eight successor claims from research commit `d2a8af5909fabdfcba19d9b176321f2704068929`. The earlier 14-claim review commit `05734ce12a01242dafb9672422ce6233d0937eb2` was cherry-picked into this review branch as `2953ac151`; its four failed revision-1 mappings remain failed.

Pinned SCES-1.0 policy commit `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`, adoption manifest, CI caller, research brief, Evidence Standard, protocol, and contract schema were inspected. This is review and disposition, not selection or release qualification.

A fresh `curl.exe` GET of the [official Eclipse EPL 2.0 plaintext](https://www.eclipse.org/org/documents/epl-2.0/EPL-2.0.txt) completed at 2026-12-15 03:17:44 UTC (tool event `88d0b7`). It returned 14,198 bytes, SHA-256 `0becf16567beb77fa252b7664631dd177c8f9a1889e48995b45379c7130e5303`, equal to the registered official source. The independent web-open `turn78view0` corroborated content and authority. The exact source is Eclipse Foundation EPL 2.0; this review makes no conclusion for another license edition, a particular work, or rights beyond the contributors' grants.

Independent recomputation passed all eight claim-byte hashes, 17 exact dependency references, 13 byte-span digests, and the exact 33-question inventory (14 research-supported candidates, 11 bounded-absence candidates, 8 unresolved). Each of the 16 new verification and disposition records passes the pinned JSON contract. The retained reproduction and receipt artifacts bind these results to this execution.

## Dispositions

| Route | Composite term | Revision-2 mapping | Finding |
| --- | --- | --- | --- |
| Redistribute Program Source Code | Supported | Supported | Section 2(a) Distribution grant plus the Distribute definition and sections 3.1–3.2 support the conditional source route. |
| Redistribute Program in other form, including binary | Supported | Supported | Section 2(a) grant plus the Distribute definition and section 3.1 source-availability and other-license requirements support the conditional other-form route. |
| Commercial product redistribution | Rejected | Rejected | The claim invokes section 3 requirements generally, but its section-3 dependency stops before section 3.3. The commercial grant and section 4 indemnity are present; the bound support omits a material distributed-copy notice duty. |
| Share modifications as part of a distributed Program | Rejected | Rejected | The claim invokes section 3 distribution terms generally, but its section-3 dependency stops before section 3.3. The grant and Modified Works definition are present; the bound support omits a material distributed-copy notice duty. |

The common definitions citation spans bytes 1637–2275 and contains the definitions of Modified Works and Distribute. It does not contain the earlier definitions of Contribution, Program, or Derivative Works, or the later Source Code definition. Review reasoning relies only on the cited Distribute and Modified Works definitions, the grant, and the cited sections 3.1–3.2/4. The full official text was searched for contrary or limiting language, including §2(c) third-party rights, §3.3 notice duties, §4's causation/IP-infringement limits, §7 termination and reserved rights, and Exhibit A. No claim is treated as a general use grant, hosted-interaction grant, blanket rights clearance, or unconditional distribution permission.

The prospective in-memory consumer projection therefore has **12** reviewed supported cells: the ten cells from the earlier review plus `redistribute_source` and `redistribute_binary`. It excludes both rejected revision-2 mappings and all four failed revision-1 mappings. The 11 bounded absence candidates and eight unresolved questions remain unselected. The projection is retained as `prospective-projection.json`; no consumer selection, historical gate, release, or push was run.

Observed review wall time from fresh fetch to completed dispositions was about 6 minutes 23 seconds. Aggregate CPU time was not captured. One complete official-text fetch succeeded for this execution. Independent research-harness history was not available here; this review is bound to the exact committed research records, and SCES publication approval must still inspect underlying invocation history.
