# 0.2.70 coverage checkpoint erratum

The immutable coverage snapshot introduced at Git commit
`f0a743c6d0996791cd6f0dc820f844c87db88208` labels the 0.2.70
selection `qualified-selection`. That label was premature: the commit did not
contain the selected release's `claims.json` or `qualification.json`. It was a
record of the selected inventory and coverage assessment, not proof that the
SCES qualification had completed at that cutoff.

The exact publication blob (`6fbc3db9085ee621cd005f11e98b63a4cad3ec7e`)
and every candidate and entity blob were unchanged through
`1ea2ad6d0ee877ef596088e054065327a9d9cf68`, which committed both generated
0.2.70 artifacts after the six existing legacy claims received their
precommitted research and independent-review remedies. The pinned SCES
validator independently checks that later commit, its first-parent release
transition, frozen source, selected claims, verification records and generated
artifact bytes. Historical coverage replay uses those *later qualified claims*
to test the earlier coverage counts. It does not assert that qualification
existed at `f0a743c6`.

Both Git commits, the original snapshot blob
`d1bc82bba883f615b5e06a4b68d6f690178d350f`, and the source-call custody
remain unchanged. The exception is pinned to these exact commits and blobs in
`tools/distribution.py`. All other historical checkpoints continue to require
qualification at their own recorded cutoff.
