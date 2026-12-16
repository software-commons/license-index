# MPL 2.0 exact-profile cohort 3

Read the complete retained Mozilla publisher text once from `mpl-2.0-mozilla-publisher.txt`. This handoff summarizes only the exact frozen records named below; the files control if any summary differs.
Source SHA-256: `3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04`; manifest SHA-256: `7f1bbc21ef82553667061d41a09637f14543dae4a03270a9b05b3613a441e7da`; cohort file SHA-256: `265a2a3e7bfd094916261535c523f22b0e5f09cda3a8548ed1781984759137b5`.
Check every exact claim and dependency byte against `frozen-record-manifest.json` programmatically, without printing the whole manifest or JSON records into context. Inspect the full source and contrary sections. An unresolved state preserves a question gap; a bounded absence does not grant permission.

## source_disclosure
Question: When recipients share compiled software, should they have to make source code available?
Options: require, conditional, explicit_absence, no_preference; proposed state: `conditional`.
Source claim `mpl2-complete-20261216-source-disclosure-source-term` (source-disclosure, conditional): The exact Mozilla MPL 2.0 publisher edition states the following scoped term: Executable distribution requires Covered Software source available and instructions for timely reasonable access at at most distribution cost.
Conditions: The particular covered work is governed by this exact Mozilla Public License 2.0 edition. | When Covered Software is distributed in Executable Form, §3.2(a) requires timely, reasonable source access and recipient instructions at no more than distribution cost.
Limits: Only the exact Mozilla publisher edition and named attribute question are assessed. | No work-specific adoption, contributor authority, compliance, compatibility, enforceability, or license-document redistribution right is established. | Research verification, separate independent review, and SCES release selection remain pending. | Duty is triggered by executable distribution, not all hosted use.
Source edge `mpl2-complete-20261216-source-disclosure-source-term-publisher-source`; cited spans: 3.2 [6224,6944) sha256:98bc2bc8179b3b36e21ad9aba202806244bdcaaf4752b74dade457ca1fa9ccfe; 3.1 [5762,6224) sha256:99fe13ba6ffe56a65b2a9b6f5e4149582a2bcdaf4386d25fae20ed875e251f4e
Mapping `mpl2-complete-20261216-source-disclosure-attribute-mapping`; premise edge `mpl2-complete-20261216-source-disclosure-attribute-mapping-premise`; scope activity `redistribute-binary`; material `covered-software`.

## reciprocity_work
Question: When a combined program is shared, should the whole combined program use the same license?
Options: require, conditional, explicit_absence, no_preference; proposed state: `unresolved`.
Source claim `mpl2-complete-20261216-reciprocity-work-partial-coverage` (partial-coverage, conditional): The exact Mozilla MPL 2.0 publisher edition only partly addresses the named question: Larger Work may be distributed on chosen terms while Covered Software obligations remain.
Conditions: The particular covered work is governed by this exact Mozilla Public License 2.0 edition.
Limits: Only the exact Mozilla publisher edition and named attribute question are assessed. | No work-specific adoption, contributor authority, compliance, compatibility, enforceability, or license-document redistribution right is established. | Research verification, separate independent review, and SCES release selection remain pending. | Secondary-license option applies only to qualifying combinations and is not a general whole-work mandate; other combinations need scope review.
Source edge `mpl2-complete-20261216-reciprocity-work-partial-coverage-publisher-source`; cited spans: 1.7 [1192,1344) sha256:afb86cb2bc1883143aafbb5ac0a7dd51d7133b9725272e030be9116a0c8b79a4; 3.3 [6944,7621) sha256:dc600154ba3e53f1d7c12aad4420f21c30817e0152c391c2fa6750afb3bdec3a; 1.5 [751,1108) sha256:086b47390b0673a0b68a3275fa235968c666d8b688d259eee4e0713ed5ae1c01; 1.12 [2294,2540) sha256:afcdface0c62a6f29abe427faac6e29eeff7efa15786eed0429fa6b0ba887142
Mapping `mpl2-complete-20261216-reciprocity-work-attribute-mapping`; premise edge `mpl2-complete-20261216-reciprocity-work-attribute-mapping-premise`; scope activity `share-combined-program`; material `covered-software`.

## preserve_copyright_notice
Question: Should people keep existing copyright notices when they share the software?
Options: require, conditional, explicit_absence, no_preference; proposed state: `conditional`.
Source claim `mpl2-complete-20261216-preserve-copyright-notice-source-term` (notice-obligation, conditional): The exact Mozilla MPL 2.0 publisher edition states the following scoped term: Source-form copyright notices within Covered Software cannot be removed or substantively altered.
Conditions: The particular covered work is governed by this exact Mozilla Public License 2.0 edition. | The §3.4 duty concerns notices within Covered Software in Source Code Form and permits correction of known factual inaccuracies.
Limits: Only the exact Mozilla publisher edition and named attribute question are assessed. | No work-specific adoption, contributor authority, compliance, compatibility, enforceability, or license-document redistribution right is established. | Research verification, separate independent review, and SCES release selection remain pending. | Known factual inaccuracies may be corrected; scope does not expressly cover every shared executable.
Source edge `mpl2-complete-20261216-preserve-copyright-notice-source-term-publisher-source`; cited spans: 3.4 [7621,7971) sha256:579d62263db083c4e2ea212f5b662c9b23003e3370e74514f023cfb903c4565f
Mapping `mpl2-complete-20261216-preserve-copyright-notice-attribute-mapping`; premise edge `mpl2-complete-20261216-preserve-copyright-notice-attribute-mapping-premise`; scope activity `redistribute-source-or-binary`; material `covered-software`.

## give_attribution
Question: Should people credit the original authors when they share the software?
Options: require, conditional, explicit_absence, no_preference; proposed state: `unresolved`.
Source claim `mpl2-complete-20261216-give-attribution-partial-coverage` (partial-coverage, conditional): The exact Mozilla MPL 2.0 publisher edition only partly addresses the named question: Existing copyright and license notices in Covered Software Source Code Form must not be substantively removed or altered under §3.4, except that license notices may be altered to remedy known factual inaccuracies; this does not create an independent author-credit duty.
Conditions: The particular covered work is governed by this exact Mozilla Public License 2.0 edition. | MPL 2.0 §3.4 permits changing license notices to remedy known factual inaccuracies; preservation does not create a general new author-credit duty.
Limits: Only the exact Mozilla publisher edition and named attribute question are assessed. | No work-specific adoption, contributor authority, compliance, compatibility, enforceability, or license-document redistribution right is established. | Research verification, separate independent review, and SCES release selection remain pending. | Section 3.4 permits correcting known factual inaccuracies in license notices and does not create a general new author-credit duty.
Source edge `mpl2-complete-20261216-give-attribution-partial-coverage-publisher-source`; cited spans: 3.4 [7621,7971) sha256:579d62263db083c4e2ea212f5b662c9b23003e3370e74514f023cfb903c4565f; Exhibit A [15903,16490) sha256:50865187f0b5f1db45608df00938012b4f56b565aaf3124c344957ab23139b20
Mapping `mpl2-complete-20261216-give-attribution-attribute-mapping`; premise edge `mpl2-complete-20261216-give-attribution-attribute-mapping-premise`; scope activity `license-terms-for-give-attribution`; material `covered-software`.

## carry_notice_attributions
Question: Should distributors pass on applicable attribution notices supplied with the software?
Options: require, conditional, explicit_absence, no_preference; proposed state: `unresolved`.
Source claim `mpl2-complete-20261216-carry-notice-attributions-partial-coverage` (partial-coverage, conditional): The exact Mozilla MPL 2.0 publisher edition only partly addresses the named question: The substance of existing license notices in Covered Software Source Code Form must be preserved under §3.4, except that license notices may be altered to remedy known factual inaccuracies; this does not settle the full attribution-notice question for every sharing mode.
Conditions: The particular covered work is governed by this exact Mozilla Public License 2.0 edition. | MPL 2.0 §3.4 permits changing license notices to remedy known factual inaccuracies and applies to notices in Covered Software Source Code Form.
Limits: Only the exact Mozilla publisher edition and named attribute question are assessed. | No work-specific adoption, contributor authority, compliance, compatibility, enforceability, or license-document redistribution right is established. | Research verification, separate independent review, and SCES release selection remain pending. | Section 3.4 permits correcting known factual inaccuracies in license notices and does not extend to every notice or sharing mode.
Source edge `mpl2-complete-20261216-carry-notice-attributions-partial-coverage-publisher-source`; cited spans: 3.4 [7621,7971) sha256:579d62263db083c4e2ea212f5b662c9b23003e3370e74514f023cfb903c4565f
Mapping `mpl2-complete-20261216-carry-notice-attributions-attribute-mapping`; premise edge `mpl2-complete-20261216-carry-notice-attributions-attribute-mapping-premise`; scope activity `license-terms-for-carry-notice-attributions`; material `covered-software`.

## mark_changes
Question: Should people identify the changes they made when sharing a modified version?
Options: require, conditional, explicit_absence, no_preference; proposed state: `explicit_absence`.
Source claim `mpl2-complete-20261216-mark-changes-bounded-absence` (explicit-absence, conditional): The exact Mozilla MPL 2.0 publisher edition has the following bounded absence: No general change-marking duty found.
Conditions: The particular covered work is governed by this exact Mozilla Public License 2.0 edition.
Limits: Only the exact Mozilla publisher edition and named attribute question are assessed. | No work-specific adoption, contributor authority, compliance, compatibility, enforceability, or license-document redistribution right is established. | Research verification, separate independent review, and SCES release selection remain pending. | Section 4 requires describing legal compliance limitations and affected code; it is not a general change log.
Source edge `mpl2-complete-20261216-mark-changes-bounded-absence-publisher-source`; cited spans: 1.10 [1591,1891) sha256:9b7e660001446922a9ec6cde853316b966ff2b8f78162d314da5925df4df42dc; 3.1 [5762,6224) sha256:99fe13ba6ffe56a65b2a9b6f5e4149582a2bcdaf4386d25fae20ed875e251f4e; 3.4 [7621,7971) sha256:579d62263db083c4e2ea212f5b662c9b23003e3370e74514f023cfb903c4565f; 4 [8657,9376) sha256:a228c877528cbeb989f98fbeac851d8ace3ad56495c2f1b1956de42cc5fd4cc5
Mapping `mpl2-complete-20261216-mark-changes-attribute-mapping`; premise edge `mpl2-complete-20261216-mark-changes-attribute-mapping-premise`; scope activity `share-modified-version`; material `covered-software`.
