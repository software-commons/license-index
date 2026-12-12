# Formal clause rights handoff

## Protected owner-grant record

The corrected five-paragraph authorization is committed at `sces/artifacts/adaptive-six-original-clauses-v2/owner-grant--1.json` in `eefb0b902dda3e6e1129633957caa29c69aef4c9`; SHA-256 `5e6bf30806aaf91e05ee28bcd31216d03d08ac7949cda2d769a6e0ecaddb558f` (3,905 bytes). Its `authorization_verbatim` exactly matches `owner-grant-verbatim.txt` after CRLF-to-LF normalization and exclusion of the text file's final newline. It binds C1–C6 revision 2 to their six exact paragraph digests, the v2 packet SHA-256 `f0358df6fdcbdd25a4b58d8cc83867d80d54162440b2b9233909a51e8547a7a6`, and source commit `0fe57af564115559de6bf0049f4fc94f6a49ef25`. The user grant is expressly limited to rights they hold and excludes third-party material without such rights.

## Fresh fixed-source research and independent review

The pinned manifest `fixed-sources.json` has SHA-256 `ff991cb6e6392776b0218407cf49b090a0227dc0091c0b7dca48b7d44b11e92a`. Separate read-only Codex CLI executions each reacquired ten commit-pinned HTTPS sources through native `fixed_public_source.open_original_source` calls. The later review's prompt supplied no prior research rationale and required source-first acquisition. Native CLI event logs and session logs are retained in this directory.

| Phase | Execution | Events SHA-256 | Session SHA-256 |
| --- | --- | --- | --- |
| Research | `01a2618c-fdea-7f31-8dd4-4202fe8c853c` | `59c2e4a19ea4f52a5d0e7ca50368ad1cee48769d03cc02949c1e0c126fb034b7` | `55b23e753e47d23645186d5b12912e8c419b00cfef3531da6a5ca963b92e1869` |
| Independent review | `01a2618e-253c-7c70-9d90-3d2c8cbc2f89` | `badad29749c6fd6cc5598cc64864adc248e6b78732182dde15e3297668db99d2` | `9d6f15af9760e2e52be2ef6d43881b1523aaeec6832bdd06d85bd145bf291824` |

`native-capture-summary.json` SHA-256 `7dbb57393684d0bada18ace8d4cf7eed931b3d7b06d9c9212f817afdbe9b2a37` cross-checks the two execution IDs, native session/CLI MCP completions, exact source order, HTTP source digests, and the six delivered paragraph-range digests. This is a focused trace check, **not** a pass from `tools/audit_receipts.py`. The latter needs eligible registered claim/dependency/verification records and does not accept arbitrary local file reads as source receipts. Earlier CLI IDs `01a26184-7847-73a0-ac23-5fa38e6526c4` and `01a26185-be02-73b2-b8f0-5aae634829e1` were access-blocked preflight attempts; their failures and traces remain preserved separately.

## Scoped findings and record proposals

Both fresh runs found that the committed grant's six SHA-256 bindings match the separately reacquired v2 source paragraph bytes. They read the permission as covering Index use and downstream generated-license incorporation, modification, combination and redistribution, including commercial use without royalties or further permission, **to the extent of rights the user holds**. The source trail does not establish original authorship, authenticated legal identity, contributor assignments, absence of third-party wording, or a complete rights chain. Neither run assesses legal enforceability or substantive clause correctness. No assembled instrument bytes are bound by the owner-grant artifact.

Two unselected `source` records are committed under `sces/records/source/`. The grant source has role `primary-history`, proving the committed statement, not ownership. The v2 packet source has role `primary-history`, proving exact repository text, not origin or legal effect. Their direct capture locators are immutable raw GitHub URLs. The prior clause-source path defect was corrected and the protected SCES check passed on `9540cdcb76c921e103fde4f1590b1ea964262f2d`.

Do not attach a `text-redistribution` or `text-revision` claim to an unrelated license entity. `tools/qualification.py` requires a claim subject to be an accepted `e-` entity. The domain schema and engine support separate clause and composition-profile entity kinds. Meaning, reuse, composition, and equivalence predicates are recorded only in the unselected `clause-predicate-proposal.json`; the active `sces/adoption.json` remains frozen to the 0.2.71 source. No such entity or operative clause is selected. The six paragraphs remain interdependent and lack a final title/version/Application Notice; the recorded grant and bounded drafting trace do not establish a complete rights chain or substantively qualify the clauses. Third-party permissions if needed, complete composition review, counsel review, claim records/receipt audit, and release gates remain outstanding. The bounded authorship analysis is recorded in `clause-authorship-provenance.md` and its raw task events remain private.
