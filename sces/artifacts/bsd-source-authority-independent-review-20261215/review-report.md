# Independent BSD source-authority correction review

Reviewed correction commit: `3debd99959b774c09f814c3762984303cb747e39`.
Pinned standard: SCES-1.0 `ab26f278422772f2d9e5d4dd016407d14372a710`.

**Finding: pass, limited to the exact OSI documentary-template editions.** I independently reopened the official [BSD-2-Clause](https://opensource.org/license/bsd-2-clause) and [BSD-3-Clause](https://opensource.org/license/bsd-3-clause) pages and reacquired the corresponding OSI API responses. The responses were 4,998 and 5,285 bytes with SHA-256 `0972932428185a111651396e33aef28bc20d2a4f97528766944220f8cd5b6ba9` and `fb86d668744c02136d24ada4078f883490c18791694fdfde15f999de8160f32a`, respectively. Both contain the operative grant, redistribution conditions, and disclaimers; the three-clause edition also contains the name-endorsement restriction.

The exact operative license text can act as the governing specification for the terms of that publisher reference template. It does not establish that a particular software work adopted the template, who owns that work, whether extra terms apply, or the legal effect of any use. Those limits are material to interpreting the source role.

The correction changes only `role` from `official-documentation` to `governing` in the two source revision 1 records. Before and after raw record SHA-256 values match the correction artifact:

| Edition | Before | After |
| --- | --- | --- |
| BSD-2-Clause | `75938fe290e57476ff84619f7759de4c3043c099f86fda0b6b6ddff35445c560` | `6fb05c617347190f0b939cfac65d894887f41e77b4ae9bc3d96080f8b6759c15` |
| BSD-3-Clause | `83a90be7deb927ff96e86d970379f5b8dc4ac2073ed4053569d84d088fca1987` | `bd5d15da42362c29217b2d4f782106c4270d70fa173a9c1d61c502e3ce427e2e` |

No other parsed source field changed. Neither source record exists at trusted predecessor `ebe997dd52518401df409a6530caed53d16cefa1`; its 0.2.84 publication selected neither. This is a documented correction of unpublished draft source classification. It would be inappropriate as an in-place rewrite of an already selected or protected record.

This note reviews source authority and correction integrity only. Claim semantics, method reproduction, disposition eligibility, and publication still require their separate gates.
