# Stage 1 investigation ledger

The frozen ledger records an investigation entry for all 840 candidates in the discovery census. A repository replay verified the 840 stable candidate IDs, candidate objects, and recorded dispositions at protected base `c131b43d6fe7a4e3d40e108fcce8e2c502236a6f`. It also checked the ledger's route labels and state counts.

The workspace audit reported verification of all 840 investigation links. Of the archived rows, 642 point to locally retained research packets. The repository carries their fingerprints. A repository reader can reproduce the census and ledger checks. Reproducing the packet checks requires the retained workspace evidence.

The [frozen ledger](stage1-candidate-execution-view.json) has SHA-256 `ee7ca954dbd6c589954ccabbded5dc495852532b99ee5a73909d65dd74a5fbfc`. The [repository integrity audit](stage1-independent-audit.json) has SHA-256 `39b9fc2a16871d51831c6a974f10d76d75bdb00ce56e380721db1de94011e492`. Canonical adjudication and claim qualification have separate evidence requirements.
