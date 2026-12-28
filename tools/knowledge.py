"""Read scoped evidence from approved checkouts or explicitly untrusted offline archives."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import re

from .licensing_framework import (KnowledgeSnapshot, read_licensing_json, _declared_attribute_bindings,
                                  choice_notices, load_category_prompts, load_definitions)
from .records import DataError, decode, encode, require

DEFINITIONS = "licensing/attributes/v1.json"
BINDINGS = "licensing/attribute-bindings/v1.json"
ARCHIVED_SNAPSHOT = "licensing/qualified-snapshot-v1.json"
ARCHIVED_CLAIMS = "licensing/selected-claims-v1.json"
ARCHIVED_ENTITIES = "licensing/qualified-entities-v1.json"
ARCHIVED_MANIFEST = "licensing/qualified-snapshot-manifest-v1.json"


def _checked_offline_clause_provenance(manifest, clauses_raw, entities_raw=None,
                                       records=None):
    from .clause_records import assemble_clause_catalog, clause_records_digest

    require(isinstance(manifest, dict)
            and isinstance(manifest.get("clauses_sha256"), str)
            and (clause_records_digest(clauses_raw, records) if records
                 else sha256(clauses_raw).hexdigest()) == manifest["clauses_sha256"],
            "offline clause catalog integrity check failed")
    require(entities_raw is not None
            and isinstance(manifest.get("qualified_entities_sha256"), str)
            and sha256(entities_raw).hexdigest() == manifest["qualified_entities_sha256"],
            "offline qualified entity integrity check failed")
    # A matching digest proves byte consistency, not that the catalog header
    # is parseable or has the supported structure.
    assemble_clause_catalog(clauses_raw, records or {})
    entities = decode(entities_raw)
    require(isinstance(entities, list), "invalid offline qualified entities")
    return entities


def _checked_archived_entities(snapshot, entities, selected):
    """Reconcile archived candidate identity and crosswalks to exact claims."""
    from .qualification import _binding_specs, _validate_entities, _validate_target

    require(isinstance(entities, list), "invalid offline qualified entities")
    by_id = {}
    bound_keys = set()
    for entity in entities:
        require(isinstance(entity, dict) and isinstance(entity.get("id"), str)
                and entity["id"] not in by_id,
                "invalid or duplicate offline qualified entity")
        by_id[entity["id"]] = entity
    _validate_entities(by_id)
    for entity in entities:
        try:
            specs = list(_binding_specs(entity))
        except (KeyError, TypeError, IndexError, ValueError) as error:
            raise DataError("invalid offline qualified entity binding") from error
        for reference, predicate, value, scope in specs:
            key = reference["id"], reference["revision"]
            bound_keys.add(key)
            claim = selected.get(key)
            require(isinstance(claim, dict)
                    and claim.get("subject") == "e-" + entity["id"]
                    and claim.get("predicate") == predicate
                    and claim.get("value") == value
                    and claim.get("scope") == scope
                    and (predicate not in {"instrument-identity", "spdx-membership",
                                           "clause-identity", "composition-profile-identity"}
                         or claim.get("polarity") == "affirmative"),
                    "offline entity binding differs from selected claim")
    # Checking only retained entity bindings permits matching omissions from
    # the entity and projection while the exact selected claim remains. Two
    # historical exception statements use plain license names and are not
    # canonical relation records; structural relation values are.
    entity_predicates = {"instrument-identity", "spdx-membership",
                         "clause-identity", "composition-profile-identity"}
    relation_predicates = {"exception-relationship", "historical-relationship",
                           "cross-index-relationship"}
    for key, claim in selected.items():
        predicate = claim.get("predicate")
        if predicate in entity_predicates:
            require(key in bound_keys,
                    "offline selected entity binding missing from qualified entities")
        elif predicate in relation_predicates:
            value = claim.get("value")
            if not isinstance(value, str):
                continue
            _, separator, target = value.partition(":")
            if separator and target.startswith("{"):
                try:
                    parsed = decode(target.encode("utf-8"))
                except (ValueError, UnicodeError):
                    continue
                if isinstance(parsed, dict) and ("id" in parsed or "index" in parsed):
                    require(key in bound_keys,
                            "offline selected relationship missing from qualified entities")
    for entity in entities:
        for relation in entity["relations"]:
            _validate_target(relation["target"], entity, relation["type"], by_id)
    active = {key: row for key, row in by_id.items()
              if row.get("kind") == "license" and row.get("state") == "active"}
    # The entity file cannot define its own completeness. A selected active
    # canonical identity still requires an offline candidate, even if it has
    # no projected licensing facts or incoming relationship.
    selected_active = set()
    for claim in selected.values():
        if (claim.get("predicate") != "instrument-identity"
                or claim.get("polarity") != "affirmative"
                or not isinstance(claim.get("value"), str)):
            continue
        try:
            identity = decode(claim["value"].encode("utf-8"))
        except (ValueError, UnicodeError):
            continue
        if (isinstance(identity, dict)
                and identity.keys() == {"kind", "name", "state"}
                and identity["kind"] == "license" and identity["state"] == "active"
                and isinstance(claim.get("subject"), str)
                and claim["subject"].startswith("e-")):
            selected_active.add(claim["subject"][2:])
    require(set(active) == selected_active,
            "offline active license population differs from selected identity claims")
    candidates = snapshot["candidates"]
    require(len(candidates) == len(active)
            and {row.get("id") for row in candidates} == set(active),
            "offline candidates differ from qualified license entities")
    for candidate in candidates:
        entity = active[candidate["id"]]
        expected_ids = sorted({item["key"] for item in entity["crosswalks"]
                               if item.get("origin") == "spdx"})
        require(candidate.get("name") == entity["name"]
                and candidate.get("edition") == entity.get("identity_scope", {}).get("edition", "")
                and candidate.get("identifiers") == expected_ids,
                "offline candidate identity or SPDX keys differ from qualified entity")



# Exact claim shape from pinned SCES v1.0 contracts.schema.json, SHA-256
# 574956395247de677332da8e2cec19453bd34cf0497b40c31280b202cfd8630c.
# This bounded standard-library check runs in extracted offline distributions.
_SCES_KEY = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
_SCES_SCOPE_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+:-]*\Z")
_SCES_PATH = re.compile(r"[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)+\Z")
_SCES_MODALITIES = {"required", "prohibited", "permitted", "optional",
                    "conditional", "implementation-defined", "unspecified",
                    "descriptive"}


def _checked_sces_claim(claim):
    required = {"kind", "id", "revision", "subject", "predicate", "statement",
                "value", "category", "modality", "polarity", "scope",
                "conditions", "limitations", "risks", "corroboration_required",
                "revalidation"}
    optional = {"primary_unavailable", "derivation", "method"}
    require(isinstance(claim, dict) and required <= claim.keys()
            and claim.keys() <= required | optional,
            "archived selected claim violates pinned SCES claim contract")
    require(claim["kind"] == "claim"
            and all(isinstance(claim[name], str) and _SCES_KEY.fullmatch(claim[name])
                    for name in ("id", "subject", "predicate"))
            and type(claim["revision"]) is int and 1 <= claim["revision"] <= 2147483647
            and isinstance(claim["statement"], str) and claim["statement"].strip()
            and type(claim["value"]) in (str, int, bool)
            and isinstance(claim["category"], str)
            and claim["category"] in {"normative", "documented", "implemented",
                                      "historical", "descriptive", "reported",
                                      "observed", "derived"}
            and isinstance(claim["modality"], str)
            and claim["modality"] in _SCES_MODALITIES
            and isinstance(claim["polarity"], str)
            and claim["polarity"] in {"affirmative", "documented-absence",
                                      "observed-absence"}
            and isinstance(claim["scope"], dict) and bool(claim["scope"])
            and all(isinstance(key, str) and _SCES_KEY.fullmatch(key)
                    and isinstance(value, str) and _SCES_SCOPE_VALUE.fullmatch(value)
                    for key, value in claim["scope"].items())
            and type(claim["corroboration_required"]) is bool,
            "archived selected claim violates pinned SCES claim contract")
    for name in ("conditions", "limitations"):
        rows = claim[name]
        require(isinstance(rows, list)
                and all(isinstance(row, str) and row.strip() for row in rows)
                and len(rows) == len(set(rows)),
                "archived selected claim violates pinned SCES claim contract")
    risks = claim["risks"]
    require(isinstance(risks, list)
            and all(isinstance(risk, str) for risk in risks)
            and len(risks) == len(set(risks))
            and set(risks) <= {"identity-merge", "normative-semantics",
                               "compatibility", "security", "cross-index"},
            "archived selected claim violates pinned SCES claim contract")
    for name in ("primary_unavailable", "derivation"):
        require(name not in claim or (isinstance(claim[name], str)
                                      and claim[name].strip()),
                "archived selected claim violates pinned SCES claim contract")
    if "method" in claim:
        method = claim["method"]
        require(isinstance(method, dict) and method.keys() == {"path", "sha256"}
                and isinstance(method["path"], str)
                and _SCES_PATH.fullmatch(method["path"])
                and isinstance(method["sha256"], str)
                and re.fullmatch(r"[0-9a-f]{64}", method["sha256"]),
                "archived selected claim violates pinned SCES claim contract")
    revalidation = claim["revalidation"]
    require(isinstance(revalidation, dict)
            and revalidation.keys() == {"due", "triggers"}
            and isinstance(revalidation["due"], str)
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",
                             revalidation["due"])
            and isinstance(revalidation["triggers"], list)
            and bool(revalidation["triggers"])
            and all(isinstance(row, str) and row.strip()
                    for row in revalidation["triggers"])
            and len(revalidation["triggers"]) == len(set(revalidation["triggers"])),
            "archived selected claim violates pinned SCES claim contract")
    try:
        datetime.strptime(revalidation["due"], "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise DataError("archived selected claim violates pinned SCES claim contract") from exc


def _checked_archived_claim_graph(dependencies_by_claim):
    graph = {key: tuple((edge["basis"]["id"], edge["basis"]["revision"])
                        for edge in edges if edge["basis"]["kind"] == "claim")
             for key, edges in dependencies_by_claim.items()}
    done = set()
    active = set()
    for root in graph:
        if root in done:
            continue
        stack = [(root, iter(graph[root]))]
        active.add(root)
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                active.remove(node)
                done.add(node)
                stack.pop()
            elif child in active:
                raise DataError("archived selected claim provenance-cycle")
            elif child not in graph:
                # A separately qualified premise may be absent from the
                # publication selection, so its outgoing graph is unavailable.
                continue
            elif child not in done:
                active.add(child)
                stack.append((child, iter(graph[child])))


def finding_claims(fact):
    """Return the exact selected claims needed to interpret a recorded finding."""
    binding = fact["projection"]
    if binding.get("kind") == "reviewed-binding":
        return fact["claim"], binding.get("mapping_claim")
    require(binding.get("kind") == "direct-tagged-claim" and "mapping_claim" not in binding,
            "invalid projection for a directly tagged claim")
    return (fact["claim"],)


def _check_archived_evidence(raw_snapshot, raw_claims, raw_entities):
    """Validate the archive graph and release its temporary indexes before replay."""
    require(isinstance(raw_snapshot, dict) and raw_snapshot.keys() == {
                "revision", "qualification", "source_commit",
                "question_vocabulary_qualification", "definitions", "candidates"}
            and isinstance(raw_snapshot["candidates"], list)
            and isinstance(raw_claims, list),
            "invalid offline snapshot contract or selected claim inventory")
    require(raw_snapshot["question_vocabulary_qualification"] != "synthetic",
            "offline archive cannot claim synthetic question vocabulary")
    from .generated_schema import validate_licensing_snapshot
    from .records import SCHEMA_ROOT
    validate_licensing_snapshot(raw_snapshot, SCHEMA_ROOT)
    selected = {}
    selected_ids = set()
    archived_dependencies = {}
    dependency_keys = set()
    for row in raw_claims:
        require(isinstance(row, dict) and row.keys() == {"claim", "dependencies"},
                "archived selected claim row lacks exact claim and dependencies")
        claim = row["claim"]
        _checked_sces_claim(claim)
        key = claim["id"], claim["revision"]
        require(claim["id"] not in selected_ids,
                "archived release-duplicate-claim")
        selected_ids.add(claim["id"])
        selected[key] = claim
        dependencies = row["dependencies"]
        require(isinstance(dependencies, list),
                "invalid archived selected dependencies")
        archived_dependencies[key] = dependencies
        owner = {"kind": "claim", "id": key[0], "revision": key[1]}
        for dependency in dependencies:
            require(isinstance(dependency, dict)
                    and {"kind", "id", "revision", "claim", "basis", "relation"}
                        <= dependency.keys()
                    and dependency.keys() <= {"kind", "id", "revision", "claim",
                                              "basis", "relation", "citation"}
                    and dependency.get("kind") == "dependency"
                    and isinstance(dependency.get("id"), str)
                    and _SCES_KEY.fullmatch(dependency["id"])
                    and type(dependency.get("revision")) is int
                    and 1 <= dependency["revision"] <= 2147483647
                    and isinstance(dependency.get("claim"), dict)
                    and dependency["claim"].keys() == {"kind", "id", "revision"}
                    and dependency["claim"].get("kind") == "claim"
                    and isinstance(dependency["claim"].get("id"), str)
                    and _SCES_KEY.fullmatch(dependency["claim"]["id"])
                    and type(dependency["claim"].get("revision")) is int
                    and 1 <= dependency["claim"]["revision"] <= 2147483647
                    and dependency["claim"] == owner
                    and isinstance(dependency.get("relation"), str)
                    and dependency.get("relation") in {
                        "support", "counterevidence", "context", "premise", "corroboration"}
                    and isinstance(dependency.get("basis"), dict)
                    and dependency["basis"].keys() == {"kind", "id", "revision"}
                    and isinstance(dependency["basis"].get("kind"), str)
                    and dependency["basis"].get("kind") in {"source", "claim"},
                    "archived selected dependency lacks its exact owner, role or basis")
            dependency_key = dependency["id"], dependency["revision"]
            require(dependency_key not in dependency_keys,
                    "archived selected dependency duplicate-id")
            dependency_keys.add(dependency_key)
            if dependency["basis"]["kind"] == "claim":
                require(dependency["relation"] in {"premise", "context", "counterevidence"}
                        and "citation" not in dependency,
                        "archived claim dependency has an invalid citation or role")
                continue
            citation = dependency.get("citation")
            require(dependency["relation"] != "premise"
                    and isinstance(citation, dict)
                    and citation.keys() >= {"locator", "modality"}
                    and citation.keys() <= {"locator", "modality", "start", "end", "sha256"}
                    and isinstance(citation["locator"], str) and citation["locator"].strip()
                    and isinstance(citation["modality"], str)
                    and citation["modality"] in {
                        "required", "prohibited", "permitted", "optional", "conditional",
                        "implementation-defined", "unspecified", "descriptive"},
                    "archived source dependency requires a structured citation")
            span = {"start", "end", "sha256"} & citation.keys()
            require(not span or (span == {"start", "end", "sha256"}
                    and type(citation["start"]) is int and citation["start"] >= 0
                    and type(citation["end"]) is int and citation["end"] > citation["start"]
                    and isinstance(citation["sha256"], str)
                    and re.fullmatch(r"[0-9a-f]{64}", citation["sha256"])),
                    "archived source dependency has an invalid citation span")
    for dependencies in archived_dependencies.values():
        for dependency in dependencies:
            basis = dependency["basis"]
            require(isinstance(basis.get("id"), str)
                    and _SCES_KEY.fullmatch(basis["id"])
                    and type(basis.get("revision")) is int
                    and 1 <= basis["revision"] <= 2147483647,
                    "archived selected dependency has an invalid basis reference")
            # A qualified premise need not itself be selected for publication.
            # The archived edge records its identity; only selected claims can
            # be inspected for cycles or replayed as projected attributes.
    _checked_archived_claim_graph(archived_dependencies)
    _checked_archived_entities(raw_snapshot, raw_entities, selected)
    notices = choice_notices(raw_entities, raw_claims)
    fact_fields = {"state", "conditions", "applicability", "scope", "claim",
                   "statement", "limitations", "sources", "qualification", "projection"}
    for candidate in raw_snapshot["candidates"]:
        require(isinstance(candidate, dict) and isinstance(candidate.get("facts"), dict),
                "invalid offline snapshot candidate")
        require(candidate.get("choice_notice") == notices.get(candidate["id"]),
                "offline choice notice differs from selected evidence")
        for facts in candidate["facts"].values():
            require(isinstance(facts, list), "invalid offline snapshot fact list")
            for fact in facts:
                require(isinstance(fact, dict) and fact.keys() == fact_fields
                        and fact["qualification"] == raw_snapshot["qualification"]
                        and isinstance(fact["projection"], dict)
                        and isinstance(fact["sources"], list),
                        "invalid offline snapshot fact contract")
                term_refs = finding_claims(fact)
                references = list(term_refs)
                references.extend(edge.get("owner_claim") if isinstance(edge, dict) else None
                                  for edge in fact["sources"])
                for reference in references:
                    require(isinstance(reference, dict)
                            and (reference.get("id"), reference.get("revision")) in selected,
                            "offline projection refers to a missing selected claim")
                expected_edges = [
                    {**dependency, "owner_claim": reference}
                    for reference in term_refs
                    for dependency in archived_dependencies[(reference["id"],
                                                             reference["revision"])]
                ]
                require(fact["sources"] == expected_edges,
                        "offline projection sources differ from selected claim dependencies")
                # The term and its reviewed mapping must describe this exact
                # canonical entity, not merely exist somewhere in the archive.
                for reference in term_refs:
                    key = reference["id"], reference["revision"]
                    require(selected[key].get("subject") == "e-" + candidate["id"],
                            "offline projection claim subject differs from candidate")


def _checked_archived_projection(raw_snapshot, raw_claims, raw_entities, *, binding_catalog=None):
    """Check the exact archive contract and claim graph before restoring it."""
    _check_archived_evidence(raw_snapshot, raw_claims, raw_entities)
    # The independent replay below can supply the immutable candidates directly.
    # Restore the vocabulary and metadata through the ordinary archive reader.
    header = {**raw_snapshot, "candidates": []}
    snapshot = KnowledgeSnapshot.from_dict(header, verified_manifest=True)
    # The producer's serializer is the offline schema contract. Its only
    # permitted normalization here is lowering selected evidence to archive
    # observations; missing or extra serialized fields cannot be concealed.
    # Copy only the containers whose qualification changes. Source edges and
    # reviewed mappings can be compared in place without rewriting the input.
    lowered = dict(header)
    lowered["qualification"] = "archive-observation"
    if lowered["question_vocabulary_qualification"] == "selected-sces":
        lowered["question_vocabulary_qualification"] = "archive-observation"
    elif lowered["question_vocabulary_qualification"] == "frozen-source-unselected":
        lowered["question_vocabulary_qualification"] = "unverified"
    require(lowered == snapshot.to_dict(),
            "offline snapshot differs from the published serialization contract")
    if binding_catalog is None:
        # Standalone contract checks have no mapping catalog to replay.
        snapshot = KnowledgeSnapshot.from_dict(raw_snapshot, verified_manifest=True)
    else:
        bindings_raw, catalog_revision = binding_catalog
        require(catalog_revision == decode(bindings_raw).get("knowledge_revision"),
                "offline frozen catalog revision mismatch")
        bindings = _declared_attribute_bindings(bindings_raw, catalog_revision,
                                                selected_claims=raw_claims)
        replay_report = {"repository": "software-commons/license-index",
                         "synthetic": False,
                         "outcome": "structure-and-recorded-review-qualified",
                         "release": snapshot.revision,
                         "source_commit": snapshot.source_commit}
        replayed = KnowledgeSnapshot.from_qualified_export(
            {"release": replay_report, "entities": raw_entities,
             "claims": raw_claims}, snapshot.definitions,
            bindings=bindings, bindings_reviewed=True)
        snapshot = replace(snapshot, candidates=replayed.candidates)
    # Compare every field, including source order, one edition at a time.
    # A whole second frozen inventory and its serialization need not coexist.
    require(len(snapshot.candidates) == len(raw_snapshot["candidates"]),
            "offline projected candidate count differs from archived claim evidence")
    for raw, candidate in zip(raw_snapshot["candidates"], snapshot.candidates, strict=True):
        expected = {**raw, "facts": {
            key: [{**fact, "qualification": "archive-observation"} for fact in facts]
            for key, facts in raw["facts"].items()
        }}
        require(expected == candidate.to_dict(),
                "offline projected facts differ from archived claim evidence"
                if binding_catalog is not None else "offline snapshot differs from the published serialization contract")
    return snapshot


def _check_archived_vocabulary(snapshot, manifest_raw):
    from .qualification import _RC2_RELEASE

    if snapshot.get("revision") == _RC2_RELEASE:
        require(snapshot.get("question_vocabulary_qualification") == "frozen-source-unselected",
                "offline RC2 question vocabulary must remain frozen-source-unselected")
        # The producer wrote these exact projection digests. A replacement
        # sibling manifest cannot select different questionnaire bytes.
        require(sha256(manifest_raw).hexdigest() ==
                "cf1438fec12ccdf56d61848babe1a00e28e0a3d1da109becaf59c00bcac99912",
                "offline projection differs from the pinned RC2 manifest")


def _archive_claims(manifest, report_raw, claims_raw, *, catalog=None, entities=None):
    """Bind development observations to the selected report without granting authority."""
    from .qualification import _verified_archived_claims
    report = decode(report_raw)
    require(isinstance(report, dict) and report.get("repository") == "software-commons/license-index"
            and report.get("dataset") == "license-index" and report.get("synthetic") is False
            and report.get("outcome") == "structure-and-recorded-review-qualified"
            and report.get("release") == manifest["release"]
            and report.get("source_commit") == manifest["source_commit"],
            "offline qualification report differs from snapshot")
    rows = _verified_archived_claims(report, claims_raw, report_raw=report_raw)
    coverage = report.get("coverage")
    require(isinstance(coverage, dict) and type(coverage.get("selected")) is int
            and coverage["selected"] == len(rows), "offline report selection count differs")
    if catalog is not None:
        from .distribution import check_archive_selection
        check_archive_selection(catalog, rows, entities, report=report)
    return rows


def load_knowledge(catalog, policy):
    """Load checked SCES data or explicitly unverified archive observations."""
    if policy is not None:
        from .distribution import validated_knowledge
        return validated_knowledge(catalog, policy)
    from .clause_records import (assemble_clause_catalog, read_clause_record_bytes)
    from .qualification import _exact_file, validate_archived_discovery
    from .records import local_path
    snapshot_path = catalog.root / ARCHIVED_SNAPSHOT
    manifest_path = catalog.root / ARCHIVED_MANIFEST
    require(snapshot_path.is_file() and manifest_path.is_file(),
            "active publication requires --policy with the pinned SCES checkout; "
            "offline bundles need a checked qualified snapshot")
    from .distribution import ARCHIVED_REPORT
    archive_names = (ARCHIVED_REPORT, ARCHIVED_SNAPSHOT, ARCHIVED_CLAIMS, ARCHIVED_ENTITIES,
                     ARCHIVED_MANIFEST, DEFINITIONS, BINDINGS,
                     "licensing/clauses/v1.json")
    archived_bytes = {name: _exact_file(local_path(catalog.root, name))
                      for name in archive_names}
    records = read_clause_record_bytes(catalog.root)
    archived_bytes.update(records)
    raw = archived_bytes[ARCHIVED_SNAPSHOT]
    claims_raw = archived_bytes[ARCHIVED_CLAIMS]
    definitions_raw = archived_bytes[DEFINITIONS]
    bindings_raw = archived_bytes[BINDINGS]
    manifest = decode(archived_bytes[ARCHIVED_MANIFEST])
    clause_header = archived_bytes["licensing/clauses/v1.json"]
    entities_raw = archived_bytes[ARCHIVED_ENTITIES]
    entities = _checked_offline_clause_provenance(manifest, clause_header, entities_raw,
                                                 records)
    clause_bytes = (encode(assemble_clause_catalog(clause_header, records))
                    if records else clause_header)
    require(isinstance(manifest, dict) and manifest.keys() == {
                "schema_version", "status", "release", "source_commit", "sha256",
                "definitions_sha256", "bindings_sha256", "selected_claims_sha256",
                "qualified_entities_sha256", "clauses_sha256"}
            and manifest.get("schema_version") == "1.0.0"
            and manifest.get("status") == "checked-development-projection"
            and manifest.get("sha256") == sha256(raw).hexdigest()
            and manifest.get("selected_claims_sha256") == sha256(claims_raw).hexdigest()
            and manifest.get("definitions_sha256")
            == sha256(definitions_raw).hexdigest()
            and manifest.get("bindings_sha256")
            == sha256(bindings_raw).hexdigest(),
            "offline qualified snapshot integrity check failed")
    selected_claims = _archive_claims(manifest, archived_bytes[ARCHIVED_REPORT], claims_raw,
                                      catalog=catalog, entities=entities)
    raw_snapshot = read_licensing_json(raw)
    require(isinstance(raw_snapshot, dict), "invalid archived snapshot")
    _check_archived_vocabulary(raw_snapshot, archived_bytes[ARCHIVED_MANIFEST])
    catalog_revision = decode(clause_header)["knowledge_revision"]
    snapshot = _checked_archived_projection(
        raw_snapshot, selected_claims, entities,
        binding_catalog=(bindings_raw, catalog_revision))
    del raw_snapshot
    validate_archived_discovery(entities, getattr(catalog, 'candidates', {}))
    definitions = load_definitions(definitions_raw, compile_patterns=False)
    load_category_prompts(definitions_raw, compile_patterns=False)
    # Rehashed sibling manifests are only archive integrity checks. Re-run
    # the selected-claim, entity, and question-reference gates on every
    # assembled clause/rule before accepting or rebundling observations.
    from .clause_library import ClauseLibrary
    ClauseLibrary.validate_archive(decode(clause_bytes), definitions,
                                   selected_claims=selected_claims,
                                   eligible_entities=entities)
    require(snapshot.qualification == "archive-observation" and snapshot.revision == manifest.get("release")
            and snapshot.source_commit == manifest.get("source_commit")
            and snapshot.definitions == definitions,
            "offline qualified snapshot release mismatch")
    object.__setattr__(snapshot, "_catalog_revision", catalog_revision)
    return snapshot, {"release": {"release": snapshot.revision},
                      "claims": [], "entities": [],
                      "archived_publisher_entities": [
                          entity for entity in entities
                          if any(link["origin"].startswith("https://") for link in entity["crosswalks"])],
                      "definitions_bytes": definitions_raw,
                      "clauses_bytes": clause_bytes,
                      "archived_claims_count": len(selected_claims),
                      "archived_bytes": archived_bytes}
