# Stage 1 investigation completion

Stage 1 investigation is complete for all 840 candidates in the frozen discovery census. The independent audit records 840 exact protected candidate objects, 840 verified evidence routes and 840 verified investigation links, with zero exceptions. The audit used protected base `c131b43d6fe7a4e3d40e108fcce8e2c502236a6f` and the recorded PR #40 preview `f6f432f5469b9ff37057b50eb85b84265728817b`.

The repository contains the [frozen ledger](stage1-candidate-execution-view.json) and [original independent audit](stage1-independent-audit.json), along with the frozen candidate objects and disposition records needed for census replay. The ledger SHA-256 is `ee7ca954dbd6c589954ccabbded5dc495852532b99ee5a73909d65dd74a5fbfc`. The original audit SHA-256 is `636e8130a7c4121c59494bc947de53b2ace6c9f3b68992e4294a29bd0d5e1943`.

The [evidence custody record](stage1-evidence-custody.json) identifies the protected archive by SHA-256 and locates the original independent audit trace, procedure, replay reports and source receipts. Software Commons retains the archive in its protected evidence store and stages it for both independent integration reviews. Packet replay uses that archive. Canonical adjudication and claim qualification retain the statuses and limits recorded at the audit cutoff.
