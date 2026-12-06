# Canonical crosswalk scope repair — 2026-12-05

The 0.2.64 draft release failed the Ubuntu registry schema check because 21 canonical entity crosswalk scopes omitted fields present in their exact selected SCES claims. Eighteen were from the UUIDv4 entity correction and three from the subsequent complete original-source cohort. The claims, evidence, candidate dispositions, and entity identities were unaffected.

The repaired crosswalk scopes are derived from the already independently reviewed claim records. Each canonical scope now equals its selected claim scope after the pinned `data-revision` dimension is applied. The correction map is retained in the D: qualification workspace as `crosswalk-scope-repair-map.json` with SHA-256 `c03894427697bd6e14696e480f617947414c0c4f836959bc13d9a74e1f47f0e5`. It is a reproducible comparison of the prior draft release payload and canonical records, not a new source judgment.

The repository's `_bind_payload` check bound all 1,831 selected claims against the repaired canonical entities before rebuilding the draft release. The previous unmerged release build is superseded; the replacement must pass the full pinned SCES builder and protected CI checks before integration.
