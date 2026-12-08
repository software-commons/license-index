# Invalidated interim 0.2.70 coverage cutoff

The frozen source checkpoint f0a743c6d0996791cd6f0dc820f844c87db88208 recorded registry/coverage/snapshots/2026-12-06-bulk-source-73-0-2-70.json. Its sces/publication.json named bulk-source-73-0-2-70, but that commit has neither sces/releases/bulk-source-73-0-2-70/claims.json nor its qualification.json. Its recorded 2,019 selected claims and 792 accepted entities therefore cannot be credited as a qualified selection at that cutoff.

The original snapshot remains byte for byte at its registry path because it is the exact predecessor named by the later coverage checkpoint. Its original Git blob is d1bc82bba883f615b5e06a4b68d6f690178d350f, and its SHA-256 is e918ca823ed553adfd705c3b2b799a6f4f77d13a5b822867fbb37486f817a68e. The retained archival copy and introducing commit remain reachable. The machine-readable erratum pins the missing release files and the later corrected checkpoint.

At the original commit, the discovery and research assessment fields reproduce from the frozen inputs. The 792 entity files exist structurally, but their selected qualification is not accepted from this cutoff. The later checkpoint at 8c93d43bd2d4de49a727663acc1614827f3288b0 contains the release files and is replayed normally. The active 0.2.71 selection is independently validated. This correction does not add or requalify claims.

Historical SCES transition replay also checks the original commit, frozen snapshot blob, missing release files, and named publication before skipping this invalid transition. It requires the corrected 8c93d43bd2d4de49a727663acc1614827f3288b0 commit to precede the replay target, then qualifies the corrected release through the normal SCES validator. The skipped transition contributes no qualified claims.
