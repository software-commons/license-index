"""CLI presentation for the evidence-qualified licensing engines."""

from __future__ import annotations

from dataclasses import replace
from decimal import InvalidOperation
from datetime import datetime
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from .licensing_framework import (KnowledgeSnapshot, DEFAULT_DECISION_LABELS,
                                  exact_json_number, _licensing_json, load_attribute_bindings,
                                  choice_notices, load_category_prompts, load_definitions)
from .records import DataError, decode, encode, require, unique_fields
from .selection_engine import (
    SelectionSession, _context_comparisons, _edition_words, _focus_context, _matching_descriptions, _opposing_terms,
    _question_direction, _requested_term,
)


DEFINITIONS = "licensing/attributes/v1.json"
BINDINGS = "licensing/attribute-bindings/v1.json"
ARCHIVED_SNAPSHOT = "licensing/qualified-snapshot-v1.json"
ARCHIVED_CLAIMS = "licensing/selected-claims-v1.json"
ARCHIVED_ENTITIES = "licensing/qualified-entities-v1.json"
ARCHIVED_MANIFEST = "licensing/qualified-snapshot-manifest-v1.json"
_DEFAULT_OPTION_LABELS = DEFAULT_DECISION_LABELS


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
    from .records import ROOT
    validate_licensing_snapshot(raw_snapshot, ROOT)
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
                references = [fact["claim"]]
                if fact["projection"].get("kind") == "reviewed-binding":
                    references.append(fact["projection"].get("mapping_claim"))
                references.extend(edge.get("owner_claim") if isinstance(edge, dict) else None
                                  for edge in fact["sources"])
                for reference in references:
                    require(isinstance(reference, dict)
                            and (reference.get("id"), reference.get("revision")) in selected,
                            "offline projection refers to a missing selected claim")
                term_refs = references[:2 if fact["projection"].get("kind") ==
                                       "reviewed-binding" else 1]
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
                for reference in references[:2 if fact["projection"].get("kind")
                                           == "reviewed-binding" else 1]:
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
        bindings = load_attribute_bindings(bindings_raw, catalog_revision,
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


def load_knowledge(catalog, policy):
    """Load checked SCES data or explicitly unverified archive observations."""
    if policy is not None:
        from .clause_records import assemble_clause_catalog
        from .distribution import (legacy_licensing_inputs, licensing_catalog_bytes,
                                   qualified_export, validate)
        report, claims = validate(catalog, policy=policy)
        require(report, "no active SCES-qualified release")
        source_bytes = licensing_catalog_bytes(catalog, report)
        legacy_catalogs = source_bytes is None
        if legacy_catalogs:
            source_bytes = legacy_licensing_inputs(catalog, report, claims)
        records = {name: payload for name, payload in source_bytes.items()
                   if name.startswith("licensing/clauses/")
                   and name != "licensing/clauses/v1.json"}
        clause_header = source_bytes["licensing/clauses/v1.json"]
        clause_bytes = (encode(assemble_clause_catalog(clause_header, records))
                        if records else clause_header)
        definitions = load_definitions(source_bytes[DEFINITIONS])
        export = qualified_export(catalog, report, claims)
        catalog_revision = decode(clause_header)["knowledge_revision"]
        bindings = load_attribute_bindings(source_bytes[BINDINGS], catalog_revision,
                                           selected_claims=claims)
        return KnowledgeSnapshot._from_pinned_export(
            export, definitions, bindings=bindings,
            bindings_reviewed=True, catalog_revision=catalog_revision,
            question_vocabulary_qualification=(
                "unqualified-working-tree" if legacy_catalogs else "frozen-source-unselected")), {
            "release": report, "claims": claims, "entities": export["entities"],
            "definitions_bytes": source_bytes[DEFINITIONS],
            "clauses_bytes": clause_bytes,
            "legacy_question_vocabulary": legacy_catalogs,
        }
    from .clause_records import (assemble_clause_catalog, read_clause_record_bytes)
    from .qualification import _exact_file
    from .records import local_path
    snapshot_path = catalog.root / ARCHIVED_SNAPSHOT
    manifest_path = catalog.root / ARCHIVED_MANIFEST
    require(snapshot_path.is_file() and manifest_path.is_file(),
            "active publication requires --policy with the pinned SCES checkout; "
            "offline bundles need a checked qualified snapshot")
    archive_names = (ARCHIVED_SNAPSHOT, ARCHIVED_CLAIMS, ARCHIVED_ENTITIES,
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
    from .distribution import check_archive_selection
    selected_claims = decode(claims_raw)
    check_archive_selection(catalog, selected_claims, entities)
    catalog_revision = decode(clause_header)["knowledge_revision"]
    snapshot = _checked_archived_projection(
        _licensing_json(raw), selected_claims, entities,
        binding_catalog=(bindings_raw, catalog_revision))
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


def _answer_actions(path):
    if path is None:
        return []
    raw = sys.stdin.buffer.read() if str(path) == "-" else Path(path).read_bytes()
    try:
        data = json.loads(raw, parse_float=_exact_json_float,
                          object_pairs_hook=unique_fields)
    except (ValueError, UnicodeError, InvalidOperation) as error:
        raise DataError(f"invalid answers JSON: {error}") from error
    if isinstance(data, list):
        return data
    require(isinstance(data, dict) and isinstance(data.get("answers"), list),
            "answers must be a list or an object with an answers list")
    if "inactive_answers" in data or "applicability_skips" in data:
        return [{"action": "restore_selection", "state": data}]
    return data["answers"]


def _exact_json_float(raw):
    """Preserve a JSON decision number or reject a lossy conversion."""
    return _exact_number(raw)


def _exact_number(raw):
    return exact_json_number(raw)


def _terminal_safe_text(value, *, preserve_newlines=False):
    """Render archive text visibly without allowing terminal state changes."""
    def visible(character):
        code = ord(character)
        if code == 10 and preserve_newlines:
            return character
        if (code < 32 or 127 <= code <= 159 or code in (0x2028, 0x2029)
                or 0x202a <= code <= 0x202e or 0x2066 <= code <= 0x2069):
            return f"\\u{code:04x}"
        return character
    return "".join(visible(character) for character in value)


def _terminal_safe_data(value):
    if isinstance(value, str):
        return _terminal_safe_text(value)
    if isinstance(value, dict):
        return {_terminal_safe_text(key) if isinstance(key, str) else key:
                _terminal_safe_data(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_terminal_safe_data(item) for item in value)
    return value


def _print_line(value=""):
    sys.stdout.buffer.write((_terminal_safe_text(value) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def _read_line(prompt):
    _print_line(prompt)
    value = sys.stdin.readline()
    if not value:
        raise EOFError("input ended")
    return value.strip()


def _option_choice(question, response):
    options = question["options"]
    if response.isascii() and response.isdecimal() and len(response) <= 32:
        number = int(response)
        if 1 <= number <= len(options):
            return options[number - 1]
    require(response in options, f"choose one of: {', '.join(options)}")
    return response


def _read_condition_choice(session, attribute_id, *, prior=(), browser=None):
    """Keep the prior scope on revision unless the user changes it separately."""
    return _read_condition_decision(session, attribute_id, prior=prior, offer_scope=False,
                                    browser=browser)[0]


def _condition_rows(details, query):
    """Keep the original set and scope numbers when filtering the display."""
    for number, item in enumerate(details, 1):
        terms = item["conditions"]
        groups = item.get("sources_by_scope")
        for index, scope in enumerate(item["scopes"] or ({},), 1):
            sources = groups[index - 1] if groups else ()
            if query and not any(query in value.casefold() for value in (*terms, *scope.values())):
                sources = [row for row in sources if any(
                    query in value.casefold() for value in (
                        row["name"], row["id"], row["edition"] or "", *row["identifiers"],
                        row["predicate"] or "", row["state"]))]
                if not sources:
                    continue
            yield number, index, terms, scope, sources


def _read_condition_decision(session, attribute_id, *, prior=(), offer_scope=True, browser=None):
    """Pair terms with a scope only when the user explicitly selects both."""
    details = session.condition_set_details(attribute_id)
    previous = session.answers.get(attribute_id) if offer_scope else None
    def can_add_scope(scope):
        return previous is None or all(
            key not in previous.context_actions and previous.context.get(key, value) == value
            for key, value in scope.items())

    query = browser.get("pin", "") if browser is not None else ""
    rows = list(_condition_rows(details, query.casefold()))
    page_size = 8
    offset = 0
    while True:
        scoped = {}
        visible = {}
        if details:
            label = {"selected-sces": "Selected evidence condition sets",
                     "archive-observation": "Unverified archived condition sets",
                     "synthetic": "Synthetic fixture condition sets"}[session.snapshot.qualification]
            _print_line(label + " for this question:")
            if browser and browser.get("pin"):
                _print_line("Pinned menu search: " + browser["pin"] + ". Use /all to clear it.")
            if query and (not browser or browser.get("pin") != query):
                _print_line("Current menu search: " + query)
            if not rows:
                _print_line("No matching entries. Use /all to clear the search.")
            elif len(rows) > page_size:
                _print_line(f"Showing {offset + 1}–{min(len(rows), offset + page_size)} of {len(rows)} entries.")
            for number, index, terms, scope, sources in rows[offset:offset + page_size]:
                if number not in visible:
                    _print_line(f"  {number}. " + json.dumps(list(terms), ensure_ascii=False))
                    visible[number] = terms
                if scope:
                    label = f"scope {number}.{index}"
                    if offer_scope and can_add_scope(scope):
                        scoped[label] = (terms, scope)
                    _print_line("     " + (label if label in scoped else "Scope") + ": "
                                + json.dumps(scope, sort_keys=True, ensure_ascii=False))
                    if offer_scope and label not in scoped:
                        _print_line("     This scope would replace a previous answer. "
                                    "Revise the context separately to change it.")
                if len(sources) > 3:
                    counts = Counter(row["predicate"] or row["state"] for row in sources)
                    _print_line("     Findings: " + ", ".join(
                        f"{kind} ({count})" for kind, count in sorted(counts.items())))
                for source in sources[:3]:
                    kind = source["predicate"] or source["state"]
                    term = kind if kind == source["state"] else f"{kind} ({source['state']})"
                    _print_line(f"     {source['name']} [{source['id']}] — {term}")
                if len(sources) > 3:
                    _print_line(f"     {len(sources) - 3} more findings. Use /find with an edition ID.")
            if scoped:
                _print_line("Enter a set number for conditions alone. To also specify the exact "
                            "situation shown, type its scope label, such as " + next(iter(scoped)) + ".")
            _print_line("Conditions may describe restrictions. Matching a term does not prove "
                        "your project meets its conditions.")
            _print_line("Use /find TEXT, /all, /next or /back to browse. Use /literal TEXT for literal input.")
            if browser is not None:
                _print_line("Use /pin TEXT to repeat a menu search on later questions. "
                            "This does not filter licenses or select an answer.")
        response = _read_line(
            "Set number or semicolon-separated conditions; leave blank if unsure"
            + (" or to keep the earlier answer:" if prior else ":"))
        if not response:
            return tuple(prior), {}
        if details and (response in {"/all", "/find"} or response.startswith("/find ")
                        or browser is not None and response.startswith("/pin ")):
            query = response.partition(" ")[2].strip()
            if browser is not None:
                if response == "/all":
                    browser.clear()
                elif response.startswith("/pin "):
                    browser["pin"] = query
                elif not query:
                    query = browser.get("pin", "")
            rows = list(_condition_rows(details, query.casefold()))
            offset = 0
            continue
        if details and response in {"/next", "/back"}:
            step = page_size if response == "/next" else -page_size
            if 0 <= offset + step < len(rows):
                offset += step
            else:
                _print_line("No more entries in that direction.")
            continue
        if details and response.startswith("/literal "):
            response = response[9:]
        elif offer_scope and response.startswith("scope ") and response[6:7].isdigit():
            if response not in scoped and any(
                    response == f"scope {number}.{index}" and scope and can_add_scope(scope)
                    for number, index, _, scope, _ in _condition_rows(details, "")):
                _print_line("That scope is hidden. Use /all or /find to display it first.")
                continue
            require(response in scoped, "choose a displayed scope label or enter the set number alone")
            return scoped[response]
        elif details and response.isascii() and response.isdecimal():
            if len(response) <= 32 and 1 <= int(response) <= len(details) and int(response) not in visible:
                _print_line("That set is hidden. Use /all or /find to display it first.")
                continue
            require(len(response) <= 32 and int(response) in visible,
                    "choose a displayed set number or use /literal for a numeric condition")
            return visible[int(response)], {}
        conditions = tuple(item.strip() for item in response.split(";"))
        require(all(conditions), "conditions must be nonempty; separate them with semicolons")
        return conditions, {}


def _read_choose_question(session, question, count, qualification):
    """Page large applicability menus while keeping exact, stable option numbers."""
    options = question["options"]
    if question.get("kind") != "applicability" or len(options) <= 12:
        _present_question(question, count, qualification)
        return _read_line("Choice:")
    sources = session.scope_sources(question["attribute_id"], question["dimension"])
    query, offset, size = "", 0, 10
    while True:
        entries = {}
        for index, value in enumerate(options[:-2], 1):
            rows = sources.get(value, [])
            if query and query not in value.casefold() and query not in question["option_labels"][value].casefold():
                rows = [row for row in rows if any(query in field.casefold() for field in
                        (row["name"], row["id"], row["edition"] or "", *row["identifiers"]))]
                if not rows:
                    continue
            entries[index] = rows
        page = list(entries)[offset:offset + size]
        visible = {index: entries[index] for index in page}
        visible.update({len(options) - 1: [], len(options): []})
        _present_question(question, count, qualification, visible=visible)
        _print_line(f"Showing {len(page)} of {len(entries)} matching details. "
                    "Use /find TEXT, /next, /prev or /all.")
        _print_line("A different situation rules out every listed value, including hidden pages.")
        response = _read_line("Choice:")
        if response not in options and response in {"/next", "/prev", "/all"}:
            if response == "/all":
                query, offset = "", 0
            elif response == "/prev":
                offset = max(0, offset - size)
            elif offset + size < len(entries):
                offset += size
            continue
        if response not in options and response.startswith("/find "):
            query, offset = response[6:].strip().casefold(), 0
            continue
        number = response if response in options else response.removeprefix("scope ")
        if response not in options and response.startswith("scope "):
            number = number.partition(".")[0]
        if number.isascii() and number.isdecimal() and len(number) <= 32:
            if int(number) not in visible:
                _print_line("Choose a displayed number. Use /find or /next to show more.")
                continue
        elif response in options and options.index(response) + 1 not in visible:
            _print_line("Use /find to display that detail before choosing it.")
            continue
        return response


def _choose_scope_shortcuts(question):
    """Use original option positions even when paged or labels look alike."""
    shortcuts = {}
    for index, value in enumerate(question["options"], 1):
        single = question.get("scope_choices", {}).get(value)
        entries = [(f"scope {index}", single)] if single else [
            (f"scope {index}.{part}", scope)
            for part, scope in enumerate(question.get("scope_alternatives", {}).get(value, ()), 1)]
        for command, scope in entries:
            if command not in question["options"]:
                shortcuts.setdefault(index, {})[command] = scope
    return shortcuts


def _present_question(question, count, qualification, *, visible=None):
    scopes = _choose_scope_shortcuts(question)
    question = _terminal_safe_data(question)
    _print_line(f"{count} candidates remain under consideration.")
    if question.get("kind") == "applicability":
        _print_line("For your earlier answer: " + question["context_for"])
        if question.get("clears_confirmations"):
            refs = ", ".join(f"{item['id']}@{item['revision']}" for item in question["clears_confirmations"])
            keep = question["options"].index(question["preserve_confirmations_option"]) + 1
            _print_line(f"Choosing a scope or a different situation clears prior confirmations for {refs}. "
                        f"Excluded licenses may return. Choose {keep} to leave this detail uncertain "
                        "and keep those confirmations.")
        if question.get("skippable_dimensions") and "skip scope" not in question["options"]:
            _print_line("Type 'skip scope' to leave these details uncertain for this answer only: "
                        + ", ".join(question["skippable_dimensions"]))
    _print_line(question["question"])
    if scopes:
        _print_line("Type a number for one detail or a displayed scope command for the exact combination.")
    if question.get("scoped_candidates") and question.get("kind") != "applicability":
        source = ("archived observations" if qualification == "archive-observation"
                  else "synthetic fixture facts" if qualification == "synthetic"
                  else "selected evidence")
        _print_line(f"Some {source} apply only in specific contexts; "
                    "your answer may leave those candidates conditional.")
    for number, option in enumerate(question["options"], 1):
        if visible is not None and number not in visible:
            continue
        label = question.get("option_labels", {}).get(
            option, _DEFAULT_OPTION_LABELS.get(option, option.replace("_", " ")))
        consequence = question.get("consequences", {}).get(option)
        _print_line(f"  {number}. {label}" + (f" — {consequence}" if consequence else ""))
        if visible and visible[number]:
            rows = visible[number]
            names = ", ".join(row["name"] for row in rows[:2])
            _print_line("     " + names + (f" and {len(rows) - 2} more" if len(rows) > 2 else ""))
        for command, scope in scopes.get(number, {}).items():
            _print_line(f"     {command}  " + json.dumps(scope, sort_keys=True))


def _append_evaluated_evidence(lines, evidence, label):
    claim = evidence.get("claim") or {}
    lines.append(f"  {label} {claim.get('id', 'unknown')}@{claim.get('revision', '?')} "
                 f"[{evidence['evaluation_outcome']}]: {evidence.get('statement', '')}")
    mapping = evidence.get("projection", {}).get("mapping_claim")
    if mapping:
        lines.append(f"  {label} attribute mapping {mapping['id']}@{mapping['revision']}")
    for key in ("scope", "applicability"):
        if evidence.get(key):
            lines.append(f"  {key.title()}: " + json.dumps(evidence[key], sort_keys=True))
    for condition in evidence.get("conditions", ()):
        lines.append("  Condition: " + condition)
    for limitation in evidence.get("limitations", ()):
        lines.append("  Limit: " + limitation)


def _review_opposing_terms(snapshot, key, state, strength, conditions, context):
    if strength != "mandatory":
        return None
    if state in {"explicit_absence", "permit", "require", "prohibit"}:
        return _confirm_scoped_conflict(snapshot, key, state, context=context)
    if state == "conditional" and conditions:
        return _confirm_scoped_conflict(snapshot, key, state, conditions=conditions, context=context)
    return None


def _confirm_scoped_conflict(snapshot, attribute_id, state="permit", *, conditions=(), context=None):
    """Ask whether an exact opposing term applies."""
    overlap = None
    if state == "conditional":
        definition = next(item for item in snapshot.definitions if item.id == attribute_id)
        state = _requested_term(state, _question_direction(definition))
        if not conditions or state is None:
            return None
        overlap = {"state": state, "conditions": list(conditions)}
    packages = _opposing_terms(snapshot.candidates, attribute_id, state, context,
                               conditional=overlap is not None)
    return _confirm_packages(packages, state, overlap)


def _confirm_packages(packages, state, overlap, *, requested_conditions=None, guided=False):
    if not packages:
        return None
    if requested_conditions == []:
        _print_line("Does this offer cover the use you need? Check its purpose, duration and other terms. "
                    "Reject only if you find the recorded offer insufficient. This does not establish "
                    "a prohibition or confirm applicability. Leave uncertain offers open.")
    elif requested_conditions:
        _print_line("You want permission under these conditions: "
                    + json.dumps(requested_conditions, ensure_ascii=False))
        _print_line("Compare the recorded permission with your limits. Different wording alone does not "
                    "establish a conflict. Reject a grant only if its inclusion is unacceptable to you.")
    elif state == "explicit_absence":
        _print_line("You need this provision to be absent. Some editions include it in a "
                    "specific situation. Confirm only if that exact situation applies. "
                    "A confirmed term can rule out that edition.")
    elif state == "prohibit":
        _print_line("A license permits the activity under specific conditions. "
                    "Confirm only if the exact edition, scope and every condition apply. "
                    "A confirmed permission can rule out that license for your ban.")
    elif state == "require":
        _print_line("Some editions expressly lack the requested duty in a specific scope. "
                    "Confirm only if the exact edition, scope and all conditions apply. "
                    "A confirmed conflict can exclude that edition.")
    elif any(p.get("missing_express_grant") for p in packages):
        _print_line("You require an express grant. A prohibition or a documented absence of that grant "
                    "can conflict with this requirement. Silence does not prohibit the activity. "
                    "Confirm only if the exact scope and all conditions apply.")
    else:
        _print_line("A selected license term may prohibit this activity. Confirm applicability only "
                    "if you know every listed fact holds for the software and planned activity.")
    if len(packages) > 5:
        query = _read_line(f"{len(packages)} possible terms. Filter by canonical ID, edition, license name or identifier "
                           "or leave blank to skip confirmation:").strip().casefold()
        if not query:
            return None
        exact = [p for p in packages if query == p["candidate_id"].casefold()]
        packages = exact or [
            p for p in packages if any(query in label.casefold() for label in
                                       (p["example"], p["edition"] or "", *p["identifiers"]))]
        if not packages:
            _print_line("No matching term. No applicability confirmed.")
            return None
    def show_term(number, package):
        edition = package["edition"] or "unspecified"
        _print_line(f"  {number}. {package['example']} (edition {edition}) — {package['claim']['id']}@"
                    f"{package['claim']['revision']}")
        _print_line("     Canonical ID: " + package["candidate_id"])
        if package["identifiers"]:
            _print_line("     Identifiers: " + ", ".join(package["identifiers"]))
        if package["statement"]:
            _print_line("     Finding: " + package["statement"])
        for limit in package["limitations"]:
            _print_line("     Limitation: " + limit)
        for key, value in sorted(package["context"].items()):
            _print_line(f"     {key.replace('_', ' ')}: {value}")
        for condition in package["conditions"]:
            _print_line("     • " + condition)
        if package["provenance"]:
            _print_line("     Source: " + package["provenance"])

    for number, package in enumerate(packages, 1):
        show_term(number, package)
    # The guided menu has already selected this topic. Still ask for an
    # explicit decision on the exact term after displaying its evidence.
    reply = ("1" if guided and len(packages) == 1 else
             _read_line("Exact term number(s) separated by commas, or 0 if unconfirmed:"))
    if reply.isdecimal() and len(reply) <= 32 and int(reply) == 0:
        return None
    entries = [item.strip() for item in reply.split(",")]
    require(all(item.isdecimal() and len(item) <= 32 and 1 <= int(item) <= len(packages)
                for item in entries), "choose a listed term or 0")
    numbers = [int(item) for item in entries]
    require(len(set(numbers)) == len(numbers), "choose each term only once")
    confirmed = []
    for number in numbers:
        package = packages[number - 1]
        if len(packages) > 1:
            show_term(number, package)
        if requested_conditions is not None:
            reply = _read_line("Type 'reject grant' to rule out this exact permission for your requirement "
                               "without confirming applicability. Press Enter to keep it open:")
            if reply.strip().casefold() == "reject grant":
                confirmed.append({key: package[key] for key in ("claim", "conditions", "context")}
                                 | {"reject_grant": True, "requested_conditions": list(requested_conditions)})
            continue
        if overlap:
            term = "permission" if state == "permit" else "duty"
            _print_line(f"You requested a {term} under these conditions: "
                        + json.dumps(overlap["conditions"], ensure_ascii=False))
            prompt = (f"Does the exact term above apply, including every listed condition, "
                      f"in a situation where you need that {term}? [y/N]")
        else:
            prompt = "Do the exact scope and every condition above apply here? [y/N]"
        allow_rejection = state == "prohibit" and not overlap
        if allow_rejection:
            prompt += (" Or type 'reject grant' to rule out the license for containing this exact permission "
                       "even if its conditions never apply to your project.")
        answer = _read_line(prompt).casefold()
        if allow_rejection and answer == "reject grant":
            confirmed.append({key: package[key] for key in ("claim", "conditions", "context")}
                             | {"reject_grant": True})
            continue
        require(answer in {"", "y", "yes", "n", "no"}, "answer yes or no")
        if answer in {"y", "yes"}:
            confirmed.append({key: package[key] for key in ("claim", "conditions", "context")}
                             | {"confirmed": True} | ({"overlap": overlap} if overlap else {}))
    return confirmed[0] if len(confirmed) == 1 else confirmed or None


def _attach_text_options(catalog, view, provenance):
    from .records import Catalog
    if isinstance(catalog, Catalog):
        view["text_options"] = catalog.text_options(view["identifiers"])
        identity = view.get("candidate_id", view.get("id"))
        entities = provenance.get("archived_publisher_entities", provenance.get("entities", ()))
        entity = next((item for item in entities if item["id"] == identity), None)
        if entity:
            sources = catalog.publisher_sources(entity)
            if sources:
                view["publisher_sources"] = sources
            if view.get("license_sha256") and "existing_license_check" in view:
                routes = catalog.edition_text_routes(entity, view["text_options"], sources)
                view["draft_text_checks"] = [
                    {**route, "same_digest": route["sha256"] == view["license_sha256"]} for route in routes]


def _text_option_lines(view):
    from .li_install import LGPL_V3_SUPPLEMENT
    if "text_options" not in view:
        return []
    lines = []
    if "draft_text_checks" in view:
        if not view["draft_text_checks"]:
            lines.append("No edition-bound catalog digest is available to compare with LICENSE.")
        for route in view["draft_text_checks"]:
            label = {"bundled": "bundled text", "spdx_descriptor": "pinned SPDX text",
                     "publisher_reference": "publisher reference"}[route["kind"]]
            result = "matches" if route["same_digest"] else "differs from"
            lines.append(f"Draft LICENSE digest {result} the {label} digest for {route['identifier']}.")
        if view["draft_text_checks"]:
            lines.append("Digest comparisons alone cannot establish legal equivalence or reuse rights.")
    for reference in view.get("publisher_sources", ()):
        claim = reference["crosswalk_claim"]
        lines.extend([f"Publisher reference for {reference['identifier']}: {reference['source']}",
                      f"Expected SHA-256: {reference['sha256']}  Crosswalk: {claim['id']}@{claim['revision']}",
                      f"Inspect discovery record: license-index sources {reference['discovery_id']}",
                      "Check the publisher bytes against the digest. This reference does not authorize reuse."])
    if not view["text_options"]:
        return lines + ["No bundled text or pinned SPDX retrieval route is available in this catalog."]
    lines.append("Check the edition and notices before use. An SPDX crosswalk does not prove text equivalence.")
    for option in view["text_options"]:
        identifier = option["identifier"]
        source = "" if option["bundled"] else " --artifact-root PATH"
        lines.append(f"{identifier} ({option['representation']})  SHA-256 {option['sha256']}")
        lines.append(f"Retrieve SPDX-keyed text (verify the edition and notices): license-index text {identifier}{source}")
        if not option["bundled"]:
            lines.append("Use an extracted SPDX archive or replace --artifact-root PATH with --fetch for HTTPS retrieval.")
        if option["provisional_explanation"]:
            lines.append(f"Provisional explanation: license-index explain {identifier}")
        recipe = option["install_recipe"]
        if recipe:
            companion = " --gplv3-text PATH" if recipe == LGPL_V3_SUPPLEMENT else ""
            lines.append(f"Check installation recipe: license-index add {identifier}{source}{companion} --dry-run")
            if recipe == "mit-notice":
                lines.append("Supply --holder and --year when installing the MIT notice.")
        else:
            lines.append(f"No installation recipe is available for {identifier}.")
    return lines


def _revision_lines(options):
    if not options:
        return []
    lines = ["These changes would bring candidates back for review. "
             "They do not establish suitability or change your answers."]
    for option in options:
        count = option["candidate_count"]
        lines.append(f"  revise {option['attribute']} {option['state']} "
                     f"→ {count} candidate{'s' if count != 1 else ''}")
        if option["deactivated"]:
            lines.append("    Would deactivate answers to " + ", ".join(option["deactivated"]))
        if option["reactivated"]:
            lines.append("    Would restore answers to " + ", ".join(option["reactivated"]))
    return lines


def _exact_version_label(row):
    identifier = row.get("compared_as", "")
    if identifier.endswith("-only") and identifier in row.get("identifiers", ()):
        return identifier
    return None


def _version_links(pair, versions):
    """Index notice questions without treating similar topics as corresponding rights."""
    questions = {}
    for key in sorted(versions):
        if versions[key] == "equivalent_findings":
            continue
        covered = [pair[side] for side in ("left", "right")
                   if any(t["topic"] == key for t in pair[side].get("version_elections", ()))]
        if not covered:
            continue
        who = "Both editions" if len(covered) == 2 else covered[0].get("compared_as") or covered[0]["name"]
        question = _VERSION_QUESTIONS.get(key, "Which notice applies?")
        questions.setdefault(question, []).append(f"{who} [--attribute {key}]")
    if not questions:
        return []
    lines = []
    exact = [label for side in ("left", "right") if (label := _exact_version_label(pair[side]))]
    if exact:
        lines.append("This comparison keeps " + " and ".join(exact) + " fixed.")
    if "insufficient_evidence" in versions.values():
        lines.append("Each link covers only the named editions. Unpaired terms remain unresolved.")
    for question, links in questions.items():
        lines.append(f"  {question} " + " · ".join(links))
    return lines


def _inspection_lines(row, *, terms=True):
    lines = []
    if row.get("version_elections"):
        identifier = _exact_version_label(row)
        lines.append(f"Version choice for {row['name']} under the stated notice only")
        if identifier:
            lines.append(f"  You selected {identifier}. This comparison keeps that exact version. "
                         "An option requiring a different notice does not override this selection.")
        lines.append("  Check the actual notice and terms. Do not assume that selecting one "
                     "edition automatically authorizes a switch.")
    for option in [*row.get("version_elections", ()), *(row.get("context_terms", ()) if terms else ())]:
        ref = option["claim"]
        if option in row.get("context_terms", ()):
            label = ("no express provision in scope" if option.get("predicate") == "explicit-absence"
                     else option["modality"])
            lines.append(f"{row['name']} · {option['topic'].replace('-', ' ')} [{label}]")
        lines.append("  " + option["statement"])
        lines.extend("  Condition: " + value for value in option["conditions"])
        lines.extend("  Limit: " + value for value in option["limitations"])
        lines.append(f"  Evidence: {ref['id']}@{ref['revision']}")
        for edge in option["sources"]:
            source = edge["basis"]
            lines.append(f"    {source['id']}@{source['revision']} · {edge['citation']['locator']}")
    return lines


def _choice_notice_lines(row):
    note = row.get("choice_notice")
    if not note:
        return []
    return ["   Choice notice · " + note["statement"],
            *("   " + text for text in note["conditions"] + note["limitations"]),
            f"   Evidence · {note['claim']['id']} r{note['claim']['revision']} · "
            f"{note['source']['id']} r{note['source']['revision']} · {note['locator']}"]


def _confirmation_notice(proposal):
    claims = proposal.get("clears_confirmations", ())
    if not claims:
        return []
    refs = ", ".join(f"{row['id']}@{row['revision']}" for row in claims)
    return [f"Replacing this answer would clear prior confirmations for {refs}. "
            "The preview assumes no fresh confirmations. Previously excluded editions may return."]


def _tie_preview_lines(diagnosis):
    lines = []
    labels = {"edition_label_only": "Only the edition label differs in the recorded wording",
              "matching_evaluated_findings": "Matching findings on your answers",
              "insufficient_evidence": "Insufficient evidence",
              "scope_or_detail_review": "Check conditions, wording and scope before distinguishing",
              "unanswered_difference": "Unanswered topics with different findings",
              "no_preference": "Different findings where you indicated no preference",
              "outside_active_questions": "Differences outside the active questions",
              "ranking_review": "Different recorded states at equal rank. Review how your choices were scored"}
    for cause, keys in diagnosis.get("reasons", {}).items():
        lines.append(labels[cause] + ": " + ", ".join(keys))
    questions = diagnosis.get("question_previews", [])
    if questions:
        lines.append("These unanswered questions can distinguish the pair. "
                     "The examples evaluate one preference at a time and leave your answers unchanged.")
        for item in questions[:3]:
            answer = item["answers"][0]
            lines.append(f"  ask {item['attribute_id']} · {item['question']}")
            lines.append(f"    If you choose {answer['label']}, {diagnosis['left']} would be "
                         f"{answer['left']} and {diagnosis['right']} would be {answer['right']} on this question.")
            counts = answer["tied_outcomes"]
            lines.append(f"    Across {sum(counts.values())} tied editions: "
                         + ", ".join(f"{n} {state}" for state, n in counts.items()) + ".")
    limits = diagnosis.get("question_limits", {})
    for reason, label in (("same_basic_outcomes", "Basic answers alone do not distinguish"),
                          ("needs_scope_or_evidence", "Check scope or evidence before distinguishing")):
        if limits.get(reason):
            lines.append(label + ": " + ", ".join(limits[reason]))
    scoped = diagnosis.get("scoped_questions", ())
    if scoped:
        lines.append("These questions expose a conflict only within the scope shown. No answer has been applied.")
        for item in scoped[:2]:
            key = item["attribute_id"]
            scope = ", ".join(f"{k}={v}" for k, v in item["context"].items())
            counts = item["tied_outcomes"]
            lines.append(f"  ask {key} · {item['question']}")
            lines.append(f"    If you choose {item['label']} ({item['state']}) for {scope}, "
                         f"{diagnosis['left']} is {item['left']} and {diagnosis['right']} is {item['right']}.")
            lines.append(f"    Across {sum(counts.values())} tied editions: "
                         + ", ".join(f"{n} {state}" for state, n in counts.items()) + ".")
            if not counts.get("supported"):
                lines.append("    No tied edition has demonstrated support for this answer.")
            projection = item["projected_result"]
            count = projection["top_evidence_tie_count"]
            if projection["recommended_id"]:
                outcome = f"Unique supported recommendation — {projection['recommended_id']}."
            elif count == 1:
                outcome = "One evidence leader. No unique supported recommendation."
            elif count:
                outcome = f"{count} editions tied for the lead."
            else:
                outcome = "No evidence leader."
            lines.append(f"    With this preference, {projection['candidate_count']} editions would remain "
                         f"across the full inventory. {outcome}")
            if projection["uncertain_alternatives_count"]:
                lines.append(f"    Editions with open questions: {projection['uncertain_alternatives_count']}.")
        lines.append("For the current example in compare tied, use 'consider tied ATTRIBUTE' "
                     "to review an exact scoped preference.")
        lines.append("Conditional findings still need review. A conflict on one side cannot establish "
                     "support on the other. A preference can change rank without excluding an edition.")
    if diagnosis.get("unscored_context"):
        lines.append("Additional wording or scope differences have no separate scoring question. "
                     + ", ".join(diagnosis["unscored_context"]))
    cautions = set()
    for side in ("left", "right"):
        option = next((p for p in diagnosis.get("conditional_questions", ()) if p["side"] == side), None)
        if option:
            other = "right" if side == "left" else "left"
            lines.append(f"Inspect 'consider {diagnosis[side]} add-{option['number']}' for an unanswered "
                         f"preference on {option['action']['attribute_id']}. With these exact conditions "
                         f"{diagnosis[side]} would be supported and {diagnosis[other]} would have outcome "
                         f"{option['other_evaluation']['outcome']}.")
            counts = option.get("tied_outcomes")
            if counts:
                total = sum(counts.values())
                supported = counts.get("supported", 0)
                conflicts = counts.get("conflict", 0)
                lines.append(f"  Across {total} tied editions · {supported} supported · "
                             f"{conflicts} conflicting · {total - supported - conflicts} undetermined")
                if not conflicts:
                    cautions.add(option["action"]["attribute_id"])
    if cautions:
        lines.append("For " + ", ".join(sorted(cautions)) + ", an exact match alone does not rule out "
                     "other editions. Choose these terms only if you want them for your project.")
    previews = diagnosis.get("conditional_previews", [])
    if previews:
        lines.append("If you changed one answer to accept exact conditions, these two editions "
                     "would differ on that answer. Your answers and ranking are unchanged.")
        for side in ("left", "right"):
            preview = next((p for p in previews if p["side"] == side), None)
            if preview:
                key = preview["action"]["attribute_id"]
                other = "right" if side == "left" else "left"
                outcome = preview["evaluations"][other]["outcome"]
                lines.append(f"  Inspect 'consider {diagnosis[side]} {preview['number']}' in Choose. "
                             f"For {key}, {diagnosis[side]} would be supported and "
                             f"{diagnosis[other]} would be {outcome}.")
                lines.extend(_confirmation_notice(preview))
                if outcome == "inapplicable":
                    lines.append("  The other edition's evidence falls outside this scope. "
                                 "That leaves its answer open.")
        lines.append("Review the scope and wording before accepting a change for all editions.")
    for group in diagnosis.get("combined_previews", ()):
        identifier = diagnosis[group["side"]]
        numbers = ",".join(map(str, group["numbers"]))
        lines.append(f"Preview {len(group['numbers'])} conditional changes together without accepting them "
                     f"with 'consider {identifier} {numbers}'.")
        if group["other_open_answers"]:
            lines.append("  Other open answers for this edition: " + ", ".join(group["other_open_answers"]) + ".")
    return lines


def _format_selection(result):
    result = _terminal_safe_data(result)
    lines = [f"Knowledge release: {result['knowledge_revision']}",
             f"Candidates remaining: {result['candidate_count']} of {result['population_count']}"]
    shown_notices = set()

    def show_notice(item):
        if item.get("choice_notice") and item["id"] not in shown_notices:
            lines.extend(_choice_notice_lines(item))
            shown_notices.add(item["id"])

    qualification = result["knowledge_qualification"]
    labels = {"selected-sces": "Selected SCES", "archive-observation": "Archived observation",
              "synthetic": "Synthetic fixture"}
    require(qualification in labels, "unknown selection knowledge qualification")
    archived = qualification == "archive-observation"
    if archived:
        lines.append("Offline facts are unverified archive observations. Use --policy with the pinned SCES checkout for a qualified recommendation.")
    if qualification == "synthetic":
        lines.append("Synthetic fixture data only; this is not a qualified license recommendation.")
    evidence_label = labels[qualification]
    if result.get("question_vocabulary_qualification") == "frozen-source-unselected":
        lines.append("The question wording matches the release source, but has no selected SCES claim of its own.")
    without_facts = result.get("candidates_without_decision_facts", 0)
    if without_facts:
        lines.append(
            f"Evidence limit: {without_facts} active candidates have no selected decision-supporting facts. "
            "They cannot be excluded by this release, so a unique recommendation is unavailable.")
    tiers = result["tiers"]
    lines.append("Evidence: " + ", ".join(f"{count} {tier}" for tier, count in tiers.items()))
    if result["status"] == "no_substantive_answers":
        lines.append("No licensing requirement or preference has been recorded.")
    if result.get("next_question") is None and result["candidate_count"] > 1:
        lines.append("No further question can distinguish these candidates using available evidence.")
    elif (result.get("next_question") or {}).get("kind") == "applicability":
        pending = result["next_question"]
        lines.append(f"Scope still open for {pending['attribute_id']} ({pending['dimension']}). "
                     "The interview is incomplete.")
    if result.get("optional_requirements"):
        lines.append("Additional requirements you can check with ask ATTRIBUTE during Choose:")
        lines.extend(f"  {item['id']}  {item['question']}" for item in result["optional_requirements"])
    if result["status"] == "no_candidate":
        lines.append("No candidate satisfies every mandatory requirement on available evidence.")
        if result["conflicting_requirements"]:
            lines.append("Evidenced conflicts: " + ", ".join(result["conflicting_requirements"]))
        lines.extend(_revision_lines(result.get("revision_options", ())))
        excluded = result.get("excluded_candidates", ())
        for item in excluded[:5]:
            lines.append(f"Excluded: {item['name']} ({item['id']})")
            for attribute_id, evaluation in item["evaluations"].items():
                if evaluation["outcome"] != "conflict":
                    continue
                lines.append(f"  {attribute_id}: {evaluation['reason']}")
                for evidence in evaluation["evidence"]:
                    _append_evaluated_evidence(lines, evidence, evidence_label)
        if len(excluded) > 5:
            lines.append(f"{len(excluded) - 5} more exclusions; use --json for every evaluation.")
        if result["reconsideration"]:
            lines.append(result["reconsideration"])
        lines.append("You can revise answers or use license-index generate.")
        return "\n".join(lines)
    recommended = result.get("recommended")
    if recommended:
        lines.append(("Recommended: " if result["unique"] else "Best supported candidate: ")
                     + recommended["name"] + (f" ({recommended['edition']})" if recommended["edition"] else ""))
        lines.append("Identity: " + recommended["id"])
        show_notice(recommended)
        if recommended["identifiers"]:
            lines.append("Documented SPDX crosswalks: " + ", ".join(recommended["identifiers"]))
        for attribute_id, evaluation in recommended["evaluations"].items():
            if evaluation["outcome"] == "skipped":
                continue
            lines.append(f"{attribute_id}: {evaluation['outcome']} — {evaluation['reason']}")
            for evidence in evaluation["evidence"]:
                _append_evaluated_evidence(lines, evidence, evidence_label)
        remaining_terms = {key: value for key, value in recommended.get("known_terms", {}).items()
                           if (key not in recommended["evaluations"]
                               or recommended["evaluations"][key]["outcome"] == "skipped")}
        for attribute_id, facts in remaining_terms.items():
            for fact in facts:
                claim = fact.get("claim") or {}
                other_label = "Other selected term" if qualification == "selected-sces" else f"Other {evidence_label.lower()} term"
                lines.append(f"{other_label}, {attribute_id}: {fact['state']} — "
                             + fact.get("statement", ""))
                lines.append(f"  {evidence_label} {claim.get('id', 'unknown')}@{claim.get('revision', '?')}")
                for key in ("scope", "applicability"):
                    if fact.get(key):
                        lines.append(f"  {key.title()}: " + json.dumps(fact[key], sort_keys=True))
                for condition in fact.get("conditions", ()):
                    lines.append("  Condition: " + condition)
                for limitation in fact.get("limitations", ()):
                    lines.append("  Limit: " + limitation)
        lines.append("Other terms may lack evidence; inspect the full license text before use.")
        if qualification != "synthetic":
            lines.append(f"Inspect: license-index show --qualified --policy PATH {recommended['id']}")
        lines.extend(_text_option_lines(recommended))
    else:
        lines.append("No unique qualified recommendation is justified by the available evidence.")
        leaders = result.get("top_evidence_tie_count", 0)
        if result["candidate_count"] and result["tiers"]["preference_conflict"] == result["candidate_count"]:
            lines.append("Every remaining edition conflicts with all your stated preferences. "
                         "You can still compare editions or revise a preference.")
        if leaders and result.get("best_supported"):
            first = result["best_supported"][0]
            if not first["mandatory_matches"] and not first["preference_matches"]:
                lines.append("No answer has a confirmed match in the leading group. "
                             "Check the scope and conditions before relying on these editions.")
        if leaders > 1:
            lines.append(f"{leaders} candidates share the highest evidence rank. "
                         "Display order within that group is not a preference.")
        for item in result.get("best_supported", ())[:3]:
            if leaders:
                counts = Counter(row["outcome"] for row in item["evaluations"].values())
                lines.append(
                    f"{item['name']} (edition {item['edition']}, {item['id']}) — "
                    f"mandatory matches {item['mandatory_matches']}, "
                    f"preference matches {item['preference_matches']}, "
                    f"preference conflicts {item['preference_conflicts']}, "
                    f"conditional {counts['conditional']}, "
                    f"unknown or outside scope {item['unknown_count']}.")
                show_notice(item)
                if counts["conditional"] or item["unknown_count"]:
                    pending = [key for key, row in item["evaluations"].items()
                               if row["outcome"] in {"conditional", "unknown", "inapplicable"}]
                    lines.append("Still to verify: " + ", ".join(pending))
                if item.get("possible_conflicts"):
                    lines.append("Possible conflicts with mandatory answers: "
                                 + ", ".join(item["possible_conflicts"]))
        if leaders > 3:
            lines.append(f"Comparing three of {leaders} equally ranked candidates.")
            lines.append("Use --candidates with the same answers to inspect every tied edition.")
        for item in result.get("best_supported", ())[:3]:
            assessed = [f"{key}: {value['outcome']} — {value['reason']}"
                        for key, value in item["evaluations"].items()
                        if value["outcome"] != "skipped"]
            if assessed:
                lines.append(f"Candidate {item['name']} ({item['id']}) [{item['tier']}]: "
                             + ", ".join(assessed))
                for evaluation in item["evaluations"].values():
                    for evidence in evaluation["evidence"]:
                        _append_evaluated_evidence(lines, evidence, evidence_label)
    peers = result.get("best_supported", ())
    if result.get("tie_diagnosis"):
        diagnosis = result["tie_diagnosis"]
        lines.append(f"One tied pair: {diagnosis['left']} and {diagnosis['right']}")
        lines.extend(_tie_preview_lines(diagnosis))
    contrast = result.get("tie_comparison")
    if contrast:
        key = contrast["attribute_id"]
        lines.append(f"Compare {key} across {contrast['compared_count']} of "
                     f"{result['top_evidence_tie_count']} tied editions: {contrast['question']}")
        if contrast["required_context"]:
            lines.append("Recorded scope to check: " + json.dumps(contrast["required_context"], sort_keys=True))
        lines.append("Recorded labels: " + ", ".join(
            f"{count} {state}" for state, count in contrast["state_counts"].items()))
        left, right = contrast["examples"]
        for example in (left, right):
            lines.append(f"  {example['name']} [{example['id']}] — {example['state']}")
            show_notice(example)
            for condition in example["conditions"]:
                lines.append("    Condition: " + condition)
        lines.append("These differences need review. They do not break the tie or establish applicability.")
        if qualification != "synthetic":
            lines.append("Compare recorded findings: license-index choose --policy PATH "
                         f"--profile {left['id']} --against {right['id']} --attribute {key}")
    elif len(peers) >= 2 and qualification != "synthetic":
        lines.append("Compare recorded findings: license-index choose --policy PATH "
                     f"--profile {peers[0]['id']} --against {peers[1]['id']}")
    if result["uncertain_alternatives_count"]:
        lines.append(f"{result['uncertain_alternatives_count']} candidates still have material uncertainty.")
    lead = result.get("leading_match")
    if lead:
        lines.append(f"Leading edition for inspection only — {lead['name']} [{lead['id']}]")
        show_notice(lead)
        if qualification != "synthetic":
            lines.append(f"Inspect all recorded terms: license-index choose --policy PATH --profile {lead['id']}")
        lines.extend(_text_option_lines(lead))
    if result.get("open_findings"):
        labels = {"conditional": "conditional", "inapplicable": "outside scope",
                  "no_finding": "no finding", "textual_silence": "text silent",
                  "unresolved_finding": "unresolved finding", "other_uncertainty": "other uncertainty"}
        lines.append("Open comparisons across all uncertain editions. An edition can appear under several answers.")
        for row in result["open_findings"][:3]:
            reasons = ", ".join(f"{row['reasons'][key]['count']} {label}"
                                for key, label in labels.items() if key in row["reasons"])
            lines.append(f"  {row['attribute']} ({row['strength']}) — {reasons}. "
                         f"Only open answer for {row['only_open_answer']} editions.")
        if len(result["open_findings"]) > 3:
            lines.append("Use --json for the remaining open comparisons.")
        if any("conditional" in row["reasons"] for row in result["open_findings"][:3]):
            lines.append("Check the terms as well as the scope. Matching an activity alone may leave conditions open.")
        first = result["open_findings"][0]
        if lead and qualification != "synthetic":
            lines.append(f"Check one example: license-index choose --policy PATH --profile {lead['id']} "
                         f"--against {first['example_id']} --attribute {first['attribute']}")
        elif not lead:
            lines.append(f"Inspect an example during the interview with assess {first['example_id']}.")
    if result["front_runners"] and len(result["front_runners"]) > 1:
        lines.append("Equally ranked leaders: " + ", ".join(item["name"] for item in result["front_runners"][:10]))
    others = [item for item in result["alternatives"] if not lead or item["id"] != lead["id"]]
    if others:
        lines.append("Other candidates: " + ", ".join(
            f"{item['name']} [{item['tier']}]" for item in others[:10]))
    if result.get("ranking_comparisons"):
        names = {c["id"]: c["name"] for c in result["best_supported"]}
        basis = {"tier": "different levels of support for your answers",
                 "preference_matches": "more supported preferences",
                 "preference_conflicts": "fewer conflicts with preferences",
                 "mandatory_matches": "more supported mandatory requirements",
                 "unknown_count": "fewer unknown or out-of-scope answers",
                 "possible_conflicts": "fewer potential conflicts with mandatory requirements"}
        lines.append("How the leading edition compares on your answers. "
                     "An open question about an alternative does not disqualify it.")
        for pair in result["ranking_comparisons"]:
            first, second = pair["left"], pair["right"]
            labels = {key: names[key] if names[first] != names[second] else f"{names[key]} ({key})"
                      for key in (first, second)}
            lines.append(f"  {labels[first]} [{pair['left_tier']}] versus {labels[second]} [{pair['right_tier']}]")
            lines.append(f"    First ranking difference: {basis[pair['ranking_basis']]}.")
            for row in pair["differences"][:3]:
                label = _COMPARISON_LABELS.get(row["classification"], row["classification"].replace("_", " "))
                lines.append(f"    {row['question']} ({row['relevance']}: {row['requested']}, {label})")
                for side, identifier in (("left", first), ("right", second)):
                    assessment = row[side + "_evaluation"]
                    refs = ", ".join(f"{c['id']}@{c['revision']}" for c in row[side + "_claims"])
                    caution = " Possible conflict." if assessment.get("possible_conflict") else ""
                    lines.append(f"      {labels[identifier]}: {assessment['outcome']}.{caution}"
                                 + (f" Evidence: {refs}" if refs else ""))
            if len(pair["differences"]) > 3:
                lines.append("    See --json for all differences on your answers.")
            if qualification != "synthetic":
                policy = "" if archived else " --policy PATH"
                lines.append(f"    Inspect the evidence: license-index compare {first} {second}{policy} --detailed")
    if result.get("answers"):
        lines.append("A matched term does not verify which license governs a particular work "
                     "or compliance with all its conditions.")
    return "\n".join(lines)


_PRIORITY_TOPICS = {
    "endorsement": "Check whose names you may use to promote a derived product.",
    "linked_works": "Check how linking affects your application's distribution terms.",
    "network_interaction": "Check what users of a hosted service can request.",
    "larger_work": "Check the terms for distributing this software as part of a larger work.",
    "secondary_licenses": "Check whether another license can apply when combining code.",
    "license_combination": "Check how the terms apply when combining separately licensed components.",
    "patent_grant": "Check the patent rights you need before distributing or relying on the software.",
    "promotional_name_use": "Check whether you can use the authors' names to promote a derived product.",
    "trademark_use": "Check which names and marks you can use in your product.",
    "source_availability": "Plan how recipients will obtain source when you ship binaries.",
    "source_disclosure": "Plan how recipients will obtain source when you ship binaries.",
    "network_source_offer": "Check what you must offer users who interact with a hosted version.",
    "reciprocity": "Check which terms you can use for your changes.",
    "reciprocity_work": "Check which terms you can use for a combined work.",
    "reciprocity_file": "Check which terms you can use for modified files.",
    "notices": "Check the notices to include with your release.",
    "preserve_copyright_notice": "Check which copyright notices must travel with a copy.",
    "provide_license_text_with_copies": "Check what license text to include in your distribution.",
    "mark_changes": "Check how your release must identify changes, if required.",
    "modification": "Check the steps required before sharing your changes.",
    "termination": "Check when you or your recipients could lose rights.",
    "termination_for_breach": "Check what happens to your rights after a breach.",
    "copyright_grant": "Check which rights cover copying, changing and sharing the work.",
    "redistribute_binary": "Check what must accompany a compiled release.",
    "trademark": "Review the names and marks you plan to use.",
    "warranty": "Check what assurances recipients can rely on.",
    "version_choice": "Check which versions the project's licensing notice allows.",
}

# Wording alone must not promote a topic into the short view.
_COMPARISON_TOPICS = {
    **_PRIORITY_TOPICS,
    "use_software": "Can you run the software for your intended purpose?",
    "commercial_use": "Can you use the software commercially?",
    "commercial_revenue_threshold": "Does your revenue affect commercial use?",
    "commercial_redistribution": "Can you distribute the software in a commercial product?",
    "competing_product_use": "Can you use the software in a competing product?",
    "provide_competing_product": "Can you offer a competing product?",
    "modify_software": "Can you change the software?",
    "share_modifications": "What must you do before sharing your changes?",
    "redistribute_source": "What must accompany a source distribution?",
    "provide_coverage_statement": "Must you identify who offers the license and which portions it covers?",
    "pass_on_original_offer_notice": "Must you pass on the original notice identifying the parties and covered code?",
    "give_attribution": "Must you credit the original authors when sharing the software?",
    "carry_notice_attributions": "Which supplied attribution notices must you pass on?",
    "hosted_service_use": "Can you run the software as a service for others?",
    "ai_training": "Can you train AI models on the software or its contents?",
    "warranty_disclaimer": "Does the license expressly disclaim warranties?",
    "liability_limit": "Does the license limit the licensor's liability for losses?",
    "reinstatement_after_cure": "Can you regain rights after fixing a violation?",
    "governing_law": "Does the license specify which law governs disputes?",
    "special_exception": "Does an exception change how a restriction applies?",
}


def _contrast_priority(row):
    """Prefer a specific provision opposite a gap over two superficially different labels."""
    def signals(cell):
        if "facts" not in cell:
            return ({cell["state"]} if cell["sources"] else set()), set()
        return ({f["state"] for f in cell["facts"]},
                {f.get("projection", {}).get("source_predicate") for f in cell["facts"]})
    a, pa = signals(row["left"])
    b, pb = signals(row["right"])
    missing = {"unresolved", "not_addressed", "explicit_absence", "inapplicable"}
    if not (a | b) - missing:
        return 5
    if not a or not b:
        return 2 if row["attribute_id"] in _PRIORITY_TOPICS else 4
    if bool(a - missing) != bool(b - missing):
        if (a | b) & {"not_addressed", "explicit_absence"}:
            return 0
        if "partial-coverage" in pa | pb:
            # A bounded answer opposite an explicit term can be more useful
            # than two descriptions with different assessment labels.
            return 0 if row["attribute_id"] in _PRIORITY_TOPICS and row["attribute_id"] != "copyright_grant" else 3
        if "documented" in (a | b):
            return 4
        return 2
    if "facts" not in row["left"] and (a | b) & {"condition", "restriction"}:
        return 1
    if a != b:
        return 1
    if pa != pb:
        return 3
    return 4


def _comparison_premise(fact, labels):
    return (fact["state"], fact.get("projection", {}).get("source_predicate"),
            _edition_words(labels, fact["statement"]),
            [_edition_words(labels, value) for value in fact["limitations"]])


def _extra_conditions(pair, row):
    """Find a strict superset of documented conditions for a single aligned observation."""
    if row.get("comparison") != "different_conditions":
        return None
    conditions = {}
    premises = []
    for side in ("left", "right"):
        facts = row[side]["facts"]
        if len(facts) != 1:
            return None
        fact, labels = facts[0], pair[side]["identifiers"]
        premises.append(_comparison_premise(fact, labels))
        conditions[side] = {_edition_words(labels, value): value for value in fact["conditions"]}
    # A longer list of conditions does not explain a change in the underlying finding.
    if premises[0] != premises[1]:
        return None
    for more, less in (("left", "right"), ("right", "left")):
        if conditions[less] and conditions[more].keys() > conditions[less].keys():
            return more, [value for words, value in conditions[more].items() if words not in conditions[less]]
    return None


def _edition_id(session, identifier):
    matches = [c.id for c in session.snapshot.candidates if c.kind == "license" and c.state == "active"
               and identifier.casefold() in {s.casefold() for s in (c.id, *c.identifiers)}]
    require(len(matches) == 1, f"unknown or ambiguous active license: {identifier}. Use its canonical ID.")
    return matches[0]


def _link_source_records(view, snapshot, attribute, *, compared=()):
    """Offer separate inspection by provenance without joining scoped evidence."""
    if snapshot is None or snapshot.qualification != "selected-sces":
        return
    def digests(candidate):
        return {value for fact in candidate.facts.get(attribute, ())
                if fact.qualification == "selected-sces"
                and isinstance(value := fact.scope.get("provenance"), str)
                and re.fullmatch(r"sha256:[0-9a-f]{64}", value)}
    active = [c for c in snapshot.candidates if c.state == "active" and c.kind == "license"]
    current = next(c for c in active if c.id == view["candidate_id"])
    provenance = digests(current)
    if not provenance:
        return
    links = [{"candidate_id": c.id, "edition": c.edition, "provenance": digest,
              "attribute_id": attribute}
             for c in sorted(active, key=lambda item: item.id) if c.id != current.id and c.id not in compared
             for digest in sorted(provenance & digests(c))]
    if links:
        view["other_source_records"] = links


def _source_record_lines(view, *, draft=False):
    links = view.get("other_source_records")
    if not links:
        return []
    name = view.get("compared_as") or view["name"]
    lines = [f"Other records sharing a source digest with {name}. Scopes may differ. "
             "Their findings are excluded from this comparison."]
    for link in links:
        other, key = link["candidate_id"], link["attribute_id"]
        action = (f"--compare-profile {other} --compare-attribute {key}" if draft else
                  f"license-index compare {view['candidate_id']} {other} --attribute {key}")
        lines.append(f"  {link['edition']} · {action}")
    return lines


def _identified_pair(session, values, *, attribute=None):
    ids = [_edition_id(session, value) for value in values]
    pair = session.compare_profiles(*ids, attribute_id=attribute)
    if attribute is not None and not pair.get("focused_context"):
        pair["focused_attribute"] = attribute
    for side, value in zip(("left", "right"), values, strict=True):
        view = pair[side]
        if pair.get("focused_attribute"):
            _link_source_records(view, session.snapshot, attribute, compared=ids)
        view["compared_as"] = next((label for label in view["identifiers"]
                                    if label.casefold() == value.casefold()), view["candidate_id"])
    return pair


def _provisional_pair(catalog, identifiers):
    from .index import comparison
    legacy = comparison(catalog, identifiers, allow_same=True)
    left, right = legacy["records"]
    rows = []
    # The original registry uses two keys for version elections. Preserve
    # both raw records and never overwrite a profile with two observations.
    versions = ("version_choice", "version_election")
    recorded_versions = [[k for k in versions if entry["dimensions"].get(k, {}).get("sources")]
                         for entry in (left, right)]
    align = all(len(keys) == 1 for keys in recorded_versions) and recorded_versions[0] != recorded_versions[1]
    for key, a in left["dimensions"].items():
        b = right["dimensions"][key]
        fields = {}
        if align and key in versions:
            if key == "version_election":
                continue
            (first,), (second,) = recorded_versions
            a, b = left["dimensions"][first], right["dimensions"][second]
            fields = {"source_attributes": {"left": first, "right": second}}
        if not a["sources"] or not b["sources"]:
            kind = "insufficient_evidence"
        elif "unresolved" in (a["state"], b["state"]):
            kind = "unresolved"
        elif (a["state"], a["text"]) == (b["state"], b["text"]):
            kind = "same_provisional_description"
        else:
            kind = "textual_treatment"
        rows.append({**fields, "attribute_id": key, "classification": kind, "relevance": "other",
                     "left": a, "right": b})
    return {**legacy, "knowledge_qualification": "provisional",
            "same_edition": left["identifier"] == right["identifier"],
            "left": {"name": left["identifier"], "compared_as": left["identifier"]},
            "right": {"name": right["identifier"], "compared_as": right["identifier"]},
            "classifications": dict(sorted(Counter(r["classification"] for r in rows).items())),
            "rows": rows}


_COMPARISON_LABELS = {
    "edition_label_only": "matching recorded terms apart from the edition label",
    "scope_difference": "scope differs",
    "textual_treatment": "difference in wording or coverage",
    "unresolved": "effect unresolved",
    "insufficient_evidence": "insufficient evidence",
}


_VERSION_QUESTIONS = {
    "proxy-version-acceptance": "Can a proxy approve a future version?",
    "unnumbered-version-choice": "What if the notice gives no version number?",
    "choose-gplv2-or-fsf-published-later-version": "Does the notice allow later versions?",
    "stated-later-edition-election": "Does the notice allow later versions?",
    "elect-agplv3-or-a-later-fsf-published-agpl-version": "Does the notice allow later versions?",
    "stated-later-library-edition-election": "Does the library notice allow later versions?",
    "software-later-revision-election": "Can you choose a later revision?",
    "version-election": "Which versions does the notice allow?",
}


_CONTEXT_QUESTIONS = {
    "organizational-scope": "Which affiliates count when your organization exercises rights?",
    "copyright-duration": "Does the copyright grant expressly address duration and revocability?",
    "patent-litigation-termination": "Before filing a patent claim, which rights could you lose?",
    "contribution-terms": "What terms apply when you submit a contribution?",
    "voluntary-support": "Whose obligations do you take on when offering support or warranties?",
    "noncompliance-reinstatement": "When can rights resume after you correct a violation?",
    "source-contents": "Which files, scripts and libraries belong in the source package?",
    "written-source-offer": "Who can request source and how long must you honor a written offer?",
    "forward-source-offer": "When can you pass along a source offer you received?",
    "source-format": "How must recipients be able to open and copy the source?",
    "installation-information": "When must you help recipients install a modified version?",
    "acceptance-and-sublicensing": "Which actions signal acceptance and who licenses downstream recipients?",
    "running-and-contractors": "Can you run the software privately or give a copy to a contractor?",
    "whole-work-and-aggregation": "When do the terms cover the whole product or leave separate works outside?",
    "copy-fees-and-recipients": "What can you charge for copies and what rights pass to recipients?",
    "verbatim-copy-notices": "Which notices and license copies travel with unchanged source?",
    "modified-interface-notices": "How must you mark changes and display notices in interactive software?",
    "geographical-distribution-limit": "Who can limit distribution to particular countries and when?",
    "patent-arrangement-scope": "Which patent agreements can affect distribution?",
    "brand-rights": "When may you use a name or mark in a notice or product?",
    "support-responsibility": "Who is responsible if you offer support or a warranty?",
    "secondary-and-later-versions": "Can you distribute under another license or a later version?",
    "legal-impediments": "What must you do if a legal order prevents compliance?",
    "litigation-forum": "Where can a license dispute be heard and under which law?",
    "license-document": "Can you change the license document itself and how is it interpreted?",
    "reuse-and-sale": "What does the text say about selling copies or granting rights downstream?",
    "promotional-names": "Can you use a name to promote a derived product?",
    "supplementary-terms": "When can you add or remove terms or combine differently licensed material?",
    "combined-work-terms": "Which terms can you choose for an application linked to a library?",
    "library-relinking": "Can users replace the library or relink your application?",
    "library-header-material": "What must accompany object code that uses library headers?",
    "library-input-dependency": "What if a modified library needs data or functions from your application?",
    "side-by-side-libraries": "What must you supply when shipping libraries side by side?",
    "library-version-choice": "Which library license versions does the notice let you choose?",
    "offer-modified-version-corresponding-source-to-interacting-remote-users":
        "How should you offer source to remote users of a modified version?",
    "knowing-patent-reliance": "What if you rely on a patent license to distribute the software?",
    "selective-patent-extension": "Who else can benefit from a patent license granted to some recipients?",
    "discriminatory-patent-arrangement": "Which patent arrangements can prevent distribution?",
    "technological-measures": "What limits apply to enforcing technical protection measures?",
    "derivative-boundary": "Which modifications fall within the definition of a derivative work?",
    "notice-additions": "What can you add to a NOTICE file?",
    "notice-content": "Which notices must you preserve or add when shipping copies?",
    "patent-acts": "Which uses and patent claims does the express grant cover?",
    "contributor-identity": "Who counts as a contributor?",
    "default-warranty": "Which warranties are disclaimed and who bears the risk?",
    "damages-coverage": "Whose liability for damages is limited and what exceptions apply?",
}

# Display links only. These claims are not additional scored answers.
_RELATED_CONTEXT = {
    "network_source_offer": (
        "network-interaction-without-copy-transfer-falls-outside-conveying-definition",
        "offer-modified-version-corresponding-source-to-interacting-remote-users",
    ),
    "mark_changes": ("modified-source-date-notice",),
    "provide_license_text_with_copies": ("notice-additions",),
    "reciprocity_file": (
        "distribute-covered-source-under-mpl-inform-recipients-and-preserve-source-rights",
        "choose-larger-work-terms-while-complying-with-mpl-for-covered-software",
    ),
}


def _related_context_lines(pair, side, key):
    """Show separately qualified details without changing the paired verdict."""
    terms = pair[side].get("context_terms", ())
    if not terms:
        return []
    equivalent = {row["topic"] for row in pair.get("context_comparisons", ())
                  if row["classification"] == "equivalent_findings"}
    lines = []
    for topic in _RELATED_CONTEXT.get(key, ()):
        for term in terms:
            if term["topic"] == topic and topic not in equivalent:
                source = term["claim"]
                lines.append(f"    Related term: {term['statement']} ({source['id']}@{source['revision']})")
                if topic == "notice-additions":
                    lines.append("    " + " ".join(term["conditions"] + term["limitations"]))
    return lines


def _download_context(pair):
    """Show a paired delivery route without assuming it is the only option."""
    terms = [[t for t in pair[s].get("context_terms", ())
              if t["topic"] == "designated-place-source-access"] for s in ("left", "right")]
    if any(len(group) != 1 for group in terms):
        return []
    (first,), (second,) = terms
    if all(first[k] == second[k] for k in ("statement", "conditions", "limitations")):
        return []
    lines = ["For binary downloads, check where you must offer source. "
             "These are specific delivery options. See --detailed for all conditions and limits."]
    for side, finding in zip(("left", "right"), (first, second)):
        locations = ", ".join(edge["citation"]["locator"] for edge in finding["sources"])
        label = pair[side].get("compared_as") or pair[side]["name"]
        lines.append(f"  {label} — {finding['statement']} ({locations})")
    # Peer delivery and incidental receipt have different triggers. A finding
    # for one edition cannot supply the other edition's answer.
    shared = {r["topic"] for r in pair.get("context_comparisons", ())
              if r["classification"] == "equivalent_findings"}
    for topic, title in (("peer-source-directions", "Sending object code to peers"),
                         ("incidental-peer-receipt", "Receiving a copy from peers")):
        if topic in shared:
            continue
        entries = [(side, term) for side in ("left", "right")
                   for term in pair[side].get("context_terms", ()) if term["topic"] == topic]
        if not entries:
            continue
        lines.append(f"  {title} [--attribute {topic}]")
        for side, term in entries:
            source = term["claim"]
            label = pair[side].get("compared_as") or pair[side]["name"]
            lines.append(f"    {label} — {term['statement']} ({source['id']}@{source['revision']})")
            lines.extend("      " + c for c in term["conditions"])
            if term.get("predicate") == "explicit-absence":
                lines.append("      Silence about this route establishes neither permission nor prohibition.")
        if len({side for side, _ in entries}) == 1:
            lines.append("    No corresponding finding here for the other edition.")
    return lines


def _patent_termination_lines(by_topic, side):
    """Quote only explicit patent caveats from a scoped negative breach finding."""
    breach = by_topic.get("termination_for_breach")
    if not breach or breach["classification"] in {"equivalent_findings", "edition_label_only"}:
        return []
    facts = breach[side]["facts"]
    if len(facts) != 1 or facts[0]["state"] != "explicit_absence":
        return []
    fact = facts[0]
    ref = fact.get("claim")
    if not ref:
        return []
    return [f"    General breach and patent termination: {fact['statement']} {limit} "
            f"({ref['id']}@{ref['revision']})"
            for limit in fact["limitations"]
            if "patent" in limit.casefold() and "terminat" in limit.casefold()]


def _short_finding(key, fact):
    """Fold only the exact repeated scope reminder into the summary's scope note."""
    statement = fact["statement"]
    suffix = (f" For the shared {key} question, this conditional answer applies only to the stated "
              "activity, material and conditions.")
    if fact["state"] == "conditional" and statement.endswith(suffix) and statement[:-len(suffix)].strip():
        return statement[:-len(suffix)]
    return statement


def _distribution_followup(pair, row, summarize):
    """Link a skipped notice comparison to the distribution instructions."""
    if (row["attribute_id"] not in {"mark_changes", "preserve_copyright_notice"}
            or "requirement" in row or row["classification"] in {"edition_label_only", "equivalent_findings"}
            or row.get("comparison") == "candidate_name_only_in_wording"):
        return []
    cells = [row[side]["facts"] for side in ("left", "right")]
    if not all(len(cell) == 1 and cell[0].get("statement") for cell in cells):
        return []
    states = {cell[0]["state"] for cell in cells}
    if ("inapplicable" in states or not states & {"require", "conditional"}
            or cells[0][0]["statement"] == cells[1][0]["statement"]
            or not (states & {"not_addressed", "explicit_absence"} or row["classification"] == "scope_difference")):
        return []
    key = row["attribute_id"]
    label = "Changed files" if key == "mark_changes" else "Upstream notices"
    scope = "Scopes differ. " if row["classification"] == "scope_difference" else ""
    lines = [f"  {label}. {scope}Check --attribute {key} for conditions and exceptions."]
    for side in ("left", "right"):
        fact = row[side]["facts"][0]
        ref = fact.get("claim") or {}
        caution = {"not_addressed": " (text silent)", "explicit_absence": " (bounded absence)",
                   "conditional": " (conditional)", "unresolved": " (unresolved)"}.get(fact["state"], "")
        lines.append(f"    {pair[side]['name']}{caution} — {summarize(key, fact)} "
                     f"({ref.get('id', 'unbound')}@{ref.get('revision', '?')})")
        # An exception may occur only in a condition, even when the finding
        # reads like an unconditional instruction.
        lines.extend("      " + condition for condition in fact["conditions"]
                     if condition not in fact["statement"])
    return lines


_LEADING_ACTIVITIES = ("patent-litigation-termination", "notice-content", "patent-acts")


def _activity_order(topics, classifications):
    paired = [key for key in topics if key in _CONTEXT_QUESTIONS
              and classifications.get(key) == "textual_treatment"]
    # Keep patent acts with a paired litigation trigger. Otherwise prefer
    # the time-sensitive delivery and cure steps over further grant detail.
    priority = (*_LEADING_ACTIVITIES, "contribution-terms", "written-source-offer",
                "noncompliance-reinstatement")
    if "patent-litigation-termination" not in paired:
        priority = ("combined-work-terms", "library-relinking",
                    "notice-content", "written-source-offer", "noncompliance-reinstatement",
                    "patent-acts", "contribution-terms")
    paired.sort(key=lambda key: priority.index(key) if key in priority else len(priority))
    count = 3 if tuple(paired[:3]) == _LEADING_ACTIVITIES else 2
    return paired[:count], paired[count:]


def _activity_index(keys):
    """Group navigation only. No availability or difference is inferred from a group."""
    if len(keys) <= 2:
        return " ".join(f"{_CONTEXT_QUESTIONS[k]} [--attribute {k}]" for k in keys)
    if len(keys) <= 6:
        return "use --attribute with one of " + ", ".join(keys) + "."
    groups = (
        ("Resolve disputes", ("legal-impediments", "litigation-forum", "license-document")),
        ("Reuse and support", ("reuse-and-sale", "secondary-and-later-versions", "promotional-names",
                               "brand-rights", "support-responsibility", "voluntary-support")),
        ("Use a library", ("combined-work-terms", "library-relinking", "library-header-material",
                           "library-input-dependency", "side-by-side-libraries", "library-version-choice")),
        ("Deliver source", ("written-source-offer", "forward-source-offer", "source-contents",
                            "source-format", "installation-information", "peer-source-directions")),
        ("Ship changes", ("verbatim-copy-notices", "modified-interface-notices", "notice-content",
                          "copy-fees-and-recipients", "geographical-distribution-limit")),
        ("Combine or delegate", ("whole-work-and-aggregation", "supplementary-terms",
                                 "running-and-contractors", "acceptance-and-sublicensing")),
        ("Check patent terms", ("patent-acts", "patent-litigation-termination", "patent-arrangement-scope",
                                "knowing-patent-reliance", "selective-patent-extension",
                                "discriminatory-patent-arrangement")),
    )
    remaining = dict.fromkeys(keys)
    lines = ["use --attribute with one topic."]
    for label, group in groups:
        present = [key for key in group if key in remaining]
        if present:
            lines.append(f"  {label} — " + ", ".join(present))
            for key in present:
                del remaining[key]
    if remaining:
        lines.append("  Other topics — " + ", ".join(remaining))
    return "\n".join(lines)


_REUSE_TOPICS = ("promotional-names", "reuse-and-sale", "notice-content",
                 "default-warranty", "damages-coverage")


def _reuse_overview(pair, classifications):
    paired = {k for k, state in classifications.items() if state == "textual_treatment"}
    return ({"reuse-and-sale", "default-warranty", "damages-coverage"} <= paired
            and paired.issubset(_REUSE_TOPICS)
            and all("requirement" not in r and r["relevance"] == "other" for r in pair["rows"]))


def _activity_summary(pair, topics, classifications, *, index_only=False, overview_words=None,
                      followups=(), compact_labels=False):
    """Prioritize actionable paired evidence and point to narrower findings."""
    expanded, deferred = _activity_order(topics, classifications)
    if compact_labels and tuple(expanded) == _LEADING_ACTIVITIES:
        # Explain the patent grant before the event that can end it.
        expanded = ["notice-content", "patent-acts", "patent-litigation-termination"]
    notes = []
    matching = []
    reuse = _reuse_overview(pair, classifications)
    if reuse:
        paired = [k for k in _REUSE_TOPICS if k in expanded or k in deferred]
        matching = [k for k in paired if _matching_descriptions(pair, k)]
        expanded = [k for k in paired if k not in matching]
        deferred = []
    if overview_words is not None:
        # A list of links alone leaves the developer to discover the difference.
        # Fit a complete pair, including conditions, exceptions and citations.
        # Never shorten a term to fit or present only the shorter side.
        order = sorted(expanded, key=lambda key: key != "notice-content")
        link_words = sum(len(line.split()) for line in followups)
        examples = []
        for key in order:
            if _matching_descriptions(pair, key):
                continue
            example = _activity_summary(pair, [key], classifications)
            example[0] += f" [--attribute {key}]"
            size = sum(len(line.split()) for line in example)
            if size <= overview_words:
                defer = size + link_words > overview_words
                examples.append((defer, size if defer else 0, key, example))
        if examples:
            # Prefer retaining the links. If none fit, spend their space on
            # a complete paired finding before offering more navigation.
            # When replacing links, use the shortest complete comparison.
            defer_links, _, key, example = min(examples, key=lambda item: item[:2])
            if defer_links:
                followups = ()
            notes.extend(example)
            expanded.remove(key)
        index_only = True
    if index_only:
        notes.extend(f"{_CONTEXT_QUESTIONS[key]} [--attribute {key}]" for key in expanded)
        expanded = []
    scoped_limits = [set(term.get("limitations", ())) for side in ("left", "right")
                     for term in pair[side].get("context_terms", ()) if term["topic"] in expanded
                     and (not reuse or term["topic"] in {"reuse-and-sale", "promotional-names"})]
    common = set.intersection(*scoped_limits) if scoped_limits else set()
    shared = []
    omission = False
    for topic in expanded:
        compact = reuse and topic in {"notice-content", "default-warranty", "damages-coverage"}
        notes.append(_CONTEXT_QUESTIONS[topic] + (f" [--attribute {topic}]" if compact or compact_labels else ""))
        for side in ("left", "right"):
            for term in pair[side]["context_terms"]:
                if term["topic"] != topic:
                    continue
                ref = term["claim"]
                omission |= term.get("predicate") == "explicit-absence"
                name = ((reuse or compact_labels) and pair[side].get("compared_as")) or pair[side]["name"]
                notes.append(f"  {name} — {term['statement']} "
                             f"({' '.join(term['conditions'])}) [{ref['id']}@{ref['revision']}]")
                if compact and term["predicate"] != "explicit-absence":
                    continue
                if term.get("limitations"):
                    limits = [text for text in term["limitations"] if text not in common]
                    shared.extend(text for text in term["limitations"] if text in common and text not in shared)
                    if limits:
                        notes.append("    " + " ".join(limits))
    if shared:
        notes.append("Both editions: " + " ".join(shared))
    if matching:
        noun = "description matches" if len(matching) == 1 else "descriptions match"
        notes.append(f"{len(matching)} scoped {noun}. This does not establish legal equivalence.")
        if "notice-content" in matching:
            notes.append("Use each edition’s own notice conditions.")
    if reuse and any(k in expanded for k in ("notice-content", "default-warranty", "damages-coverage")):
        notes.append("Check linked topics for exceptions before relying on these terms. Enforceability remains open.")
    if omission:
        notes.append("The wording alone does not resolve the legal effect of an omission.")

    if overview_words is not None or compact_labels:
        if followups:
            notes[:0] = [*followups, ""]
        # Keep the exhaustive topic index in detailed mode. Label gaps by side.
        if deferred:
            noun = "topic" if len(deferred) == 1 else "topics"
            notes.append(f"{len(deferred)} more paired activity {noun}.")
        for side in ("left", "right"):
            present = {term["topic"] for term in pair[side].get("context_terms", ())}
            single = sum(classifications.get(key) == "insufficient_evidence" for key in present)
            if single:
                name = pair[side].get("compared_as") or pair[side]["name"]
                noun = "topic" if single == 1 else "topics"
                notes.append(f"Only {name} assessed on {single} activity {noun}.")
        return notes
    if deferred:
        notes.append("Other comparisons: " + _activity_index(deferred))
    for side in ("left", "right"):
        single = [k for k in topics if classifications.get(k) == "insufficient_evidence"
                  and k in _CONTEXT_QUESTIONS and any(t["topic"] == k for t in pair[side].get("context_terms", ()))]
        if single:
            if reuse:
                name = pair[side].get("compared_as") or pair[side]["name"]
                notes.append(f"Only {name} assessed: " + ", ".join(single))
            else:
                notes.append(f"Only {pair[side]['name']} assessed here: " + _activity_index(single))
    return notes


def _focused_term_lines(profile):
    terms = profile.get("version_elections") or profile.get("context_terms")
    if not terms:
        return [f"{profile['name']} — no assessment for this topic."]
    lines = _inspection_lines(profile)
    for term in terms:
        scope = term["scope"]
        lines.append(f"  {term['predicate'].replace('-', ' ').capitalize()} · "
                     f"{scope['activity'].replace('-', ' ')} · {scope['material'].replace('-', ' ')}")
        lines.append(f"  Edition: {scope['edition']} · {scope['authority']} · {scope['revision']}")
    return lines


def _related_evidence_lines(pair):
    lines = []
    for item in pair.get("related_evidence", ()):
        lines.append(f"Separate evidence for {item['name']} · {item['attribute_id']}. "
                     "Check its own trigger before applying this to a combination.")
        for fact in item["facts"]:
            _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]}, "Evidence")
        lines.extend(_inspection_lines(item))
    return lines


def _focused_context_summary(pair):
    comparison, = pair["context_comparisons"]
    topic = comparison["topic"]
    classification = comparison["classification"]
    lines = [f"{pair['left']['name']} versus {pair['right']['name']}",
             f"Evidence: {pair['knowledge_revision']} [{pair['knowledge_qualification']}]",
             _VERSION_QUESTIONS.get(topic) or _CONTEXT_QUESTIONS.get(topic, topic.replace("-", " ").capitalize()),
             f"{topic} [{classification}] · This topic does not affect Choose scores."]
    if pair["knowledge_qualification"] == "archive-observation":
        lines.append("Archive observations are unverified. Use --policy to verify the evidence.")
    for side in ("left", "right"):
        profile = pair[side]
        lines.extend(_choice_notice_lines(profile))
        if side == "right" and pair["same_edition"]:
            lines.append("Both identifiers resolve to the same edition. Check any notice-specific choices.")
            break
        lines.extend(_focused_term_lines(profile))
    lines.extend(_related_evidence_lines(pair))
    lines.append({
        "insufficient_evidence": "One-sided evidence cannot establish a difference.",
        "unresolved": "The evidence leaves the comparison unresolved.",
        "equivalent_findings": "The findings match only within the recorded scope.",
        "textual_treatment": "Compare the wording within each stated scope. Legal effects may depend on other facts.",
    }[classification])
    lines.append("Silence does not establish permission, prohibition, waiver or legal equivalence.")
    return "\n".join(lines)


def _comparison_link(pair, row, topic):
    """Keep the comparison class and each side's evidence status with the drill-down."""
    kind = row["classification"]
    label = _COMPARISON_LABELS.get(kind, kind.replace("_", " "))
    states = {"not_addressed": "text silent", "explicit_absence": "no express provision",
              "unresolved": "unresolved", "inapplicable": "outside scope",
              "permit": "permission", "require": "requirement", "prohibit": "prohibition",
              "conditional": "conditional term"}
    findings = []
    for side in ("left", "right"):
        facts = row[side]["facts"]
        name = pair[side].get("compared_as") or pair[side]["name"]
        status = "multiple findings" if facts else "no assessment"
        if len(facts) == 1:
            status = states.get(facts[0]["state"], "see finding")
        findings.append((name, status))
    if findings[0][1] != findings[1][1]:
        label += " · " + ", ".join(f"{name} — {status}" for name, status in findings)
    return f"{topic} [{label}] [--attribute {row['attribute_id']}]"


def _pair_summary(pair, *, detailed=False):
    body = _comparison_body(pair, detailed=detailed)
    if "eligibility" not in pair:
        return body
    lines = ["Choose eligibility across all answers. Inspecting a license leaves your choices unchanged."]
    for side in ("left", "right"):
        view = pair["eligibility"][side]
        name = pair[side].get("compared_as") or pair[side]["name"]
        if view["tier"] != "excluded":
            lines.append(f"{name} remains under consideration ({view['tier']}).")
            continue
        lines.append(f"{name} was excluded by mandatory requirements.")
        for item in view["mandatory_conflicts"]:
            key = item["attribute_id"]
            lines.append(f"  {key} = {item['requested']} — {item['reason']}")
            for ref in item["claims"]:
                label = "Grant you rejected" if ref in item["rejected_grants"] else "Evidence"
                lines.append(f"    {label}: {ref['id']}@{ref['revision']}")
    return "\n".join([*lines, "", body])


def _comparison_body(pair, *, detailed=False):
    if pair.get("focused_context"):
        return _focused_context_summary(pair)
    focused = pair.get("focused_attribute")
    detailed = detailed or focused is not None
    provisional = pair["knowledge_qualification"] == "provisional"
    topics = []
    activity_notes = []
    activity_count = 0
    classifications = {}
    versions = {}
    lines = [f"{pair['left']['name']} versus {pair['right']['name']}"]
    if provisional:
        lines.append("Provisional profile descriptions. Use --policy with the pinned checkout for selected evidence.")
        lines.append("These summaries vary in detail. Differences in description alone do not establish different rights.")
    else:
        lines.append(f"Evidence: {pair['knowledge_revision']} [{pair['knowledge_qualification']}]")
        versions = {r["topic"]: r["classification"] for r in pair.get("version_comparisons", ())}
        for side in ("left", "right"):
            lines.extend(_choice_notice_lines(pair[side]))
            if not focused and (detailed or pair["same_edition"]) and (side == "left" or not pair["same_edition"]):
                for key in sorted({t["topic"] for t in pair[side].get("version_elections", ()) if t.get("topic")}):
                    label = _COMPARISON_LABELS.get(versions.get(key), "notice-dependent version choice")
                    lines.append(f"Inspect this version choice with --attribute {key} ({label}).")
                lines.extend(_inspection_lines(pair[side], terms=False))
        if not focused and not pair["same_edition"]:
            classifications = {r["topic"]: r["classification"] for r in pair.get("context_comparisons", ())}
            topics = sorted({t["topic"] for s in ("left", "right") for t in pair[s].get("context_terms", ())
                             if classifications.get(t["topic"]) != "equivalent_findings"})
            if topics:
                if not detailed:
                    activity_notes.extend(_activity_summary(pair, topics, classifications))
                    activity_count = len(activity_notes)
                else:
                    lines.append("Additional terms depend on the activity. A missing finding leaves the other "
                                 "license unresolved on that point.")
                    for topic in topics:
                        lines.append(f"Inspect this activity with --attribute {topic}.")
                        if topic in _CONTEXT_QUESTIONS:
                            lines.append(_CONTEXT_QUESTIONS[topic])
                        for side in ("left", "right"):
                            terms = [t for t in pair[side].get("context_terms", ()) if t["topic"] == topic]
                            lines.extend(_inspection_lines({"name": pair[side]["name"], "context_terms": terms}))
        if not detailed and not pair["same_edition"] and any(v != "equivalent_findings" for v in versions.values()):
            if "insufficient_evidence" in versions.values():
                if all(pair[s].get("version_elections") for s in ("left", "right")):
                    activity_notes.append("Both editions address version choices. Some questions lack paired evidence.")
                else:
                    activity_notes.append("Only one edition has version findings here. The other remains unresolved.")
            activity_notes.append("Check the governing notice before switching versions.")
        if pair["knowledge_qualification"] == "archive-observation":
            lines.append("Archive observations are unverified. Use --policy to verify the evidence.")
    if pair["same_edition"]:
        lines.append("Both identifiers resolve to the same edition. Unknown findings remain unknown.")
        left, right = pair["left"], pair["right"]
        if (left.get("compared_as") != right.get("compared_as")
                and all(side.get("compared_as") in side.get("identifiers", ()) for side in (left, right))):
            lines.append("Distinct identifiers share this edition. Their version or exception choices "
                         "may differ. Check the identifier actually offered by the project.")
            for side in (left, right):
                lines.append(f"  {side['compared_as']} — {side.get('registry_name', side['name'])}")
        if not focused:
            return "\n".join(lines)
    if focused:
        lines.append(f"Showing only {focused}.")
        lines.extend(_source_record_lines(pair["left"]))
        if not pair["same_edition"]:
            lines.extend(_source_record_lines(pair["right"]))
    if "tie_diagnosis" in pair:
        lines.append("These candidates are tied on the current evidence.")
        lines.extend(_tie_preview_lines(_terminal_safe_data(pair["tie_diagnosis"])))
    field = "sources" if provisional else "facts"
    coverage = {side: {row["attribute_id"] for row in pair["rows"] if row[side][field]}
                for side in ("left", "right")}
    for side, observed in coverage.items():
        if not observed:
            extent = "for this topic" if focused else "in this inventory"
            lines.append(f"No assessment recorded for {pair[side]['name']} {extent}.")
    paired = coverage["left"] & coverage["right"]
    if not paired:
        lines.append("No topic has evidence for both editions. One-sided findings cannot establish a difference.")
    priority = {key: i for i, key in enumerate(_PRIORITY_TOPICS)}

    def decision_differs(row):
        left, right = (row.get(side + "_evaluation", {}) for side in ("left", "right"))
        return (left.get("outcome") != right.get("outcome")
                or bool(left.get("rejected_grants")) != bool(right.get("rejected_grants")))

    def order(row):
        key = row["attribute_id"]
        relevance = {"mandatory": 0, "preference": 1, "other": 2}[row["relevance"]]
        # Prioritize concrete distribution decisions over incidental changes
        # in how otherwise unrelated questions were assessed.
        contrast = _contrast_priority(row)
        return (relevance, not decision_differs(row), key not in priority and contrast > 0,
                contrast, priority.get(key, len(priority)))

    rows = sorted(pair["rows"], key=order)
    if detailed and not provisional and any(
            fact["state"] == "explicit_absence" and "no express provision of this kind: No " in fact["statement"]
            for row in rows for side in ("left", "right") for fact in row[side]["facts"]):
        lines.append("In explicit_absence findings, a repeated negative describes one textual omission. "
                     "It does not reverse the finding.")
    by_topic = {r["attribute_id"]: r for r in rows}
    reuse = not detailed and _reuse_overview(pair, classifications)
    grouped_notices = (not detailed and classifications.get("notice-content") == "textual_treatment"
                       and all("requirement" not in by_topic.get(k, {}) for k in (
                           "mark_changes", "preserve_copyright_notice", "carry_notice_attributions",
                           "provide_license_text_with_copies")))
    if grouped_notices:
        attribution = by_topic.get("carry_notice_attributions")
        if attribution:
            unclear = [pair[s].get("compared_as") or pair[s]["name"] for s in ("left", "right")
                       if not attribution[s]["facts"] or any(f["state"] in {"unresolved", "not_addressed"}
                                                           for f in attribution[s]["facts"])]
            if unclear:
                activity_notes.append("For other cases the broader attribution "
                                      "question remains open for " + ", ".join(unclear)
                                      + ". Check --attribute carry_notice_attributions.")
    # Keep short, topic-specific scope limits next to the findings they
    # qualify. Repeated profile-wide caveats remain in the detailed view.
    limit_counts = {}
    if not detailed and not provisional:
        for side in ("left", "right"):
            limit_counts[side] = Counter(
                limit for item in rows
                for limit in {value for f in item[side]["facts"] for value in f.get("limitations", ())})
    shown_terms = {}
    related_shown = set()
    scope_warning = False
    shown = 0
    delivery_end = None
    notice_links = []
    folded_scope = False

    def summarize(key, fact):
        nonlocal folded_scope
        text = _short_finding(key, fact)
        folded_scope |= text != fact["statement"]
        return text

    # The paired patent-acts and litigation findings give the scope,
    # trigger and limits together. Prefer them over repeating the broader
    # patent question when the complete notice comparison also fits.
    patent_overview = []
    if (not detailed and pair["knowledge_qualification"] == "selected-sces"
            and "mark_changes" in by_topic and rows[0]["attribute_id"] == "patent_grant"
            and all(len(rows[0][s]["facts"]) == 1 for s in ("left", "right"))
            and by_topic["mark_changes"]["classification"] == "textual_treatment"
            and rows[0]["classification"] == "textual_treatment"
            and all(r["relevance"] == "other" and "requirement" not in r
                    and not decision_differs(r) and (
                        r["attribute_id"] in {"patent_grant", "mark_changes"}
                        or r["classification"] in {"equivalent_findings", "scope_difference",
                                                   "unresolved", "insufficient_evidence", "edition_label_only"})
                    for r in rows)
            and all(classifications.get(k) == "textual_treatment" for k in _LEADING_ACTIVITIES)
            and all(len([t for t in pair[side]["context_terms"] if t["topic"] == k]) == 1
                    for side in ("left", "right") for k in _LEADING_ACTIVITIES)
            and not any(_matching_descriptions(pair, k) for k in _LEADING_ACTIVITIES)):
        complete = _activity_summary(pair, topics, classifications, compact_labels=True)
        if sum(len(line.split()) for line in complete) <= 530:
            patent_overview = complete

    gaps = 0
    omitted = 0
    grouped = {}
    followups = []
    conditional_topics = []
    for row in rows:
        key, kind = row["attribute_id"], row["classification"]
        if not focused and not decision_differs(row) and kind in {
                "equivalent_findings", "same_provisional_description"}:
            continue
        gap = kind in {"unresolved", "insufficient_evidence"}
        if gap:
            gaps += 1
        if patent_overview:
            omitted += 1
            continue
        if reuse and not decision_differs(row):
            # Keep the general notice row until both editions have a notice assessment.
            retain = not grouped_notices and key == "preserve_copyright_notice"
            if kind == "conditional_difference":
                conditional_topics.append(key)
            notice = grouped_notices and key == "preserve_copyright_notice"
            if not retain and (gap or kind in {"scope_difference", "edition_label_only", "conditional_difference"}
                               or (kind == "textual_treatment" and notice)
                               or (kind == "textual_treatment" and key == "promotional_name_use"
                                   and classifications.get("promotional-names") == "textual_treatment")):
                omitted += 1
                continue
        if not detailed and key == "carry_notice_attributions" and "requirement" not in row and all(
                (side, key) in related_shown for side in ("left", "right")):
            continue
        if not detailed and (shown + len(followups) >= (3 if paired else 1)
                             or (provisional and kind == "textual_treatment"
                                 and row["left"]["state"] == row["right"]["state"] == "documented")
                             or (not decision_differs(row) and (
                                 row.get("comparison") == "candidate_name_only_in_wording"
                                 or _contrast_priority(row) == 5))):
            if not grouped_notices and delivery_end is not None and (links := _distribution_followup(pair, row, summarize)):
                notice_links.extend(links)
            else:
                omitted += 1
            continue
        topic = _COMPARISON_TOPICS.get(key, row.get("question", key.replace("_", " ")))
        # A single comparison can already include several linked findings.
        # Once it fills the overview, defer secondary questions as a unit.
        # Keep the usual priority slots, including any explicit Choose answers.
        if (shown and not detailed and not provisional and paired
                and row["relevance"] == "other" and "requirement" not in row
                and not decision_differs(row)
                and (followups or sum(len(line.split()) for line in lines) +
                     sum(len(fact["statement"].split()) for side in ("left", "right")
                         for fact in row[side]["facts"]) > 220)):
            followups.append(_comparison_link(pair, row, topic))
            omitted += 1
            continue
        relevance = "" if row["relevance"] == "other" else " · " + row["relevance"]
        extra = None if detailed or "requirement" in row else _extra_conditions(pair, row)
        if extra:
            side, conditions = extra
            signature = (side, tuple(conditions), relevance)
            if signature not in grouped:
                shown += 1
                grouped[signature] = [f"\nAdditional recorded condition for {pair[side]['name']}{relevance}",
                                      *(f"  {value}" for value in conditions)]
            claims = [(row[s]["facts"][0].get("claim") or {}) for s in ("left", "right")]
            refs = ", ".join(f"{c['id']}@{c['revision']}" for c in claims if c)
            grouped[signature].append(f"  {key.replace('_', ' ')}" + (f" ({refs})" if refs else ""))
            continue
        shown += 1
        if (key == "reinstatement_after_cure" and kind == "scope_difference" and not detailed
                and "requirement" not in row and "requirement" not in by_topic.get("termination_for_breach", {})
                and "noncompliance-reinstatement" in _activity_order(topics, classifications)[0]):
            activity_notes.append("The general cure assessments cover different scopes. Inspect them with "
                                  "--attribute reinstatement_after_cure or --attribute termination_for_breach.")
            omitted += 1
            continue
        if key == "carry_notice_attributions":
            related_shown.update((side, key) for side in ("left", "right"))
        if (key == "reciprocity_file" and not detailed and not provisional
                and "requirement" not in row and "requirement" not in by_topic.get("reciprocity_work", {})
                and classifications.get("combined-work-terms") == "textual_treatment"):
            # Prefer the actual linking test over a general changed-file answer.
            # Keep the broader assessments discoverable under their own scopes.
            lines.extend(["", *_activity_summary(pair, ["combined-work-terms"], classifications)])
            lines.append("For the broader file and whole-work assessments, check --attribute reciprocity_file "
                         "and --attribute reciprocity_work.")
            omitted += 1
            topics.remove("combined-work-terms")
            remaining = _activity_summary(pair, topics, classifications)
            activity_notes[:activity_count] = remaining
            activity_count = len(remaining)
            continue
        if (key == "source_disclosure" and not detailed and not provisional
                and not pair["same_edition"] and "requirement" not in row
                and (delivery := _download_context(pair))):
            lines.extend(["", *delivery])
            continue
        label = _COMPARISON_LABELS.get(kind, kind.replace("_", " "))
        if kind == "unresolved" and not provisional and any(
                (fact.get("projection") or {}).get("source_predicate") == "partial-coverage"
                for side in ("left", "right") for fact in row[side]["facts"]):
            label = "partial answer, broader effect unresolved"
        if provisional and kind == "textual_treatment":
            label = "compare recorded descriptions"
        lines.append(f"\n{topic} [{label}{relevance}]")
        if key == "patent_grant" and not detailed and not provisional and all(
                any(f["state"] in {"permit", "conditional"} for f in row[s]["facts"])
                for s in ("left", "right")):
            lines.append("  A limit described for just one grant may also apply to the other. "
                         "Different levels of detail do not establish different patent rights.")
        if "requirement" in row:
            request = row["requirement"]
            lines.append(f"  Your answer: {request['state']}")
            for key_name in ("conditions", "context", "context_actions"):
                if request[key_name]:
                    lines.append(f"    {key_name}: " + json.dumps(request[key_name], ensure_ascii=False,
                                                                 sort_keys=True))
        if kind == "scope_difference" and not scope_warning:
            lines.append("  The findings may cover different circumstances. Check where their conditions overlap.")
            scope_warning = True
        for side in ("left", "right"):
            name = pair[side]["name"]
            if not detailed and len(pair[side].get("identifiers", ())) == 1:
                name = min(name, pair[side]["identifiers"][0] or name, key=len)
            cell = row[side]
            if "requirement" in row:
                judgment = row[side + "_evaluation"]
                lines.append(f"  {name} [{judgment['outcome']}] {judgment['reason']}")
                for decision in judgment.get("rejected_grants", ()):
                    claim = decision["claim"]
                    scope = ", ".join(f"{k}={v}" for k, v in sorted(decision["context"].items()))
                    lines.append(f"    Grant you rejected for {name} — {claim['id']}@{claim['revision']}"
                                 + (f" ({scope})" if scope else ""))
            if provisional:
                refs = ", ".join(s["locator"] + (" " + s["url"] if detailed else "") for s in cell["sources"])
                lines.append(f"  {name} [{cell['state']}] {cell['text']}" + (f" ({refs})" if refs else ""))
                continue
            if not cell["facts"]:
                lines.append(f"  {name} — no assessment")
            for fact in cell["facts"]:
                claim = fact.get("claim") or {}
                if detailed:
                    lines.append(f"  {name}")
                    _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]}, "Evidence")
                else:
                    caution = {"unresolved": " (unresolved)", "not_addressed": " (text silent)",
                               "inapplicable": " (outside scope)"}.get(fact["state"], "")
                    lines.append(f"  {name}{caution} — {summarize(key, fact)} "
                                 f"({claim.get('id', 'unbound')}@{claim.get('revision', '?')})")
                    shown_conditions = ()
                    scoped_term = (key in {"network_source_offer", "mark_changes", "reciprocity_file",
                                           "patent_grant"}
                                   and fact["state"] in {"permit", "require", "prohibit", "conditional",
                                                         "explicit_absence"})
                    if (scoped_term or key in {"copyright_grant", "redistribute_binary", "reciprocity_file",
                                               "termination_for_breach"}
                            or row.get("comparison") == "different_conditions"):
                        terms = tuple(term for term in fact["conditions"] if term not in fact["statement"])
                        if (row.get("comparison") == "different_conditions"
                                and len(row["left"]["facts"]) == len(row["right"]["facts"]) == 1):
                            other = "right" if side == "left" else "left"
                            common = {_edition_words(pair[other]["identifiers"], term)
                                      for term in row[other]["facts"][0]["conditions"]}
                            terms = tuple(term for term in terms
                                          if _edition_words(pair[side]["identifiers"], term) not in common)
                        if terms and sum(map(len, terms)) <= (900 if key == "patent_grant" else 440):
                            if (side, terms) in shown_terms and key != "patent_grant":
                                lines.append(f"    Same recorded conditions as for {shown_terms[side, terms]}.")
                            else:
                                lines.append("    Conditions: " + " ".join(terms))
                                shown_terms[side, terms] = key.replace("_", " ")
                            shown_conditions = terms
                    if scoped_term:
                        limits = [value for value in fact.get("limitations", ())
                                  if limit_counts[side][value] == 1 and value not in fact["statement"]
                                  and value not in shown_conditions]
                        if limits and sum(map(len, limits)) <= 480:
                            lines.append("    Limits: " + " ".join(limits))
                        elif limits:
                            lines.append(f"    Check --detailed --attribute {key} for the limits on this finding.")
                        if (key == "patent_grant" and fact["state"] in {"permit", "conditional"}
                                and len(cell["facts"]) == 1 and (focused or detailed or
                                classifications.get("patent-litigation-termination") != "textual_treatment")):
                            lines.extend(_patent_termination_lines(by_topic, side))
                if not detailed and not provisional and len(cell["facts"]) == 1:
                    if (grouped_notices or reuse) and key in {"provide_license_text_with_copies", "preserve_copyright_notice"}:
                        continue
                    links = _related_context_lines(pair, side, key) if not focused else []
                    lines.extend(links)
                    related = {"provide_license_text_with_copies": "carry_notice_attributions",
                               "preserve_copyright_notice": "carry_notice_attributions",
                               "reinstatement_after_cure": "termination_for_breach",
                               "reciprocity_file": "reciprocity_work"}.get(key)
                    if links and key == "network_source_offer":
                        related = "special_exception"
                    elif links and key == "reciprocity_file":
                        related = "redistribute_binary"
                    if related in by_topic and (side, related) not in related_shown:
                        context = by_topic[related][side]["facts"]
                        eligible = {"require", "permit", "conditional"}
                        if related == "carry_notice_attributions":
                            if by_topic[related]["classification"] in {"equivalent_findings", "edition_label_only"}:
                                continue
                            eligible.update(("unresolved", "not_addressed"))
                        if (len(context) == 1 and context[0]["state"] in eligible
                                and context[0]["statement"] != fact["statement"]):
                            related_shown.add((side, related))
                            finding = context[0]
                            ref = finding.get("claim") or {}
                            caution = {"unresolved": "(unresolved) ", "not_addressed": "(text silent) "}.get(
                                finding["state"], "")
                            lines.append(f"    Check --attribute {related} for the applicable conditions. "
                                         f"{caution}{summarize(related, finding)} ({ref.get('id', 'unbound')}@"
                                         f"{ref.get('revision', '?')})")
                            limit = {"termination_for_breach": 440, "reciprocity_work": 900}.get(related, 0)
                            if sum(map(len, finding["conditions"])) <= limit:
                                lines.extend("    " + term for term in finding["conditions"]
                                             if term not in finding["statement"])
        if key == "provide_license_text_with_copies" and not detailed and not provisional and paired:
            delivery_end = len(lines)
    if detailed:
        lines.extend(_related_evidence_lines(pair))
    if notice_links:
        lines[delivery_end:delivery_end] = notice_links
    for group in grouped.values():
        lines.extend(group)
    if patent_overview:
        patent_overview.append("Inspect the broader questions with --attribute patent_grant or "
                               "--attribute mark_changes.")
        activity_notes[:activity_count] = patent_overview
        shown = len(_LEADING_ACTIVITIES)
    elif (activity_count and not detailed and not provisional and shown and not reuse
            and (followups or sum(len(line.split()) for line in (*lines, *activity_notes)) > 340)):
        # Move whole findings together with their conditions, never cut a sentence
        # or leave one side of an activity in the overview without its counterpart.
        available = 490 - sum(len(line.split()) for line in (*lines, *activity_notes[activity_count:]))
        activity_notes[:activity_count] = _activity_summary(
            pair, topics, classifications, overview_words=available, followups=followups)
        followups = []
    if followups:
        lines.extend(["", *followups])
    if activity_notes:
        lines.extend(["", *activity_notes])
    # Keep navigation outside the budget for complete paired evidence.
    if not detailed and not pair["same_edition"] and not focused and not provisional and versions:
        lines.extend(_version_links(pair, versions))
    if conditional_topics:
        lines.append("Conditions differ for " + ", ".join(conditional_topics) + ".")
    if not detailed and shown and not provisional and folded_scope:
        lines.append("Conditional findings apply only to the stated activity, material and conditions.")
    if not shown and provisional and any(r["classification"] == "textual_treatment" for r in rows):
        lines.append("The descriptions differ. Check --detailed for the evidence before drawing a conclusion.")
    elif not shown and not reuse and any(r["classification"] in {"scope_difference", "conditional_difference"} for r in rows):
        lines.append("The assessments cover different situations or conditions. "
                     "They leave the effect under matching circumstances open.")
    elif not shown and topics:
        if not reuse:
            lines.append("The shared questions establish no clear difference. "
                         "Check the activity-specific terms separately.")
    elif not shown and not focused and any(kind != "equivalent_findings" for kind in versions.values()):
        lines.append("The shared questions establish no clear difference. "
                     "Check the notice-dependent version choices separately.")
    elif not shown:
        lines.append("No clear difference established. " + (
            "Assessment coverage or evidence is insufficient." if gaps else
            "The recorded findings match or differ only in presentation."))
    elif focused and rows[0]["classification"] in {"equivalent_findings", "same_provisional_description"}:
        lines.append("The records match on this topic. Other topics were not compared.")
    elif not any(r["classification"] not in {"equivalent_findings", "same_provisional_description",
                                              "insufficient_evidence", "unresolved"} for r in rows):
        lines.append("The evidence leaves this comparison open. A term shown on one side may also apply on the other.")
    elif not provisional and all(r["classification"] in {
            *_COMPARISON_LABELS, "equivalent_findings"} for r in rows):
        lines.append("This comparison leaves differences in legal effect under matching conditions open.")
    if not detailed and not provisional and (shown or omitted or activity_notes or topics):
        detail = "scope, conditions and limits"
        if omitted:
            noun = "attribute" if omitted == 1 else "attributes"
            detail += f" ({omitted} {noun} deferred)"
        lines.append(f"Use --detailed for {detail}.")
    elif omitted:
        noun = "comparison" if omitted == 1 else "comparisons"
        lines.append(f"Use --detailed to inspect {omitted} additional {noun}.")
    counts = [f"{gaps} attribute" + ("" if gaps == 1 else "s")]
    for label, findings in (("activity topic", classifications), ("version choice", versions)):
        if findings and not focused:
            count = sum(kind in {"unresolved", "insufficient_evidence"} for kind in findings.values())
            counts.append(f"{count} {label}" + ("" if count == 1 else "s"))
    lines.append("Unresolved or missing findings (" + ", ".join(counts) + "). "
                 "Silence does not establish rights or legal equivalence.")
    return "\n".join(lines)


def _numbered_passage(raw, locator):
    """Find an unambiguous numbered section, preserving the exact original bytes."""
    match = re.match(r"^§(\d+)(?=$|[, (])", locator)
    if not match:
        return None
    headings = list(re.finditer(rb"(?m)^[ \t]*(\d+)\. [A-Z]", raw))
    numbered = [i for i, heading in enumerate(headings)
                if heading.group(1).decode("ascii") == match[1]]
    if len(numbered) != 1:
        return None
    i = numbered[0]
    if i + 1 >= len(headings) or int(headings[i + 1][1]) != int(match[1]) + 1:
        return None
    start, end = headings[i].start(), headings[i + 1].start()
    return {"start": start, "end": end, "sha256": sha256(raw[start:end]).hexdigest()}


def _cell_references(cell):
    sources = [dict(s) for s in cell.get("sources", [])]
    for fact in cell.get("facts", []):
        for edge in fact["sources"]:
            citation = edge.get("citation")
            if citation and edge.get("basis", {}).get("kind") == "source":
                sources.append({**citation, "basis": edge["basis"]})
    return sources


def _publisher_passages(catalog, pair, rows, sides):
    """Match exact citation ranges against admitted, locally packaged publisher bytes."""
    texts = {}
    unavailable = {}
    for side in sides:
        view = pair[side]
        labels = view.get("identifiers", [view["name"]])
        if view.get("compared_as") in labels:
            labels = [view["compared_as"]]
        elif len(labels) > 1:
            # An edition ID alone cannot select one of several application variants.
            labels = []
        unavailable[side] = "no_packaged_text" if labels else "ambiguous_identifier"
        for identifier in labels:
            if identifier in catalog.packaged:
                raw, package = catalog.text(catalog.resolve(identifier))
                # Catalog.text checks the edition, source, rights pin and bytes.
                # Never infer Markdown ranges from numbered section headings.
                if (package["representation"] == "publisher plain text"
                        or (package["representation"] == "publisher source Markdown"
                            and pair["knowledge_qualification"] != "provisional")):
                    texts[side] = raw, package
                    break
                unavailable[side] = "unsupported_representation"
    for row in rows:
        row["legal"] = {}
        for side in sides:
            cell = row[side]
            sources = _cell_references(cell)
            passages = []
            seen = set()
            if side in texts:
                raw, package = texts[side]
                for ref in sources:
                    if "sources" in cell and pair["knowledge_qualification"] == "provisional":
                        section = _numbered_passage(raw, ref["locator"])
                        if section is None:
                            continue
                        ref = {**ref, **section}
                    start, end = ref.get("start"), ref.get("end")
                    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(raw)
                            or end - start == len(raw) or (start, end) in seen
                            or sha256(raw[start:end]).hexdigest() != ref.get("sha256")):
                        continue
                    try:
                        passage = raw[start:end].decode("utf-8")
                    except UnicodeDecodeError:
                        # Byte offsets may bisect a character. Keep the citation
                        # rather than changing the bytes to fit the display.
                        continue
                    seen.add((start, end))
                    passages.append({"start": start, "end": end, "sha256": ref["sha256"],
                                     "locator": ref.get("locator", ""),
                                     "source": package["source"], "rights": package["rights"],
                                     "document_sha256": package["sha256"],
                                     "text": passage})
            status = ("unassessed" if pair.get("focused_context") and not cell.get("facts") else
                      "verified" if passages else "no_reference" if not sources else
                      unavailable[side] if side not in texts else "no_verified_subrange")
            row["legal"][side] = {"references": sources, "passages": passages, "excerpt_status": status}


def _comparison_passages(catalog, pair):
    rows = list(pair["rows"])
    contexts = {}
    for field, key in (("version_elections", "version_election_legal"), ("context_terms", "context_legal")):
        pair.pop(key, None)
        if not pair.get("focused_attribute") and any(pair[s].get(field) for s in ("left", "right")):
            contexts[key] = {s: {"facts": pair[s].get(field, [])} for s in ("left", "right")}
            rows.append(contexts[key])
    _publisher_passages(catalog, pair, rows, ("left", "right"))
    for key, context in contexts.items():
        pair[key] = context["legal"]


def _legal_topics(pair, *, rows="context_comparisons", field="context_terms", legal="context_legal"):
    """Align already verified excerpts by topic without changing the JSON export."""
    for comparison in pair.get(rows, ()):
        if comparison["classification"] == "equivalent_findings" and not pair.get("focused_context"):
            continue
        topic = comparison["topic"]
        cells = {}
        for side in ("left", "right"):
            pool = pair[legal][side]
            terms = [t for t in pair[side].get(field, ()) if t["topic"] == topic]
            refs = _cell_references({"facts": terms})
            passages = [p for p in pool["passages"] if any(
                type(r.get("start")) is int and type(r.get("end")) is int
                and all(r.get(k) == p[k] for k in ("start", "end", "sha256")) for r in refs)]
            status = pool["excerpt_status"]
            if not terms:
                status = "unassessed"
            elif not refs:
                status = "no_reference"
            elif not passages and status == "verified":
                status = "no_verified_subrange"
            cells[side] = {"references": refs, "passages": passages, "excerpt_status": status}
        yield {"attribute_id": _CONTEXT_QUESTIONS.get(topic, topic.replace("-", " ").capitalize()),
               "classification": comparison["classification"], "legal": cells}


def _legal_view(pair):
    from itertools import zip_longest
    from textwrap import wrap
    focused = pair.get("focused_attribute") or pair.get("focused_context")
    if pair["same_edition"] and not focused:
        return _pair_summary(pair)
    lines = [f"Original passages · {pair['knowledge_qualification']}",
             ("Draft excerpts show linked clauses. Publisher excerpts require verified local text."
              if pair.get("draft_comparison") else "Only locally verified publisher passages are shown.")
             + " See the full text for surrounding terms."]
    excerpts = {}
    citations = {}
    if "version_election_legal" in pair:
        lines.append("Version choices depend on the applicable terms and notice. "
                     "No automatic switch is inferred.")
    context = ([{"attribute_id": pair.get("focused_context", "Version choices"),
                 "classification": (pair["context_comparisons"][0]["classification"]
                                    if pair.get("focused_context") else "notice-dependent context"),
                 "legal": pair["version_election_legal"]}] if "version_election_legal" in pair else [])
    if "version_election_legal" in pair and pair.get("version_comparisons"):
        context = list(_legal_topics(pair, rows="version_comparisons", field="version_elections",
                                     legal="version_election_legal"))
    if "context_legal" in pair and pair.get("context_comparisons"):
        context.extend(_legal_topics(pair))
    elif "context_legal" in pair:
        context.append({"attribute_id": "Additional terms", "classification": "activity-dependent context",
                        "legal": pair["context_legal"]})
    for row in [*context, *pair["rows"]]:
        if not focused and row["classification"] in {
                "equivalent_findings", "same_provisional_description"}:
            continue
        if not focused and not any(cell["references"] for cell in row["legal"].values()):
            continue
        lines.append(f"\n{row['attribute_id']} [{row['classification']}]")
        columns = []
        for side in ("left", "right"):
            cell = row["legal"][side]
            column = [pair[side]["name"]]
            for entry in cell["passages"]:
                key = (side, entry["document_sha256"], entry["start"], entry["end"], entry["sha256"])
                if key in excerpts:
                    column.append(f"See passage {excerpts[key]}.")
                    continue
                excerpts[key] = f"P{len(excerpts) + 1}"
                column.append(f"{excerpts[key]} {entry['source']} [{entry['start']},{entry['end']})")
                column.extend(entry["text"].splitlines())
            if not cell["passages"]:
                column.append({
                    "intent_only": "Intent only. No license text was generated.",
                    "no_linked_clause": "No clause linked to this topic. The draft's effect remains open.",
                    "unassessed": "No assessment for this topic. Its effect remains unknown.",
                    "no_reference": "No source reference for this topic.",
                    "no_packaged_text": "No publisher text packaged for this identifier.",
                    "ambiguous_identifier": "Choose an exact identifier for this edition.",
                    "unsupported_representation": "This text format is unavailable for excerpts.",
                    "no_verified_subrange": "No verified excerpt range within the packaged text.",
                }.get(cell.get("excerpt_status"), "No verified excerpt available."))
            repeated = []
            seen = set()
            for ref in cell["references"]:
                key = (side, json.dumps(ref, sort_keys=True))
                if key in seen:
                    continue
                seen.add(key)
                if key in citations:
                    repeated.append(citations[key])
                    continue
                basis = ref.get("basis", {})
                source = f"{basis['id']}@{basis['revision']}" if "id" in basis and "revision" in basis else ""
                label = " ".join(filter(None, (source, ref.get("locator"), ref.get("url"))))
                if label:
                    citations[key] = f"R{len(citations) + 1}"
                    column.append(f"{citations[key]} {label}")
            if repeated:
                column.append("See references " + ", ".join(repeated) + ".")
            columns.append([piece for line in column for piece in wrap(line, 52) or [""]])
        lines.extend(f"{a:<52} | {b}" for a, b in zip_longest(*columns, fillvalue=""))
    if not excerpts and not citations and not pair.get("draft_comparison"):
        lines.append("No differing passages with source references available.")
        kinds = {row["classification"] for row in pair["rows"]}
        kinds.update(item["classification"] for item in pair.get("context_comparisons", ()))
        kinds.update(item["classification"] for item in pair.get("version_comparisons", ()))
        if kinds == {"equivalent_findings"}:
            lines.append("The assessed findings match within their recorded scope. "
                         "This does not establish legal equivalence.")
        elif kinds & {"insufficient_evidence", "unresolved"}:
            lines.append("Evidence is insufficient or unresolved for some topics. "
                         "Missing passages cannot establish equivalence.")
        else:
            lines.append("Excerpt availability alone cannot establish equivalence. "
                         "Use --detailed to inspect the recorded findings.")
    return "\n".join(lines)


def compare_command(catalog, args):
    identifiers = args.identifiers
    attribute = getattr(args, "attribute", None)
    if args.policy is not None or (catalog.root / ARCHIVED_SNAPSHOT).exists():
        snapshot, provenance = load_knowledge(catalog, args.policy)
        session = SelectionSession(snapshot)
        pair = _identified_pair(session, identifiers, attribute=attribute)
        for side in ("left", "right"):
            _attach_text_options(catalog, pair[side], provenance)
            if hasattr(catalog, "spdx_exact"):
                record = catalog.spdx_exact(pair[side]["compared_as"])
                if record:
                    pair[side]["registry_name"] = record["origin"]["name"]
    else:
        pair = _provisional_pair(catalog, identifiers)
        if attribute is not None:
            pair["rows"] = [r for r in pair["rows"] if r["attribute_id"] == attribute]
            require(pair["rows"], "unknown comparison attribute")
            pair["focused_attribute"] = attribute
            pair["classifications"] = {pair["rows"][0]["classification"]: 1}
    pair["format"] = "license-comparison-v1"
    if args.legal:
        _comparison_passages(catalog, pair)
        return pair, None if args.json else _legal_view(pair)
    return pair, None if args.json else _pair_summary(pair, detailed=args.detailed or args.legal)


def _compare_remaining(session, values, *, attribute=None, include_excluded=False):
    remaining, leaders = session.comparison_candidates()
    if tuple(values) == ("tied",):
        require(not include_excluded, "name two editions when including excluded licenses")
        values = session.example_tied_pair(leaders)
    require(len(values) == 2, "use: compare FIRST SECOND or compare tied")
    pair = _identified_pair(session, values, attribute=attribute)
    ids = {pair[side]["candidate_id"] for side in ("left", "right")}
    if include_excluded:
        pair["eligibility"] = {side: session.comparison_eligibility(pair[side]["candidate_id"])
                               for side in ("left", "right")}
    else:
        require(ids <= remaining, "choose two remaining candidates or use --include-excluded to inspect exclusions")
    if len(ids) == 2 and ids <= {row["id"] for row in leaders}:
        diagnosis = session._diagnose_tie(pair["left"]["candidate_id"], pair["right"]["candidate_id"],
                                          leaders, pair=pair if attribute is None else None, remaining=remaining)
        preview = {side: diagnosis[side] for side in ("left", "right")}
        reasons = {cause: [key for key in keys if attribute is None or attribute == key]
                   for cause, keys in diagnosis["reasons"].items()}
        for field in ("conditional_previews", "question_previews", "conditional_questions", "scoped_questions"):
            items = [p for p in diagnosis.get(field, ())
                     if attribute is None or p.get("action", p)["attribute_id"] == attribute]
            if items:
                preview[field] = items
        if attribute is None:
            for field in ("question_limits", "unscored_context", "combined_previews"):
                if field in diagnosis:
                    preview[field] = diagnosis[field]
        if attribute is None or len(preview) > 2:
            preview["reasons"] = {cause: keys for cause, keys in reasons.items() if keys}
            pair["tie_diagnosis"] = preview
    return pair


def _format_profile_comparison(result, *, detailed):
    data = _terminal_safe_data(result)
    if data.get("focused_context"):
        return _pair_summary(data)
    lines = [f"Knowledge: {data['knowledge_revision']} [{data['knowledge_qualification']}]"]
    if data["knowledge_qualification"] == "archive-observation":
        lines.append("Unverified archive observations. Use --policy to verify the selected evidence.")
    if data["question_vocabulary_qualification"] == "frozen-source-unselected":
        lines.append("The question wording has no selected SCES claim of its own.")
    for label, side in (("A", "left"), ("B", "right")):
        item = data[side]
        lines.append(f"{label}  {item['name']}  {item['edition'] or ''} ({item['candidate_id']})")
        lines.extend(_choice_notice_lines(item))
        if detailed:
            lines.extend(_inspection_lines(item))
    for row in data["rows"]:
        lines.append(f"{row['attribute_id']}  [{row['comparison'].replace('_', ' ')}]  {row['question']}")
        for label, side in (("A", "left"), ("B", "right")):
            cell = row[side]
            states = ", ".join(fact["state"] for fact in cell["facts"]) or "no fact"
            scope = ", ".join(cell["required_context_dimensions"])
            lines.append(f"  {label}  {states}" + (f"  (context: {scope})" if scope else ""))
            if detailed:
                for fact in cell["facts"]:
                    _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]},
                                               "Source claim")
    if not detailed:
        lines.append("Add --attribute ID to inspect both sets of claims, conditions and limits.")
    lines.append(data["coverage_note"])
    return "\n".join(lines)


def _format_assessment(report):
    view = _terminal_safe_data(report)
    candidate = view["candidate"]
    lines = [f"{candidate['name']} ({candidate['edition'] or 'edition unspecified'}) [{candidate['id']}]",
             f"Knowledge: {view['knowledge_revision']} [{view['knowledge_qualification']}]",
             f"Assessment: {candidate['tier']}",
             f"{view['candidate_count']} of {view['population_count']} candidates remain.", view["note"]]
    lines.extend(_text_option_lines(candidate))
    if view["knowledge_qualification"] == "archive-observation":
        lines.append("Archive observations are unverified.")
    if view["question_vocabulary_qualification"] == "frozen-source-unselected":
        lines.append("The question wording has no selected SCES claim of its own.")
    if view["inactive_answers"]:
        lines.append("Inactive answers are excluded from this assessment.")
    for number, proposal in enumerate(view["conditional_revisions"], 1):
        action = proposal["action"]
        key = action["attribute_id"]
        lines.append(f"To inspect a conditional alternative for {key}, type "
                     f"'consider {candidate['id']} {number}'. It would revise your requirement for all editions.")
        lines.extend(_confirmation_notice(proposal))
    if len({p["action"]["attribute_id"] for p in view["conditional_revisions"]}) > 1:
        lines.append(f"To preview several different answers together, type consider {candidate['id']} "
                     "followed by comma-separated revision numbers. This never accepts the revisions.")
    for preview in view["scope_previews"]:
        key = preview["attribute_id"]
        lines.append(f"Possible scope for {key} on this edition only. No answers changed.")
        if any(option.get("clears_term_decisions") for option in preview["options"]):
            lines.append("  Changing scope clears all grant rejections and confirmations for this answer "
                         "across editions. These previews assume that reset. Review the terms again afterward.")
        for option in preview["options"]:
            details = json.dumps(option["details"], ensure_ascii=False, sort_keys=True)
            lines.append(f"  {details} -> {option['outcome']}. {option['reason']}")
            for term in option["remaining_terms"]:
                claim = term["claim"]
                source = f" ({claim['id']}@{claim['revision']})" if claim else ""
                lines.append(f"  These details alone cannot settle the following term{source}.")
                lines.extend(f"    {condition}" for condition in term["conditions"])
        lines.append(f"Only if these details describe your situation, use 'context {key} DIMENSION VALUE' "
                     "for each detail. This changes the comparison for all editions.")
    for review in view.get("grant_reviews", ()):
        key = review["attribute_id"]
        lines.append(f"Does the recorded permission fit your limits for {key}? "
                     f"To inspect it in Choose, type 'review {candidate['id']} {key} grant'.")
    for review in view["pending_term_reviews"]:
        lines.append(f"Check {len(review['terms'])} potentially opposing term(s) for "
                     f"{review['attribute_id']}. In Choose, type "
                     f"'review {candidate['id']} {review['attribute_id']}'.")
    for cell in view["unanswered_followups"]:
        lines.append(f"Open question after {', '.join(cell['related_answers'])}: "
                     f"{cell['question']} [{cell['attribute_id']}]")
        if not cell["facts"]:
            lines.append("  No recorded finding. This question remains unresolved.")
        for fact in cell["facts"]:
            _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]}, "Finding")
    for answer in view["answers"]:
        key = answer["attribute_id"]
        row = candidate["evaluations"][key]
        lines.append(f"{key} ({answer['strength']}, {answer['state']}): {row['outcome']} — {row['reason']}")
        for fact in row["evidence"]:
            _append_evaluated_evidence(lines, fact, "Finding")
    return "\n".join(lines)


def _proposal_lines(preview):
    lines = []
    counts = preview["outcomes"]
    lines.append(f"Proposed answer across {preview['remaining']} remaining editions. "
                f"Exact support {counts['supported']}, conflict {counts['conflict']}, "
                f"conditional {counts['conditional']}, unknown {counts['unknown']}, "
                f"outside scope {counts['inapplicable']}.")
    if counts["supported"] == 1 and preview["remaining"] > 1 and not counts["conflict"]:
        lines.append("Only one edition has exact support. The others remain open. "
                    "This answer alone cannot establish a unique recommendation.")
    return lines + _projected_lines(preview["projected_result"])


def _projected_lines(projected):
    lines = []
    lines.append(f"With your other answers and no further confirmations, "
                f"{projected['candidate_count']} editions would remain "
                f"({projected['restored']} restored, {projected['newly_excluded']} newly excluded).")
    if projected["recommended_id"]:
        lines.append(f"Choose would recommend {projected['recommended_id']}.")
    elif projected["top_evidence_tie_count"] > 1:
        lines.append(f"{projected['top_evidence_tie_count']} editions would tie for first place.")
    elif not projected["candidate_count"]:
        lines.append("No edition would meet all mandatory requirements.")
    else:
        lines.append("One edition would rank first, but the evidence would not support a unique recommendation.")
    lines.append("Your answers are unchanged.")
    return lines


def _combined_preview(session, identifier, numbers):
    parts = numbers.split(",")
    require(all(p.isascii() and p.isdecimal() and not p.startswith("0") and len(p) <= 9 for p in parts),
            "use comma-separated displayed revision numbers, for example 1,3")
    report = session.preview_conditional_revisions(identifier, [int(p) for p in parts])
    lines = [f"Preview for {identifier} ({report['knowledge_qualification']}). "
             "Each change would apply to all editions. Review and accept changes individually."]
    for proposal in report["proposals"]:
        action = proposal["action"]
        lines.append(f"  {proposal['number']}. {action['attribute_id']} ({action['strength']})")
        lines.extend(_confirmation_notice(proposal))
        lines.extend("    " + term for term in action["conditions"])
        if action["context"]:
            lines.append("    Scope: " + json.dumps(action["context"], sort_keys=True))
        if proposal.get("claim"):
            lines.append("    Evidence: " + json.dumps(proposal["claim"], sort_keys=True))
    lines.append(f"Edition assessment: {report['prior_tier']} to {report['projected_tier']}.")
    joint = report["joint_outcomes"]
    lines.append(f"Across {sum(joint.values())} currently remaining editions — "
                 f"support for every revised answer: {joint['supported']}, "
                 f"at least one conflict: {joint['conflict']}, still open: {joint['open']}.")
    for key, outcome in report["projected_outcomes"].items():
        if outcome not in {"skipped", "supported"}:
            lines.append(f"  {key}: {outcome}")
    lines.append("A match does not confirm that your work meets the conditions.")
    lines.extend(_projected_lines(report["projected_result"]))
    return report, [_terminal_safe_text(line) for line in lines]


def _conditional_proposal(session, identifier, number):
    if number.startswith("add-"):
        diagnosis = session.result().get("tie_diagnosis", {})
        proposal = next((p for p in diagnosis.get("conditional_questions", ())
                         if number == f"add-{p['number']}" and diagnosis[p["side"]] == identifier), None)
        require(proposal, "choose a current conditional question from compare tied")
        require(proposal["action"]["attribute_id"] not in session.answers, "question already answered")
        return proposal, (diagnosis["left"], diagnosis["right"])
    view = session.assess_candidate(identifier)
    proposals = view["conditional_revisions"]
    require(number in {str(i) for i in range(1, len(proposals) + 1)}, "choose a displayed revision number")
    return proposals[int(number) - 1], None


def _scoped_tie_preview(session, key):
    """Resolve the current example again so a saved suggestion cannot select stale scope."""
    require(key in session.definitions and key not in session.answers,
            "Choose an unanswered attribute shown with a scope in compare tied.")
    pair = _compare_remaining(session, ["tied"], attribute=key)
    options = pair.get("tie_diagnosis", {}).get("scoped_questions", ())
    require(len(options) == 1 and options[0]["attribute_id"] == key,
            "No current scoped preference for this attribute. Check compare tied again.")
    option = options[0]
    action = {"action": "answer", "attribute_id": key, "state": option["state"],
              "strength": "preference", "context": dict(option["context"])}
    report = {"knowledge_revision": session.snapshot.revision,
              "knowledge_qualification": session.snapshot.qualification,
              "proposal": {"action": action}, "comparison": pair,
              "tied_pair": [pair[side]["candidate_id"] for side in ("left", "right")],
              "tied_outcomes": option["tied_outcomes"], "projected_result": option["projected_result"],
              "assumes_no_further_confirmations": True}
    lines = [_pair_summary(pair, detailed=True),
             f"Proposed preference across all editions: {key} = {option['label']} ({option['state']})",
             "Exact scope: " + json.dumps(action["context"], sort_keys=True),
             "Use this only if every scope value describes your work. No additional conditions are accepted.",
             *_projected_lines(option["projected_result"])]
    if not option["tied_outcomes"].get("supported"):
        lines.append("No current leader fully supports this preference on the available evidence. "
                     "A smaller leading group can still have unresolved conditions.")
    return report, _terminal_safe_text("\n".join(lines), preserve_newlines=True)


def _consider_revision(session, response):
    pieces = response.split()
    require(len(pieces) == 3, "use: consider CANONICAL_ID NUMBER")
    _, identifier, number = pieces
    if identifier == "tied" and number in session.definitions:
        report, text = _scoped_tie_preview(session, number)
        _print_line(text)
        if _read_line("Add this preference with this exact scope? [y/N]").casefold() not in {"y", "yes"}:
            _print_line("Your answers are unchanged.")
            return None
        action = report["proposal"]["action"]
        return session.answer(number, action["state"], strength="preference", context=action["context"])
    if "," in number:
        _, lines = _combined_preview(session, identifier, number)
        for line in lines:
            _print_line(line)
        return None
    proposal, tied = _conditional_proposal(session, identifier, number)
    action = proposal["action"]
    key = action["attribute_id"]
    preview = _proposal_lines(session.preview_conditional_action(action))
    if tied:
        pair = _identified_pair(session, tied, attribute=key)
        _print_line(_terminal_safe_text(_pair_summary(pair, detailed=True)))
        _print_line(_terminal_safe_text(f"Proposed preference for {key} from {identifier}"))
        for term in action["conditions"]:
            _print_line(_terminal_safe_text("  " + term))
        if action["context"]:
            _print_line("Scope: " + json.dumps(action["context"], sort_keys=True))
        _print_line("This preference applies to all editions. A wording match alone does not "
                    "establish different legal outcomes or compliance.")
        for line in preview:
            _print_line(line)
        if _read_line("Add this exact conditional preference? [y/N]").casefold() not in {"y", "yes"}:
            _print_line("Your answers are unchanged.")
            return
        return session.answer(key, "conditional", strength="preference",
                              conditions=action["conditions"], context=action["context"])
    prior = session.answers[key]
    name = next(c.name for c in session.snapshot.candidates if c.id == identifier)
    _print_line(_terminal_safe_text(f"{name} [{identifier}] — {key} ({prior.strength})"))
    _print_line("Current answer: " + json.dumps(prior.to_dict(), sort_keys=True))
    _print_line("Proposed replacement: " + json.dumps(proposal, sort_keys=True))
    _print_line("This changes your requirement for all editions. A matching term does not establish compliance.")
    for line in preview:
        _print_line(line)
    if prior.applicability_confirmation:
        for line in _confirmation_notice(proposal):
            _print_line(_terminal_safe_text(line))
        prompt = "Type replace to adopt the new requirement and clear these confirmations: "
        accepted = _read_line(prompt).strip().casefold() == "replace"
    else:
        prompt = "Replace this answer with the exact conditional requirement? [y/N]"
        accepted = _read_line(prompt).casefold() in {"y", "yes"}
    if not accepted:
        _print_line("Your answers are unchanged.")
        return
    confirmation = _review_opposing_terms(session.snapshot, key, "conditional", prior.strength,
                                          action["conditions"], action["context"])
    progress = session.revise(key, "conditional", conditions=action["conditions"], context=action["context"],
                              applicability_confirmation=confirmation)
    _print_line(f"{progress['candidate_count']} candidates remain.")
    return progress


def _review_edition(session, response):
    pieces = response.split()
    require(len(pieces) in (2, 3) or (len(pieces) == 4 and pieces[3] == "grant"),
            "use: review CANONICAL_ID [ATTRIBUTE [grant]]")
    identifier = pieces[1]
    view = session.assess_candidate(identifier)
    if len(pieces) > 2:
        return _review_topic(session, identifier, view, pieces[2], len(pieces) == 4)[0]

    topics = [(row, False) for row in view["pending_term_reviews"]]
    topics.extend((row, True) for row in view.get("grant_reviews", ()))
    if not topics:
        _print_line("No pending term or grant reviews for this edition.")
        return
    _print_line(f"Review {view['candidate']['name']} [{identifier}]. Selecting topics makes no decisions.")
    for number, (row, grant) in enumerate(topics, 1):
        key = row["attribute_id"]
        label = "Check grant" if grant else "Possible conflict"
        _print_line(f"  {number}. {label} — {session.definitions[key].question} ({key})")
    choice = _read_line("Topic numbers separated by commas, 'all' to inspect each, or Enter to cancel:").strip()
    if not choice:
        return
    if choice.casefold() != "all":
        numbers = [value.strip() for value in choice.split(",")]
        require(all(value.isdecimal() and len(value) <= 10 and 1 <= int(value) <= len(topics)
                    for value in numbers), "choose listed review topics")
        selected = {int(value) for value in numbers}
        require(len(selected) == len(numbers), "choose each review topic only once")
        topics = [item for n, item in enumerate(topics, 1) if n in selected]
    progress = None
    for row, grant in topics:
        key = row["attribute_id"]
        _print_line(f"Review {key}. Press Enter at a decision to leave it open.")
        try:
            updated, view = _review_topic(session, identifier, view, key, grant, guided=True)
        except DataError as error:
            _print_line(f"Review stopped. Earlier decisions are preserved. {error}")
            break
        if updated:
            progress = updated
            if view["candidate"]["tier"] == "excluded":
                _print_line("This edition is now excluded. No further terms were reviewed.")
                break
    return progress


def _review_topic(session, identifier, view, key, grant, *, guided=False):
    if grant:
        review = next((row for row in view.get("grant_reviews", ()) if row["attribute_id"] == key), None)
        require(review is not None, "No recorded permission to review for this edition and answer.")
        confirmation = _confirm_packages(review["terms"], "permit", None,
                                         requested_conditions=review["requested_conditions"], guided=guided)
    else:
        review = next((row for row in view["pending_term_reviews"] if row["attribute_id"] == key), None)
        require(review is not None, "No pending opposing term for this edition and answer.")
        confirmation = _confirm_packages(review["terms"], review["requested"], review["overlap"], guided=guided)
    if not confirmation:
        _print_line("No new confirmation. Your answers are unchanged.")
        return None, view
    answer = session.answers[key]
    prior = answer.applicability_confirmation
    previous = prior if isinstance(prior, list) else [prior] if prior else []
    added = confirmation if isinstance(confirmation, list) else [confirmation]
    progress = session.revise(key, answer.state, applicability_confirmation=previous + added)
    updated = session.assess_candidate(identifier)
    if any(item.get("reject_grant") for item in added):
        evaluation = updated["candidate"]["evaluations"][key]
        _print_line(evaluation["reason"])
    _print_line(f"{progress['candidate_count']} candidates remain.")
    return progress, updated


def _candidate_lines(report, start=0, size=None):
    rows = report["candidates"][start:start + size if size is not None else None]
    lines = [f"Knowledge: {report['knowledge_revision']} [{report['knowledge_qualification']}]",
             f"Showing {len(rows)} of {report['match_count']} search results. "
             f"{report['candidate_count']} candidates remain.", report["note"]]
    if report["knowledge_qualification"] == "archive-observation":
        lines.append("Archive observations are unverified.")
    for number, row in enumerate(rows, start + 1):
        rank = f"rank {row['rank']}" if row["rank"] is not None else "unranked"
        lines.append(f"{number}. {row['name']} ({row['edition'] or 'edition unspecified'}) "
                     f"[{row['id']}] — {rank}, {row['tier']}")
        lines.extend(_choice_notice_lines(row))
        if row["rank"] is not None and not row["mandatory_matches"] and not row["preference_matches"]:
            lines.append("   No confirmed matches.")
        if row["identifiers"]:
            lines.append("   Identifiers: " + ", ".join(row["identifiers"]))
        if row["possible_conflicts"]:
            lines.append("   Possible conflicts with mandatory answers: "
                         + ", ".join(row["possible_conflicts"]))
        for outcome, label in (("supported", "Supported"), ("conflict", "Preference conflicts"),
                               ("conditional", "Check conditions or scope"), ("unknown", "Unresolved"),
                               ("inapplicable", "Outside scope")):
            keys = [key for key, value in row["outcomes"].items() if value == outcome]
            if keys:
                lines.append(f"   {label}: " + ", ".join(keys))
    return lines


def _skip_topics(session):
    topics = session.open_topics()
    if not topics:
        _print_line("No open topics accept no preference.")
        return
    _print_line("Mark no preference for selected questions. Unselected questions remain open.")
    for i, topic in enumerate(_terminal_safe_data(topics), 1):
        _print_line(f"  {i}. {topic['question']} [{topic['id']}]")
    reply = _read_line("Numbers to skip, 'except 2 4' to keep only 2 and 4 open from this list, "
                       "'all' to skip every displayed topic, or Enter to cancel:").strip()
    if not reply:
        return
    if reply == "all":
        keys = [topic["id"] for topic in topics]
    else:
        choices = {str(i): topic["id"] for i, topic in enumerate(topics, 1)}
        numbers = reply.replace(",", " ").split()
        keep = numbers[:1] == ["except"]
        if keep:
            numbers = numbers[1:]
        require(numbers and len(numbers) == len(set(numbers)) and all(n in choices for n in numbers),
                "select distinct displayed topic numbers")
        keys = ([value for n, value in choices.items() if n not in numbers] if keep
                else [choices[n] for n in numbers])
        if not keys:
            _print_line("All displayed topics remain open.")
            return
    progress = session.skip_topics(keys)
    _print_line(f"No preference recorded for {len(keys)} topics. "
                f"{progress['candidate_count']} candidates remain.")
    return progress


def _browse_candidates(session, query, catalog, provenance):
    start, size = 0, 5
    report = session.browse_candidates(query)
    while True:
        for line in _candidate_lines(report, start, size):
            _print_line(line)
        response = _read_line("Number to assess, /next, /back, /find TEXT, /all, or Enter to return:")
        if not response or response == "done":
            return
        if response in {"/next", "/back"}:
            target = start + (size if response == "/next" else -size)
            if 0 <= target < report["match_count"]:
                start = target
            else:
                _print_line("No more entries in that direction.")
        elif response == "/all" or response.startswith("/find "):
            report = session.browse_candidates(response.partition(" ")[2])
            start = 0
        elif (response.isdecimal() and len(response) <= 12
              and start < int(response) <= min(start + size, report["match_count"])):
            row = report["candidates"][int(response) - 1]
            assessment = session.assess_candidate(row["id"])
            _attach_text_options(catalog, assessment["candidate"], provenance)
            for line in _format_assessment(assessment).splitlines():
                _print_line(line)
        else:
            _print_line("Choose a displayed number or a browsing command.")


def _check_session_target(catalog, save):
    from .li_install import InstallError
    from .distribution import validate_build_destination
    require(save.suffix.lower() == ".json", "session output needs a .json target")
    validate_build_destination(catalog.root, save)
    if save.exists() or save.is_symlink():
        raise InstallError(f"Session target already exists. Choose a new file: {save}")
    require(save.parent.is_dir(), "choose an existing directory for the session file")


def _save_session(session, save):
    from .li_install import write_license
    data = encode(session.checkpoint())
    write_license(save, data)
    return {"path": str(save), "sha256": sha256(data).hexdigest()}


def choose_command(catalog, args):
    topics_first = getattr(args, "topics_first", False)
    consider = getattr(args, "consider", None)
    compare = getattr(args, "compare", None)
    include_excluded = getattr(args, "include_excluded", False)
    require(not include_excluded or compare is not None, "--include-excluded requires --compare")
    assess = getattr(args, "assess", None)
    search = getattr(args, "candidates", None)
    save = getattr(args, "save_session", None)
    resume = getattr(args, "resume", None)
    require(consider is None or all(v is None for v in (compare, assess, search, save, getattr(args, "profile", None))),
            "--consider previews one proposal and cannot be combined with another inspection or saving")
    require(compare is None or (save is None and search is None and assess is None
                                and getattr(args, "profile", None) is None),
            "--compare cannot be combined with saving, searching or inspecting one edition")
    if save is not None:
        require(search is None and assess is None and getattr(args, "profile", None) is None,
                "save a Choose session separately from inspecting candidates")
        _check_session_target(catalog, save)
    require(search is None or (assess is None and getattr(args, "profile", None) is None),
            "--candidates cannot be combined with --assess or --profile")
    require(assess is None or getattr(args, "profile", None) is None,
            "--assess cannot be combined with --profile")
    against = getattr(args, "against", None)
    require(not topics_first or all(v is None for v in (
        compare, assess, consider, search, getattr(args, "profile", None))),
        "--topics-first is for Choose interviews and progress, not inspection")
    attribute = getattr(args, "attribute", None)
    require(against is None or getattr(args, "profile", None) is not None,
            "--against requires --profile")
    require(attribute is None or against is not None or compare is not None,
            "--attribute requires --profile and --against or --compare")
    if getattr(args, "profile", None) is not None:
        require(args.answers is None, "--profile cannot be combined with --answers")
        require(resume is None, "--profile cannot be combined with --resume")
    snapshot, provenance = load_knowledge(catalog, args.policy)
    if resume is not None:
        try:
            saved = _licensing_json(resume)
        except OSError as error:
            raise DataError(f"cannot read Choose session: {error}") from error
        session = SelectionSession.from_checkpoint(snapshot, saved)
    else:
        session = SelectionSession(snapshot)
    if getattr(args, "profile", None) is not None:
        if against is not None:
            require(args.profile != against, "choose two distinct canonical licenses")
            comparison = session.compare_profiles(args.profile, against, attribute_id=attribute)
            return comparison, None if args.json else _format_profile_comparison(
                comparison, detailed=attribute is not None)
        profile = session.inspect_profile(args.profile)
        _attach_text_options(catalog, profile, provenance)
        if args.json:
            return profile, None
        lines = [f"{profile['name']} ({profile['candidate_id']})",
                 f"Knowledge: {profile['knowledge_revision']} [{profile['knowledge_qualification']}]",
                 f"Fact-bearing cells: {profile['fact_bearing_attribute_count']}/{profile['attribute_count']}; "
                 f"substantive: {profile['substantive_fact_attribute_count']}; "
                 f"textual omission: {profile['textual_omission_attribute_count']}; "
                 f"scoped: {profile['scoped_fact_count']}; no fact: {profile['missing_fact_count']}"]
        lines.extend(_choice_notice_lines(profile))
        lines.extend(_inspection_lines(profile))
        for cell in profile["cells"]:
            scope = ("; context: " + ", ".join(cell["required_context_dimensions"])
                     if cell["required_context_dimensions"] else "")
            states = ", ".join(sorted({fact["state"] for fact in cell["facts"]}))
            detail = f" [{states}]" if states else ""
            lines.append(f"{cell['attribute_id']}: {cell['fact_status']}{detail}{scope}")
        lines.append(profile["coverage_note"])
        lines.extend(_text_option_lines(profile))
        return profile, "\n".join(lines)
    for action in _answer_actions(args.answers):
        require(isinstance(action, dict), "answer action must be an object")
        operation = action.get("action", "answer")
        attribute_id = action.get("attribute_id")
        if operation == "restore_selection":
            require(resume is None, "cannot replace a resumed session with restore_selection")
            session = SelectionSession.from_saved(snapshot, action.get("state"))
        elif operation == "remove":
            session.remove(attribute_id)
        elif operation == "skip_topics":
            require(set(action) == {"action", "attributes"}, "invalid skip_topics fields")
            session.skip_topics(action["attributes"])
        elif operation == "skip_scope":
            require(set(action) == {"action", "attribute_id", "dimensions"}, "invalid skip_scope fields")
            session.skip_scope(attribute_id, action["dimensions"])
        elif operation == "apply_shared_scope":
            require(set(action) == {"action", "group"}, "invalid shared scope fields")
            session.apply_shared_scope(action["group"])
        elif operation == "leave_scope_uncertain":
            require(set(action) == {"action", "groups"}, "invalid scope checklist fields")
            session.leave_scope_uncertain(action["groups"])
        elif operation == "applicability":
            session.answer_applicability(attribute_id, action.get("dimension"),
                                         action.get("value"))
        else:
            require(operation in {"answer", "revise"}, f"unknown answer action: {operation}")
            if operation == "revise":
                supplied = {key: action[key] for key in ("strength", "conditions", "context",
                                                         "context_actions", "applicability_confirmation")
                            if key in action}
                session.revise(attribute_id, action.get("state"), **supplied)
            else:
                session.answer(attribute_id, action.get("state"),
                               strength=action.get("strength", "preference"),
                               conditions=action.get("conditions", ()),
                               context=action.get("context"),
                               context_actions=action.get("context_actions"),
                               applicability_confirmation=action.get("applicability_confirmation"))
    if consider is not None:
        if consider[0] == "tied" and consider[1] in session.definitions:
            report, text = _scoped_tie_preview(session, consider[1])
            return report, None if args.json else text
        if "," in consider[1]:
            report, lines = _combined_preview(session, *consider)
            return report, None if args.json else "\n".join(lines)
        proposal, tied = _conditional_proposal(session, *consider)
        preview = session.preview_conditional_action(proposal["action"])
        report = {"knowledge_revision": snapshot.revision, "knowledge_qualification": snapshot.qualification,
                  "candidate_id": consider[0], "proposal": proposal, "tied_pair": list(tied) if tied else None,
                  "assumes_no_further_confirmations": True, **preview}
        if args.json:
            return report, None
        action = proposal["action"]
        lines = [f"{consider[0]} ({snapshot.qualification})",
                 f"Proposed {action['strength']} answer for {action['attribute_id']} across all editions",
                 *("  " + _terminal_safe_text(term) for term in action["conditions"])]
        if action["context"]:
            lines.append("Scope: " + json.dumps(action["context"], sort_keys=True))
        if proposal.get("claim"):
            lines.append("Evidence: " + json.dumps(proposal["claim"], sort_keys=True))
        lines.extend(_confirmation_notice(proposal))
        if tied:
            lines.append(_pair_summary(_identified_pair(session, tied, attribute=action["attribute_id"]), detailed=True))
        lines.extend(_proposal_lines(preview))
        return report, _terminal_safe_text("\n".join(lines), preserve_newlines=True)
    if compare is not None:
        pair = _compare_remaining(session, compare, attribute=attribute, include_excluded=include_excluded)
        return pair, None if args.json else _pair_summary(pair)
    if search is not None:
        report = session.browse_candidates(search)
        return report, None if args.json else "\n".join(_candidate_lines(_terminal_safe_data(report)))
    session.topics_first = topics_first
    if args.answers is None and not args.json:
        condition_browser = {}
        _print_line("Answer with a number or state. Type 'revise ATTRIBUTE STATE [mandatory|preference]', "
                    "'context ATTRIBUTE DIMENSION VALUE', 'remove ATTRIBUTE', or 'done'.")
        _print_line("For a substantive answer, you can include its strength in one line, "
                    "such as 'mandatory 1' or 'preference permit'.")
        _print_line("Type 'skip topics' to mark no preference for several open questions at once.")
        _print_line("Type 'defer scope' to answer licensing questions first, or 'review scope' to return to details.")
        _print_line("Type 'candidates' to browse remaining editions or 'candidates TEXT' to search. "
                    "Use 'assess CANONICAL_ID' to inspect one license or 'review CANONICAL_ID' to check its terms.")
        _print_line("Type 'compare FIRST SECOND [ATTRIBUTE]' to compare two remaining licenses or 'compare tied' "
                    "to inspect an example pair of tied leaders.")
        _print_line("Type 'compare --include-excluded FIRST SECOND [ATTRIBUTE]' to inspect a ruled-out license.")
        _print_line("Type 'generate' to start a draft with these choices as reminders. "
                    + ("Choose inputs will be saved before switching." if save is not None
                       else "No files will be written."))
        without_facts = session.progress()["candidates_without_decision_facts"]
        if without_facts:
            _print_line(
                f"{without_facts} candidates have no selected decision-supporting facts. "
                "This release cannot give a unique recommendation; type done at any time "
                "to inspect the evidence gathered so far.")
        requested = None
        progress = session.progress()
        while True:
            # Every edit returns the next adaptive question with the count.
            # Browsing and comparison leave this session state unchanged.
            question = requested or progress["next_question"]
            requested = None
            if session.topics_first and question and question.get("kind") == "applicability":
                _print_line("Scope details remain unresolved. No further distinguishing topic is pending.")
                groups = session.scope_checklist()
                if groups:
                    for group in _terminal_safe_data(groups):
                        key = group["attribute_id"]
                        prompt = _terminal_safe_text(session.definitions[group["attribute_id"]].question)
                        _print_line(f"  {prompt} [{key}] ({group['strength']} {group['state']}) — "
                                    + ", ".join(group["dimensions"]))
                    _print_line("Type 'unsure listed' to skip just these details. Their effect stays uncertain.")
                shared = session.shared_scopes() if len(groups) > 1 else []
                if shared:
                    _print_line("Use 'apply scope N' only if the entire scope fits every answer listed beside it. "
                                "This does not confirm any conditions.")
                    for number, group in enumerate(_terminal_safe_data(shared), 1):
                        details = ", ".join(f"{k} = {v}" for k, v in group["context"].items())
                        keys = ", ".join(a["attribute_id"] for a in group["answers"])
                        _print_line(f"  apply scope {number} · {details} · {keys}")
                _print_line("Answer the question below to continue individually, or type 'done'.")
                response = _read_choose_question(session, question, progress["candidate_count"],
                                                 snapshot.qualification)
                if response.startswith("apply scope ") and response not in question["options"]:
                    choice = next((g for i, g in enumerate(shared, 1) if response == f"apply scope {i}"), None)
                    if choice is None:
                        _print_line("Choose a displayed scope number. No answers changed.")
                    else:
                        progress = session.apply_shared_scope(choice)
                        _print_line(f"{progress['candidate_count']} candidates remain.")
                    continue
                if response == "unsure listed" and groups and response not in question["options"]:
                    progress = session.leave_scope_uncertain(groups)
                    continue
            elif question is not None:
                response = _read_choose_question(session, question, progress["candidate_count"],
                                                 snapshot.qualification)
            else:
                optional = progress["optional_requirements"]
                if not session.answers and not optional:
                    break
                count = progress["candidate_count"]
                _print_line(f"{count} candidates remain. "
                            "No further selected question separates them.")
                if optional:
                    _print_line("A mandatory requirement may still rule out all remaining candidates.")
                    for item in _terminal_safe_data(optional):
                        _print_line(f"  ask {item['id']}  {item['question']}")
                if count == 0:
                    for line in _revision_lines(_terminal_safe_data(session.result()["revision_options"])):
                        _print_line(line)
                response = _read_line("Ask a question, revise an answer, remove it, type generate, or type done:")
            if response == "done":
                break
            if response in {"defer scope", "review scope"} and response not in (question or {}).get("options", ()):
                session.topics_first = response == "defer scope"
                progress = session.progress()
                continue
            if response == "skip topics" and response not in (question or {}).get("options", ()):
                try:
                    progress = _skip_topics(session) or progress
                except DataError as error:
                    _print_line(_terminal_safe_text(str(error)))
                continue
            if ((response == "candidates" or response.startswith("candidates "))
                    and response not in (question or {}).get("options", ())):
                _browse_candidates(session, response.partition(" ")[2], catalog, provenance)
                requested = question
                continue
            if response == "generate" and response not in (question or {}).get("options", ()):
                from argparse import Namespace
                preview = Namespace(policy=args.policy, answers=None, json=False, write=False, archive=None)
                if save is not None:
                    _save_session(session, save)
                    _print_line("Choose inputs saved to " + _terminal_safe_text(str(save)))
                return _generate_with_knowledge(catalog, preview, snapshot, provenance, session)
            if response.startswith("compare ") and response not in (question or {}).get("options", ()):
                try:
                    pieces = response.split()
                    include = pieces[1:2] == ["--include-excluded"]
                    if include:
                        pieces.pop(1)
                    focus = pieces.pop() if len(pieces) == 4 else None
                    pair = _compare_remaining(session, pieces[1:], attribute=focus, include_excluded=include)
                    for line in _pair_summary(pair).splitlines():
                        _print_line(_terminal_safe_text(line))
                except DataError as error:
                    _print_line(_terminal_safe_text(str(error)))
                continue
            if response.startswith("consider ") and response not in (question or {}).get("options", ()):
                try:
                    progress = _consider_revision(session, response) or progress
                except DataError as error:
                    _print_line(str(error))
                continue
            if response.startswith("review ") and response not in (question or {}).get("options", ()):
                try:
                    progress = _review_edition(session, response) or progress
                except DataError as error:
                    _print_line(str(error))
                continue
            if response.startswith("assess ") and response not in (question or {}).get("options", ()):
                try:
                    assessment = session.assess_candidate(response.split(maxsplit=1)[1])
                    _attach_text_options(catalog, assessment["candidate"], provenance)
                except DataError as error:
                    _print_line(str(error))
                    continue
                for line in _format_assessment(assessment).split("\n"):
                    _print_line(line)
                if assessment["unanswered_followups"]:
                    first = assessment["unanswered_followups"][0]["attribute_id"]
                    _print_line(f"Type 'ask ATTRIBUTE' to open a question, for example 'ask {first}'.")
                continue
            if response.startswith("ask ") and response not in (question or {}).get("options", ()):
                try:
                    requested = session.question_for(response.split(maxsplit=1)[1])
                except DataError as error:
                    _print_line(str(error))
                continue
            if response.startswith("context "):
                pieces = response.split(maxsplit=3)
                require(len(pieces) == 4,
                        "use: context ATTRIBUTE DIMENSION VALUE")
                progress = session.answer_applicability(pieces[1], pieces[2], pieces[3])
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            if response.startswith("revise "):
                pieces = response.split(maxsplit=3)
                require(len(pieces) in {3, 4},
                        "use: revise ATTRIBUTE STATE [mandatory|preference]")
                prior = session.answers.get(pieces[1])
                require(prior is not None, f"no earlier answer for {pieces[1]}")
                conditions, added_scope = (_read_condition_decision(
                    session, pieces[1], prior=prior.conditions, browser=condition_browser)
                    if pieces[2] == "conditional" else ((), {}))
                strength = pieces[3] if len(pieces) == 4 else prior.strength
                context = {**prior.context, **added_scope}
                confirmation = None if prior.context_actions else _review_opposing_terms(
                    snapshot, pieces[1], pieces[2], strength, conditions, context)
                progress = session.revise(
                    pieces[1], pieces[2], strength=strength, conditions=conditions, context=context,
                    applicability_confirmation=confirmation,
                )
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            if response.startswith("remove "):
                progress = session.remove(response.split(maxsplit=1)[1])
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            require(question is not None, "type revise, remove, or done")
            if question.get("kind") == "applicability":
                session.topics_first = False
            if (response == "skip scope" and response not in question["options"]
                    and question.get("skippable_dimensions")):
                progress = session.skip_scope(question["attribute_id"], question["skippable_dimensions"])
                continue
            if ((question.get("scope_choices") or question.get("scope_alternatives"))
                    and response.startswith("scope ")
                    and response not in question["options"]):
                scope = next((items[response] for items in _choose_scope_shortcuts(question).values()
                              if response in items), None)
                require(scope is not None, "choose a displayed scope number")
                key = question["attribute_id"]
                progress = session.revise(key, session.answers[key].state, context=scope)
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            if question.get("kind") == "applicability":
                state = _option_choice(question, response)
                progress = session.answer_applicability(
                    question["attribute_id"], question["dimension"], state)
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            strength = None
            parts = response.split(maxsplit=1)
            if (response not in question["options"] and len(parts) == 2
                    and parts[0] in {"mandatory", "preference"}):
                strength, response = parts
            state = _option_choice(question, response)
            require(strength is None or state != "no_preference",
                    "omit the strength when choosing no preference")
            conditions, context = (_read_condition_decision(session, question["id"], browser=condition_browser)
                                   if state == "conditional" else ((), {}))
            if state == "no_preference":
                strength = "preference"
            elif strength is None:
                reply = _read_line("Is this mandatory? [y/N]").casefold()
                require(reply in {"", "y", "yes", "n", "no"}, "answer yes or no")
                strength = "mandatory" if reply in {"y", "yes"} else "preference"
            confirmation = _review_opposing_terms(snapshot, question["id"], state, strength,
                                                  conditions, context)
            progress = session.answer(question["id"], state, strength=strength,
                                      conditions=conditions, context=context,
                                      applicability_confirmation=confirmation)
            _print_line(f"{progress['candidate_count']} candidates remain.")
    if assess is not None:
        assessment = session.assess_candidate(assess)
        _attach_text_options(catalog, assessment["candidate"], provenance)
        return assessment, None if args.json else _format_assessment(assessment)
    result = session.result()
    if args.json and topics_first and (result["next_question"] or {}).get("kind") == "applicability":
        result["scope_checklist"] = session.scope_checklist()
        if len(result["scope_checklist"]) > 1 and (shared := session.shared_scopes()):
            result["shared_scopes"] = shared
    if result["recommended"]:
        _attach_text_options(catalog, result["recommended"], provenance)
    elif result.get("leading_match"):
        _attach_text_options(catalog, result["leading_match"], provenance)
    human = _format_selection(result)
    if provenance.get("legacy_question_vocabulary"):
        result["catalog_status"] = "unqualified-question-vocabulary; no selected licensing facts"
        human += ("\nThis qualified release predates the question catalog; "
                  "no license attribute or reusable clause is selected.")
    if save is not None:
        result["saved_session"] = _save_session(session, save)
        human += "\nChoose inputs saved to " + _terminal_safe_text(str(save))
    return result, human


def _offered_generation_scopes(library):
    return sorted({tuple(sorted({
        **row["applicability"],
        **{key: value for key, value in row["selected_scope"].items()
           if key == "representation"},
    }.items())) for row in library.clauses.values()})



def _scope_choice(response, count, *, allow_zero=False):
    """Parse one displayed menu token without Unicode or integer ambiguity."""
    message = ("choose an available qualified scope detail or 0 to skip"
               if allow_zero else "choose one available qualified scope")
    require(response.isascii() and response.isdecimal()
            and len(response) <= max(32, len(str(count)) + 2), message)
    number = int(response)
    require((0 if allow_zero else 1) <= number <= count, message)
    return number


def _scope_menu_rows(scopes):
    """Show exact scope values whenever friendly rows would be ambiguous."""
    friendly = ["; ".join(
        f"{key.replace('_', ' ')}: {value.replace('-', ' ')}"
        for key, value in scope) for scope in scopes]
    return [label if friendly.count(label) == 1 else
            label + " [exact: " + "; ".join(f"{key}={value}" for key, value in scope) + "]"
            for label, scope in zip(friendly, scopes)]


def _select_generation_scope(library, *, revising=False):
    scopes = _offered_generation_scopes(library)
    if not scopes:
        _print_line("No qualified scopes are available. Use 'scope JSON' to enter the exact context.")
        return None
    _print_line("Choose the scope these license terms should cover:")
    if revising:
        _print_line("  0. Keep the current scope")
    for number, label in enumerate(_scope_menu_rows(scopes), 1):
        _print_line(f"  {number}. {label}")
    number = _scope_choice(_read_line("Scope number:"), len(scopes), allow_zero=revising)
    if not number:
        return None
    return _complete_generation_scope(library, dict(scopes[number - 1]))


def _generation_context(raw):
    try:
        context = json.loads(raw, object_pairs_hook=unique_fields)
    except (TypeError, ValueError) as error:
        raise DataError("--context must be a JSON object of exact scope values") from error
    require(isinstance(context, dict), "--context must be a JSON object of exact scope values")
    return context


def _complete_generation_scope(library, context):
    """Ask only for exact additional dimensions compatible with the chosen scope."""
    skipped = set()
    while True:
        options = {}
        for row in (*library.clauses.values(), *getattr(library, "rules", ())):
            scope = {**row["applicability"],
                     **{key: value for key, value in row["selected_scope"].items()
                        if key == "representation"}}
            if any(key in context and context[key] != value
                   for key, value in scope.items()):
                continue
            for key, value in scope.items():
                if key not in context and key not in skipped:
                    options.setdefault(key, set()).add(value)
        if not options:
            return context
        key = min(options)
        values = sorted(options[key])
        _print_line(f"Additional scope: {key.replace('_', ' ')}")
        _print_line("  0. Skip this detail")
        friendly = [value.replace("-", " ") for value in values]
        for number, (value, label) in enumerate(zip(values, friendly), 1):
            if friendly.count(label) > 1:
                label += f" [exact: {value}]"
            _print_line(f"  {number}. {label}")
        response = _read_line("Scope detail number:")
        number = _scope_choice(response, len(values), allow_zero=True)
        if number == 0:
            skipped.add(key)
        else:
            context[key] = values[number - 1]


def _draft_review_questions():
    """Prompt review of the actual wording, including terms beyond quiz labels."""
    return (
        "Which files and contributions are covered? Check the offeror's authority for each one. "
        "Who originally owned the rights, and who holds them today?",
        "From the first copy onward, can each recipient read the coverage statement "
        "with every separately transferable copy and identify the release and files it covers?",
        "What must travel with each copy? Check the license, coverage details and original notices.",
        "For modified files, check whether to identify the files or describe each edit. "
        "Does this also apply to compiled copies?",
        "Which uses and charges are allowed? Check separate patent and trademark rights.",
    )


def _generation_notice(item):
    """Keep the evidence boundary visible while a user can still change the answer."""
    label = {
        "procedural-uncertainty": "Uncertain effect, consider legal review",
        "structural-logic": "Conflicting choices",
        "selected-sces": "Selected SCES rule",
        "archive-observation": "Unverified archive observation",
        "synthetic": "Test fixture",
    }.get(item.get("qualification"), "Review")
    claim = item.get("claim")
    if isinstance(claim, dict) and "id" in claim and "revision" in claim:
        label += f" [{claim['id']}@{claim['revision']}]"
    text = label + ": " + item["message"]
    if item.get("qualification") == "procedural-uncertainty" and item.get("question_ids"):
        text += " Review answers " + ", ".join(item["question_ids"]) + "."
    return text


def _show_generation_update(session, update):
    for key in update.get("cleared_answers", ()):
        _print_line(f"Cleared {key} because the scope changed.")
    for key in update.get("suspended_answers", ()):
        _print_line(f"Set aside your earlier answer to {key}. It no longer applies.")
    for key in update.get("restored_answers", ()):
        decision = session.answers[key]["decision"]
        _print_line(f"Restored {key} [{decision}]  {session.by_id[key].question}")
        _print_line(f"Use revise {key} <state> or remove {key} to change it.")
    for notice in update["new_notifications"]:
        _print_line(_generation_notice(notice))


def _existing_text_options(package):
    """Identify byte-identical alternatives without suggesting a different text source."""
    text = package.get("LICENSE")
    alternatives = package.get("existing_alternatives")
    if not text or not alternatives or package["status"] not in {"ready", "synthetic-test-only"}:
        return []
    digest = sha256(text.encode("utf-8")).hexdigest()
    require(all(row["text_route"]["sha256"] == digest for row in alternatives),
            "existing alternative does not identify the displayed license text")
    title = ("Consider an existing license before adopting a custom draft."
             if package["status"] == "ready" else "Synthetic alternatives for testing only.")
    lines = [title, "The LICENSE file contains the exact text of each listed alternative."]
    for row in _terminal_safe_data(alternatives):
        claim = row["qualification"]
        lines.append(f"  {row['identifier']} [{row['entity_id']}]  "
                     f"Equivalence claim {claim['id']}@{claim['revision']}")
    lines.append("LICENSE SHA-256: " + digest)
    return lines


def _preview_generation(package):
    """Show the actual draft and risk disclosures while answers are editable."""
    _print_line("Draft status: " + package["status"])
    for line in _existing_text_options(package):
        _print_line(line)
    if package["LICENSE"]:
        _print_line("Read the complete terms. A clause can include details beyond your answers.")
        for question in _draft_review_questions():
            _print_line(question)
        for line in package["LICENSE"].split("\n"):
            _print_line(line)
    else:
        _print_line("No license text is ready. Your current choices follow.")
        for line in package["summary.txt"].split("\n"):
            _print_line(line)
    review = package["review.json"]
    for item in (*review["issues"], *review["risks"]):
        _print_line(_generation_notice(item))
    for item in (*review["unsupported_provisions"], *review["clause_conflicts"]):
        _print_line("Review: " + (item.get("reason") or item.get("message")
                                  or json.dumps(item, ensure_ascii=False)))


def _generation_sections(package):
    sections = _existing_text_options(package)
    if package.get("LICENSE"):
        sections.append("Review the draft before installation\n" + "\n".join(_draft_review_questions()))
    for name in ("LICENSE", "license.json", "summary.txt", "provenance.json", "review.json"):
        value = package[name]
        sections.append(f"--- {name} ---\n"
                        + (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)))
    if package.get("existing_alternatives"):
        sections.append("Alternative evidence: "
                        + json.dumps(_terminal_safe_data(package["existing_alternatives"]), ensure_ascii=False))
    return sections


def _preview_generation_files(session, selection=None):
    package, digest = session.preview_archive()
    _print_line("Package status: " + package["status"])
    if selection is not None:
        _print_line(_format_selection_review(session._review_selection(selection, package)))
    for section in _generation_sections(package):
        for line in section.split("\n"):
            _print_line(line)
    if package["status"] == "ready":
        _print_line("ZIP SHA-256: " + digest)
    else:
        _print_line("No installable ZIP is available for these choices.")


def _generation_wording_hint(question, session):
    """Report clause inventory without predicting a successful composition."""
    from .generation_engine import wording_options
    if question["kind"] == "category" and "wording_options" in question:
        inventory = question["wording_options"]
        if not any(inventory.values()):
            return ("No clause covers these detailed choices in the current scope. "
                    "You can still record your preferences.")
        if not all(inventory.values()):
            return "Only some questions in this category have wording in the current scope."
        return None
    if question["kind"] != "attribute":
        return None
    # Recheck reuse if a caller presents a saved question in a different session.
    key = question["id"]
    choices = wording_options(session.library, session.context, [session.by_id[key]])[key]
    labels = [question.get("option_labels", {}).get(
        option, _DEFAULT_OPTION_LABELS.get(option, option.replace("_", " ")))
        for option in question["options"] if option in choices]
    if not labels:
        return ("No clause is available for this question in the current session and scope. "
                "You can still record your preference.")
    return ('This scope has wording for ' + ', '.join(f'"{label}"' for label in labels)
            + ". Other choices and details must also fit before a draft is available.")


def _coverage_input(raw):
    """Keep ordinary single paths literal and decode an explicit list in order."""
    if not raw.startswith(":files "):
        return raw
    try:
        rows = json.loads(raw[len(":files "):])
    except (ValueError, RecursionError) as error:
        raise DataError('Use :files followed by a JSON array of file paths.') from error
    require(isinstance(rows, list) and rows
            and all(isinstance(row, str) and row and row.isprintable() for row in rows),
            "Provide one nonempty printable file path per array item.")
    require(rows == sorted(set(rows)), "Use each file path once in sorted order.")
    # GenerationSession validates the complete list against the selected
    # coverage contract, including path safety, row count and duplicates.
    return "\n".join(rows)


def _show_generation_question(question, session):
    """Display the engine's question and the exact identifiers usable in revisions."""
    if question.get("permission_effects"):
        _print_line("Before confirming, review what the broader grant allows.")
        for effect in question["permission_effects"]:
            _print_line(_generation_notice(effect))
            if effect["individual_answer"] != "permit":
                target = effect["attribute"]
                if effect["individual_answer"] is None:
                    target = "category:" + session.by_id[target].category
                _print_line("  You did not separately request this permission. "
                            f"Revisit {target} if it conflicts with your plans.")
    if question["id"] == "variable:COVERED_ROWS":
        _print_line("Use distinct paths from the release root in sorted order, one whole file per path.")
        _print_line('Enter a single path or use :files ["src/helpers.py", "src/main.py"]')
    if question["kind"] == "attestation" and "COVERED_ROWS" in session.variables:
        variables = session.variables
        files = variables["COVERED_ROWS"].split("\n")
        for name, label in (("OFFEROR_NAME", "Offeror"), ("RELEASE_ID", "Release")):
            if name in variables:
                _print_line(f"{label}: {variables[name]}")
        _print_line(f"Covered files: {len(files)}")
        if not session.attestations or "copyright_grant" in question.get("question_ids", ()):
            for i, path in enumerate(files, 1):
                _print_line(f"  [{i}] {path}")
            _print_line("To correct the list, use revise variable:COVERED_ROWS <value>.")
    _print_line(question.get("text", question.get("question", "")))
    if "exception_targets" in question:
        if question["exception_targets"]:
            _print_line("Enter an attribute reference from this list or describe the restriction in your own words.")
        else:
            _print_line("No active restriction, duty or condition is available to link. "
                        "Describe the intended restriction or revise an earlier choice.")
        for item in question["exception_targets"]:
            _print_line(f"  {item['reference']} [{item['decision']}]  {item['question']}")
        _print_line("Use 'revise special_exception STATE' to change the exception decision.")
    if question.get("reason"):
        _print_line("Why: " + question["reason"])
    if question["kind"] in {"resolution", "unsupported"}:
        if question.get("missing_context"):
            _print_line("Use 'scope' to review missing details: " + ", ".join(question["missing_context"]))
        if question.get("mismatched_context"):
            _print_line("The available wording requires different scope values for: "
                        + ", ".join(question["mismatched_context"]))
            _print_line("Use 'scope' only if your actual circumstances differ from your answers.")
        if question.get("unassessed_context"):
            _print_line("The wording does not cover these requested details: "
                        + ", ".join(question["unassessed_context"]))
            _print_line("Use 'scope' to correct mistakes. Keep any requirements that still apply.")
        for row in question.get("omission_conflicts", ()):
            choices = ", ".join(item["attribute"] for item in row["linked_to"])
            _print_line(f"You chose to omit {row['category'].replace('_', ' ')} provisions. "
                        f"The available wording for {choices} includes this term:")
            _print_line(f"  {row['question']}  {row['label']} ({row['decision']})")
        if question.get("linked_decisions"):
            _print_line("The wording for this choice also includes these terms. "
                        "Review them only if they fit your intent. No answers have changed.")
            _print_line("Type 'check linked' to preview the listed choices together.")
            for item in question["linked_decisions"]:
                _print_line(f"  {item['question']}  {item['label']} ({item['decision']})")
        for key in question.get("question_ids", ()):
            if key in session.by_id:
                definition = session.by_id[key]
                choice = session.answers.get(key, {}).get("decision", "unanswered")
                _print_line(f"  {key} [{choice}]  {definition.question}")
                _print_line(f"    revise {key} <state>    " + ", ".join(definition.options))
            elif key.startswith("category:"):
                category = key.partition(":")[2]
                choice = session.category_answers.get(category, "unanswered")
                _print_line(f"  {key} [{choice}]")
                _print_line(f"    revise {key} <state>    specify, no_preference, explicit_absence")
            else:
                _print_line("  Review: " + key)
        if question["id"].startswith("unsupported:"):
            rule = question["id"].partition(":")[2]
            if rule in session.attestations:
                _print_line(f"  To revisit your declaration, remove attestation:{rule}")
        return
    if question.get("wording_links"):
        _print_line("The available wording for earlier choices also includes these terms. "
                    "Choose them only if they fit your plans.")
        for link in question["wording_links"]:
            if question["kind"] == "category":
                _print_line(f"  {link['question']}  {link['label']}")
            else:
                _print_line(f"  {link['label']} ({link['decision']})")
    hint = _generation_wording_hint(question, session)
    if hint:
        _print_line(hint)
    _print_line("Question ID: " + question["id"])
    for number, option in enumerate(question.get("options", ()), 1):
        label = question.get("option_labels", {}).get(
            option, _DEFAULT_OPTION_LABELS.get(option, option.replace("_", " ")))
        _print_line(f"  {number}. {label} [{option}]")
        consequence = question.get("consequences", {}).get(option)
        if consequence:
            _print_line("     " + consequence)


def _included_search_lines(view, interactive):
    keys = [row["attribute_id"] for row in view.get("additional_permissions", ())]
    if not keys:
        return []
    command = "terms " if interactive else "--find-terms "
    return ["The draft grant also covers " + ", ".join(key.replace("_", " ") for key in keys)
            + ". These permissions did not filter the default profile search.",
            "Inspect their permission labels separately with '" + command + " ".join(keys) + "'."]


def _format_search_gaps(report, *, interactive=False):
    view = _terminal_safe_data(report)
    lines = [f"Search coverage across {view['active_editions']} active editions "
             f"[{view['knowledge_qualification']}]", view["note"]]
    lines.extend(_included_search_lines(view, interactive))
    if view["manual_review"]:
        lines.append("Compare conditions or parameters directly for "
                     + ", ".join(view["manual_review"]) + ".")
    if view["unmatched_combination"]:
        lines.append("These labels occur individually but never together as single findings "
                     "in this inventory — " + ", ".join(view["unmatched_combination"]) + ".")
    example = None
    for key, row in view["label_counts"].items():
        if row["matching"] and example is None:
            example = key
        details = [f"{row[field]} {label}" for field, label in (
            ("missing", "missing"), ("multiple", "multiple findings"),
            ("unresolved", "unresolved"), ("not_addressed", "silent"),
            ("other_label", "different label")) if row[field]]
        lines.append(f"  {key} = {row['decision']} — {row['matching']} matching"
                     + (" · " + ", ".join(details) if details else ""))
    command = "terms " if interactive else "--find-terms "
    subsets = view.get("inspection_subsets", [])
    if subsets:
        lines.append("Inspect matching labels together. These searches leave your draft unchanged. "
                     "Unchecked choices may conflict. Check conditions and scope separately.")
        for subset in subsets[:3]:
            query = command + " ".join(subset["attributes"])
            lines.append(f"  {query}  ({subset['editions']} found)")
            lines.append("    Outside this subset: " + ", ".join(subset["outside_subset"]))
        if len(subsets) > 3:
            lines.append(f"{len(subsets) - 3} more searches in inspection_subsets with --json.")
    elif example:
        lines.append(f"Inspect one label with '{command}{example}'. Other choices stay in your draft.")
    return "\n".join(lines)


def _format_draft_candidates(report, *, interactive=False, page=1):
    view = _terminal_safe_data(report)
    rows = view["profiles"]
    lines = [f"Existing licenses to inspect ({len(rows)}, alphabetical)",
             view["note"]]
    command = "profiles"
    if "outside_search" not in view:
        lines.extend(_included_search_lines(view, interactive))
    if "outside_search" in view:
        command = "terms"
        lines.append("Checked only " + ", ".join(view["attributes"])
                     + " [" + view["knowledge_qualification"] + "]")
        for effect in view.get("additional_permissions", ()):
            status = "Included in search" if effect["searched"] else "Outside search"
            lines.append(f"{status} — {effect['attribute_id']} is permitted by the rendered grant. "
                         "You did not request it separately.")
        if view["outside_search"]:
            lines.append("Not checked against these editions: " + ", ".join(view["outside_search"]))
        if not rows:
            lines.append("No edition has one matching finding for every requested label.")
            if "search_gaps" in view:
                lines.append(_format_search_gaps(view["search_gaps"], interactive=interactive))
            return "\n".join(lines)
    start = 5 * (page - 1)
    if interactive and len(rows) > 5:
        suffix = " " + " ".join(view["attributes"]) if command == "terms" else ""
        lines.append(f"Page {page} of {(len(rows) + 4) // 5}. Type '{command} NUMBER{suffix}' for another page.")
    visible = rows[start:start + 5]

    def scope_warning(unmatched):
        dimensions = sorted({dim for values in unmatched.values() for dim in values})
        affected = next(iter(unmatched)) if len(unmatched) == 1 else f"{len(unmatched)} choices"
        return ("Draft scope unconfirmed for " + ", ".join(dimensions)
                + f" ({affected}). Different labels can overlap.")

    shared = visible[0].get("unmatched_draft_dimensions") if len(visible) > 1 else None
    if shared and all(row.get("unmatched_draft_dimensions") == shared for row in visible):
        lines.append("For all editions shown here — " + scope_warning(shared))
    else:
        shared = None
    for row in visible:
        lines.append(f"  {row['name']} [{row['id']}]")
        for attribute, bucket in row.get("included_permission_labels", {}).items():
            detail = {"matching": "same permit label, check scope and conditions",
                      "other_label": "different label, compare the terms",
                      "missing": "no finding", "multiple": "multiple findings, check scope",
                      "unresolved": "unresolved", "not_addressed": "no express treatment"}[bucket]
            lines.append(f"    {attribute.replace('_', ' ')} — {detail}")
        unmatched = row.get("unmatched_draft_dimensions", {})
        if unmatched and not shared:
            lines.append("    " + scope_warning(unmatched))
        if row["check_context"]:
            lines.append("    Check scope for " + ", ".join(row["check_context"]))
        if row["check_conditions"]:
            lines.append("    Check conditions for " + ", ".join(row["check_conditions"]))
    if not interactive and len(rows) > 5:
        lines.append(f"Use --json for all {len(rows)} profiles.")
    lines.append("Type 'compare ID' to inspect an edition without changing your draft."
                 if interactive else "Preview with --compare-profile ID and omit --write to inspect the evidence.")
    return "\n".join(lines)


def _focus_generation_profile(report, attribute, snapshot=None):
    if attribute is None:
        return report
    rows = [row for row in report["decisions"] if row["attribute_id"] == attribute]
    extra = [row for row in report.get("additional_permissions", ()) if row["attribute_id"] == attribute]
    other = [row for row in report.get("other_edition_terms", ()) if row["attribute_id"] == attribute]
    observations = [row for row in report.get("other_edition_observations", ()) if row["attribute_id"] == attribute]
    if not (rows or extra or other or observations) and any(
            term["topic"] == attribute for key in ("context_terms", "version_elections")
            for term in report.get(key, ())):
        draft, edition, field = _focus_context({}, report, attribute)
        edition.pop("version_comparisons", None)
        return {**edition, "decisions": [], "additional_permissions": [], "draft_confirmations": [],
                "other_edition_terms": [],
                "other_edition_observations": [], "total_decisions": len(report["decisions"]),
                "focused_context": attribute, "draft_topic_status": "unassessed",
                "context_comparisons": _context_comparisons(draft, edition, field=field)}
    require(len(rows) + len(extra) + len(other) + len(observations) == 1,
            f"no explicit active draft decision, rendered permission or other edition finding for {attribute}")
    focused = {k: v for k, v in report.items() if k not in (
        "context_comparisons", "version_comparisons", "context_terms", "version_elections")}
    related = {
        "source_disclosure": ("source-contents", "written-source-offer", "forward-source-offer",
                              "source-format", "installation-information",
                              "offer-modified-version-corresponding-source-to-interacting-remote-users"),
        "preserve_copyright_notice": ("verbatim-copy-notices", "modified-interface-notices",
                                      "supplementary-terms"),
    }.get(attribute, ())
    if related:
        available = {term["topic"] for term in report.get("context_terms", ())}
        links = [topic for topic in related if topic in available]
        if links:
            focused["related_edition_topics"] = links
    if attribute == "preserve_copyright_notice" and report.get("knowledge_qualification") == "selected-sces":
        available = {row["attribute_id"] for field in ("decisions", "additional_permissions",
                                                      "other_edition_terms", "other_edition_observations")
                     for row in report.get(field, ()) if row["facts"]}
        filters = [key for key in ("share_modifications", "redistribute_binary",
                                   "provide_license_text_with_copies") if key in available]
        if filters:
            focused["related_notice_attributes"] = filters
    _link_source_records(focused, snapshot, attribute)
    return {**focused, "decisions": rows, "additional_permissions": extra, "other_edition_terms": other,
            "draft_confirmations": [item for item in report.get("draft_confirmations", ())
                                    if attribute in item["question_ids"]],
            "other_edition_observations": observations,
            "focused_attribute": attribute,
            "total_decisions": len(report["decisions"])}


def _attach_generation_passages(catalog, report, identifier):
    """Align one focused edition cell with clauses bound to the rendered LICENSE."""
    topic = report.get("focused_context") or report.get("focused_attribute")
    require(topic, "draft passages require a focused comparison")
    if report.get("focused_context"):
        cell = {"facts": [t for field in ("context_terms", "version_elections")
                          for t in report.get(field, ()) if t["topic"] == topic]}
    else:
        cell, = [r for field in ("decisions", "additional_permissions", "other_edition_terms",
                                 "other_edition_observations") for r in report.get(field, ())]
    alias = next((v for v in report["identifiers"] if v.casefold() == identifier.casefold()), None)
    row = {"right": cell}
    _publisher_passages(catalog, {"right": {**report, "compared_as": alias},
                                  "knowledge_qualification": report["knowledge_qualification"]},
                        [row], ("right",))
    linked = set(cell.get("rendered_clauses", ()))
    excerpts = []
    for unit in report["draft_evidence"]:
        if unit["id"] in linked:
            excerpts.append({**unit["license_utf8_range"], "document_sha256": report["license_sha256"],
                             "source": f"LICENSE {unit['id']}@{unit['version']}",
                             "text": unit["rendered_text"], "sha256": unit["rendered_sha256"]})
    require(len(excerpts) == len(linked), "missing linked draft evidence")
    status = "verified" if excerpts else "no_linked_clause" if report["license_sha256"] else "intent_only"
    report["legal"] = {"draft": {"excerpt_status": status, "passages": excerpts, "references": []},
                       "edition": row["legal"]["right"]}


def _draft_distribution_summary(view):
    key = view.get("focused_attribute")
    if (key not in ("source_disclosure", "preserve_copyright_notice") or "legal" in view
            or not view.get("license_sha256") or not view["decisions"]
            or view.get("knowledge_qualification") != "selected-sces"):
        return []
    row, = view["decisions"]
    if row["draft_decision"] != "require" or not row.get("rendered_clauses"):
        return []
    action = ("make source available" if key == "source_disclosure" else "preserve copyright notices")
    lines = [_PRIORITY_TOPICS[key], f"Your draft choice is to require distributors to {action} when "
             "redistributing under the conditions below."]
    for confirmation in view.get("draft_confirmations", ()):
        lines.append(f"  Your confirmed choice [{confirmation['rule_id']}] {confirmation['message']}")
    for fact in row["facts"]:
        if fact.get("statement"):
            lines.append(f"Existing edition [{fact['state']}] {fact['statement']}")
    if not row["facts"]:
        lines.append("No recorded finding for this question.")
    if row["facts"] and all(f["state"] == "explicit_absence" for f in row["facts"]):
        lines.append("Your choice adds an express requirement compared with the recorded text on this point.")
    if any(f["state"] == "explicit_absence" for f in row["facts"]):
        lines.append("Silence on this point establishes neither permission nor a waiver.")
    if key == "source_disclosure":
        lines.append("Check the delivery method and timing. A finding about one route cannot settle other routes.")
    else:
        lines.append("Check which notices to keep and where to put them in source and binary distributions.")
    lines.append(f"Comparison in draft scope [{row['draft_scope_comparison']}]. "
                 "The comparison does not verify your choices or establish the draft's legal effect.")
    if view.get("related_notice_attributes"):
        lines.append("Check separate conditions for modified copies, binaries or license delivery "
                     "with --compare-attribute " + ", ".join(view["related_notice_attributes"])
                     + " (one at a time).")
    for topic in view.get("related_edition_topics", ()):
        lines.append(f"  Existing edition only: {_CONTEXT_QUESTIONS[topic]} [--compare-attribute {topic}]")
    return lines


def _format_generation_profile(comparison):
    view = _terminal_safe_data(comparison)
    summary = _draft_distribution_summary(view)
    lines = [f"Draft comparison with {view['name']} [{view['candidate_id']}]",
             *summary,
             *(_source_record_lines(view, draft=True) if "legal" not in view else []),
             f"Edition: {view.get('edition') or 'unspecified'}",
             f"Knowledge: {view['knowledge_revision']} ({view.get('knowledge_qualification', 'unverified')})",
             "Draft scope: " + json.dumps(view["draft_context"], sort_keys=True, ensure_ascii=False),
             view["note"]]
    check = view.get("existing_license_check")
    if check:
        prefix = "Synthetic test only. " if check["synthetic"] else ""
        lines.append(prefix + {
            "intent_only": "No rendered text is available for an exact license check.",
            "no_mapping": "No equivalence mapping covers this edition. Similar answers cannot establish a match.",
            "no_exact_match": "No mapping matches the whole draft. Legal equivalence remains unassessed.",
            "exact_match": "The complete LICENSE matches an existing alternative in the mapped scope.",
        }[check["status"]])
        for item in check["checks"]:
            ref = item["qualification"]
            differences = ", ".join(key.replace("_", " ") for key in item["differences"])
            result = "Unmatched checks — " + differences if differences else "Exact match"
            lines.append(f"  {item['identifier']} [{ref['id']}@{ref['revision']}] {result}")
    if view.get("draft_confirmations") and not summary:
        lines.append("You confirmed these points for the draft. The comparison does not verify them "
                     "or establish that the existing license has the same terms.")
        for confirmation in view["draft_confirmations"]:
            lines.append(f"  [{confirmation['rule_id']}] {confirmation['message']}")
    if "legal" in view:
        topic = view.get("focused_attribute") or view["focused_context"]
        for side, cell in view["legal"].items():
            for safe, original in zip(cell["passages"], comparison["legal"][side]["passages"], strict=True):
                safe["text"] = _terminal_safe_text(original["text"], preserve_newlines=True)
        if view.get("license_sha256"):
            lines.append(f"Rendered LICENSE SHA-256 {view['license_sha256']}")
        if view.get("additional_permissions"):
            lines.append("The grant includes this permission even though you did not request it separately.")
        lines.append(view["effect_limit"])
        lines.append(_legal_view({
            "draft_comparison": True, "same_edition": False, "focused_attribute": topic,
            "knowledge_qualification": view["knowledge_qualification"],
            "left": {"name": "Generated draft"}, "right": {"name": view["name"]},
            "rows": [{"attribute_id": topic, "classification": "legal effect unassessed",
                      "legal": {"left": view["legal"]["draft"], "right": view["legal"]["edition"]}}]}))
        return "\n".join(lines)
    if view.get("focused_context"):
        topic = view["focused_context"]
        classification = view["context_comparisons"][0]["classification"]
        lines.append(_CONTEXT_QUESTIONS.get(topic, topic.replace("-", " ").capitalize()))
        lines.append(f"{topic} [{classification}] · Only the existing edition has a finding. "
                     "The draft's effect is unassessed. No gain or loss is established.")
        lines.extend(_focused_term_lines(view))
    elif not view.get("focused_attribute"):
        topics = [row["topic"] for key in ("version_comparisons", "context_comparisons")
                  for row in view.get(key, ())]
        if topics:
            lines.append("Only the existing edition has findings for the following topics. "
                         "The draft's effect is unassessed. No gain or loss is established.")
            if view.get("version_comparisons"):
                lines.append("Check the applicable notice before switching versions.")
            lines.append("Inspect the evidence with --compare-attribute ID: " + ", ".join(topics))
        else:
            lines.extend(_inspection_lines(view))
    if view.get("license_sha256"):
        lines.append(f"Rendered draft [{view['draft_status']}] SHA-256 {view['license_sha256']}")
    else:
        lines.append("Intent only. No license text was generated.")
    lines.append("A match compares recorded terms. It does not establish legal equivalence or compliance.")
    if view.get("effect_limit"):
        lines.append(view["effect_limit"])
    if view.get("focused_context"):
        lines.extend(_text_option_lines(view))
        if view.get("question_vocabulary_qualification") == "frozen-source-unselected":
            lines.append("The question wording has no selected SCES claim of its own.")
        return "\n".join(lines)
    extra = view.get("additional_permissions", ())
    other = view.get("other_edition_terms", ())
    observations = view.get("other_edition_observations", ())
    if observations:
        lines.append("The draft's effect on these topics is unassessed. Missing evidence or textual silence "
                     "cannot establish a permission, prohibition or waiver.")
        if "focused_attribute" not in view:
            lines.append("Inspect omissions, limited findings or gaps with --compare-attribute ID: "
                         + ", ".join(r["attribute_id"] for r in observations))
    if other:
        lines.append("The existing edition also covers topics outside the compared draft decisions. "
                     "The draft's effect on these topics is unassessed. A skipped question does not waive a duty.")
        if "focused_attribute" not in view:
            lines.append("Inspect with --compare-attribute ID: " + ", ".join(r["attribute_id"] for r in other))
    if "focused_attribute" in view and (other or observations):
        lines.append("Showing the existing edition's findings only. Draft evidence covers the whole package.")
    elif "focused_attribute" in view and extra:
        lines.append(f"Showing the additional permission for {view['focused_attribute']}. "
                     "The draft evidence and grant effects cover the whole package.")
    elif "focused_attribute" in view:
        coverage = (" The draft evidence and grant effects cover the whole package."
                    if view.get("license_sha256") else "")
        lines.append(f"Showing {view['focused_attribute']} only, one of {view['total_decisions']} decisions."
                     + coverage)
    elif view["decisions"] and "draft_scope_comparison" in view["decisions"][0]:
        counts = Counter(row["draft_scope_comparison"] for row in view["decisions"])
        lines.append("In the draft scope: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())))
        alternatives = [row["attribute_id"] for row in view["decisions"] if row.get("edition_conditional_terms")]
        if alternatives:
            lines.append("Existing terms to consider under their own conditions: " + ", ".join(alternatives))
    linked = {identifier for row in [*view["decisions"], *extra]
              for identifier in row.get("rendered_clauses", ())}
    for unit in view.get("draft_evidence", ()):
        lines.append(f"  Rendered clause {unit['id']}@{unit['version']} SHA-256 {unit['rendered_sha256']}")
        if view.get("focused_attribute") and unit["id"] in linked and "license_utf8_range" in unit:
            span = unit["license_utf8_range"]
            lines.append(f"    Draft wording from LICENSE (UTF-8 bytes {span['start']} to "
                         f"{span['end']}, end excluded)")
            lines.append("    " + unit["rendered_text"])
    for effect in view.get("inherent_effects", ()):
        lines.append("Additional effect of the generated grant: " + effect["message"])
    lines.extend(_text_option_lines(view))
    if view.get("question_vocabulary_qualification") == "frozen-source-unselected":
        lines.append("The question wording has no selected SCES claim of its own.")
    if not view["decisions"] and not extra and not other and not observations:
        lines.append("No explicit draft decisions to compare yet.")
    focused_terms = (other or observations) if view.get("focused_attribute") else ()
    for row in [*view["decisions"], *extra, *focused_terms]:
        heading = (_COMPARISON_TOPICS.get(row["attribute_id"], row["question"])
                   if focused_terms else row["question"])
        lines.append(f"{heading} [{row['attribute_id']}]")
        if "rendered_permission" in row:
            lines.append("  The rendered grant includes this permission. You did not request it separately.")
        if "draft_scope_comparison" in row:
            lines.append(f"  Existing edition in draft scope [{row['draft_scope_comparison']}]: "
                         f"{row['draft_scope_explanation']}")
            if row["comparison"] != row["draft_scope_comparison"]:
                lines.append(f"  Without draft scope [{row['comparison']}]: {row['explanation']}")
            for preview in row.get("edition_scope_previews", ()):
                details = json.dumps(preview["details"], ensure_ascii=False, sort_keys=True)
                lines.append(f"  If assessed in the existing edition's scope {details} "
                             f"[{preview['outcome']}]: {preview['reason']}")
                if preview["remaining_terms"]:
                    lines.append("  That scope alone leaves conditions to check in the findings below.")
            for option in row.get("edition_conditional_terms", ()):
                term = "permission" if option["direction"] == "grant" else "obligation"
                ref = option["claim"]
                source = f" ({ref['id']}@{ref['revision']})" if ref else ""
                lines.append(f"  Review the conditional {term}{source} in the findings below. "
                             "Draft unchanged. Applicability remains open.")
        if row.get("rendered_clauses"):
            lines.append("  Draft clauses: " + ", ".join(row["rendered_clauses"]))
        if "omitted_category" in row:
            lines.append(f"  You asked to omit the entire {row['omitted_category']} category.")
        if "draft_decision" in row:
            parameters = row["draft_parameters"]
            lines.append("  Draft: " + row["draft_decision"]
                         + (" " + json.dumps(parameters, ensure_ascii=False) if parameters else ""))
        if not row["facts"]:
            lines.append("  No recorded finding for this question.")
        for fact in row["facts"]:
            lines.append("  Recorded: " + fact["state"] + " " + fact.get("statement", ""))
            predicate = fact.get("projection", {}).get("source_predicate")
            if predicate:
                lines.append("    Source predicate: " + predicate)
            if fact["state"] == "conditional":
                lines.append("    Check what the conditions govern. This label alone does not grant permission.")
            for label, ref in (("Source", fact.get("claim")),
                               ("Mapping", fact.get("projection", {}).get("mapping_claim"))):
                if ref:
                    lines.append(f"    {label}: {ref['id']}@{ref['revision']}")
            for field in ("scope", "applicability", "conditions", "limitations"):
                if fact.get(field):
                    lines.append("    " + field + ": " + json.dumps(fact[field], ensure_ascii=False, sort_keys=True))
    return "\n".join(lines)


def _selection_reminder(row):
    text = f"Choose {row['strength']} · {row['attribute_id']} = {row['requested']}"
    if row.get("rejected_grants"):
        refs = ", ".join(f"{r['claim']['id']}@{r['claim']['revision']}" for r in row["rejected_grants"])
        text += f"  You rejected these existing grants: {refs}. Check the draft separately."
    for key in ("conditions", "context", "context_actions"):
        if row[key]:
            text += f"  {key} " + json.dumps(row[key], sort_keys=True)
    return text


def _format_selection_review(review):
    review = _terminal_safe_data(review)
    lines = [review["note"]]
    if not review.get("license_sha256"):
        lines.append("Intent only. No license text was generated.")
    if review.get("draft_context") or review.get("draft_evidence"):
        lines.append("Compare the requested scope with the draft scope: "
                     + json.dumps(review["draft_context"], sort_keys=True, ensure_ascii=False))
    for row in review["decisions"]:
        label = row["draft_decision"] or "open"
        if row["draft_parameters"]:
            label += " " + json.dumps(row["draft_parameters"], sort_keys=True, ensure_ascii=False)
        if not row.get("rendered_permission"):
            lines.append(f"{_selection_reminder(row)} → draft {label}")
        else:
            lines.append(f"{_selection_reminder(row)} → draft choice {label}, rendered grant permits this use.")
            if row["permission_review"] == "different_label":
                lines.append("  The permission differs from your Choose request. Review the grant before adopting it.")
            elif row["permission_review"] == "review_conditions":
                lines.append("  Check whether the grant includes your requested conditions.")
            for effect in row["grant_effects"]:
                lines.append("  " + effect["message"])
        if row["status"] == "different_label":
            lines.append("  The draft decision differs from your Choose answer.")
        links = dict.fromkeys([*row.get("decision_clauses", ()), *row.get("rendered_clauses", ())])
        for offer in row.get("rejected_grant_evidence", ()):
            edition = f" ({offer['edition']})" if offer["edition"] else ""
            lines.append(f"  Existing offer from {offer['name']}{edition} [{offer['candidate_id']}]")
            lines.append(f"    Choose assessment for this answer [{offer['outcome']}] {offer['reason']}")
            for fact in offer["facts"]:
                _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]},
                                           "Rejected grant")
        if row.get("rejected_grants"):
            if links and row["requested"] == "permit":
                lines.append("  Check whether the linked grant covers the use you need, including "
                             "its purpose and duration. The same decision label cannot settle that.")
            elif links:
                lines.append("  Check the linked wording against the offer you declined. "
                             "The draft may still grant the same permission.")
            elif review.get("license_sha256"):
                lines.append("  No wording is linked to this answer. The effect of the draft remains open.")
        if links:
            lines.append("  Wording in LICENSE — " + ", ".join(links))
    for unit in review.get("draft_evidence", ()):
        span = unit["license_utf8_range"]
        lines.append(f"  {unit['id']}@{unit['version']} in LICENSE, UTF-8 bytes "
                     f"{span['start']} to {span['end']} (end excluded), SHA-256 {unit['rendered_sha256']}")
    if review["inactive_answers"]:
        lines.append("Inactive in Choose: " + ", ".join(review["inactive_answers"]))
    return "\n".join(lines)


def generate_command(catalog, args):
    expected = getattr(args, "expect_sha256", None)
    if expected is not None:
        require(args.write, "--expect-sha256 requires --write")
        require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected),
                "--expect-sha256 requires 64 lowercase hexadecimal characters")
    saved = getattr(args, "from_choose", None)
    if saved is not None:
        require(str(saved) != "-" or (args.json and str(args.answers) != "-"),
                "use a Choose result file when standard input is needed for Generate answers")
    snapshot, provenance = load_knowledge(catalog, args.policy)
    selection = None
    if saved is not None:
        source = sys.stdin.buffer.read() if str(saved) == "-" else saved
        selection = SelectionSession.from_saved(snapshot, _licensing_json(source))
    return _generate_with_knowledge(catalog, args, snapshot, provenance, selection)


def _generate_with_knowledge(catalog, args, snapshot, provenance, selection):
    from .clause_library import ClauseLibrary
    from .generation_engine import GenerationError, GenerationSession
    expected = getattr(args, "expect_sha256", None)
    compare_id = getattr(args, "compare_profile", None)
    compare_attribute = getattr(args, "compare_attribute", None)
    legal = getattr(args, "legal", False)
    require(not legal or (compare_id and compare_attribute),
            "--legal requires --compare-profile and --compare-attribute")
    require(compare_attribute is None or compare_id is not None, "--compare-attribute requires --compare-profile")
    if compare_id is not None:
        compare_id = _edition_id(SelectionSession(snapshot), compare_id)
    if compare_id is not None and args.answers is None and not args.json:
        # Catch an invalid command-line ID before collecting interactive answers.
        SelectionSession(snapshot).inspect_profile(compare_id)
    library_data = json.loads(provenance["clauses_bytes"])
    if args.policy is None:
        # The checked archive supplies the questionnaire vocabulary but
        # cannot authorize operative legal text without pinned SCES review.
        library_data = {**library_data, "clauses": [], "rules": [], "equivalences": []}
    library = ClauseLibrary(library_data, selected_claims=provenance["claims"],
                            eligible_entities=provenance.get("entities", ()))
    context_option = getattr(args, "context", None)
    resume = getattr(args, "resume", None)
    save = getattr(args, "save_session", None)
    listing = getattr(args, "extensions", False)
    extension = getattr(args, "check_extension", None)
    revisit_skips = getattr(args, "revisit_skips", False)
    require(not revisit_skips or extension, "--revisit-skips requires --check-extension")
    if listing or extension:
        require(args.json and args.policy is not None, "extension queries require --json and --policy")
        require(not args.write and not args.force and args.archive is None and save is None
                and expected is None, "extension queries are read-only")
        require(selection is None and not getattr(args, "find_terms", None) and not legal
                and (not listing or compare_id is None),
                "review other searches, Choose results or legal passages separately from extension queries")
        require(not extension or len(extension) >= 2, "supply a package rule and at least one extension ID")
        require(resume is not None or context_option is not None,
                "supply --context or --resume to identify the draft scope")
    if save is not None:
        require(not args.write and not args.force and args.archive is None,
                "save a session separately from writing a package")
        _check_session_target(catalog, save)
    prompts = load_category_prompts(
        provenance["definitions_bytes"],
        compile_patterns=(snapshot.question_vocabulary_qualification == "selected-sces"))
    if resume is not None:
        require(context_option is None, "resume the saved scope first, then use revise_context")
        try:
            saved = _licensing_json(resume)
        except OSError as error:
            raise DataError(f"cannot read generation session: {error}") from error
        session = GenerationSession.from_checkpoint(snapshot, library, saved, category_prompts=prompts)
    elif context_option is not None:
        context = _generation_context(context_option)
    elif args.answers is None and not args.json and library.clauses:
        context = _select_generation_scope(library)
    else:
        context = None
    if resume is None:
        session = GenerationSession(snapshot, library, context=context, category_prompts=prompts)
    for action in _answer_actions(args.answers):
        require(isinstance(action, dict), "answer action must be an object")
        question_id = action.get("question_id", action.get("attribute_id"))
        operation = action.get("action", "answer")
        if operation == "revise_context":
            require(action.keys() == {"action", "context"},
                    "revise_context requires only an action and the complete context")
            session.revise_context(action["context"])
            continue
        require(isinstance(question_id, str) and bool(question_id),
                "answer action requires a nonempty question_id")
        binding = {}
        if "basis_sha256" in action:
            basis = action["basis_sha256"]
            require(operation in {"answer", "revise"} and question_id.startswith("attestation:")
                    and isinstance(basis, str) and re.fullmatch(r"[0-9a-f]{64}", basis),
                    "basis_sha256 requires an attestation answer and 64 lowercase hexadecimal characters")
            binding["basis_sha256"] = basis
        if operation == "remove":
            session.remove(question_id)
            continue
        require(operation in {"answer", "revise"}, f"unknown generation action: {operation}")
        method = session.revise if operation == "revise" else session.answer
        method(question_id, action.get("decision", action.get("state", action.get("value"))),
               parameters=action.get("parameters"), **binding)
    if listing or extension:
        result = {"knowledge_revision": snapshot.revision, "knowledge_qualification": snapshot.qualification,
                  "question_vocabulary_qualification": session.question_vocabulary_qualification,
                  "context": dict(session.context), "hypothetical": True}
        if listing:
            result["extensions"] = session.extension_choices()
        else:
            preview = session.preview_package_decisions(
                extension[0], extensions=extension[1:], revisit_skips=revisit_skips)
            changes = preview.pop("changes")
            result["preview"] = preview
            # A JSON object can lose prerequisite order during serialization.
            result["actions"] = [{"action": "revise", "question_id": key, "decision": value}
                                 for key, value in changes.items()]
            if compare_id is not None:
                result["profile_comparison"] = _focus_generation_profile(
                    session.compare_revisions(changes, compare_id), compare_attribute, snapshot)
        return result, None
    if args.answers is None and not args.json:
        if resume is not None:
            _print_line("Draft inputs restored. Review the draft and confirm any declarations again.")
            for risk in session.analyze()["risks"]:
                _print_line(_generation_notice(risk))
        _print_line("Answer with a number or state. Type 'revise QUESTION STATE', "
                    "'remove QUESTION', 'preview' for the draft, 'package' for all files, or 'done' to finish.")
        _print_line("Use 'profiles' to find editions or 'compare ID [ATTRIBUTE]' "
                    "to review all decisions or one topic.")
        _print_line("Use 'compare-legal ID ATTRIBUTE' to inspect available passages.")
        _print_line("Use 'terms ATTRIBUTE ...' to search only those draft choices.")
        _print_line("Use 'check package' to preview the core choices for an available package in this scope.")
        _print_line("Type 'extensions' to list optional package combinations for this scope.")
        _print_line("Use 'scope' to review or replace the draft scope.")
        _print_line("Type 'check QUESTION STATE [QUESTION STATE ...]' to try choices without changing the draft.")
        _print_line("Use 'compare-checked ID [ATTRIBUTE]' to compare the preview before 'apply checked'.")
        reminders = {}
        if selection is not None:
            review = session.review_selection(selection)
            _print_line(review["note"])
            reminders = {row["attribute_id"]: row for row in review["decisions"]}

        def parse_value(question_id, raw):
            if question_id == "variable:COVERED_ROWS":
                return _coverage_input(raw)
            if question_id.startswith("parameter:"):
                parts = question_id.split(":", 2)
                require(len(parts) == 3 and bool(parts[1]) and bool(parts[2]),
                        "parameter question ID must name an attribute and detail")
                _, identifier, name = parts
            elif question_id.startswith("condition:"):
                parts = question_id.split(":")
                require(len(parts) == 2 and bool(parts[1]),
                        "condition question ID must name an attribute")
                identifier, name = parts[1], "condition"
            else:
                return raw
            definition = session.by_id.get(identifier)
            rule = definition.parameters.get(name) if definition is not None else None
            if rule is None or rule.get("type") not in {"integer", "number"}:
                return raw
            try:
                if rule["type"] == "integer":
                    return int(raw)
                return _exact_number(raw)
            except (ValueError, InvalidOperation, OverflowError) as error:
                raise DataError("enter a number for this detail") from error

        def displayed_binding(question_id, displayed):
            if not question_id.startswith("attestation:"):
                return {}
            require(displayed and displayed["kind"] == "attestation"
                    and displayed["id"] == question_id,
                    f"Answer the declaration when shown. If already answered, use remove {question_id}.")
            return {"basis_sha256": displayed["basis_sha256"]}

        checked = None

        def apply_revision_command(response):
            nonlocal checked
            if response == "terms" or response.startswith("terms "):
                fields = response.split()[1:]
                page = 1
                if fields and re.fullmatch(r"[1-9][0-9]{0,8}", fields[0]):
                    page = int(fields.pop(0))
                try:
                    report = session.find_terms(fields)
                except GenerationError as error:
                    _print_line("Cannot search: " + _terminal_safe_text(str(error)))
                    return True
                if page > max(1, (len(report["profiles"]) + 4) // 5):
                    _print_line("No such page. Omit the page number to start again.")
                else:
                    for line in _format_draft_candidates(report, interactive=True, page=page).split("\n"):
                        _print_line(line)
                return True
            if response == "profiles" or response.startswith("profiles "):
                number = response.partition(" ")[2].strip() or "1"
                if not re.fullmatch(r"[1-9][0-9]{0,8}", number):
                    _print_line("Use 'profiles' or enter a positive page number after 'profiles'.")
                    return True
                preview = session.package()
                matches = session._comparison_candidates(preview)
                page = int(number)
                if matches and page > (len(matches["profiles"]) + 4) // 5:
                    _print_line("No such page. Type 'profiles' to see the first page.")
                elif matches:
                    for line in _format_draft_candidates(matches, interactive=True, page=page).split("\n"):
                        _print_line(line)
                else:
                    gaps = session._comparison_gaps(preview)
                    if gaps:
                        for line in _format_search_gaps(gaps, interactive=True).split("\n"):
                            _print_line(line)
                    else:
                        _print_line("No suggestions yet. Choose a term or an explicit omission to search for editions.")
                    _print_line("You can still type 'compare CANONICAL_ID'.")
                return True
            if response == "compare-checked" or response.startswith((
                    "compare ", "compare-legal ", "compare-checked ")):
                try:
                    args_compare = response.split()
                    passages = args_compare[0] == "compare-legal"
                    require(not passages or len(args_compare) == 3, "use: compare-legal ID ATTRIBUTE")
                    require(len(args_compare) in (2, 3), f"use: {args_compare[0]} ID [ATTRIBUTE]")
                    hypothetical = args_compare[0] == "compare-checked"
                    if hypothetical:
                        require(checked and checked[0] == session.revision,
                                "Run check again on the current draft before comparing proposed choices.")
                    edition = _edition_id(SelectionSession(snapshot), args_compare[1])
                    report = (session.compare_revisions(checked[1], edition) if hypothetical
                              else session.compare_profile(edition))
                    if len(args_compare) == 3:
                        report = _focus_generation_profile(report, args_compare[2], snapshot)
                    if passages:
                        _attach_generation_passages(catalog, report, args_compare[1])
                    _attach_text_options(catalog, report, provenance)
                except DataError as error:
                    _print_line("Cannot compare: " + str(error))
                    return True
                if hypothetical:
                    _print_line("Hypothetical comparison. Your draft is unchanged. "
                                "The preview does not carry over confirmations.")
                for line in _format_generation_profile(report).split("\n"):
                    _print_line(line)
                return True
            if response == "package":
                _preview_generation_files(session, selection)
                return True
            if response == "preview":
                package = session.package()
                _preview_generation(package)
                if selection is not None:
                    _print_line(_format_selection_review(session._review_selection(selection, package)))
                return True
            try:
                if response == "extensions":
                    options = session.extension_choices()
                    if not options:
                        _print_line("No package extensions are available in this scope.")
                    for option in options:
                        rule, extras = option["package_rule"], option["extensions"]
                        step = option["next_step"]
                        if step["status"] == "current":
                            _print_line(_terminal_safe_text("Current draft — " + " ".join(extras)))
                        elif step["status"] == "review":
                            _print_line(_terminal_safe_text("Review " + " ".join(extras) + " — " + step["reason"]))
                            if step.get("outside_extension"):
                                labels = ", ".join(f"{d['attribute']} = {d['decision']}"
                                                   for d in step["outside_extension"])
                                _print_line(_terminal_safe_text("  Current terms outside this option: " + labels))
                            for combined in step.get("combined_options", ()):
                                ids = " ".join(combined["extensions"])
                                if combined["status"] == "current":
                                    hint = "Your current draft already covers these choices in " + ids
                                else:
                                    hint = "Check both sets of choices together: check extension " + rule + " " + ids
                                    if combined["status"] == "revisit_skips":
                                        hint += " --revisit-skips"
                                _print_line(_terminal_safe_text("  " + hint))
                        else:
                            command = "check extension " + " ".join((rule, *extras))
                            if step["reopened"]:
                                command += " --revisit-skips"
                            _print_line(_terminal_safe_text(command))
                            if step["reopened"]:
                                _print_line(_terminal_safe_text("  Would reopen " + ", ".join(step["reopened"])))
                            if step["cleared_declarations"]:
                                _print_line("  Applying these changes would clear your confirmations.")
                        for item in option["decisions"]:
                            suffix = " (included in the wording)" if item["inherent"] else ""
                            _print_line(_terminal_safe_text(
                                f"  {item['question']} {item['label']} [{item['attribute']}]{suffix}"))
                            if item["consequence"]:
                                _print_line(_terminal_safe_text("    " + item["consequence"]))
                    if options:
                        _print_line("These checks leave your draft unchanged. Review the proposed choices "
                                    "before applying any changes.")
                    return True
                if response == "check" or response.startswith("check "):
                    checked = None
                    parts = response.split()[1:]
                    if parts == ["linked"]:
                        preview = session.preview_linked_decisions()
                    elif parts[:1] == ["package"] and len(parts) <= 2 and "package" not in session.by_id:
                        preview = session.preview_package_decisions(*parts[1:])
                    elif parts[:1] == ["extension"] and "extension" not in session.by_id:
                        revisit = parts[-1] == "--revisit-skips"
                        if revisit:
                            parts.pop()
                        require(len(parts) >= 3,
                                "use: check extension RULE_ID EXTRA_ID [EXTRA_ID ...] [--revisit-skips]")
                        preview = session.preview_package_decisions(
                            parts[1], extensions=parts[2:], revisit_skips=revisit)
                    else:
                        require(parts and len(parts) % 2 == 0 and len(set(parts[::2])) == len(parts) // 2,
                                "use: check QUESTION STATE [QUESTION STATE ...] with distinct questions")
                        preview = session.preview_revisions(dict(zip(parts[::2], parts[1::2])))
                    _print_line("Hypothetical choices only. Your draft is unchanged.")
                    if "package_rule" in preview:
                        label = "Extended package " if parts[0] == "extension" else "Core package "
                        _print_line(label + preview["package_rule"] + " — "
                                    + ", ".join(preview["member_clauses"]))
                        _print_line("Review each proposed choice. Further questions and checks can still block rendering.")
                        for key, template in preview.get("extension_templates", {}).items():
                            _print_line(_terminal_safe_text(f"Optional wording template [{key}]"))
                            _print_line(_terminal_safe_text(template))
                        if preview["included_permissions"]:
                            _print_line("The grant also includes these uses even if you skip their questions: "
                                        + ", ".join(preview["included_permissions"]))
                    for key, value in preview["changes"].items():
                        previous = (session.category_answers.get(key.partition(":")[2])
                                    if key.startswith("category:") else session.answers.get(key, {}).get("decision"))
                        suffix = f" (replaces {previous})" if previous is not None else ""
                        _print_line(_terminal_safe_text(f"  {key} -> {value}{suffix}"))
                        if "package_rule" in preview and key in session.by_id:
                            _print_line(_terminal_safe_text("    " + session.by_id[key].question))
                    for field, label in (("suspended", "Answers set aside"), ("restored", "Answers restored"),
                                         ("inactive_changes", "Proposed answers that would be inactive"),
                                         ("cleared_parameters", "Answers losing entered details"),
                                         ("cleared_declarations", "Declarations requiring fresh review")):
                        if preview[field]:
                            _print_line(label + ": " + _terminal_safe_text(", ".join(preview[field])))
                    for risk in preview["risks"]:
                        _print_line(_generation_notice(risk))
                    pending = preview["next_question"]
                    if pending:
                        _print_line(f"Next [{pending['id']}]: " + _terminal_safe_text(
                            pending.get("text") or pending.get("question") or pending["kind"]))
                    else:
                        _print_line("No further question. Review the package after making any changes.")
                    checked = (session.revision, preview["changes"])
                    _print_line("Type 'apply checked' to adopt these choices together.")
                    return True
                if response == "apply checked":
                    require(checked and checked[0] == session.revision,
                            "Run check again on the current draft before applying changes.")
                    update = session.apply_revisions(checked[1])
                    checked = None
                    _print_line("Applied the checked choices. Review the updated draft.")
                elif response == "scope" or response.startswith("scope "):
                    _print_line("Current scope: " + json.dumps(session.context, sort_keys=True))
                    replacement = (_select_generation_scope(library, revising=True)
                                   if response == "scope" else _generation_context(response[6:]))
                    if replacement is None or replacement == session.context:
                        return True
                    _print_line("Proposed scope: " + json.dumps(replacement, sort_keys=True))
                    _print_line("This replaces the entire scope and clears text fields and declarations. "
                                "Your category and attribute choices will be kept.")
                    if _read_line("Type apply to change scope, or press Enter to cancel:") != "apply":
                        return True
                    update = session.revise_context(replacement)
                elif response.startswith("remove "):
                    update = session.remove(response.split(maxsplit=1)[1])
                elif response.startswith("revise "):
                    pieces = response.split(maxsplit=2)
                    require(len(pieces) == 3, "use: revise QUESTION STATE")
                    update = session.revise(pieces[1], parse_value(pieces[1], pieces[2]),
                                            **displayed_binding(pieces[1], question))
                else:
                    return False
            except (DataError, GenerationError) as error:
                _print_line("Invalid change: " + str(error))
                return True
            _show_generation_update(session, update)
            return True

        while True:
            question = session.next_question()
            if question is None:
                if not (session.answers or session.category_answers):
                    break
                if args.write:
                    package = session.package()
                    _preview_generation(package)
                    if selection is not None:
                        _print_line(_format_selection_review(session._review_selection(selection, package)))
                response = _read_line("No further question. Revise, remove, scope, preview, package, or type done:")
                if response == "done":
                    break
                if not apply_revision_command(response):
                    _print_line("Type revise QUESTION STATE, remove QUESTION, preview, package, or done.")
                continue
            if question["kind"] == "category":
                for row in reminders.values():
                    if row["category"] == question["category"]:
                        _print_line(_selection_reminder(row))
            elif question["id"] in reminders:
                _print_line(_selection_reminder(reminders[question["id"]]))
            _show_generation_question(question, session)
            if question.get("kind") in {"resolution", "unsupported"}:
                response = _read_line("Enter 'revise QUESTION STATE', 'remove QUESTION', 'scope', 'preview', 'package', or 'done':")
                if response == "done":
                    break
                if not apply_revision_command(response):
                    _print_line("Use an exact question ID to revise or remove a choice.")
                continue
            response = _read_line("Choice or value (or done):")
            if response == "done":
                break
            if apply_revision_command(response):
                continue
            try:
                if question.get("options"):
                    decision = _option_choice(question, response)
                else:
                    decision = parse_value(question["id"], response.removeprefix("value "))
                update = session.answer(question["id"], decision,
                                        **displayed_binding(question["id"], question))
            except (DataError, GenerationError) as error:
                _print_line("Invalid answer: " + str(error))
                continue
            _show_generation_update(session, update)
    package, digest = (session.package(), None) if args.write else session.preview_archive()
    result = {"package": package, "next_question": session.next_question(),
              "answer_status": session.answer_status(),
              "knowledge_revision": snapshot.revision,
              "knowledge_qualification": snapshot.qualification}
    if provenance.get("legacy_question_vocabulary"):
        result["catalog_status"] = "unqualified-question-vocabulary; no selected licensing facts"
    if selection is not None:
        result["selection_review"] = session._review_selection(selection, package)
    candidates = session._comparison_candidates(package)
    if candidates:
        result["comparison_candidates"] = candidates
    elif getattr(args, "find_terms", None) is None:
        gaps = session._comparison_gaps(package)
        if gaps:
            result["comparison_gaps"] = gaps
    if getattr(args, "find_terms", None) is not None:
        result["term_search"] = session._find_terms(args.find_terms, package)
    if compare_id is not None:
        result["profile_comparison"] = _focus_generation_profile(
            session._compare_package(compare_id, package), compare_attribute, snapshot)
        if legal:
            _attach_generation_passages(catalog, result["profile_comparison"], args.compare_profile)
        _attach_text_options(catalog, result["profile_comparison"], provenance)
    if args.write:
        target = args.archive if args.archive is not None else args.output
        result["installation"] = session.install_archive(
            target, force=args.force, source_root=catalog.root,
            **({"expected_sha256": expected} if expected is not None else {}))
        if "sha256" in result["installation"]:
            result["archive_sha256"] = result["installation"]["sha256"]
    elif args.archive is not None:
        raise DataError("--archive requires --write")
    elif package["status"] == "ready":
        result["archive_sha256"] = digest
    if save is not None:
        result["saved_session"] = _save_session(session, save)
    sections = [f"Generation status: {package['status']}",
                f"Knowledge release: {_terminal_safe_text(snapshot.revision)}"]
    if save is not None:
        sections.append("Draft inputs saved without confirmations to " + _terminal_safe_text(str(save)))
    if snapshot.qualification == "archive-observation":
        sections.append("Offline archive observations are unverified; production text requires --policy and pinned SCES validation.")
    if provenance.get("legacy_question_vocabulary"):
        sections.append("This qualified release predates the question catalog; no reusable clause is selected.")
    elif snapshot.question_vocabulary_qualification == "frozen-source-unselected":
        sections.append("The question wording matches the release source, but has no selected SCES claim of its own.")
    if compare_id is not None:
        sections.append(_format_generation_profile(result["profile_comparison"]))
    if selection is not None:
        sections.append(_format_selection_review(result["selection_review"]))
    if candidates:
        sections.append(_format_draft_candidates(candidates))
    if "comparison_gaps" in result:
        sections.append(_format_search_gaps(result["comparison_gaps"]))
    if "term_search" in result:
        sections.append(_format_draft_candidates(result["term_search"]))
    sections.extend(_generation_sections(package))
    if "archive_sha256" in result:
        sections.append("ZIP SHA-256: " + result["archive_sha256"])
    if "installation" in result:
        sections.append("Installation: " + json.dumps(result["installation"], ensure_ascii=False))
    return result, "\n\n".join(sections)
