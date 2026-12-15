# GPLv3 section 6(a) review-edge correction before publication

The local, unreleased 0.2.84 candidate contains a clerical reference error in
the independent-review record for
`gnu-gpl-3-0-physical-object-code-source-option-source-disclosure-attribute-mapping`.
The claim under research is revision 2, SHA-256
`47cc19e0d970dfa5e08c22d266441aeaa71660da808ff374e23abd65316cc112`.
The independent run's retained reproduction file explicitly identifies this
mapping as revision 2 with `source_disclosure=require`, exact conditions and
scope. Its review record mistakenly points at revision 1 and carries the
revision-1 digest. The disposition successor likewise mistakenly targets
revision 1, although its research and predecessor disposition target revision 2.
The pinned SCES Registry rejects the mismatched dependency with `review-edge`.

Before publication, the two erroneous pointers are corrected in place:

| Record | Before SHA-256 | After SHA-256 | Changed fields |
| --- | --- | --- | --- |
| independent-review revision 1 | `28ad507aace779d6527cf0c239b2ce2cae52b0779ba288615a062db2730e11ec` | `ee019be5301c29486f478cf3f5d7903d7fa6d6ab52651b070b2b28ee1b819b2a` | `claim.revision`: 1 → 2; `claim_sha256`: revision-1 digest → revision-2 digest |
| disposition revision 2 | `3e4b30660d81d63a9d11f253fc33dba240b442eca2dcac231e1ca4654edeb8aa` | `b043a62338efa0c870230b8bc099a2c81696a44daeb6713c907ca2db9b38bd42` | `target.revision`: 1 → 2 |

The original run ID, timestamps, trace, reproduction artifact, assessments,
challenge, reasoning, and conclusion are preserved. No claim text, mapping
state, source interpretation, or substantive fact finding changes. The prior
Git commit retains the erroneous bytes for audit, but it has never been a
qualified or public 0.2.84 release. A fresh, separate independent execution
also reopened the exact retained Free Software Foundation text, recomputed
the section 6(a) span and claim binding, challenged alternative routes, and
recorded successor review revision 2 and disposition revision 3. The later
disposition supersedes the corrected original review chain for selection.

This prepublication correction departs from the one-file-per-revision
immutability convention only because the original record cannot pass the
SCES structural validator at all. Validation from a trusted base containing
the malformed bytes will fail `history-rewrite`; the integration must name a
trusted base before that local review commit or a corrected checkpoint.
