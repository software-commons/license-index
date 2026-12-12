# Provisional attribute research and independent review packet

## Preparation and status

Task: candidate normalized attributes for adaptive License Index selection. This is a research inventory and a proposed first independent-review cohort. It creates no SCES claim, verification, receipt, disposition, release, or production binding. No option below is qualified by this mapping. The independent execution must reopen the exact sources before reading the mapping rationale and must write its own actual acquisition records.

SCES: 1.0 at `ab26f278422772f2d9e5d4dd016407d14372a710`, bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`. Active selection: `bulk-protected-integration-0-2-71` at source commit `7ac62f4e75751d06e0f58e79c55f87c6349d154e` with 2019 selected claim refs. Proposed vocabulary: `1.0.0`. Cutoff for this inventory: 2026-12-10, using the checkout observed in this execution. Intended output: review candidates, not canonical assertions.

The broader JSON contains 151 provisional candidate pairings across 32 active canonical entities. It copies each selected claim's exact scope, conditions, limitations, modality, statement and dependency locators. Pattern selection and semantic normalization still require independent assessment. Historical entities were excluded from this active cohort.

## Priority and negative knowledge

1. Start with source and network disclosure, file-scoped reciprocity, patent grants, competing-product limits, notice paths and modification marking. These discriminate license choices and have selected claims with concrete activity triggers.
2. Keep source versus binary notice paths distinct. An obligation claim does not itself prove a redistribution permission. GPL source-option claims do not by themselves prove every source-compliance route.
3. Do not infer `explicit_absence` from a missing selected claim. Current selected claims do not support candidate bindings for `ai_training`, `commercial_redistribution`, `commercial_revenue_threshold`, `governing_law`, `hosted_service_use`, `reciprocity_work`, or `reinstatement_after_cure` in this active mapping. `commercial_use` has only a narrowly scoped ISC candidate.
4. Creative Commons NC, ND and SA clauses in this selection concern licensed or adapted material, including documentation and data. The v1 questions say software. Treat cross-material projection as unresolved; do not use them to assert software permissions. PolyForm clauses also require a vocabulary-fit decision because the question says use in a product while the selected clauses address specified providing or marketing conduct.
5. Exact election, later-version, license-document reuse and work-specific applicability need separate claims. SPDX membership and documentary identity are not semantic attribute evidence.

## First review cohort

The following 17 selected claims span GNU, Mozilla, CDDL, ECL, OpenLDAP, LPPL, ZPL, BSD and PolyForm sources. Each question asks for a bounded normalized claim or an explicit rejection. A selected SCES claim reference is evidence for its own original statement; it does not prequalify the new attribute interpretation.

### 1. GNU Affero General Public License version 3 — `network_source_offer`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `1714ff59fbf8472db36867fe95786a84`; SPDX: AGPL-3.0-only, AGPL-3.0-or-later. Selected claim `gnu-agpl-v3-section-13-remote-source-offer@1` (`source-disclosure`, `required`).

Original assertion: When a licensee modifies the Program and the modified version supports remote interaction through a computer network, GNU AGPL version 3 section 13 requires that version to prominently offer every user interacting with it remotely an opportunity to receive the version's Corresponding Source. Access must be available at no charge from a network server through a standard or customary means of facilitating software copying.

Exact scope: `{"activity": "remote-network-interaction", "authority": "free-software-foundation", "edition": "gnu-agpl-3.0", "material": "modified-program-version", "provenance": "sha256:0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0", "representation": "publisher-plain-text", "revision": "gnu-agpl-3.0-2007-11-19"}`. Conditions: `["The licensee modifies the Program under this edition.", "The modified version supports interaction through a computer network and the users in scope interact with it remotely."]`. Limitations: `["Section 1 defines Corresponding Source. A particular deployment or collection of components requires its own applicability facts.", "Conveying copies and the section 13 combination and inclusion rules each have separate conditions."]`.

Independent question: Does the section 13 trigger require modification plus supported remote interaction, and what is the exact offered source scope?

Source dependencies to reopen:

- `gnu-agpl-v3-section-0-modification-definition@1` (support): `source:gnu-agpl-v3-publisher-terms@1`; claim-level locator `Section 0 definition of modify`. Source locator: https://ftp.gnu.org/pub/gnu/Licenses/agpl-3.0.txt. Source revision: `gnu-agpl-3.0-2007-11-19`. Preservation limit: [none recorded in source record]
- `gnu-agpl-v3-section-1-source-definition@1` (support): `source:gnu-agpl-v3-publisher-terms@1`; claim-level locator `Section 1 Corresponding Source context and definitions`. Source locator: https://ftp.gnu.org/pub/gnu/Licenses/agpl-3.0.txt. Source revision: `gnu-agpl-3.0-2007-11-19`. Preservation limit: [none recorded in source record]
- `gnu-agpl-v3-section-13-offer-sentence@1` (support): `source:gnu-agpl-v3-publisher-terms@1`; claim-level locator `Section 13 first paragraph, network source offer`. Source locator: https://ftp.gnu.org/pub/gnu/Licenses/agpl-3.0.txt. Source revision: `gnu-agpl-3.0-2007-11-19`. Preservation limit: [none recorded in source record]

### 2. GNU General Public License version 3 — `patent_grant`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `f6c5ffa485db43d9ad2d2898bf30b86f`; SPDX: GPL-3.0-only, GPL-3.0-or-later, GPL-3.0, GPL-3.0+. Selected claim `gnu-gpl-3-0-contributor-essential-patent-license@1` (`patent-grant`, `permitted`).

Original assertion: GPL version 3 section 11 grants a non-exclusive, worldwide, royalty-free license under each contributor's essential patent claims for the listed activities involving the contents of that contributor's version.

Exact scope: `{"activity": "use-contributor-version", "authority": "free-software-foundation", "edition": "gnu-gpl-3.0", "expression": "GPL-3.0-only", "material": "contributor-version", "provenance": "sha256:3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986", "representation": "publisher-plain-text", "revision": "gnu-gpl-3.0-2007-06-29"}`. Conditions: `["Apply the section 11 definitions of contributor, contributor version and essential patent claims to the identified version and activity."]`. Limitations: `["The stated proposition applies within the cited edition, activity and facts.", "Review the full provision for the other prerequisites and options. A specific work requires its exact governing notice."]`.

Independent question: Do contributor and essential-claim definitions limit the grant to the stated contributor version?

Source dependencies to reopen:

- `gnu-gpl-3-0-contributor-essential-patent-license-exact-source@1` (support): `source:gnu-gpl-3-0-verbatim-source-governing-text@1`; claim-level locator `Publisher source clause 11`. Source locator: https://ftp.gnu.org/pub/gnu/Licenses/gpl-3.0.txt. Source revision: `gnu-gpl-3.0-2007-06-29`. Preservation limit: The exact complete publisher original already appears as a digest-bound SCES artifact. Use only the applicable numbered section.

### 3. GNU General Public License version 2 — `source_disclosure`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `c2df69134e8a4f52a44193d8428c00a3`; SPDX: GPL-2.0-only, GPL-2.0-or-later, GPL-2.0, GPL-2.0+. Selected claim `gnu-gpl-v2-object-code-accompany-source@1` (`source-disclosure`, `required`).

Original assertion: Under GPL version 2 section 3(a), the accompaniment option for distributing covered object code uses complete corresponding machine-readable source code on a medium customarily used for software interchange and under sections 1 and 2.

Exact scope: `{"activity": "distribute-object-code-with-source", "authority": "free-software-foundation", "edition": "gnu-gpl-2.0", "expression": "GPL-2.0-only", "material": "covered-program-object-code", "provenance": "sha256:edaef632cbb643e4e7a221717a6c441a4c1a7c918e6e4d56debc3d8739b233f6", "representation": "publisher-plain-text", "revision": "gnu-gpl-2.0-1991-06"}`. Conditions: `["You distribute covered object code under section 3 and elect the accompaniment option in section 3(a)."]`. Limitations: `["Section 3 separately defines complete corresponding source and provides other conditional distribution routes."]`.

Independent question: Is section 3(a) merely one object-code source route, so a broad source-duty projection would overstate this selected claim?

Source dependencies to reopen:

- `gnu-gpl-v2-object-code-accompany-source-exact-source@1` (support): `source:gnu-gpl-v2-governing-plaintext@1`; claim-level locator `Publisher plaintext section 3`. Source locator: https://ftp.gnu.org/gnu/Licenses/gpl-2.0.txt. Source revision: `gnu-gpl-2.0-1991-06`. Preservation limit: [none recorded in source record]

### 4. GNU Lesser General Public License version 2.1 — `source_disclosure`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `c595af81697d426ebaff3b518a4b84b3`; SPDX: LGPL-2.1-only, LGPL-2.1-or-later, LGPL-2.1, LGPL-2.1+. Selected claim `gnu-lgpl-2-1-designated-place-source-access@1` (`source-disclosure`, `permitted`).

Original assertion: LGPL version 2.1 section 4 accepts equivalent access to the corresponding source from the same place when access to copy the object code is offered from a designated place.

Exact scope: `{"activity": "offer-library-object-code-from-designated-place", "authority": "free-software-foundation", "edition": "gnu-lgpl-2.1", "expression": "LGPL-2.1-only", "material": "library-object-code", "provenance": "sha256:20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95", "representation": "publisher-plain-text", "revision": "gnu-lgpl-2.1-1999-02"}`. Conditions: `["The Library object code is distributed by offering access to copy from a designated place under section 4."]`. Limitations: `["The stated proposition applies within the cited edition, activity and facts.", "Review the full provision for the other prerequisites and options. A specific work requires its exact governing notice."]`.

Independent question: Is same-place equivalent access conditional on object-code distribution by designated-place access?

Source dependencies to reopen:

- `gnu-lgpl-2-1-designated-place-source-access-exact-source@1` (support): `source:gnu-lgpl-2-1-verbatim-source-governing-text@1`; claim-level locator `Publisher source clause 4`. Source locator: https://ftp.gnu.org/pub/gnu/Licenses/lgpl-2.1.txt. Source revision: `sha256:20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95`. Preservation limit: The exact complete publisher original already appears as a digest-bound SCES artifact. Use only the applicable numbered section.

### 5. Mozilla Public License 2.0 — `reciprocity_file`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `b931f9c4b12647b687f442bf11d72bc7`; SPDX: MPL-2.0, MPL-2.0-no-copyleft-exception. Selected claim `mozilla-mpl-20-section-3-1-covered-source-distribution@2` (`reciprocity`, `required`).

Original assertion: MPL 2.0 section 3.1 requires distribution of Covered Software in Source Code Form under MPL 2.0, including Modifications the distributor creates or contributes to. The distributor must tell recipients that the source is governed by MPL 2.0 and how they can obtain a copy of that license, and must refrain from attempting to alter or restrict recipients’ rights in the source.

Exact scope: `{"activity": "distributing-covered-software-in-source-code-form", "authority": "mozilla-foundation", "edition": "mozilla-public-license-2.0", "material": "covered-software-in-source-code-form", "provenance": "sha256:3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04", "representation": "publisher-english-plaintext", "revision": "mozilla-public-license-2.0"}`. Conditions: `["The material is Covered Software under section 1.4 and is distributed in Source Code Form.", "Section 1.10 includes a Source Code Form file resulting from changing the contents of Covered Software and a new Source Code Form file containing any Covered Software."]`. Limitations: `["A separate file containing only other material needs its own scope assessment under sections 1.7 and 3.3. Section 3.3 also supplies a distinct route for additional licensing.", "Project-specific applicability depends on its actual files, notices, licensing history, and distribution facts."]`.

Independent question: Do Covered Software, Modifications and file definitions support only the selected Source Code Form boundary?

Source dependencies to reopen:

- `mozilla-mpl-20-section-3-1-covered-source-distribution-basis-1@2` (support): `source:mozilla-mpl-20-publisher-terms@1`; claim-level locator `Sections 1.4, 1.7, 1.10, 1.13, 3.1 and 3.3 | controlled capture ranges [485,751) sha256:f8ba14134a164268045d26d123e0f1baf438187ef7aaa9b1eb0062c0b019d3b7, [1192,1344) sha256:afb86cb2bc1883143aafbb5ac0a7dd51d7133b9725272e030be9116a0c8b79a4, [1591,1891) sha256:9b7e660001446922a9ec6cde853316b966ff2b8f78162d314da5925df4df42dc, [2540,2633) sha256:1c5dc7685a6343db92fdb94dcdf6565eb1fa34b260074c26f0a7c05b2556dcdc, [5762,6224) sha256:99fe13ba6ffe56a65b2a9b6f5e4149582a2bcdaf4386d25fae20ed875e251f4e, [6944,7146) sha256:f21abd56681f4a21652260c815755d123ac139fe0fc878082f1858b26c009fc7, [7146,7621) sha256:83018cf6d32aa910227b826b9cc4b88a6611927dcec7eae1ba59d0aedf104c1c`. Source locator: https://www.mozilla.org/media/MPL/2.0/index.f75d2927d3c1.txt. Source revision: `mozilla-public-license-2.0`. Preservation limit: The publisher plaintext is inspectable at this official HTTPS media URL. Controlled custody retains the complete response and verifies its digest. Reproduce by reopening the registered locator or the byte-matched pinned Bedrock file at https://raw.githubusercontent.com/mozilla/bedrock/07afef807fb14a7db6eb817e141431ae11e4c5c4/media/MPL/2.0/index.txt. Standalone public redistribution of the publisher document remains unresolved.

### 6. Mozilla Public License 2.0 — `source_disclosure`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `b931f9c4b12647b687f442bf11d72bc7`; SPDX: MPL-2.0, MPL-2.0-no-copyleft-exception. Selected claim `mozilla-mpl-20-section-3-2-a-executable-source-access@2` (`source-disclosure`, `required`).

Original assertion: MPL 2.0 section 3.2(a) requires a distributor of Covered Software in Executable Form to make the Covered Software available in Source Code Form as described in section 3.1 and inform executable recipients how to get that source by reasonable means in a timely manner, at a charge no more than the cost of distribution to the recipient.

Exact scope: `{"activity": "making-covered-source-available-to-executable-recipients", "authority": "mozilla-foundation", "edition": "mozilla-public-license-2.0", "material": "covered-software-distributed-in-executable-form", "provenance": "sha256:3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04", "representation": "publisher-english-plaintext", "revision": "mozilla-public-license-2.0"}`. Conditions: `["The distributor distributes Covered Software in Executable Form as defined in sections 1.4 and 1.6."]`. Limitations: `["The source availability requirement addresses the Covered Software. Whether a particular means, schedule or charge meets the clause depends on the actual distribution.", "Project-specific applicability depends on its actual files, notices, licensing history, and distribution facts."]`.

Independent question: What recipient notice, timing, price and Covered Software bounds accompany executable distribution?

Source dependencies to reopen:

- `mozilla-mpl-20-section-3-2-a-executable-source-access-basis-1@2` (support): `source:mozilla-mpl-20-publisher-terms@1`; claim-level locator `Sections 1.4, 1.6, 1.13, 3.1 and 3.2(a) | controlled capture ranges [485,751) sha256:f8ba14134a164268045d26d123e0f1baf438187ef7aaa9b1eb0062c0b019d3b7, [1108,1192) sha256:037b9eb7a4e9810267e7f8f1dcb160e0714b544459c8b5ca9a375af28c357fae, [2540,2633) sha256:1c5dc7685a6343db92fdb94dcdf6565eb1fa34b260074c26f0a7c05b2556dcdc, [5762,6224) sha256:99fe13ba6ffe56a65b2a9b6f5e4149582a2bcdaf4386d25fae20ed875e251f4e, [6224,6323) sha256:1e3af2e35dd9c2fc24bfa8a72cc5d3b2d20e12198382f10df402e78fdde0dbba, [6323,6662) sha256:60f0084956cd09c021a2c8d3273b56d264912522ec202a43af469b2963b8172d`. Source locator: https://www.mozilla.org/media/MPL/2.0/index.f75d2927d3c1.txt. Source revision: `mozilla-public-license-2.0`. Preservation limit: The publisher plaintext is inspectable at this official HTTPS media URL. Controlled custody retains the complete response and verifies its digest. Reproduce by reopening the registered locator or the byte-matched pinned Bedrock file at https://raw.githubusercontent.com/mozilla/bedrock/07afef807fb14a7db6eb817e141431ae11e4c5c4/media/MPL/2.0/index.txt. Standalone public redistribution of the publisher document remains unresolved.

### 7. Common Development and Distribution License 1.1 — `source_disclosure`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `8e9f11d369f54e8c91db782b6c146b25`; SPDX: CDDL-1.1. Selected claim `cddl-1-1-executable-source@2` (`source-disclosure`, `required`).

Original assertion: CDDL-1.1 section 3.1 requires a distributor making Covered Software available in executable form to make its Source Code available under the CDDL and inform recipients how to obtain it in a reasonable manner through a medium customarily used for software exchange. Each distributed copy of that Source Code must include a copy of the license.

Exact scope: `{"activity": "distribute-or-make-executable-available", "authority": "oracle-open-source", "edition": "cddl-1-1", "material": "covered-software-in-executable-form", "revision": "sha256:d7465eca7c78ca9487757afdaa2c4ff328470590c8cd288b6f0a4c06484d5d59"}`. Conditions: `["You distribute or otherwise make Covered Software available in Executable form."]`. Limitations: `["The claim covers Covered Software. The adequacy of a particular access method depends on the circumstances."]`.

Independent question: Is source availability triggered by making Covered Software available in Executable form under the attached CDDL 1.1 edition?

Source dependencies to reopen:

- `cddl-1-1-executable-source-oracle-clause@2` (support): `source:cddl-1-1-oracle-governing-text@1`; claim-level locator `Publisher text from heading 3.1. up to heading 3.2. bytes [6097,6770), SHA-256 661db7193d63135bde2861e20412b0fd6977151c472597e6381ca9bc83e987ee`. Source locator: https://oss.oracle.com/licenses/CDDL-1.1. Source revision: `sha256:d7465eca7c78ca9487757afdaa2c4ff328470590c8cd288b6f0a4c06484d5d59`. Preservation limit: Full publisher response is used under controlled inspection.

### 8. Common Development and Distribution License 1.1 — `patent_grant`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `8e9f11d369f54e8c91db782b6c146b25`; SPDX: CDDL-1.1. Selected claim `cddl-1-1-contributor-patent-grant@2` (`patent-grant`, `conditional`).

Original assertion: CDDL-1.1 sections 1.11 and 2.2(b) through (d) cover the Contributor’s licensable Patent Claims infringed by making, using or selling that Contributor’s Modifications alone or with its Contributor Version, within the stated grant. The grant starts when the Contributor first distributes or otherwise makes those Modifications available to a third party. Exceptions cover code the Contributor deleted, infringement caused by third-party modifications or specified combinations of its Modifications with other software or devices, and claims infringed by Covered Software in the absence of its Modifications.

Exact scope: `{"activity": "exercise-contributor-patent-rights", "authority": "oracle-open-source", "edition": "cddl-1-1", "material": "contributor-modifications-and-contributor-version", "revision": "sha256:d7465eca7c78ca9487757afdaa2c4ff328470590c8cd288b6f0a4c06484d5d59"}`. Conditions: `["The scope is the Contributor grant and compliance with section 3.1. The grant is subject to third-party intellectual-property claims."]`. Limitations: `["The combination exclusion for other software has an exception for combinations as part of the Contributor Version."]`.

Independent question: Do the deleted-code, third-party-modification and combination exceptions change the normalized option?

Source dependencies to reopen:

- `cddl-1-1-contributor-patent-grant-oracle-clause@2` (support): `source:cddl-1-1-oracle-governing-text@1`; claim-level locator `Publisher text from heading 1.11. up to heading 3. bytes [1881,6067), SHA-256 6506d89a8f3f1606993220c9df48643512e87727602146df2ec154262e9645a4`. Source locator: https://oss.oracle.com/licenses/CDDL-1.1. Source revision: `sha256:d7465eca7c78ca9487757afdaa2c4ff328470590c8cd288b6f0a4c06484d5d59`. Preservation limit: Full publisher response is used under controlled inspection.

### 9. Educational Community License 2.0 — `give_attribution`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `4fbbe6e3375b4781ac83ef61bfc37d26`; SPDX: ECL-2.0. Selected claim `ecl-2-0-redistribution-notice-file-attribution@1` (`attribution`, `conditional`).

Original assertion: If the Work’s distribution includes a NOTICE text file, include a readable copy of its applicable attribution notices with any Derivative Work you distribute. Place them in a distributed NOTICE file, in the Source form or documentation provided with the Derivative Work, or in a display it generates where third-party notices normally appear. The NOTICE contents are informational and do not modify the licence. Additional attribution is permitted alongside or in an addendum to the Work’s NOTICE text so long as it cannot be construed as modifying the licence.

Exact scope: `{"activity": "redistribution-notice-file-attribution", "authority": "ecl-2-0-sakai-applied-specimen", "edition": "ecl-2-0-documentary-edition", "material": "work-governed-by-this-exact-edition", "source-revision": "sha256:0688f62d04f14e4b7a9a81d9414b5747ed1ea8c1cba78c954908ed67c2cd6372"}`. Conditions: `["The cited text governs the particular material."]`. Limitations: `["This finding covers the exact edition’s cited clause."]`.

Independent question: Is attribution conditional on a supplied NOTICE file and only its applicable contents?

Source dependencies to reopen:

- `ecl-2-0-redistribution-notice-file-attribution-source-1@1` (support): `source:ecl20-sakai-governing-witness@1`; claim-level locator `Exact governing text bytes [5982, 6975) SHA-256 9ac40c32d661a2052f07e692d0050b2260045498beb044df6bca72934996c732`. Source locator: https://raw.githubusercontent.com/sakaiproject/sakai/ee38a3a7eb872068223ab77e1496ade7d3dc5686/LICENSE. Source revision: `sha256:0688f62d04f14e4b7a9a81d9414b5747ed1ea8c1cba78c954908ed67c2cd6372`. Preservation limit: Verify exact original bytes using the pinned locator.

### 10. OpenLDAP Public License v2.8 — `preserve_copyright_notice`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `b28666f096444aae84a9c2e5a200ce17`; SPDX: OLDAP-2.8. Selected claim `oldap-2-8-source-redistribution-notices@2` (`notice-obligation`, `required`).

Original assertion: For source redistribution, retain copyright statements and notices. Include a verbatim copy of the license document under the general redistribution clause.

Exact scope: `{"activity": "redistribute-source", "authority": "openldap-foundation", "edition": "oldap-2-8-publisher-reference", "material": "covered-software-and-associated-documentation", "revision": "sha256:310fe25c858a9515fc8c8d7d1f24a67c9496f84a91e0a0e41ea9975b1371e569"}`. Conditions: `["You redistribute covered software in source form under this edition."]`. Limitations: `["Binary redistribution has separate notice triggers. The claim addresses the exact printed source condition and the copy clause within its stated scope."]`.

Independent question: Does source redistribution require retaining notices separately from binary-documentation reproduction?

Source dependencies to reopen:

- `oldap-2-8-source-redistribution-notices-publisher@2` (support): `source:oldap-2-8-verbatim-document-copy-publisher-mirror@1`; claim-level locator `Exact publisher LICENSE conditions 1 and 3 (passage 1) bytes [235,319), SHA-256 567ec3593a2bcae87920f20a6b19f799485ea612891061d7ce28f8d0df753ab8; Exact publisher LICENSE conditions 1 and 3 (passage 2) bytes [557,622), SHA-256 a540d7b8d2a5dd01bff469af75df1736ae0f73956702b96857301abae398db40`. Source locator: https://raw.githubusercontent.com/openldap/openldap/22fe35c6b4098e3ad166469f9574c79832c42952/LICENSE. Source revision: `22fe35c6b4098e3ad166469f9574c79832c42952`. Preservation limit: Preserve the complete file with its exact edition wording and notices.

### 11. OpenLDAP Public License v2.8 — `preserve_copyright_notice`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `b28666f096444aae84a9c2e5a200ce17`; SPDX: OLDAP-2.8. Selected claim `oldap-2-8-binary-redistribution-notices@2` (`notice-obligation`, `required`).

Original assertion: For binary redistribution, reproduce applicable copyright statements and notices, the list of conditions, and the disclaimer in the documentation and/or other materials supplied with the distribution. Include a verbatim copy of the license document.

Exact scope: `{"activity": "redistribute-binaries", "authority": "openldap-foundation", "edition": "oldap-2-8-publisher-reference", "material": "covered-software-and-associated-documentation", "revision": "sha256:310fe25c858a9515fc8c8d7d1f24a67c9496f84a91e0a0e41ea9975b1371e569"}`. Conditions: `["You redistribute covered software in binary form under this edition."]`. Limitations: `["The binary notice obligations and the general verbatim-copy condition both apply to binary redistribution under this edition."]`.

Independent question: Does the binary route require the copyright, conditions, disclaimer and a verbatim license copy?

Source dependencies to reopen:

- `oldap-2-8-binary-redistribution-notices-publisher@2` (support): `source:oldap-2-8-verbatim-document-copy-publisher-mirror@1`; claim-level locator `Exact publisher LICENSE conditions 2 and 3 (passage 1) bytes [319,557), SHA-256 be7d7676f21bf471c3b0c957635097d9152b1a9099c83124960c00b6e26260b3; Exact publisher LICENSE conditions 2 and 3 (passage 2) bytes [557,622), SHA-256 a540d7b8d2a5dd01bff469af75df1736ae0f73956702b96857301abae398db40`. Source locator: https://raw.githubusercontent.com/openldap/openldap/22fe35c6b4098e3ad166469f9574c79832c42952/LICENSE. Source revision: `22fe35c6b4098e3ad166469f9574c79832c42952`. Preservation limit: Preserve the complete file with its exact edition wording and notices.

### 12. OpenLDAP Public License v2.8 — `trademark_use`

Candidate option: `prohibit`; mapping status: `candidate`. Canonical entity `b28666f096444aae84a9c2e5a200ce17`; SPDX: OLDAP-2.8. Selected claim `oldap-2-8-name-and-promotion-restriction@2` (`restriction`, `prohibited`).

Original assertion: The text restricts using the names of the authors and copyright holders in advertising or otherwise to promote the sale, use or other dealing in the Software without specific prior written permission.

Exact scope: `{"activity": "use-names-in-the-cited-promotional-or-product-scope", "authority": "openldap-foundation", "edition": "oldap-2-8-publisher-reference", "material": "covered-software-and-associated-documentation", "revision": "sha256:310fe25c858a9515fc8c8d7d1f24a67c9496f84a91e0a0e41ea9975b1371e569"}`. Conditions: `["The use falls within the exact named activity and the stated prior written permission is absent."]`. Limitations: `["The printed restriction applies to the activities it lists. Independent trademark, naming and endorsement issues require their own evidence."]`.

Independent question: Is the prohibition limited to named advertising or promotion without specific prior written permission?

Source dependencies to reopen:

- `oldap-2-8-name-and-promotion-restriction-publisher@2` (support): `source:oldap-2-8-verbatim-document-copy-publisher-mirror@1`; claim-level locator `Exact publisher LICENSE edition-specific endorsement, marketing or product naming clause (passage 1) bytes [1689,1883), SHA-256 0f3e9b3e2b51e3f75c7555f525fa78be976ea25fe52f8056ebaa901f08f69f8b`. Source locator: https://raw.githubusercontent.com/openldap/openldap/22fe35c6b4098e3ad166469f9574c79832c42952/LICENSE. Source revision: `22fe35c6b4098e3ad166469f9574c79832c42952`. Preservation limit: Preserve the complete file with its exact edition wording and notices.

### 13. LaTeX Project Public License 1.3c — `warranty_disclaimer`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `1a07620194554b8db89bfcbfc70c3e05`; SPDX: LPPL-1.3c. Selected claim `lppl-1-3c-warranty-disclaimer@1` (`explicit-absence`, `conditional`).

Original assertion: LPPL-1.3c provides that the copyright holder supplies the covered work as is without warranty, unless otherwise stated in writing.

Exact scope: `{"activity": "provide-material-under-default-warranty-terms", "authority": "latex3-project", "edition": "lppl-1-3c-publisher-reference", "material": "covered-work", "revision": "sha256:c1ae6e179a6d28bbd5c483fbacc744acc75e922d598281dc3390aab26126e163"}`. Conditions: `["The work is governed by this exact LPPL edition and a warranty has not been separately stated in writing."]`. Limitations: `["The separate damages-liability paragraph and the effect of any specific written warranty or applicable law require their own examination."]`.

Independent question: Does the disclaimer preserve a written-warranty exception and applicable-law boundary?

Source dependencies to reopen:

- `lppl-1-3c-warranty-disclaimer-publisher@1` (support): `source:lppl-1-3c-latex-project@4`; claim-level locator `Publisher warranty paragraph bytes [9309,9784)`. Source locator: https://www.latex-project.org/lppl/lppl-1-3c.txt. Source revision: `1.3c`. Preservation limit: The complete unmodified publisher original is retained in the digest-bound SCES evidence artifact. The public publisher URL remains the source locator.

### 14. Zope Public License 2.1 — `mark_changes`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `737a6defed2c4c57a4a6a682809cb604`; SPDX: ZPL-2.1. Selected claim `zpl-2-1-modified-file-notices@1` (`notice-obligation`, `conditional`).

Original assertion: Clause 5 requires modified files to carry prominent notices stating that you changed the files and the date of any change.

Exact scope: `{"activity": "marking-covered-file-changes", "authority": "zope-project", "edition": "zpl-2-1-documentary-edition", "material": "software-governed-by-this-exact-edition", "representation": "zope-publisher-license-file", "revision": "sha256:3e671db11df687516cc1db5b3d65e4aa383eaca3c20cea3faf53a0f7335d0a3c"}`. Conditions: `["The cited edition governs the software."]`. Limitations: `["This finding covers only the named clauses and activity."]`.

Independent question: Does the clause require both a prominent change indication and date on modified files?

Source dependencies to reopen:

- `zpl-2-1-modified-file-notices-source-1@1` (support): `source:zpl-2-1-publisher-document@2`; claim-level locator `Exact publisher license bytes [1175, 1330) SHA-256 ba8fe4ebc5c60139e1c18f31b7b0d947fd3f7f0bcf11fe88119c68909aef2dae`. Source locator: https://raw.githubusercontent.com/zopefoundation/Zope/af058a6b8ec4d2b501eee8d820c3542cb3addd3e/LICENSE.txt. Source revision: `sha256:3e671db11df687516cc1db5b3d65e4aa383eaca3c20cea3faf53a0f7335d0a3c`. Preservation limit: Retain publisher originals in approved custody and publish citation metadata.

### 15. BSD 3-Clause Flex variant — `preserve_copyright_notice`

Candidate option: `conditional`; mapping status: `candidate`. Canonical entity `d515d4b544234629b4470d68779fcb98`; SPDX: BSD-3-Clause-flex. Selected claim `bsd-flex-binary-provisional@1` (`notice-obligation`, `required`).

Original assertion: The notice in the exact captured bsd-flex representation requires binary redistributions to reproduce the stated copyright notice, conditions and disclaimer in documentation or other materials supplied with the distribution.

Exact scope: `{"activity": "binary-redistribution", "authority": "flex-project", "edition": "bsd-flex-captured-reference", "material": "material-covered-by-captured-notice", "revision": "sha256:97fd685958d93be7f8dab939bb8161dbd6afb0718c63bfc337c24321aea44273"}`. Conditions: `["The cited grant and its stated conditions apply."]`. Limitations: `["This claim describes only the cited captured representation and clause; no canonical identity, SPDX correspondence, work-specific applicability or legal equivalence is established.", "Other conditions, exceptions, original grant authority and document redistribution rights require separate evidence."]`.

Independent question: Is the binary-documentation notice rule specific to the captured Flex variant, with no inference to every BSD license?

Source dependencies to reopen:

- `bsd-flex-binary-provisional-reference@1` (support): `source:bsd-flex-controlled-reference@1`; claim-level locator `Exact notice passage | controlled capture ranges [906,1299) sha256:f53d830e181609f1fbffe3044b809799cbd8bac90e3221f4466e7e3c2b679b8a`. Source locator: https://raw.githubusercontent.com/westes/flex/e894bf86075e2be90bf10dcdb70c3a45cec4bc22/COPYING. Source revision: `sha256:97fd685958d93be7f8dab939bb8161dbd6afb0718c63bfc337c24321aea44273`. Preservation limit: Keep exact response bytes in controlled custody and reopen the digest-pinned source.

### 16. PolyForm Perimeter License 1.0.1 — `competing_product_use`

Candidate option: `conditional`; mapping status: `vocabulary-fit-review`. Canonical entity `a0541aa0ad5040c9ac58d292cf1f56f3`; SPDX: no SPDX crosswalk in this canonical entity. Selected claim `polyform-perimeter-qualified-competition-scope@1` (`restriction`, `conditional`).

Original assertion: The Perimeter 1.0.1 Noncompete clause excludes providing to others a product that competes with the covered software from permitted purposes. Its Competition section expressly treats a product as competing if the actor uses the covered software to market that product as a substitute for the software's functionality or value.

Exact scope: `{"activity": "providing-a-product-or-using-the-covered-software-to-market-a-substitute", "edition": "polyform-perimeter-1.0.1", "material": "software-covered-by-the-particular-publisher-form"}`. Conditions: `["The work is offered under this exact PolyForm edition, and the actor relies on its permissions for the conduct."]`. Limitations: `["The marketing sentence uses a condition about the actor's use of the software. It does not settle competition when that condition is absent.", "The assertion records the scope of these clauses. Particular product classification, statutory rights and enforceability need separate evidence."]`.

Independent question: Does using the covered software to market a substitute fit the vocabulary wording 'use in a product'?

Source dependencies to reopen:

- `polyform-perimeter-qualified-competition-scope-perimeter-live@1` (support): `source:polyform-perimeter-live@1`; claim-level locator `Noncompete through the related competition scope clauses | controlled capture ranges [1714,2321) sha256:0687d1249bde50ecb2db5b8e32f3a6d9cb24a7acfeaa346341654ca47a5302ac`. Source locator: https://polyformproject.org/licenses/perimeter/1.0.1.txt. Source revision: `sha256:5c7a5ccd847fcc285dda039e511ba013693fe979dfc5faee47f6fb59c7add337`. Preservation limit: Reopen the exact source and match the SHA-256. The full publisher response stays in controlled custody.

### 17. PolyForm Shield License 1.0.0 — `competing_product_use`

Candidate option: `conditional`; mapping status: `vocabulary-fit-review`. Canonical entity `287adfa284d54124a873da34e089eef2`; SPDX: no SPDX crosswalk in this canonical entity. Selected claim `polyform-shield-noncompete-scope@1` (`restriction`, `conditional`).

Original assertion: The Shield 1.0.0 Noncompete clause excludes providing a product that competes with the covered software or with a product the licensor or its affiliates provide using the software. The New Products, Discontinued Products and Sales of Business sections supply further scope rules.

Exact scope: `{"activity": "providing-a-product-under-the-license", "edition": "polyform-shield-1.0.0", "material": "software-covered-by-the-particular-publisher-form"}`. Conditions: `["The work is offered under this exact PolyForm edition, and the actor relies on its permissions for the conduct."]`. Limitations: `["The assertion records the license's definition of permitted purpose. A particular product's competitive status, statutory rights and enforceability are separate.", "The other license terms remain relevant. For Shield, review the separate new product, discontinued product and sale-of-business provisions."]`.

Independent question: How do New Products, Discontinued Products and Sales of Business bound the competing-product clause, and does it fit the question wording?

Source dependencies to reopen:

- `polyform-shield-noncompete-scope-shield-live@1` (support): `source:polyform-shield-live@1`; claim-level locator `Noncompete through the related competition scope clauses | controlled capture ranges [1708,3497) sha256:97b4cf38b21d924c0545405c201b1d4dd7f30dd61dd27f0c34bc39e941b54e91`. Source locator: https://polyformproject.org/licenses/shield/1.0.0.txt. Source revision: `sha256:67530f8e9adfcc5d2e9d72b804500cebb7472ff84c34a6729a80a2a9be901ee6`. Preservation limit: Reopen the exact source and match the SHA-256. The full publisher response stays in controlled custody.

## Acquisition events and limits in this execution

- `functions.exec` outputs `98b21a` and `0e1107`: directly read the pinned SCES Evidence Standard and Codex Research Protocol via `git show ab26f278422772f2d9e5d4dd016407d14372a710:...` from `D:\Projects\software-commons\.github`. Output `27d841` read the pinned research-task brief. Adoption and CI pin were read in outputs `d308e8` and `8a993e`. These are actual tool-event identifiers, not exported SCES receipt captures.
- `functions.exec` outputs `c1af6a`, `9d337e`, and `efec96`: hashed and directly inspected local publisher-text copies for AGPL 3.0 (section 13 around lines 541–549), GPL 2.0, OpenLDAP 2.8 (notice clauses at lines 8–14, disclaimer at 24–29, name rule at 37–39), and CC BY-NC-ND 4.0 (section 2 at lines 149–152). Hashes: AGPL `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0`; GPL 2.0 `edaef632cbb643e4e7a221717a6c441a4c1a7c918e6e4d56debc3d8739b233f6`; OpenLDAP 2.8 `310fe25c858a9515fc8c8d7d1f24a67c9496f84a91e0a0e41ea9975b1371e569`; CC BY-NC-ND 4.0 `38762e3777f4ec00a6f769062a7c3f704fb78ce08303ecff88558da4c49cf9ea`.
- `functions.exec` outputs `f6166b` and `73ee46`: hashed and inspected local publisher-text copies for LPPL 1.3c (warranty at lines 208–212), LGPL 2.1 (designated-place source at lines 234–238), and GPL 3.0 (section 11 patent grant at lines 477–490). Hashes: LPPL `c1ae6e179a6d28bbd5c483fbacc744acc75e922d598281dc3390aab26126e163`; LGPL `20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95`; GPL 3.0 `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`.
- The attempted web direct opens for current PolyForm and GNU pages returned `Internal Error`; no web content was acquired. PolyForm and several other cohort sources were inventoried through existing selected claim/source records, not freshly reopened in this execution. Their original acquisition events and source bytes must be reacquired in the independent execution. The controlled-custody notices in the source records must be respected. No new SCES receipt or verification outcome is asserted here.

## Independent execution instructions

Start a fresh context and record the actual execution/model identifiers. Read the exact pinned policy before the selected claims. Reacquire each exact source and compare its edition, URL/commit or digest, then inspect the cited clause. For each candidate, independently decide whether the normalized option and the new `scope.licensing-attribute` preserve the original edition, material, activity, modality and conditions. Search for contrary clauses and alternate routes, especially GNU source obligations, MPL file boundaries, PolyForm competition definitions, CDDL patent exceptions, and notice-only grants. Recompute any derived field and produce real tool receipts. Reject or keep provisional any mapping that broadens the source or cannot be reacquired. Only then propose new normalized SCES claim revisions, research records, independent review records, and a separately governed selection.
