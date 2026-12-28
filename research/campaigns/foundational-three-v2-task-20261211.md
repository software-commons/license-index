# Three further foundational license attributes — SCES research task

Task ID: `foundational-three-v2-20261211`. Prepared before formal research and
independent-review executions. This packet is a candidate, not a qualified
selection. Research checkout starts at feature commit
`f4e38d1c3f135953acf826a9c93fdab31e33d326`; active release 0.2.72
selected only two normalized attribute facts. The seven reviewed claims added
after that release are outside this task.

Policy: SCES-1.0 at Git `ab26f278422772f2d9e5d4dd016407d14372a710`,
bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`.
The adopted protocol and standard were reopened at that revision, and
`sces/adoption.json` names the same policy digest. Shared vocabulary v1.0.0
SHA-256 `514f88ed795ed13825ba52f2ba39e7eb9da37c86286a64871b2a49606f25e921`.

## Questions and exact input boundaries

1. Does the selected `gnu-gpl-v2-modified-files-dates@1` premise, plus the
   directly inspected GNU GPL version 2 publisher plaintext, support a
   `mark_changes=conditional` finding for the `GPL-2.0-only` expression?
   Scope only modified Program files distributed under section 2(a); the
   notice states modification and date. Premise SHA-256
   `2451e63712e43a596faaaa99ca372795c14c4db0253efdd73decc0de6cab5acd`.
   Publisher `https://ftp.gnu.org/gnu/Licenses/gpl-2.0.txt`, 17,984 bytes,
   SHA-256 `edaef632cbb643e4e7a221717a6c441a4c1a7c918e6e4d56debc3d8739b233f6`;
   cited bytes `[4547,4943)` SHA-256
   `71429663a06a8c275e5b948636f527efb1d3cda438f439f2d3f635c9fe8cebf3`.
2. Does `cddl-1-0-executable-source@2` plus the directly inspected Oracle
   CDDL 1.0 text support `source_disclosure=conditional` for Covered Software
   distributed or otherwise made available in Executable form? Preserve the
   Source Code form, CDDL-only source terms, copy-of-license, reasonable
   recipient access, and customary exchange medium. Premise SHA-256
   `95ee5d991562d19ab8b9d9c3c70370ee51ba8c76f33a40f33563561dcffff31e`.
   Publisher `https://oss.oracle.com/licenses/CDDL`, 17,310 bytes, SHA-256
   `80de54194ec451800a2568d908b2320b14f1d058073ac774dd5e65ba8688f42e`;
   cited bytes `[6252,6909)` SHA-256
   `fbcd648951cd1d3deaafa9e64b3b4dae911a4d53c8713194e78675a84797406d`.
3. Does `afl-two-one-edition-endorsement@1` plus the exact archived OSI
   Academic Free License 2.1 form support `trademark_use=conditional` only
   for use of licensor/contributor names, trademarks or service marks to
   endorse or promote a product derived from Original Work? Absent the
   licensor's express prior written permission, that use is prohibited.
   Do not imply that the license itself grants trademark rights or that
   consent has been obtained. Premise SHA-256
   `f3c98e98dc0bc45a7bb4e7b42e1bb19462e7061c116c0ba33bd43eb595661f88`.
   Archived publisher
   `https://web.archive.org/web/20060411044402id_/http://opensource.org:80/licenses/afl-2.1.php`,
   17,761 bytes, SHA-256
   `70e1b6f72cd73f7593c6659abd072b8b28157112b15dba4d24f92c62ebbbfa43`;
   cited bytes `[8488,9437)` SHA-256
   `57cc8efcad896538bd7d2f956270b8bfb51176799f0bbbb0211426f99d8105b7`.

## Authority, risk, and exclusions

The named registered publisher sources are the original legal texts. The
selected claim revisions are qualified premises, not substitutes for fresh
source inspection. Risks are normative semantics, derived normalization,
edition identity, source drift, consent interpretation, and work-specific
applicability. Both executions must independently acquire the complete source
bytes, verify whole and cited-range SHA-256, inspect surrounding definitions
and exceptions, and challenge contrary interpretations and extension to
different editions, representations, activities or works. Any changed bytes
or missing source are a blocked source binding, not an approximate match.

The OSI MIT API record 395 returned 4,456 bytes SHA-256 `b67e5882...` in
preparation, versus its selected source revision's 4,457 bytes SHA-256
`e95b1a92...`; MIT is excluded until a separate source revision and review.
No candidate here establishes work-specific coverage, compliance, legal
enforceability, general license compatibility, a third-party IP grant, or an
unconditional permission. No clause text or clause reuse rights are claimed.

## Required outputs and gates

Produce three exact candidate claim revisions, premise/source dependencies,
versioned normalization methods with adverse cases, research verification,
later fresh-context independent review verification, final dispositions, and
safe public receipt excerpts. Preserve separate actual Codex execution IDs,
native JSONL/session logs, timestamps, source-call evidence and capture bytes
in the established private evidence directory. Bind each verification to the
claim and dependency SHA-256s. Run `tools/audit_receipts.py`, pinned SCES
validation, and a consumer projection check without selecting publication.
If any gate fails, retain the attempt and report it as provisional.
