# Independent BSD rendered-source and grant-modality review

Reviewed commit: `01733bd3b709b7a71fcb219698465e7dc6b8e654`; pinned SCES-1.0: `ab26f278422772f2d9e5d4dd016407d14372a710`.

**Pass, within exact documentary-template scope.** I reopened OSI's official [BSD-2-Clause](https://opensource.org/license/bsd-2-clause) and [BSD-3-Clause](https://opensource.org/license/bsd-3-clause) pages. Each displayed notice expressly says that redistribution and use in source and binary forms, with or without modification, are permitted subject to the listed conditions. The four changed use/modify claim records themselves have `permitted` modality. Changing only those four publisher-dependency citation modalities from `conditional` to `permitted` aligns the cited opening grant with those claim modalities; it does not remove the separately recorded redistribution conditions.

The exact displayed operative notices can be `governing` for the two OSI documentary-template editions. Neither source role nor these grants establish a particular work's adoption, ownership, added rights, or work-specific legal effect. Both rendered-source records were introduced after trusted predecessor `ebe997dd52518401df409a6530caed53d16cefa1` and were absent there.

The correction commit changes exactly six parsed fields: two source `/role` values (`official-documentation` to `governing`) and four dependency `/citation/modality` values (`conditional` to `permitted`). I checked all six old/new raw record SHA-256 values against `sces/artifacts/bsd-remaining-metadata-correction-20261215/correction.json`; all match. No locator, source identity, citation locator, dependency basis, claim statement, or condition changed.

This is an independent authority and modality audit of unpublished draft metadata. It does not certify method reproduction, all claim semantics, release selection, or protected integration.
