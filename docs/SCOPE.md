# Scope and identities

Software Commons License Index owns records for software licensing instruments, including governing terms for code, relevant documentation and data, exceptions, public-domain dedications, and related notices. It includes historical editions and publicly documented source-available and proprietary terms when suitably sourced. The application can compose reviewable custom-license drafts from separately qualified, reusable clauses; those drafts are user outputs, not admitted canonical instruments. Project-specific compliance, blanket compatibility verdicts, dependency security, legal certification, and unconstrained custom contract drafting are outside the scope.

| Record | Admission criterion |
| --- | --- |
| License | A grant or licence with an identifiable text and edition, supported by a controlling source. |
| License exception | An additional permission or documented modification to a base license, with the affected editions supported separately. |
| Related legal instrument | A distinct dedication, mark, notice, or conditional term with a documented connection to software licensing. |
| License family | A documented lineage that helps resolve several instruments. Member-level claims have their own evidence. |

Discovery uses `registry/candidates/<shard>/<id>.json`. Accepted entities use `registry/entities/<shard>/<id>.json`. Both allocate independent UUIDv4 values represented as 32 lowercase hexadecimal characters, sharded by the first two characters. A discovery ID stays attached to its original lead. An accepted entity needs a new opaque ID and an exact independently supported identity claim. Record the permanent discovery IDs in the entity's `candidate_ids` and retain those candidate records. Each listed ID needs a selected SCES claim for its association with the entity. SPDX crosswalks and linked SPDX candidates must match in both directions on the exact identifier, list kind, data commit, and release. Match a retained origin at the frozen SCES source commit and in the current discovery ledger. Names, editions, classifications, SPDX identifiers, aliases, and relationships never determine a file path.

A publisher crosswalk uses the exact retained source URL as `origin`, its identifier as `key`, and the publisher representation's `sha256:` digest as `revision`. The selected identity claim binds `scope.discovery-origin` to the `sha256:` digest of the canonical record containing `candidate_id` and `origin`. Serialize that record as UTF-8 JSON with sorted keys, compact separators, unescaped non-ASCII characters, and one final LF. Use the same publisher origin present in both the frozen and retained ledgers.

A retained publisher lead keeps its origin kind, exact identifier, and any already recorded revision. Enrich a lead by appending the previous origin to its history and recording the more precise source or description. Allocate a separate discovery ID for a different lead.

Accept or merge identities only with qualified evidence for the instrument boundary, authority, edition, and applicable external identifiers. Clarify whether a deprecated SPDX identifier denotes a distinct text, an expression, or an identifier reassignment. Preserve earlier identifiers and decisions. A candidate lookup returns the upstream assertion and identifies its status. Factual canonical attributes require exact SCES claim revisions.

Discovery lookup matches case-insensitive identifiers across SPDX and publisher leads. When an identifier matches multiple records, find the exact candidate UUID with `license-index --json search QUERY` and use it for lookup or installation.

SPDX governs membership and identifiers in its own list. License publishers govern their instruments and can issue guidance. OSI and FSF own their respective approval and classification decisions. A source reference from SPDX is a discovery lead. Membership, source availability, approval, redistribution rights, and installation eligibility require separate assessments.

The index owns its data model and crosswalk decisions. External Software Commons targets specify the owning repository in `index`, the owner's exact canonical identifier in `id`, and an immutable `revision`. Resolve a target using the owning repository's published schema and record layout.

- For a full Git commit, fetch that commit from the owning repository and read the canonical record for the exact `id` in that tree.
- For `sha256:<hex>`, find the matching digest in a versioned release checksum manifest published by the owning repository. Use the manifest's path or asset name to retrieve the canonical registry export from that exact release. The digest covers the complete export file as distributed, before parsing or reserializing the JSON. Hash the downloaded bytes, then locate the exact `id` in the verified export.

Keep the relationship provisional if the owner has no manifest locating the digest, the bytes fail verification, or the pinned revision does not resolve to exactly one canonical record. Working branches and provisional records are ineligible as published targets.

Qualified `show` uses the active selection validated against the pinned SCES policy. Look up an exact opaque entity ID or a case-insensitive canonical name or alias. An ambiguous name or alias requires an opaque ID. Incoming local relationships are derived from the selected records that own those relationships and retain their claim references and scope. The domain schema defines the qualified lookup and export responses. [CLI reference](CLI.md) · [Registry schema](../schemas/domain/registry-v1.schema.json)
