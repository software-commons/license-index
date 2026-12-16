# License attribute coverage census (provisional)

## Basis and result

The [machine-readable census](attribute-coverage-30.json) enumerates every **542 active canonical license entities** against the **30** IDs in the [archived provisional vocabulary](attribute-vocabulary-v1-snapshot.json), whose exact bytes match `licensing/attributes/v1.json` (SHA-256 `514f88ed795ed13825ba52f2ba39e7eb9da37c86286a64871b2a49606f25e921`). The source selection is `sces/publication.json`, release `bulk-protected-integration-0-2-71`, frozen source commit `7ac62f4e75751d06e0f58e79c55f87c6349d154e`, with 2,019 exact selected claim revisions. SCES remains pinned to `ab26f278422772f2d9e5d4dd016407d14372a710` and bundle SHA-256 `14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce`.

| Active license cohort | Entities | Treatment |
| --- | ---: | --- |
| Prior provisional attribute candidates | 32 | 151 prior candidate pairings reconciled with the independent research findings and the revised questions. |
| Newly assessed software notice/license entries | 3 | EPL-2.0, FSFUL, FSFULLR have six further **provisional** candidate pairings. |
| Creative Commons material-scope review | 45 | Selected term claims are retained with exact refs and scopes. No software-question projection is made. |
| GFDL document-scope review | 3 | Selected term claims are retained; no compiled-software/source-code projection is made from Transparent/Opaque Document rules. |
| Documentary claims only | 5 | No selected term-predicate claim. |
| Identity and membership only | 454 | No selected term-predicate claim. |

Thus **83** active licenses have selected term-predicate claims. The first research map covered 32, so the remaining cohort was **51**, comprising three new software entries and 48 material-scope reviews. The 83 figure is a total, not an additional 83. The census contains 157 provisional candidate pairings and **zero** selected normalized SCES attribute claims. All 16,260 license–attribute cells are represented by a fixed 30-character state string in vocabulary order. `0` means unresolved in this inventory; it never means an express absence or prohibition. The sparse nonzero cells record 131 unreviewed candidates, five needing narrowing, seven with independent semantic support only, and 12 old projections rejected for their old question. Several candidate claims share a cell, so cell totals differ from pairing totals.

## Newly assessed candidate bindings

These are suggestions for a *future* normalized claim or reviewed output mapping, not SCES verification dispositions or production bindings.

| License and selected claim | Candidate attribute | Exact limit and evidence status |
| --- | --- | --- |
| EPL-2.0, `epl-20-secondary-license-conditions@1` | `special_exception=permit` | Section 3.2(a) secondary-license route only: the Program in Source Code form is combined with separately filed Secondary License material and the initial Contributor attached Exhibit A. The selected claim also points to the section 2(e), definition, and agreement-copy limits. **Vocabulary fit still needs review:** this is an alternate route under conditions, and may need a more precise question than “exception.” |
| FSFUL, `fsful-configure-script-grant@1` | `modify_software=conditional`; `share_modifications=conditional`; `copyright_grant=conditional` | The grant applies to the configure script actually governed by this notice, not all project files. Exact registered Fedora export bytes were unavailable this execution. |
| FSFULLR, `fsfullr-copying-and-distribution-with-notice@1` | `share_modifications=conditional`; `redistribute_source=conditional` | Copying or distribution, with or without modification, requires preservation of the named notice for the file actually governed by it. The selected claim does not specifically establish a binary route; source-form interpretation needs review. Exact registered Fedora export bytes were unavailable. |

For EPL-2.0 I directly inspected the retained publisher artifact `sces/artifacts/eclipse-public-licenses/epl-2.0.txt`: full SHA-256 `0becf16567beb77fa252b7664631dd177c8f9a1889e48995b45379c7130e5303`; cited bytes `[6400,6923)` SHA-256 `82f7bfa47e60385bf84569bac09c04831329ed4f644be67f4be2f409ecdc1fbb` (`functions.exec` output `b09e0c`). I independently opened [the Eclipse Foundation plain text](https://www.eclipse.org/org/documents/epl-2.0/EPL-2.0.txt) through the web tool (`turn20view0`). Those observations support a *provisional research interpretation*, not a new SCES source-verification record.

For FSFUL/FSFULLR I directly opened [Fedora's license page](https://fedoraproject.org/wiki/Licensing/FSF_Unlimited_License) (`turn24view0`), whose displayed content includes the two operative snippets and a link identifying `oldid=310966`. The registered `Special:Export` route and oldid link returned web errors (`turn19view0`, `turn22view0`, `turn25view0`); I could not recalculate registered source SHA-256 `996b4ba87c4123d548f12185c6df9849c65aabb0b78d9bc9222bcd4c6da474d7`. The exact source dependency is `fedora-fsf-unlimited-license-export-reference@3`, with claim-level byte ranges in `fsful-configure-script-grant-source-1@1` and `fsfullr-copying-and-distribution-with-notice-source-1@1`. The unavailable export is an acquisition limit, not a negative finding about the notices.

## Reconciliation with independent research

The independent semantic review of the first 17 bindings found eight claim-level projections supportable only within their stated bounds, six requiring narrowing, and three rejected under the earlier questions. This census records those findings as **research states only**. It moves ECL-2.0 NOTICE content from broad `give_attribution` to the new `carry_notice_attributions` question, OpenLDAP name promotion from `trademark_use` to `promotional_name_use`, and PolyForm's providing-conduct clauses from `competing_product_use` to `provide_competing_product`. Those new-question mappings are unreviewed. The old projections remain marked `X` for traceability. Shield still requires review of the new-product, discontinued-product and business-sale provisions; Perimeter's marketing route differs from an ordinary in-product use question. The [independent review](attribute-independent-review.md) remains the precise finding record.

## Priority and unresolved coverage

1. Review the EPL-2.0 secondary-license candidate against the exact `special_exception` question. The source was inspected, but the question may be too broad.
2. Reacquire the exact Fedora `Special:Export` bytes for FSFUL/FSFULLR and independently assess the bounded file-notice candidates. No exact capture or SCES receipt is supplied here.
3. Review new `carry_notice_attributions`, `promotional_name_use`, and `provide_competing_product` questions against the already selected claim scopes. They were introduced after the first independent review.
4. For the 45 Creative Commons and three GFDL entities, decide whether the product needs a separately scoped content/document questionnaire. Existing CC claims concern Licensed Material and Adapted Material, and GFDL claims concern Documents and Transparent/Opaque copies. The local CC BY-NC-ND 4.0 and GFDL 1.3 texts were inspected (`functions.exec` outputs `efec96` and `3088b8`); those examples confirm the material vocabulary, while each edition still needs its own applicability assessment. The JSON preserves every selected term claim reference for these 48 entities.
5. The other 459 active licenses lack selected term claims in this selection. Identity, SPDX membership, or a documentary comparison cannot be converted into a semantic option. They remain unresolved across the 30 questions until separately researched and qualified.

No production `licensing/attribute-bindings/v1.json`, SCES record, publication selection, or release artifact was changed. The matrix is a research census and must not be interpreted as license advice or an active recommendation table.
