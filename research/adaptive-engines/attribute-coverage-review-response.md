# Response to independent attribute census challenge

The independent review confirmed the 542-license, 30-attribute census and exact
selected term-claim references, then identified an unreachable follow-up:
`share_modifications` required `modify_software=permit`, despite a conditional
modification grant being a valid reason to ask about sharing changed versions.

The versioned question definition now activates `share_modifications` after
either `permit` or `conditional` on `modify_software`. A regression test checks
both routes and the prohibition route. The census was regenerated against
the revised vocabulary (SHA-256
`514f88ed795ed13825ba52f2ba39e7eb9da37c86286a64871b2a49606f25e921`)
and retains 157 provisional pairings, 143 distinct candidate cells, and zero
selected normalized attribute claims. The independent count review predates
this one-field correction; its arithmetic was recomputed after the correction
by the census script and selection test, not independently re-reviewed.

The FSFULLR pairing still needs a qualified modification predecessor and a
source-form bridge; the EPL secondary-license pairing needs vocabulary fit
review; and the registered Fedora export bytes need reacquisition. These
remain research candidates only. No production attribute binding was added.
