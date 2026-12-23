"""CLI presentation for the evidence-qualified licensing engines."""

from __future__ import annotations

from dataclasses import replace
from decimal import InvalidOperation
from datetime import datetime
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from copy import copy
from pathlib import Path
import re
import sys

from .licensing_framework import (KnowledgeSnapshot, DEFAULT_DECISION_LABELS, _PREDICATE_STATES,
                                  exact_json_number, _licensing_json, _declared_attribute_bindings,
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


def load_knowledge(catalog, policy):
    """Load checked SCES data or explicitly unverified archive observations."""
    if policy is not None:
        from .distribution import validated_knowledge
        return validated_knowledge(catalog, policy)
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
    if (isinstance(data, dict) and data.get("kind") == "generation-session-v1"
            and isinstance(data.get("answers"), dict)):
        raise DataError("saved Generate session supplied as answers. Use generate --resume FILE "
                        "to reopen it, or pass an action list to --answers.")
    require(isinstance(data, dict) and isinstance(data.get("answers"), list),
            "answers must be a list or an object with an answers list")
    if "inactive_answers" in data or "applicability_skips" in data:
        return [{"action": "restore_selection", "state": data}]
    return data["answers"]


def _batch_answers(paths, label):
    """Parse each request once before starting the shared evidence validation."""
    requests = []
    for number, path in enumerate(paths, 1):
        try:
            requests.append((path, _answer_actions(path)))
        except (DataError, OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
            raise DataError(f"{label} {number}: {error}") from error
    return requests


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


_terminal_selection = ContextVar("terminal_selection", default=None)


@contextmanager
def _terminal_evidence(snapshot):
    """Keep cached menu pages subject to the current interview's deadline."""
    token = _terminal_selection.set(snapshot)
    try:
        yield
    finally:
        _terminal_selection.reset(token)


def _check_terminal_evidence():
    snapshot = _terminal_selection.get()
    if snapshot is not None:
        snapshot().require_current_selection()


def _print_line(value=""):
    _check_terminal_evidence()
    sys.stdout.buffer.write((_terminal_safe_text(value) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def _read_line(prompt):
    _print_line(prompt)
    value = sys.stdin.readline()
    _check_terminal_evidence()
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


def _condition_rows(details, query, *, supported_only=False):
    """Keep the original set and scope numbers when filtering the display."""
    for number, item in enumerate(details, 1):
        terms = item["conditions"]
        groups = item.get("sources_by_scope")
        for index, scope in enumerate(item["scopes"] or ({},), 1):
            sources = groups[index - 1] if groups else ()
            if supported_only:
                sources = [row for row in sources if row.get("supports_scoped_choice")]
                if not sources:
                    continue
            if query and not any(query in value.casefold() for value in (*terms, *scope.values())):
                sources = [row for row in sources if any(
                    query in value.casefold() for value in (
                        row["name"], row["id"], row["edition"] or "", *row["identifiers"],
                        row["predicate"] or "", row["state"], row.get("statement") or ""))]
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
    supported_only = False
    rows = list(_condition_rows(details, query.casefold()))
    page_size = 8
    offset = 0
    while True:
        scoped = {}
        visible = {}
        inspections = {}
        if details:
            label = {"selected-sces": "Selected evidence condition sets",
                     "archive-observation": "Unverified archived condition sets",
                     "synthetic": "Synthetic fixture condition sets"}[session.snapshot.qualification]
            _print_line(label + " for this question:")
            if supported_only:
                _print_line("Showing supporting findings for this question only. Where a scope is shown, "
                            "use its scope label to include it. Other requirements remain separate.")
            if browser and browser.get("pin"):
                _print_line("Pinned menu search: " + browser["pin"] + ". Use /all to clear it.")
            if query and (not browser or browser.get("pin") != query):
                _print_line("Current menu search: " + query)
            if not rows:
                if supported_only and any(_condition_rows(details, query.casefold())):
                    _print_line("The matching findings do not establish support for this conditional answer. "
                                "Use /all to inspect restrictions, omissions or other limits.")
                else:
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
                    hint = ""
                    if offer_scope and can_add_scope(scope):
                        cmd = f"/inspect {len(inspections) + 1}"
                        inspections[cmd] = (source, terms, scope)
                        hint = f"  {cmd}"
                    _print_line(f"     {source['name']} [{source['id']}] — {term}{hint}")
                if len(sources) > 3:
                    _print_line(f"     {len(sources) - 3} more findings. Use /find with an edition ID.")
            if inspections:
                _print_line("Use /inspect N beside an edition to preview its evidence for these terms and scope.")
            if scoped:
                _print_line("Enter a set number for conditions alone. To also specify the exact "
                            "situation shown, type its scope label, such as " + next(iter(scoped)) + ".")
            _print_line("Conditions may describe restrictions. Matching a term does not prove "
                        "your project meets its conditions.")
            if offer_scope and session.snapshot.qualification != "archive-observation":
                _print_line("Use /supported to show only findings supporting the exact terms and scope.")
            _print_line("Use /find TEXT, /all, /next or /back to browse. Use /literal TEXT for literal input.")
            if browser is not None:
                _print_line("Use /pin TEXT to repeat a menu search on later questions. "
                            "This does not filter licenses or select an answer.")
        response = _read_line(
            "Set number or semicolon-separated conditions; leave blank if unsure"
            + (" or to keep the earlier answer:" if prior else ":"))
        if not response:
            return tuple(prior), {}
        if details and offer_scope and (response == "/inspect" or response.startswith("/inspect ")):
            if response not in inspections:
                _print_line("Choose an /inspect number shown on this page.")
                continue
            source, terms, scope = inspections[response]
            preview = session.inspect_condition(source["id"], attribute_id, terms, scope)
            _print_line(f"{source['name']} [{source['id']}] · Preview for this question only "
                        f"({preview['outcome']}). {preview['reason']}")
            lines = []
            for fact in preview["evidence"]:
                _append_evaluated_evidence(lines, fact, fact["state"])
            for line in lines:
                _print_line(line)
            continue
        if (details and offer_scope and response == "/supported"
                and session.snapshot.qualification != "archive-observation"):
            supported_only = True
            rows = list(_condition_rows(details, query.casefold(), supported_only=True))
            offset = 0
            continue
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
            if response == "/all":
                supported_only = False
            rows = list(_condition_rows(details, query.casefold(), supported_only=supported_only))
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
        return _typed_conditions(response), {}


def _typed_conditions(response):
    conditions = tuple(item.strip() for item in response.split(";"))
    require(all(conditions), "conditions must be nonempty; separate them with semicolons")
    return conditions


def _copied_condition_notice(source, conditions, previous_copy):
    """Shorten only an unchanged copy acknowledgement, never a term review."""
    full = "Copied text only. Scope and term decisions remain separate. " + json.dumps(
        conditions, ensure_ascii=False)
    repeated = previous_copy == tuple(conditions)
    brief = (f"Copied the same conditions as last time from {source}. Scope and term decisions remain separate. "
             "Use /conditions at a conditional question to reread them.")
    return brief if repeated and len(brief) < len(full) else full


def _read_choose_question(session, question, count, qualification):
    """Page large applicability menus while keeping exact, stable option numbers."""
    options = question["options"]
    if question.get("kind") != "applicability" or len(options) <= 12:
        _present_question(question, count, qualification)
        if question.get("kind") != "applicability" and "conditional" in options and question["id"] == "use_software":
            _print_line("If purpose or duration matters, enter 'mandatory conditional text YOUR REQUIREMENT' "
                        "to record it. Check each offer before deciding whether it fits.")
        if (question.get("kind") != "applicability" and "conditional" in options
                and (texts := session.condition_texts())):
            _print_line(f"Reuse only the condition text with 'conditional from {next(iter(texts))}'. "
                        "Type /conditions to inspect earlier wording.")
            while True:
                response = _read_line("Choice:")
                if response != "/conditions" or response in options:
                    return response
                for key, terms in texts.items():
                    _print_line(f"  conditional from {key}  " + json.dumps(terms, ensure_ascii=False))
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
                  else "selected findings")
        _print_line(f"Some {source} apply only in specific contexts. Matches may stay conditional.")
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


def _risk_subject(fact):
    """A selected risk provision is not itself an instruction to the recipient."""
    if fact.get("qualification") != "selected-sces" or fact.get("state") not in {"require", "conditional"}:
        return ""
    key = (fact.get("scope") or {}).get("licensing-attribute")
    predicate = (fact.get("projection") or {}).get("source_predicate")
    if key == "warranty_disclaimer" and predicate in {"condition", "warranty-disclaimer"}:
        return "warranty disclaimer"
    if key == "liability_limit" and predicate in {"condition", "liability-limitation"}:
        return "limit on liability"
    return ""


def _automatic_termination(fact):
    claim = fact.get("claim") or {}
    scope = fact.get("scope") or {}
    return (fact.get("qualification") == "selected-sces" and fact.get("state") == "require"
            and scope.get("licensing-attribute") == "termination_for_breach"
            and scope.get("edition") == "mozilla-public-license-2.0"
            and claim.get("id") == "mpl2-complete-20261216-termination-for-breach-source-term"
            and claim.get("revision") == 1 and (fact.get("projection") or {}).get("source_predicate") == "condition")


def _recorded_state(fact):
    if _automatic_termination(fact):
        return "automatic consequence of noncompliance"
    return "risk provision in the text" if _risk_subject(fact) else fact["state"]


def _conditional_subject(fact):
    """Describe the reviewed predicate without deciding whether its conditions hold."""
    state = fact.get("state")
    if fact.get("qualification") != "selected-sces" or (
            state != "conditional" and not fact.get("conditions")):
        return ""
    predicate = (fact.get("projection") or {}).get("source_predicate")
    if state not in _PREDICATE_STATES.get(predicate, ()):
        return ""
    if risk := _risk_subject(fact):
        return "conditional " + risk
    if _automatic_termination(fact):
        return _recorded_state(fact)
    return {
        "permission": "conditional permission",
        "restriction": "conditional restriction",
        "condition": "conditional obligation" if state == "require" else "",
        "notice-obligation": "conditional notice obligation",
        "source-disclosure": "conditional source disclosure",
        "reciprocity": "conditional reciprocity",
        "attribution": "conditional attribution",
        "warranty-disclaimer": "conditional warranty disclaimer",
        "liability-limitation": "conditional limit on liability",
        "patent-grant": "conditional patent grant",
    }.get(predicate, "")


def _pending_review(text):
    words = text.casefold()
    return ("pending" in words and "review" in words
            and ("selection" in words or "selected release" in words))


def _display_limit(text):
    """Preserve the recorded caveat without presenting it as a live status check."""
    if _pending_review(text):
        return text + " [Recorded with the claim. Check the release separately for current review status.]"
    return text


def _dual_role_terms(conditions, limits, *, minimum_words=1):
    """Only combine verbatim, unambiguous roles within one finding."""
    return {value for value in conditions if len(value.split()) >= minimum_words
            and value in limits and _display_limit(value) == value
            and conditions.count(value) == limits.count(value) == 1}


def _append_evaluated_evidence(lines, evidence, label):
    claim = evidence.get("claim") or {}
    subject = _conditional_subject(evidence)
    if subject:
        lines.append(f"  Subject: {subject}")
    outcome = evidence["evaluation_outcome"]
    if outcome == evidence.get("state") and (_risk_subject(evidence) or _automatic_termination(evidence)):
        outcome = _recorded_state(evidence)
    reference = (f"{claim['id']}@{claim['revision']}" if claim.get("id") and claim.get("revision")
                 else "without a claim reference")
    statement = evidence.get("statement", "")
    lines.append(f"  {label} {reference} [{outcome}]" + (f": {statement}" if statement else ""))
    mapping = evidence.get("projection", {}).get("mapping_claim")
    if mapping:
        lines.append(f"  {label} attribute mapping {mapping['id']}@{mapping['revision']}")
    for key in ("scope", "applicability"):
        if evidence.get(key):
            lines.append(f"  {key.title()}: " + json.dumps(evidence[key], sort_keys=True))
    conditions = evidence.get("conditions", ())
    limits = evidence.get("limitations", ())
    # Avoid printing a full paragraph twice within one finding. Preserve both
    # roles and never lose the release-status note added by _display_limit.
    shared = _dual_role_terms(conditions, limits, minimum_words=50)
    for condition in conditions:
        prefix = "  Condition and limit: " if condition in shared else "  Condition: "
        lines.append(prefix + condition)
    for limitation in limits:
        if limitation not in shared:
            if (limitation == "The claim is confined to the exact 2-Clause or 3-Clause OSI publication record "
                    "and the named distribution form." and evidence.get("qualification") == "selected-sces"):
                scope = evidence.get("scope") or {}
                edition = {"bsd-2-clause-documentary-notice": "BSD-2-Clause",
                           "bsd-3-clause-documentary-notice": "BSD-3-Clause"}.get(scope.get("edition"))
                form = {"redistribute_source": "source", "redistribute_binary": "binary"}.get(
                    scope.get("licensing-attribute"))
                if (edition and form and scope.get("authority") == "open-source-initiative"
                        and claim.get("id") == f"{edition.lower()}-osi-{form}-redistribution-term-20261215"
                        and claim.get("revision") == 2):
                    limitation = f"This finding covers only the OSI {edition} record and {form} redistribution."
            lines.append("  Limit: " + _display_limit(limitation))


def _review_opposing_terms(snapshot, key, state, strength, conditions, context, *, remaining=None, defer=None):
    if strength != "mandatory":
        return None
    options = {} if remaining is None else {"remaining": remaining}
    if defer is not None:
        options["defer"] = defer
    if state in {"explicit_absence", "permit", "require", "prohibit"} and not conditions:
        return _confirm_scoped_conflict(snapshot, key, state, context=context, **options)
    if state in {"conditional", "prohibit", "explicit_absence"} and conditions:
        return _confirm_scoped_conflict(snapshot, key, state, conditions=conditions, context=context, **options)
    return None


def _confirm_scoped_conflict(snapshot, attribute_id, state="permit", *, conditions=(), context=None,
                             remaining=None, defer=None):
    """Ask whether an exact opposing term applies."""
    overlap = None
    if state in {"prohibit", "explicit_absence"} and conditions:
        overlap = {"state": state, "conditions": list(conditions)}
    elif state == "conditional":
        definition = next(item for item in snapshot.definitions if item.id == attribute_id)
        state = _requested_term(state, _question_direction(definition))
        if not conditions or state is None:
            return None
        overlap = {"state": state, "conditions": list(conditions)}
    candidates = snapshot.candidates if remaining is None else (
        candidate for candidate in snapshot.candidates if candidate.id in remaining)
    packages = _opposing_terms(candidates, attribute_id, state, context,
                               conditional=overlap is not None)
    return _confirm_packages(packages, state, overlap, defer=defer)


def _grant_guidance(requested_conditions):
    if requested_conditions == []:
        _print_line("Does this offer cover the use you need? Check its purpose, duration and other terms. "
                    "Reject only if you find the recorded offer insufficient. This does not establish "
                    "a prohibition or confirm applicability. Leave uncertain offers open.")
    elif requested_conditions:
        _print_line("You want permission under these conditions: "
                    + json.dumps(requested_conditions, ensure_ascii=False))
        _print_line("Compare the recorded permission with your limits. Different wording alone does not "
                    "establish a conflict. Reject only if the offer falls short of your needs or grants "
                    "more than you accept. Leave uncertain offers open.")


def _show_term(number, package):
    edition = package["edition"] or "unspecified"
    _print_line(f"  {number}. {package['example']} (edition {edition}) — {package['claim']['id']}@"
                f"{package['claim']['revision']}")
    _print_line("     Canonical ID: " + package["candidate_id"])
    if package["identifiers"]:
        _print_line("     Identifiers: " + ", ".join(package["identifiers"]))
    if package["statement"]:
        _print_line("     Finding: " + package["statement"])
    shared = _dual_role_terms(package["conditions"], package["limitations"])
    for limit in package["limitations"]:
        if limit not in shared:
            _print_line("     Limitation: " + _display_limit(limit))
    for key, value in sorted(package["context"].items()):
        _print_line(f"     {key.replace('_', ' ')}: {value}")
    for condition in package["conditions"]:
        role = "Condition and limitation: " if condition in shared else ""
        _print_line("     • " + role + condition)
    if package["provenance"]:
        _print_line("     Source: " + package["provenance"])


def _grant_rejection(package, requested_conditions):
    return {key: package[key] for key in ("claim", "conditions", "context")} | {
        "reject_grant": True, "requested_conditions": list(requested_conditions)}


def _confirm_packages(packages, state, overlap, *, requested_conditions=None, guided=False, defer=None,
                      grouped=False):
    if not packages:
        return None
    if defer is not None:
        _print_line("Type 'defer terms' here to leave this and later automatic checks open.")
    if requested_conditions is not None:
        _grant_guidance(requested_conditions)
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
    direct = False
    if len(packages) > 5:
        query = _read_line(f"{len(packages)} possible terms. Filter by canonical ID, edition, license name or identifier, "
                           "type 'review ID ...' for specific canonical IDs, or leave blank to skip confirmation:"
                           ).strip().casefold()
        if not query:
            return None
        if defer is not None and query == "defer terms":
            return defer()
        if query.startswith("review "):
            ids = query.split()[1:]
            groups = {}
            for package in packages:
                groups.setdefault(package["candidate_id"].casefold(), []).append(package)
            if len(set(ids)) != len(ids) or any(key not in groups for key in ids):
                _print_line("Use distinct canonical IDs with terms for this question. No decision recorded.")
                return None
            packages = [p for key in ids for p in groups[key]]
            direct = len(packages) == len(ids)
        else:
            exact = [p for p in packages if query == p["candidate_id"].casefold()]
            packages = exact or [
                p for p in packages if any(query in label.casefold() for label in
                                           (p["example"], p["edition"] or "", *p["identifiers"]))]
        if not packages:
            _print_line("No matching term. No applicability confirmed.")
            return None
    if not direct:
        for number, package in enumerate(packages, 1):
            _show_term(number, package)
    # The guided menu has already selected this topic. Still ask for an
    # explicit decision on the exact term after displaying its evidence.
    reply = (",".join(str(n) for n in range(1, len(packages) + 1)) if direct else
             "1" if guided and len(packages) == 1 else
             _read_line("Exact term number(s) separated by commas, or 0 if unconfirmed:"))
    if defer is not None and reply.strip().casefold() == "defer terms":
        return defer()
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
        if direct or len(packages) > 1:
            _show_term(number, package)
        if requested_conditions is not None:
            reply = _read_line("Type 'reject grant' to rule out this exact permission for your requirement "
                               "without confirming applicability. Press Enter to keep it open:")
            decision = reply.strip().casefold()
            if decision not in {"", "reject grant"}:
                require(not grouped and len(numbers) == 1,
                        "Type 'reject grant' or press Enter. No decisions recorded for this review.")
                _print_line("Unrecognized response. The grant remains open.")
                continue
            if decision:
                confirmed.append(_grant_rejection(package, requested_conditions))
            continue
        if overlap:
            term = {"permit": "permission", "require": "duty", "prohibit": "prohibition",
                    "explicit_absence": "lack of an express provision"}[state]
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
    linked = set()
    for key in sorted(versions):
        if versions[key] == "equivalent_findings":
            continue
        covered = [pair[side] for side in ("left", "right")
                   if any(t["topic"] == key for t in pair[side].get("version_elections", ()))]
        if not covered:
            continue
        who = "Both editions" if len(covered) == 2 else covered[0].get("compared_as") or covered[0]["name"]
        question = _VERSION_QUESTIONS.get(key, "Which notice applies?")
        linked.add(key)
        questions.setdefault(question, []).append(f"{who} [--attribute {key}]")
    if not questions:
        return []
    lines = []
    exact = [label for side in ("left", "right") if (label := _exact_version_label(pair[side]))]
    if exact:
        lines.append("This comparison keeps " + " and ".join(exact) + " fixed.")
    lines.append("Check the governing notice before switching versions. "
                 "Selecting an edition here does not authorize a switch.")
    if "unnumbered-version-choice" in linked and linked.intersection(_LATER_VERSION_QUESTIONS):
        lines.append("Distinguish a notice that expressly allows later versions from one that "
                     "names no version. A missing notice answers neither question.")
    if "insufficient_evidence" in versions.values():
        lines.append("Each link covers only the named editions. Unpaired terms remain unresolved.")
    for question, links in questions.items():
        lines.append(f"  {question} " + " · ".join(links))
    return lines


def _version_comparison_label(pair, side, key, versions):
    if versions.get(key) != "insufficient_evidence":
        return _COMPARISON_LABELS.get(versions.get(key), "notice-dependent version choice")
    other = pair["right" if side == "left" else "left"]
    question = _LATER_VERSION_QUESTIONS.get(key)
    related = sorted({t["topic"] for t in other.get("version_elections", ())
                      if question and t.get("topic") != key
                      and _LATER_VERSION_QUESTIONS.get(t.get("topic")) == question
                      and versions.get(t["topic"]) == "insufficient_evidence"})
    if related:
        links = ", ".join("--attribute " + topic for topic in related)
        return (f"the other edition addresses this question under {links}. "
                "The findings are unpaired and their legal effects remain unresolved")
    return "no paired finding for this topic. This does not establish textual silence"


def _context_label(term):
    if term.get("predicate") != "explicit-absence":
        return term["modality"]
    if term.get("topic") == "network-interaction-without-copy-transfer-falls-outside-conveying-definition":
        return "scope of conveyance"
    return "no express provision in scope"


def _version_scope_lines(row):
    lines = []
    if row.get("version_elections"):
        identifier = _exact_version_label(row)
        lines.append(f"Version choice for {row['name']} under the stated notice only")
        if identifier:
            lines.append(f"  You selected {identifier}. This comparison keeps that exact version. "
                         "An option requiring a different notice does not override this selection.")
        lines.append("  Check the actual notice and terms. Do not assume that selecting one "
                     "edition automatically authorizes a switch.")
    return lines


def _inspection_lines(row, *, terms=True):
    lines = _version_scope_lines(row)
    for option in [*row.get("version_elections", ()), *(row.get("context_terms", ()) if terms else ())]:
        ref = option["claim"]
        if option in row.get("context_terms", ()):
            label = _context_label(option)
            if label == "prohibited" and option["topic"].startswith("preserve-"):
                # A topic may name the safeguard, rather than the prohibited act.
                label = "restriction applies to the conduct described below"
            if option["topic"] == "physical-object-code-source-option" and label == "required":
                label = "required only if you choose this delivery option"
            lines.append(f"{row['name']} · {option['topic'].replace('-', ' ')} [{label}]")
        lines.append("  " + option["statement"])
        lines.extend("  Condition: " + value for value in option["conditions"])
        lines.extend("  Limit: " + _display_limit(value) for value in option["limitations"])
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


def _comparison_notice_lines(pair, side):
    if (side == "right" and pair["same_edition"]
            and pair["left"].get("choice_notice") == pair["right"].get("choice_notice")):
        return []
    return _choice_notice_lines(pair[side])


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


def _tie_wording_lines(contrast):
    groups = contrast.get("wording_groups", ())
    notes = []
    outside = contrast.get("uncompared_leader_ids", ())
    if outside:
        notes.append(f"This comparison leaves {len(outside)} tied "
                     f"{'edition' if len(outside) == 1 else 'editions'} unassessed on this scope. "
                     "They remain tied. See uncompared_leader_ids in JSON.")
    if contrast.get("comparison") == "different_source_predicates":
        notes.append("Check whether the permission and restriction cover the same activity. "
                     "Neither finding alone resolves your use.")
    if len(groups) <= 2:
        return notes
    left, right = (item["id"] for item in contrast["examples"])
    others = [g for g in groups if g["representative"] not in (left, right)]
    count = sum(g["edition_count"] for g in others)
    return notes + [
        f"These examples show 2 of {len(groups)} combinations of recorded labels, subjects and conditions. "
        f"Other combinations cover {count} more {'edition' if count == 1 else 'editions'}. "
        "Matching wording does not establish equivalent rights.",
        f"Inspect another example in Choose with 'compare {left} {others[0]['representative']} "
        f"{contrast['attribute_id']}'.",
    ]


def _leading_answer_lines(lead, answers):
    """Explain the evaluated findings, without implying that alternatives failed."""
    lines = []
    terms = {}
    limits = {}
    for answer in sorted(answers, key=lambda a: a["strength"] != "mandatory"):
        key = answer["attribute_id"]
        evaluation = lead["evaluations"][key]
        outcome = evaluation["outcome"]
        if outcome == "skipped":
            continue
        title = _COMPARISON_TOPICS.get(key, key.replace("_", " ").capitalize())
        lines.append(f"  {title} [{key} · {answer['strength']} {answer['state']} · {outcome}]")
        if answer["context"]:
            lines.append("    Scope: " + json.dumps(answer["context"], ensure_ascii=False, sort_keys=True))
        findings = [fact for fact in evaluation["evidence"]
                    if outcome in {"unknown", "inapplicable"} or fact["evaluation_outcome"] != "inapplicable"]
        # An unresolved aggregate can have no individually unresolved facts.
        # Keep each sibling's conditions and limits attached to its own claim.
        if not findings:
            lines.append("    " + evaluation["reason"])
            continue
        explain = outcome == "unknown" or evaluation.get("possible_conflict")
        if len(findings) > 1:
            if explain:
                lines.append("    " + evaluation["reason"])
            for fact in findings:
                _append_evaluated_evidence(lines, fact, "Finding")
            continue
        fact, = findings
        claim = fact.get("claim")
        reference = f" [{claim['id']}@{claim['revision']}]" if claim else ""
        if explain and fact.get("statement"):
            lines.append("    " + evaluation["reason"])
        lines.append("    " + (fact.get("statement") or evaluation["reason"]) + reference)
        for condition in fact.get("conditions", ()):
            terms.setdefault(condition, []).append(key)
        for limit in fact.get("limitations", ()):
            limits.setdefault(limit, []).append(key)
    if terms:
        lines.append("Check these conditions against your project. A wording match does not verify compliance.")
        for term, keys in terms.items():
            lines.append("  " + ", ".join(dict.fromkeys(keys)) + " — " + term)
    if limits:
        lines.append("Limits of the supporting evidence")
        for limit, keys in limits.items():
            lines.append("  " + ", ".join(dict.fromkeys(keys)) + " — " + _display_limit(limit))
    return lines


_RANKING_LABELS = {"tier": "different levels of support for your answers",
                   "mandatory_evidence_gap": "evidence for every mandatory requirement, subject to conditions",
                   "preference_matches": "more supported preferences",
                   "preference_conflicts": "fewer conflicts with preferences",
                   "mandatory_matches": "more supported mandatory requirements",
                   "mandatory_gap_count": "fewer mandatory requirements missing relevant evidence",
                   "unknown_count": "fewer unknown or out-of-scope answers",
                   "possible_conflicts": "fewer potential conflicts with mandatory requirements"}


def _format_selection(result, *, detailed=False):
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
        noun = "active candidate has" if without_facts == 1 else "active candidates have"
        lines.append(f"Evidence limit: {without_facts} {noun} no decision-supporting facts. "
                     "The evidence cannot rule out every alternative, so a unique recommendation is unavailable.")
        gaps = result.get("decision_gap_candidates", ())
        policy = " --policy PATH" if qualification == "selected-sces" else ""
        for item in gaps[:3]:
            lines.append(f"  {item['name']} — inspect with license-index choose{policy} --profile {item['id']}")
            show_notice(item)
        if len(gaps) > 3:
            lines.append(f"  {len(gaps) - 3} more. See decision_gap_candidates in the JSON result.")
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
                    lines.append("  Limit: " + _display_limit(limitation))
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
        for key, count in sorted(result.get("mandatory_grant_gaps", {}).items()):
            noun = "edition" if count == 1 else "editions"
            lines.append(f"{key} — {count} remaining {noun} with unresolved permission. "
                         "Only conditional restrictions were found for this request. "
                         "Check for a grant covering your use.")
        for key, count in sorted(result.get("mandatory_restriction_gaps", {}).items()):
            noun = "edition" if count == 1 else "editions"
            lines.append(f"{key} — {count} remaining {noun} with unresolved prohibition. "
                         "Only permissions were found. Check their scope and any applicable restrictions.")
        for key, count in sorted(result.get("mandatory_duty_gaps", {}).items()):
            noun = "edition" if count == 1 else "editions"
            lines.append(f"{key} — {count} remaining {noun} with no finding establishing the required duty. "
                         "Check whether the recorded omission applies.")
        if review := result.get("all_conditional_leaders"):
            group = "the leading edition" if leaders == 1 else f"all {leaders} leading editions"
            lines.append(f"No answer has a confirmed match. Every stated choice is conditional for {group}. "
                         "Check the scope and conditions for " + ", ".join(review["attribute_ids"]) + ".")
        elif leaders and result.get("best_supported"):
            first = result["best_supported"][0]
            if not first["mandatory_matches"] and not first["preference_matches"]:
                lines.append("No answer has a confirmed match in the leading group. "
                             "Check the scope and conditions before relying on these editions.")
        if result.get("conditional_review_counts"):
            grouped = {}
            for topic, counts in sorted(result.get("conditional_review_counts", {}).items()):
                reasons = [f"{key} unspecified for {n}" for key, n in sorted(counts["missing_scope"].items())]
                if counts["conditional_terms"]:
                    reasons.append(f"conditional terms for {counts['conditional_terms']}")
                if counts["possible_conflicts"]:
                    reasons.append(f"possible conflicts for {counts['possible_conflicts']}")
                if reasons:
                    grouped.setdefault(", ".join(reasons), []).append(topic)
            if grouped:
                lines.append("Leading editions to check per topic (counts can overlap)")
                for reasons, topics in grouped.items():
                    lines.append(f"  {', '.join(topics)} — {reasons}")
        if leaders > 1:
            lines.append(f"{leaders} candidates share the highest evidence rank. "
                         "Display order within that group is not a preference.")
        for position, item in enumerate(result.get("best_supported", ())[:3]):
            if leaders:
                label = "Lower-ranked alternative — " if position >= leaders else ""
                counts = Counter(row["outcome"] for row in item["evaluations"].values())
                lines.append(
                    f"{label}{item['name']} (edition {item['edition']}, {item['id']}) — "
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
        # A demonstrated leader gets a scoped account below, followed by
        # the actual differences with alternatives. Avoid three full profiles.
        examples = () if result.get("leading_match") else result.get("best_supported", ())[:3]
        if (leaders == 1 and len(examples) > 1 and result.get("answers") and not detailed
                and examples[0]["tier"] == "unresolved" and result.get("ranking_comparisons")):
            first = examples[0]
            lines.append(f"Unresolved leader for inspection only — {first['name']} [{first['id']}]")
            lines.extend(_leading_answer_lines(first, result["answers"]))
            lines.append("Use --assess CANONICAL_ID or --json with the same answers and scope "
                         "for full evaluations of the alternatives.")
            examples = ()
        if leaders > 1 and examples and result.get("answers") and not detailed:
            lines.append("These counts do not establish that the terms fit your use. "
                         "Review conditions and evidence with --assess CANONICAL_ID or --json "
                         "using the same answers and scope.")
            examples = ()
        for item in examples:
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
    review = result.get("conditional_requirement_comparison")
    if review:
        left, right = review["examples"]
        lines.append(f"All {result['top_evidence_tie_count']} tied editions need a conditions check "
                     f"on your requirement: {review['question']}")
        labels = ", ".join(f"{n} {state}" for state, n in review["state_counts"].items())
        lines.append(f"Recorded findings for {review['compared_count']} in one scope ({labels}). "
                     "These labels alone cannot settle your requirement.")
        if review["comparison"] == "different_source_predicates":
            for item in (left, right):
                lines.append(f"  {item['name']} — conditional {item['source_predicate']}")
        if review["required_context"]:
            lines.append("Scope to check: " + json.dumps(review["required_context"], sort_keys=True))
        lines.append(f"Inspect {left['name']} and {right['name']} with 'compare requirement'.")
        lines.extend(_tie_wording_lines(review))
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
            subject = " " + example["source_predicate"] if example.get("source_predicate") else ""
            verdict = f" · assessment for your answer — {example['answer_outcome']}" if "answer_outcome" in example else ""
            lines.append(f"  {example['name']} [{example['id']}] — {example['state']}{subject}{verdict}")
            show_notice(example)
            for condition in example["conditions"]:
                lines.append("    Condition: " + condition)
        lines.append("These differences need review. They do not break the tie or establish applicability.")
        lines.extend(_tie_wording_lines(contrast))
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
        lines.extend(_leading_answer_lines(lead, result["answers"]))
        if qualification != "synthetic":
            lines.append(f"Inspect all recorded terms: license-index choose --policy PATH --profile {lead['id']}")
        lines.extend(_text_option_lines(lead))
    if result.get("first_conflict_check"):
        check = result["first_conflict_check"]
        term = check["terms"][0]
        ref = term["claim"]
        lines.append(f"Check {term['example']} [{term['candidate_id']}] against {check['attribute_id']}. "
                     "Confirming this term would exclude that edition. During Choose, type "
                     f"'check conflict for {term['candidate_id']} on {check['attribute_id']} "
                     f"claim {ref['id']}@{ref['revision']}'.")
    if result.get("first_grant_check"):
        offer = result["first_grant_check"]
        term = offer["terms"][0]
        lines.append(f"Does the grant in {term['example']} [{term['candidate_id']}] cover your "
                     f"{offer['attribute_id']} requirement? During Choose, type "
                     f"'check grant for {term['candidate_id']} on {offer['attribute_id']} "
                     f"claim {term['claim']['id']}@{term['claim']['revision']}'.")
    if pair := result.get("unresolved_grant_pair"):
        first, second = pair["candidate_ids"]
        key = pair["attribute_ids"][0]
        lines.append(f"Both leading editions have evidence gaps. Compare the grants for {key} with "
                     f"'check grant between {first} {second} on {key}'. "
                     "Reject only a grant that fails your requirement. Leaving it open confirms nothing.")
    if result.get("grant_period_examples"):
        lines.append("Time wording in leading grants. Check what each period governs before deciding. "
                     "It may concern a separate duty.")
        for example in result["grant_period_examples"]:
            term = example["term"]
            ref = term["claim"]
            lines.append(f"  {term['example']} mentions “{example['wording']}” in its {example['field']}. "
                         f"Inspect with 'check grant for {term['candidate_id']} on {example['attribute_id']} "
                         f"claim {ref['id']}@{ref['revision']}'.")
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
        partial = [(r["attribute"], len(r["single_partial_gap_ids"]))
                   for r in result["open_findings"] if r.get("single_partial_gap_ids")]
        if partial:
            lines.append("One mandatory evidence gap with a partial answer: "
                         + ", ".join(f"{key} ({count})" for key, count in partial) + ".")
            lines.append("Other requirements may still have conditions or possible conflicts. "
                         "See open_findings in --json for single_partial_gap_ids, then use --assess ID.")
        if any("conditional" in row["reasons"] for row in result["open_findings"][:3]):
            lines.append("Check the terms as well as the scope. Matching an activity alone may leave conditions open.")
            lines.append("Type 'consider leaders terms' to find alternatives covering every open answer.")
        lines.append("Use 'consider remaining terms' to search all remaining editions for changes "
                     "that retain your stated conditions. Check which confirmations would be cleared.")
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
        basis = _RANKING_LABELS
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
                    if (assessment.get("grant_evidence_gap") or assessment.get("restriction_evidence_gap")
                            or assessment.get("duty_evidence_gap")):
                        caution += " " + assessment["reason"]
                    lines.append(f"      {labels[identifier]}: {assessment['outcome']}.{caution}"
                                 + (f" Evidence: {refs}" if refs else ""))
                    outside = row.get(side + "_outside_scope_claims")
                    if outside:
                        lines.append("        Outside this scope: " + ", ".join(
                            f"{c['id']}@{c['revision']}" for c in outside))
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
    "source_availability": "When you ship binaries, must you make source available to recipients?",
    "source_disclosure": "When you ship binaries, must you make source available to recipients?",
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
    if (pair["same_edition"] and pair["left"]["compared_as"] != pair["right"]["compared_as"]
            and all(pair[side]["compared_as"] in pair[side]["identifiers"] for side in ("left", "right"))):
        pair["identifier_notice"] = (
            "Distinct identifiers share this edition. Their version or exception choices "
            "may differ. Check the identifier actually offered by the project.")
    return pair


def _identifier_lines(pair):
    if not pair.get("identifier_notice"):
        return []
    lines = [pair["identifier_notice"]]
    for side in ("left", "right"):
        view = pair[side]
        lines.append(f"  {view['compared_as']} — {view.get('registry_name', view['name'])}")
    return lines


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
    "textual_treatment": "compare wording and scope — legal difference not established",
    "unresolved": "effect unresolved",
    "insufficient_evidence": "insufficient evidence",
}


_LATER_VERSION_QUESTIONS = {
    "choose-gplv2-or-fsf-published-later-version": "Does the notice allow later versions?",
    "stated-later-edition-election": "Does the notice allow later versions?",
    "elect-agplv3-or-a-later-fsf-published-agpl-version": "Does the notice allow later versions?",
    "stated-later-library-edition-election": "Does the library notice allow later versions?",
}
_VERSION_QUESTIONS = {
    **_LATER_VERSION_QUESTIONS,
    "proxy-version-acceptance": "Has a designated proxy publicly accepted a specific future version?",
    "unnumbered-version-choice": "What if the notice gives no version number?",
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
    "physical-object-code-source-option": "How can you supply source alongside a physical product?",
    "written-source-offer": "Who can request source and how long must you honor a written offer?",
    "forward-source-offer": "When can you pass along a source offer you received?",
    "source-format": "How must recipients be able to open and copy the source?",
    "installation-information": "When must you help recipients install a modified version?",
    "acceptance-and-sublicensing": "Which actions signal acceptance and who licenses downstream recipients?",
    "running-and-contractors": "Can you run the software privately or give a copy to a contractor?",
    "whole-work-and-aggregation": "When do the terms cover the whole product or leave separate works outside?",
    "incorporation-permission-request": "When does GPLv2 section 10 direct you to request permission?",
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


def _related_context_lines(pair, side, key, *, file_links=None):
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
                if file_links is not None and key == "reciprocity_file":
                    file_links[lines[-1]] = f"    Check --attribute {topic} [{source['id']}@{source['revision']}]."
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


_SILENCE_TOPICS = {
    "patent_grant": "a grant of patent rights",
    "mark_changes": "marking changed files",
    "promotional_name_use": "using names in promotions",
    "trademark_use": "use of trademarks",
    "source_disclosure": "providing source code",
    "network_source_offer": "offering source code to network users",
    "reciprocity_work": "licensing the combined work under the same terms",
    "reciprocity_file": "licensing modified files under the same terms",
    "termination_for_breach": "termination for breach",
    "commercial_revenue_threshold": "a commercial revenue threshold",
    "provide_coverage_statement": "providing a coverage statement",
    "reinstatement_after_cure": "reinstatement after correcting a breach",
    "governing_law": "the choice of governing law",
    "special_exception": "a special exception",
}


def _overview_wording(key, state, statement):
    """Translate a recorded topic, retaining the exact edition and scope."""
    suffix = f" states no express provision resolving {key}."
    if state == "not_addressed" and key in _SILENCE_TOPICS and statement.endswith(suffix):
        scope = statement[:-len(suffix)]
        if scope.strip():
            return f"{scope} does not expressly address {_SILENCE_TOPICS[key]}."
    return statement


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
_DISTRIBUTION_HEADINGS = {
    "reuse-and-sale": "What may you do with a copy?",
    "notice-content": "When shipping copies",
    "derivative-boundary": "When linking or modifying",
    "secondary-and-later-versions": "Choosing downstream terms",
    "patent-acts": "Patent coverage",
    "patent-litigation-termination": "Before filing a patent claim",
}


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
        return " ".join(f"{_CONTEXT_QUESTIONS.get(k, k.replace('-', ' ').capitalize())} [--attribute {k}]"
                        for k in keys)
    if len(keys) <= 6:
        return "use --attribute with one of " + ", ".join(keys) + "."
    groups = (
        ("Resolve disputes", ("legal-impediments", "litigation-forum", "license-document")),
        ("Reuse and support", ("reuse-and-sale", "secondary-and-later-versions", "promotional-names",
                               "brand-rights", "support-responsibility", "voluntary-support")),
        ("Use a library", ("combined-work-terms", "library-relinking", "library-header-material",
                           "library-input-dependency", "side-by-side-libraries", "library-version-choice")),
        ("Deliver source", ("written-source-offer", "forward-source-offer", "physical-object-code-source-option",
                            "source-contents",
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


def _copyright_reservations(pair, side, term):
    """Surface separately assessed grant limits without merging distinct scopes."""
    rows = [r for r in pair["rows"] if r.get("attribute_id") == "copyright_grant"]
    if len(rows) != 1 or rows[0].get("classification") in {"edition_label_only", "equivalent_findings"}:
        return []
    facts = rows[0][side]["facts"]
    if len(facts) != 1:
        return []
    fact = facts[0]
    if (fact.get("qualification") != "selected-sces" or not fact.get("claim")
            or fact.get("state") not in {"permit", "conditional"}
            or (fact.get("projection") or {}).get("source_predicate") != "permission"):
        return []
    scope = fact.get("scope", {})
    source = term.get("scope", {})
    if (not scope.get("edition") or not scope.get("revision")
            or any(scope.get(k) != source.get(k) for k in
                   ("edition", "revision", "authority", "provenance", "representation"))):
        return []
    other = rows[0]["right" if side == "left" else "left"]["facts"]
    # Only highlight conditions explicitly recorded as limitations too.
    # Leave shared terms and ambiguous combinations in the detailed view.
    already = set(term["conditions"]) | set(term.get("limitations", ())) | {term["statement"]}
    shared = {x for peer in other for x in peer["conditions"] if x in peer["limitations"]}
    highlighted = [x for x in fact["conditions"]
                   if x in fact["limitations"] and x not in already and x not in shared]
    if not highlighted:
        return []
    ref = fact["claim"]
    return [f"    Copyright scope [--attribute copyright_grant] [{ref['id']}@{ref['revision']}] — "
            + " ".join(highlighted)]


def _notice_context(pair):
    """Connect a differing name condition to matching notice instructions."""
    notices = []
    predicates = {}
    for side in ("left", "right"):
        terms = pair[side]["context_terms"]
        notice, = [t for t in terms if t["topic"] == "notice-content"]
        names = [t for t in terms if t["topic"] == "promotional-names"]
        if notice["predicate"] != "notice-obligation" or len(names) != 1:
            return []
        name = names[0]
        scope = {k: v for k, v in notice["scope"].items() if k != "activity"}
        if not scope.get("edition") or scope != {k: v for k, v in name["scope"].items() if k != "activity"}:
            return []
        predicates[name["predicate"]] = pair[side].get("compared_as") or pair[side]["name"]
        notices.append(notice)
    if set(predicates) != {"condition", "explicit-absence"}:
        return []
    refs = ", ".join(f"{t['claim']['id']}@{t['claim']['revision']}" for t in notices)
    term = notices[0]  # _matching_descriptions checked both instructions and their limits.
    return [f"Shipping {predicates['condition']}? Check its full condition list, including the "
            f"terms on names in promotions, before copying a notice from {predicates['explicit-absence']}.",
            f"  {term['statement']} ({' '.join(term['conditions'])}) [{refs}]",
            "  " + " ".join(term["limitations"])]


def _reuse_boundaries(pair):
    """Keep textual gaps material to shipping separate from legal conclusions."""
    if pair.get("knowledge_qualification") != "selected-sces" or pair.get("same_edition"):
        return []
    topics = {"source_disclosure": "source delivery with binaries",
              "reciprocity_file": "same-license terms for changed files",
              "reciprocity_work": "same-license terms for combined works",
              "patent_grant": "a patent grant"}
    lines = []
    for side in ("left", "right"):
        profile = pair[side]
        missing, references, partial, qualifications = [], [], [], []
        for key, label in topics.items():
            rows = [r for r in pair["rows"] if r.get("attribute_id") == key]
            if len(rows) != 1 or rows[0]["classification"] != "unresolved":
                continue
            facts = rows[0][side]["facts"]
            if len(facts) != 1:
                continue
            fact = facts[0]
            scope = fact.get("scope", {})
            if (fact.get("qualification") != "selected-sces" or not fact.get("claim")
                    or not fact.get("sources") or not scope.get("edition")
                    or scope["edition"] != profile.get("edition") or scope.get("licensing-attribute") != key
                    or fact.get("state") not in {"not_addressed", "explicit_absence"}):
                continue
            ref = f"{fact['claim']['id']}@{fact['claim']['revision']}"
            predicate = (fact.get("projection") or {}).get("source_predicate")
            if predicate == "explicit-absence":
                missing.append(label)
                references.append(ref)
            elif predicate == "partial-coverage" and fact.get("statement"):
                partial.append(f"{fact['statement']} [{ref}]")
                for condition in fact.get("conditions", ()):
                    if condition not in qualifications:
                        qualifications.append(condition)
        name = profile.get("compared_as") or profile["name"]
        if missing:
            lines.append(f"  {name} — No express provision identified for " + ", ".join(missing)
                         + f". [{', '.join(references)}]")
        if partial:
            lines.append(f"  {name} — Limited findings. " + " ".join(partial + qualifications))
    if not lines:
        return []
    return ["Before shipping, check the exact notices governing your code.", *lines,
            "These observations do not settle implied rights or other duties. See --detailed for scope and exceptions."]


def _deadline_overview(pair, topics, classifications):
    """Show both time-sensitive decisions together when their full evidence fits."""
    keys = ["written-source-offer", "noncompliance-reinstatement"]
    if (_activity_order(topics, classifications)[0] != keys
            or any(len([t for t in pair[side]["context_terms"] if t["topic"] == key]) != 1
                   for side in ("left", "right") for key in keys)
            or any(_matching_descriptions(pair, key) for key in keys)):
        return []
    return _activity_summary(pair, keys, {k: classifications[k] for k in keys},
                             compact_labels=True, navigation=False)


def _activity_summary(pair, topics, classifications, *, index_only=False, overview_words=None,
                      followups=(), compact_labels=False, navigation=True, include_boundaries=False,
                      decision_order=(), closing=None):
    """Prioritize actionable paired evidence and point to narrower findings."""
    expanded, deferred = _activity_order(topics, classifications)
    if compact_labels and tuple(expanded) == _LEADING_ACTIVITIES:
        # Explain the patent grant before the event that can end it.
        expanded = ["notice-content", "patent-acts", "patent-litigation-termination"]
        boundary = "derivative-boundary"
        downstream = "secondary-and-later-versions"
        if (include_boundaries and boundary in deferred and not _matching_descriptions(pair, boundary)
                and all(sum(t["topic"] == boundary for t in pair[s]["context_terms"]) == 1
                        for s in ("left", "right"))):
            expanded.insert(1, boundary)
            deferred.remove(boundary)
            if downstream in deferred and not _matching_descriptions(pair, downstream):
                expanded.insert(2, downstream)
                deferred.remove(downstream)
            elif (classifications.get(downstream) == "insufficient_evidence"
                  and "reuse-and-sale" in deferred and not _matching_descriptions(pair, "reuse-and-sale")
                  and all(sum(t["topic"] == "reuse-and-sale" for t in pair[s]["context_terms"]) == 1
                          for s in ("left", "right"))):
                # A one-sided secondary-license finding cannot answer whether
                # both copyright grants address sublicensing.
                expanded.insert(0, "reuse-and-sale")
                deferred.remove("reuse-and-sale")
            elif (classifications.get(downstream) == "insufficient_evidence"
                  and sum(t["topic"] == downstream for s in ("left", "right")
                          for t in pair[s]["context_terms"]) == 1):
                expanded.insert(2, downstream)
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
            # Spend remaining space on whole evidence pairs in priority order.
            # A longer item stays linked even when a shorter one fits.
            remaining = overview_words - sum(len(line.split()) for line in (*followups, *example))
            for _, _, topic, extra in examples:
                if topic == key:
                    continue
                words = sum(len(line.split()) for line in extra)
                if words <= remaining:
                    notes.extend(["", *extra])
                    expanded.remove(topic)
                    remaining -= words
        index_only = True
    if index_only:
        if (expanded and overview_words is not None and overview_words <= 0
                and all(key.startswith("library-") for key in expanded)):
            notes.append("Inspect paired findings: " + " · ".join(f"[--attribute {k}]" for k in expanded))
            expanded = []
        notes.extend(f"{_CONTEXT_QUESTIONS[key]} [--attribute {key}]" for key in expanded)
        expanded = []
    # A linking exception or a source offer alone doesn't tell the reader
    # which work is covered. Keep the complete boundary and its exceptions.
    whole = "whole-work-and-aggregation"
    if (include_boundaries and compact_labels and not reuse and whole in topics
            and expanded in (["written-source-offer", "noncompliance-reinstatement"],
                             ["combined-work-terms", "library-relinking"])):
        counts = sorted(sum(t["topic"] == whole for t in pair[s]["context_terms"])
                        for s in ("left", "right"))
        if ((counts == [1, 1] and classifications.get(whole) == "textual_treatment"
             and not _matching_descriptions(pair, whole))
                or (counts == [0, 1] and classifications.get(whole) == "insufficient_evidence")):
            expanded.insert(0, whole)
            if whole in deferred:
                deferred.remove(whole)
    if decision_order:
        expanded = list(decision_order)
        deferred = []
    # Group repeated qualifications by their exact edition and topic coverage.
    repeated_limits = {}
    distribution = (include_boundaries and "derivative-boundary" in expanded
                    and set(_LEADING_ACTIVITIES) <= set(expanded))
    if distribution:
        for key in expanded:
            for side in ("left", "right"):
                for term in pair[side]["context_terms"]:
                    if term["topic"] == key:
                        for limit in term.get("limitations", ()):
                            repeated_limits.setdefault(limit, []).append((side, key))
        repeated_limits = {text: locations for text, locations in repeated_limits.items()
                           if len(locations) >= 3 and len(text.split()) >= 10}
    markers = {text: f"[{n}]" for n, text in enumerate(repeated_limits, 1)} if decision_order else {}
    side_limits = {}
    shared_conditions = {}
    for side in ("left", "right"):
        terms = [term for term in pair[side].get("context_terms", ()) if term["topic"] in expanded]
        limits = [set(term.get("limitations", ())) for term in terms]
        side_limits[side] = set.intersection(*limits).difference(repeated_limits) if limits else set()
        # Move only an identical, complete condition list. Individual clauses
        # can depend on one another, so a partial intersection is unsafe.
        if len(expanded) > 1 and {t["topic"] for t in terms} == set(expanded):
            conditions = {tuple(t["conditions"]) for t in terms}
            if len(conditions) == 1:
                text = " ".join(next(iter(conditions)))
                if len(text.split()) >= 10:
                    shared_conditions[side] = text
    common = side_limits["left"] & side_limits["right"]
    repeated = {"left": [], "right": []}
    shared = []
    omission = False
    for side, text in shared_conditions.items():
        name = ((reuse or compact_labels) and pair[side].get("compared_as")) or pair[side]["name"]
        notes.append(f"{name} conditions for all {len(expanded)} topics below: {text}")
    for topic in expanded:
        compact = reuse and topic in {"notice-content", "default-warranty", "damages-coverage"}
        heading = (_DISTRIBUTION_HEADINGS.get(topic) if distribution else None) or _CONTEXT_QUESTIONS[topic]
        if decision_order:
            notes.append("")
        linked = compact or (compact_labels and (not decision_order or topic in {
            "library-header-material", "library-input-dependency", "side-by-side-libraries"}))
        notes.append(heading + (f" [--attribute {topic}]" if linked else ""))
        if distribution and topic == "organizational-scope" and "patent-litigation-termination" in expanded:
            notes.append("Before an affiliate brings a patent claim, check whether it counts as part of "
                         "the party exercising rights. That can affect whose rights are at risk.")
        for side in ("left", "right"):
            if include_boundaries and not any(t["topic"] == topic for t in pair[side]["context_terms"]):
                name = pair[side].get("compared_as") or pair[side]["name"]
                notes.append(f"  {name} — no assessment for this topic. Its effect remains open.")
                if distribution and topic == "secondary-and-later-versions":
                    notes.append("    This gap concerns the version mechanism. Check the reuse grant "
                                 "and --attribute reciprocity_work separately for downstream terms.")
            for term in pair[side]["context_terms"]:
                if term["topic"] != topic:
                    continue
                ref = term["claim"]
                omission |= term.get("predicate") == "explicit-absence"
                name = ((reuse or compact_labels) and pair[side].get("compared_as")) or pair[side]["name"]
                qualifier = "" if side in shared_conditions else f" ({' '.join(term['conditions'])})"
                if decision_order:
                    qualifier = "" if side in shared_conditions else " Conditions: " + " ".join(term["conditions"])
                notes.append(f"  {name} — {term['statement']}{qualifier} [{ref['id']}@{ref['revision']}]")
                if markers:
                    notes[-1] += "".join(" " + markers[x] for x in term["limitations"] if x in markers)
                if term.get("limitations"):
                    grouped = side_limits[side] if (reuse or decision_order) and len(expanded) > 1 else common
                    if side in shared_conditions:
                        grouped = grouped | {t for t in side_limits[side] if len(t.split()) >= 10}
                    limits = [text for text in term["limitations"]
                              if text not in grouped and text not in repeated_limits]
                    repeated[side].extend(text for text in term["limitations"]
                                          if text in grouped and text not in common and text not in repeated[side])
                    shared.extend(text for text in term["limitations"] if text in common and text not in shared)
                    if limits:
                        notes.append("    " + " ".join(limits))
            if reuse and topic == "reuse-and-sale":
                terms = [t for t in pair[side]["context_terms"] if t["topic"] == topic]
                if len(terms) == 1:
                    notes.extend(_copyright_reservations(pair, side, terms[0]))
    closing_start = len(notes)
    for limit, locations in repeated_limits.items():
        if markers:
            notes.append(f"{markers[limit]} {limit}")
            continue
        labels = []
        for side in ("left", "right"):
            keys = [key for s, key in locations if s == side]
            if keys:
                labels.append((pair[side].get("compared_as") or pair[side]["name"]) + " " + ", ".join(keys))
        notes.append(" / ".join(labels) + " — " + limit)
    for side, limits in repeated.items():
        if limits:
            name = pair[side].get("compared_as") or pair[side]["name"]
            notes.append(f"{name}: " + " ".join(limits))
    if shared:
        notes.append("Both editions: " + " ".join(shared))
    if matching:
        noun = "description matches" if len(matching) == 1 else "descriptions match"
        subjects = ", ".join(topic.replace("-", " ") for topic in matching)
        notes.append(f"{len(matching)} scoped {noun} ({subjects}). This does not establish legal equivalence.")
        if "notice-content" in matching:
            context = _notice_context(pair) if "promotional-names" in expanded else []
            notes.extend(context or ["Use each edition’s own notice conditions."])
            if context:
                caveats = []
                notice_limits = next(t["limitations"] for t in pair["left"]["context_terms"]
                                     if t["topic"] == "notice-content")
                for topic in ("reuse-and-sale", "default-warranty", "damages-coverage"):
                    if topic in matching:
                        terms = [t for s in ("left", "right") for t in pair[s]["context_terms"]
                                 if t["topic"] == topic]
                        refs = ", ".join(f"{t['claim']['id']}@{t['claim']['revision']}" for t in terms)
                        notes.append(f"  Both notices — {terms[0]['statement']} "
                                     + " ".join(terms[0]["conditions"]) + f" [{refs}]")
                        for limit in terms[0]["limitations"]:
                            if limit not in caveats and limit not in notice_limits:
                                caveats.append(limit)
                if caveats:
                    notes.append("  " + " ".join(caveats))
    if reuse and any(k in expanded for k in ("notice-content", "default-warranty", "damages-coverage")):
        notes.append("Check linked topics for exceptions before relying on these terms. Enforceability remains open.")
    if omission:
        notes.append("The wording alone does not resolve the legal effect of an omission.")

    if overview_words is not None or compact_labels:
        if followups:
            notes[:0] = [*followups, ""]
        if closing is not None:
            closing_start += len(followups) + 1 if followups else 0
        # Keep the exhaustive topic index in detailed mode. Label gaps by side.
        def links(keys, *, paired=False):
            if not navigation:
                return ""
            options = [key for key in keys if key in _CONTEXT_QUESTIONS]
            if not options:
                return ""
            priority = ("contribution-terms", "derivative-boundary", "secondary-and-later-versions",
                        "support-responsibility",
                        "written-source-offer", "installation-information", "library-relinking")
            if not paired and classifications.get("library-relinking") == "textual_treatment":
                priority = ("source-contents", *priority)
            options.sort(key=lambda key: priority.index(key) if key in priority else len(priority))
            if distribution:
                return " Try --attribute " + options[0] + "."
            if paired:
                return "".join(f"\n  {_CONTEXT_QUESTIONS[key]} [--attribute {key}]" for key in options[:3])
            return " Try --attribute " + " or ".join(options[:3]) + "."

        if deferred:
            noun = "topic" if len(deferred) == 1 else "topics"
            notes.append(f"{len(deferred)} more paired activity {noun}." + links(deferred, paired=True))
        for side in ("left", "right"):
            present = {term["topic"] for term in pair[side].get("context_terms", ())}
            opposite = "right" if side == "left" else "left"
            counterpart = {term["topic"] for term in pair[opposite].get("context_terms", ())}
            single = sorted(key for key in present - counterpart
                            if classifications.get(key) == "insufficient_evidence")
            if single:
                name = pair[side].get("compared_as") or pair[side]["name"]
                noun = "topic" if len(single) == 1 else "topics"
                more = links([key for key in single if key not in expanded])
                if distribution or (not navigation and classifications.get("library-relinking") == "textual_treatment"):
                    notes.append(f"{name} has {len(single)} activity {noun} without a paired assessment. "
                                 "This includes any shown above." + more)
                else:
                    notes.append(f"Only {name} assessed on {len(single)} activity {noun}." + more)
        if closing is not None:
            closing.extend(notes[closing_start:])
            del notes[closing_start:]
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
        predicate = _context_label(term) if term["predicate"] == "explicit-absence" else term["predicate"]
        lines.append(f"  {predicate.replace('-', ' ').capitalize()} · "
                     f"{scope['activity'].replace('-', ' ')} · {scope['material'].replace('-', ' ')}")
        lines.append(f"  Edition: {scope['edition']} · {scope['authority']} · {scope['revision']}")
    if profile.get("related_context_terms"):
        lines.append("Separate whole-work terms for this edition. Check whether the combination "
                     "is covered before applying them. These terms do not classify a particular link.")
        lines.extend(_inspection_lines({"name": profile["name"],
                                        "context_terms": profile["related_context_terms"]}))
    return lines


def _related_evidence_lines(pair, *, shown=()):
    lines = []
    for item in pair.get("related_evidence", ()):
        if shown and not pair.get("focused_attribute") and not pair.get("focused_context"):
            matches = [s for s in ("left", "right") if item.get("candidate_id")
                       and pair[s].get("candidate_id") == item["candidate_id"]]
            if len(matches) == 1:
                side = matches[0]
                terms = item.get("context_terms", ())
                visible = {r["topic"] for r in pair.get("context_comparisons", ())
                           if r["classification"] != "equivalent_findings"}
                if (any(r["attribute_id"] == item["attribute_id"] and r[side]["facts"] == item["facts"]
                        for r in shown)
                        and all(t["topic"] in visible and t in pair[side].get("context_terms", ()) for t in terms)):
                    lines.append(f"For {item['name']}, see the {item['attribute_id']} finding above. "
                                 "Its own trigger still applies to a combination.")
                    continue
        lines.append(f"Separate evidence for {item['name']} · {item['attribute_id']}. "
                     "Check its own trigger before applying this to a combination.")
        for fact in item["facts"]:
            _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]}, "Evidence")
        lines.extend(_inspection_lines(item))
    return lines


def _inspection_profile(pair, side):
    # Shared documentary terms need one explanation. Keep the exact-version
    # selection visible in either comparison order.
    profile = pair[side]
    if pair["same_edition"] and not _exact_version_label(profile) and _exact_version_label(pair["right"]):
        return pair["right"]
    return profile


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
        lines.extend(_comparison_notice_lines(pair, side))
        if side == "right" and pair["same_edition"]:
            lines.append("Both identifiers resolve to the same edition. Check any notice-specific choices.")
            lines.extend(_identifier_lines(pair))
            break
        lines.extend(_focused_term_lines(_inspection_profile(pair, side)))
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
    if kind == "scope_difference" and {status for _, status in findings} == {"conditional term", "permission"}:
        label = "Assessment scopes differ. These labels alone establish no difference in rights."
    elif findings[0][1] != findings[1][1]:
        label += " · " + ", ".join(f"{name} — {status}" for name, status in findings)
    if (kind == "unresolved" and {status for _, status in findings} == {"unresolved", "requirement"}
            and pair.get("knowledge_qualification") == "selected-sces"
            and all(f.get("statement") and (f.get("claim") or {}).get("id")
                    and f["claim"].get("revision") and f.get("conditions")
                    for side in ("left", "right") for f in row[side]["facts"])):
        # A broad unresolved question can still contain a narrower duty.
        # Never present one edition as the only source of that duty.
        lines = [f"{topic} [--attribute {row['attribute_id']}]"]
        for side, (name, _) in zip(("left", "right"), findings, strict=True):
            fact, = row[side]["facts"]
            ref = fact["claim"]
            lines.append(f"  {name} — {fact['statement']} ({' '.join(fact['conditions'])}) "
                         f"[{ref['id']}@{ref['revision']}]")
        lines.append("The broader question remains unresolved. Check the stated scopes and limits "
                     "before treating this as a difference in duties.")
        if sum(len(line.split()) for line in lines) <= 180:
            return "\n".join(lines)
        label = "effect unresolved · check both findings for narrower duties"
    return f"{topic} [{label}] [--attribute {row['attribute_id']}]"


def _index_repeated_qualifications(lines, *, draft_findings=False):
    """Fold complete renderer entries only, never fragments of multiline evidence."""
    body = "\n".join(lines)
    prefixes = (("    conditions: ", "    limitations: ") if draft_findings
                else ("  Condition: ", "  Limit: "))
    counts = Counter(line for line in lines if line.startswith(prefixes)
                     and line.splitlines() == [line] and len(line.split()) >= 12)
    repeated = sorted(line for line, count in counts.items() if count >= 3)
    if not repeated:
        return body
    keys = {line: f"[Q{n}]" for n, line in enumerate(repeated, 1)}
    # Don't conflate a literal reference in a source or a user answer with
    # a generated marker. In that case retain the expanded report.
    if re.search(r"\[Q[0-9]+\]", body):
        return body
    result = []
    for line in lines:
        if line in keys:
            result.append(line.partition(": ")[0] + ": " + keys[line])
        else:
            result.append(line)
    result.extend(["", "Repeated conditions and limits apply only where marked."])
    result.extend(f"{key} {line.lstrip(' ')}" for line, key in keys.items())
    return "\n".join(result)


def _pair_summary(pair, *, detailed=False):
    body = _comparison_body(pair, detailed=detailed, index_qualifications=True)
    if pair.get("review_options"):
        lines = ["Optional checks in Choose. Reviewing a term alone does not exclude a license."]
        reviews = pair.get("paired_grant_reviews", ())
        if pair.get("paired_grant_review"):
            reviews = [pair["paired_grant_review"]]
        for review in reviews:
            lines.append(f"Check each grant in turn: check grant between {review['left']} "
                         f"{review['right']} on {review['attribute_id']}")
        for side in ("left", "right"):
            identifier = pair[side]["candidate_id"]
            options = [o for o in pair["review_options"] if o["candidate_id"] == identifier]
            if not options:
                continue
            lines.append(pair[side].get("compared_as") or pair[side]["name"])
            for kind, label in (("opposing_term", "Possible conflicts"), ("grant", "Permissions to inspect")):
                keys = [o["attribute_id"] for o in options if o["kind"] == kind]
                if keys:
                    lines.append(f"  {label}: {', '.join(keys)}")
            command = f"  review {identifier}"
            if len(options) == 1:
                command += " " + options[0]["attribute_id"]
                if options[0]["kind"] == "grant":
                    command += " grant"
            lines.append(command)
        body += "\n" + "\n".join(lines)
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
                label = ("Grant you rejected" if ref in item["rejected_grants"] else
                         "Term you marked applicable" if ref in item.get("confirmed_claims", ()) else "Evidence")
                lines.append(f"    {label}: {ref['id']}@{ref['revision']}")
    return "\n".join([*lines, "", body])


def _copyleft_decisions(pair, classes, rows):
    """Show the distribution baseline alongside special hosting or library routes."""
    sides = ("left", "right")
    binary = rows.get("redistribute_binary")
    whole = rows.get("reciprocity_work")
    if (not binary or not whole or any(len(row[s]["facts"]) != 1 for row in (binary, whole) for s in sides)
            or any(row["classification"] not in {"scope_difference", "unresolved", "insufficient_evidence",
                                                 "equivalent_findings"}
                   and not (key == "source_disclosure" and row["classification"] == "textual_treatment")
                   for key, row in rows.items())):
        return []
    terms = {s: {t["topic"]: t for t in pair[s]["context_terms"]} for s in sides}
    if any(len(terms[s]) != len(pair[s]["context_terms"]) for s in sides):
        return []
    library = ("combined-work-terms", "library-relinking", "library-header-material",
               "library-input-dependency", "side-by-side-libraries")
    network = (*_RELATED_CONTEXT["network_source_offer"],
               "gplv3-retained-on-gpl-part-and-agpl-network-rules-apply-to-combination",
               "include-corresponding-source-of-gplv3-work-incorporated-through-section-13")
    delivery = ("whole-work-and-aggregation", "written-source-offer", "installation-information",
                "noncompliance-reinstatement", "source-contents", "patent-acts")

    def contrasted(keys):
        return all(classes.get(k) == "textual_treatment" and all(k in terms[s] for s in sides)
                   and not _matching_descriptions(pair, k) for k in keys)

    def label(side):
        return pair[side].get("compared_as") or pair[side]["name"]

    shown = set()

    def version_check(key, guidance, *, suffix2="", suffix3=""):
        if not contrasted((key,)):
            return
        # Only these revisions support the version-specific reading below.
        items = {terms[s][key].get("scope", {}).get("edition"): terms[s][key] for s in sides}
        refs = []
        for version, suffix in ((2, suffix2), (3, suffix3)):
            item = items.get(f"gnu-gpl-{version}.0", {})
            ref = item.get("claim", {})
            activity = ("convey-with-technological-measures"
                        if key == "technological-measures" and version == 3 else key)
            if key == "damages-coverage":
                activity = "allocate-damages"
            elif key == "geographical-distribution-limit" and version == 2:
                activity = "limit-distribution-geographically"
            if (ref.get("id") != f"gnu-gpl{version}-context-{key}{suffix}" or ref.get("revision") != 1
                    or item["scope"].get("activity") != activity or not item.get("sources")):
                return
            refs.append(ref["id"] + "@1")
        lines.append(f"{guidance} [{', '.join(refs)}] [--attribute {key}]")
        shown.add(key)

    def show(side, item, *, follow=None):
        ref = item["claim"]
        lines.append(f"  {label(side)} — {item['statement']} [{ref['id']}@{ref['revision']}]")
        if follow:
            status = {"conditional": "Conditional.", "unresolved": "Unresolved.",
                      "not_addressed": "The text leaves this open.",
                      "explicit_absence": "Recorded absence."}.get(item.get("state"), "")
            lines.append(f"    {status + ' ' if status else ''}Check --attribute {follow} for scope and limits.")
            return
        if item.get("conditions"):
            lines.append("    Conditions: " + " ".join(item["conditions"]))

    lines = []
    if contrasted(library):
        library_checks = []
        lines.append("Before shipping a linked application, check the terms for the application, "
                     "the library and the materials needed to replace it.")
        selected = library
        for side in sides:
            show(side, whole[side]["facts"][0], follow="reciprocity_work")
        source = rows.get("source_disclosure")
        if source and source["classification"] != "equivalent_findings":
            for side in sides:
                for fact in source[side]["facts"]:
                    ref = fact.get("claim", {})
                    if (ref.get("id") == "prj-src-lgpl-3-0-complete-20261217-source-disclosure-source-term"
                            and ref.get("revision") == 1 and fact.get("scope", {}).get("edition") == "gnu-lgpl-3.0"
                            and fact.get("sources") and any("§4e" in c for c in fact.get("conditions", ()))):
                        library_checks.append("Installing a modified Combined Work? LGPLv3 §4(e) requires only the "
                                     "information otherwise required by GPLv3 §6 and needed to install and run "
                                     "the recombined or relinked work. Supply it with §4(d)(0) materials or "
                                     "by §6 methods for §4(d)(1). Check the User Product trigger and whether "
                                     "anyone retains installation ability. "
                                     f"[{ref['id']}@1] [--attribute source_disclosure]")
        exception = rows.get("special_exception")
        if exception and exception["classification"] != "equivalent_findings":
            lines.append("Check exceptions before applying the general rules. "
                         "These findings depend on the precise notice and licensor authority.")
            for side in sides:
                for fact in exception[side]["facts"]:
                    if (fact.get("scope", {}).get("edition") == "gnu-lgpl-3.0"
                            and fact.get("claim", {}).get("id") ==
                            "prj-src-lgpl-3-0-complete-20261217-special-exception-source-term"
                            and fact["claim"].get("revision") == 1 and fact.get("sources")
                            and any("GPL3 §7" in c for c in fact.get("conditions", ()))):
                        lines.append("LGPLv3 incorporates GPLv3. The Library stays covered and ordinary GPL "
                                     "duties continue unless displaced. Check whether additional permissions "
                                     "were removed under GPLv3 §7. With every Combined Work copy, prominently "
                                     "identify Library use and LGPL coverage and supply both licenses. If the "
                                     "work displays copyright notices at runtime, include the Library copyright "
                                     "and direct users to both texts. This is separate from GPL interface notices. "
                                     f"[{fact['claim']['id']}@1]")
                    elif fact.get("scope", {}).get("edition") == "gnu-gpl-3.0":
                        library_checks.append("For the separate GPL combination question see "
                                              "--attribute special_exception. It does not resolve the Library exemption.")
                        continue
                    show(side, fact, follow="special_exception")
        for key, claim_id, summary in (
                ("verbatim-copy-notices", "verbatim-copy-notices",
                 "For verbatim GPLv3 source copies publish copyright notices, preserve license, applicable "
                 "§7 nonpermissive-term and no-warranty notices, and supply the license."),
                ("modified-interface-notices", "modified-interface-notices",
                 "When conveying modified source under GPLv3 §5, prominently mark the changes and relevant "
                 "date and state release under GPLv3 and applicable §7 conditions. "
                 "On GPLv3 §5 conveyance each interactive interface must display Appropriate Legal Notices. "
                 "Inherited interfaces lacking such notices need not be changed for that reason alone. "
                 "Check newly added interfaces separately."),
                ("source-contents", "source-contents-specific",
                 "For GPLv3 object code, Corresponding Source includes source of specifically required linked "
                 "libraries and subprograms. Dynamic linking alone does not decide scope. Check System Libraries, "
                 "qualifying tools, unmodified free programs and automatically regenerable material for exclusions."),
                ("whole-work-and-aggregation", "whole-work-and-aggregation",
                 "Check controlled service arrangements and independent works in an aggregate separately.")):
            for side in sides:
                term = terms[side].get(key, {})
                ref = term.get("claim") or {}
                if (classes.get(key) == "insufficient_evidence" and ref.get("revision") == 1
                        and ref.get("id") == "gnu-gpl3-context-" + claim_id and term.get("sources")
                        and term.get("scope", {}).get("edition") == "gnu-gpl-3.0"):
                    message = f"{summary} [{ref['id']}@1] [--attribute {key}]"
                    (library_checks if key == "whole-work-and-aggregation" else lines).append(message)
        key = "technological-measures"
        if classes.get(key) == "insufficient_evidence":
            for side in sides:
                if key in terms[side]:
                    lines.append(f"{_CONTEXT_QUESTIONS[key]} Check the cited edition and any incorporated terms.")
                    show(side, terms[side][key], follow=key)
    elif contrasted((*delivery, "designated-place-source-access")):
        if contrasted(("forward-source-offer",)):
            # Issuing a written offer and forwarding one have separate eligibility tests.
            delivery = (*delivery[:2], "forward-source-offer", *delivery[2:])
        selected = delivery
        version_check("running-and-contractors",
                      "Running a service? GPLv2 leaves running unrestricted and contractor treatment open. "
                      "GPLv3 imposes no conditions on making, running or propagating without conveyance while "
                      "rights remain in force. Network interaction without transferring a copy is not conveyance. "
                      "Check output and contractor conditions separately.")
        version_check("copy-fees-and-recipients",
                      "Charging for copies? GPLv2 allows a physical transfer fee despite no-charge licensing "
                      "of the covered whole. GPLv3 §4 allows any copy price, but §10 bars charging to exercise "
                      "licensed rights. Both provide automatic downstream licensing and bar further restrictions. "
                      "Recipients get rights directly from original licensors. GPLv2 permits paid warranty "
                      "protection and GPLv3 also permits paid support. When propagation results from a qualifying "
                      "GPLv3 entity transaction, each party receiving a copy also gets its predecessor’s licenses "
                      "held or grantable under §10 and a right to obtain Corresponding Source from that predecessor "
                      "if it has or can obtain it with reasonable efforts. Check which transactions qualify.")
        version_check("acceptance-and-sublicensing",
                      "GPLv2 modification or distribution indicates acceptance. Under GPLv3, receiving or running "
                      "a copy needs no acceptance, including ancillary propagation solely from peer-to-peer receipt. "
                      "Otherwise modification or propagation signals acceptance. GPLv2 bars sublicensing "
                      "except as expressly provided. GPLv3 bars sublicensing. Under both versions, recipients "
                      "get licenses directly from the original licensors on redistribution (v2) or conveyance (v3).")
        version_check("verbatim-copy-notices",
                      "Shipping source? Include the license, publish copyright notices and preserve license "
                      "and no-warranty notices. GPLv2 requires a warranty disclaimer on each verbatim copy. "
                      "GPLv3 also protects notices of applicable nonpermissive §7 terms.")
        version_check("modified-interface-notices",
                      "Sharing modifications? On distribution under GPLv2, prominently state on changed files "
                      "that you changed them and give each change date. At ordinary interactive startup check "
                      "the announcement duty for programs normally reading commands interactively. An interactive "
                      "original that normally prints no announcement qualifies for an exception. On conveyance "
                      "under GPLv3 §5 prominently state you modified the work, give a relevant date and identify "
                      "the license and applicable §7 terms. Each interactive interface needs Appropriate Legal "
                      "Notices. The exception for inherited interfaces lacking notices does not automatically "
                      "cover newly added interfaces.")
        downloads = _download_context(pair)
    elif (all(classes.get(k) == "insufficient_evidence" for k in network)
          and any(all(k in terms[s] for k in network) for s in sides)
          and all(sum(k in terms[s] for s in sides) == 1 for k in network)
          and "network_source_offer" in rows
          and all(len(rows["network_source_offer"][s]["facts"]) == 1 for s in sides)):
        selected = ()
        exception = rows.get("special_exception")
        if (exception and exception["classification"] != "equivalent_findings"
                and all(len(exception[s]["facts"]) == 1 for s in sides)):
            lines.append("Can you combine and convey these works? Check each part's terms separately "
                         "from the network offer. See --attribute special_exception for limits.")
            for side in sides:
                show(side, exception[side]["facts"][0])
        lines.append("Are users interacting with a server or receiving a copy?")
        for side in sides:
            show(side, rows["network_source_offer"][side]["facts"][0])
        for side in sides:
            if not all(k in terms[side] for k in network):
                continue
            lines.append(f"{label(side)} — check the offer and any combined work separately. "
                         "The following findings apply only to the cited scopes.")
            for key in network:
                show(side, terms[side][key])
                lines.extend("    " + text for text in terms[side][key]["limitations"])
        if classes.get("running-and-contractors") == "insufficient_evidence":
            lines.append("Running or changing software without giving someone a copy? "
                         "Check the remote-user conditions above separately.")
            for side in sides:
                if "running-and-contractors" in terms[side]:
                    show(side, terms[side]["running-and-contractors"])
                    continue
                for key in ("use_software", "modify_software"):
                    row = rows.get(key)
                    if row and len(row[side]["facts"]) == 1 and row["classification"] != "equivalent_findings":
                        show(side, row[side]["facts"][0])
                    else:
                        lines.append(f"  {label(side)} — Check --attribute {key} for the applicable scope.")
            lines.append("A condition mentioned for one edition alone does not establish the opposite "
                         "for the other edition.")
    else:
        return []
    closing = []
    if selected:
        primary = selected
        request = "incorporation-permission-request"
        unpaired = (selected == delivery and classes.get(request) == "insufficient_evidence"
                    and sum(request in terms[s] for s in sides) == 1)
        if unpaired:
            primary = (*primary, request)
        lines.extend(_activity_summary(pair, primary, classes, compact_labels=True, navigation=False,
                                       include_boundaries=unpaired,
                                       decision_order=primary, closing=closing if selected == delivery else None))
        if selected == library:
            lines.extend(library_checks)
    if selected != delivery:
        lines.append("\nIf you also distribute software, check the whole work and any object code separately.")
        baseline = [binary] if selected == library else [whole, binary]
        if not selected:
            lines.append("For a combined work, read the whole-work terms with the specific combination "
                         "rules above. Check source copies and object code separately.")
            source_copy = rows.get("redistribute_source")
            if source_copy and all(len(source_copy[s]["facts"]) == 1 for s in sides):
                baseline.insert(1, source_copy)
        changes = rows.get("mark_changes")
        if not selected and changes and all(len(changes[s]["facts"]) == 1 for s in sides):
            baseline.append(changes)
        for row in baseline:
            if row["classification"] == "equivalent_findings":
                continue
            for side in sides:
                follow = row.get("attribute_id") if selected == library else None
                show(side, row[side]["facts"][0], follow=follow)
        if selected == library:
            source = rows.get("source_disclosure")
            if (source and source["classification"] != "equivalent_findings"
                    and all(len(source[s]["facts"]) == 1 for s in sides)):
                lines.append("Which source delivery route applies to the object code? "
                             "Check the separate relinking conditions above as well.")
                for side in sides:
                    show(side, source[side]["facts"][0], follow="source_disclosure")
            for topic, question in (
                    ("installation-information", "When must you supply installation information?"),
                    ("library-version-choice", "Which library versions does the notice allow?")):
                if classes.get(topic) == "equivalent_findings":
                    continue
                present = [s for s in sides if topic in terms[s]]
                if not present:
                    continue
                lines.append(question)
                if len(present) == 1:
                    lines.append("This finding covers one edition. Check the other edition separately, "
                                 "including any terms it incorporates.")
                for side in present:
                    item = terms[side][topic]
                    show(side, item)
                    lines.extend("    " + t for t in item["limitations"])
    else:
        lines.extend(downloads)
        version_check("source-format",
                      "GPLv2 requires machine-readable source for the object-code source routes. GPLv3 §6 "
                      "requires publicly documented formats with publicly available source implementations "
                      "for Corresponding Source and Installation Information. No special password or key may "
                      "be needed to unpack, read or copy them. Installation authorization is separate.")
        version_check("technological-measures",
                      "GPLv3 §3 excludes covered works from effective technological measures under specified "
                      "laws. On conveyance it waives power to forbid circumvention resulting from exercise of "
                      "GPL rights and disclaims intent to restrict operation or modification to enforce such "
                      "laws. GPLv2 has no express equivalent. Neither establishes general circumvention rights.",
                      suffix2="-scope")
        version_check("supplementary-terms",
                      "GPLv3 §7 treats legally valid whole-Program exceptions as included. A part can be used "
                      "separately under its own exceptions, which do not extend to the whole. When conveying a copy, "
                      "you may remove additional permissions from that copy or any part. Some require removal "
                      "on specified modifications. For material you add, extra permissions require copyright "
                      "permission you hold or can grant. Supplementary terms require the copyright holders’ "
                      "authorization. Separately, a further restriction in "
                      "a received GPLv3 notice may be removed. A restriction on incoming material under a license "
                      "permitting GPLv3 relicensing or conveyance must not survive that step. State added terms or where to "
                      "find them in relevant source files. See the focused evidence for permitted categories and limits. "
                      "GPLv2 has no express AGPLv3 combination permission. GPLv3 §13 permits combining with "
                      "AGPLv3 and conveying the result. GPLv3 stays on its part. AGPLv3 §13 network requirements "
                      "apply to the combination subject to their own triggers.", suffix3="-permissions")
        if "supplementary-terms" in shown:
            for related in pair.get("related_evidence", ()):
                if (related.get("source_identifier") == "AGPL-3.0-only"
                        and related.get("attribute_id") == "network_source_offer"):
                    for fact in related["facts"]:
                        ref = fact["claim"]
                        lines.append(f"  AGPLv3 §13 — {fact['statement']} [{ref['id']}@{ref['revision']}] "
                                     "See --attribute network_source_offer for the trigger and limits.")
        version_check("geographical-distribution-limit",
                      "GPLv2 §8 lets the original licensing copyright holder expressly exclude countries where "
                      "patents or copyrighted interfaces restrict distribution or use. GPLv3 has no equivalent "
                      "express option. External territorial limits may still apply.")
        version_check("damages-coverage",
                      "If local law cannot give the disclaimer and liability limit effect as written, GPLv3 §17 "
                      "directs courts to approximate an absolute waiver of civil liability connected with the "
                      "Program under local law, unless a warranty or liability undertaking accompanies a copy "
                      "for a fee. Check protected parties, enforceability and separate service contracts.")
        version_check("patent-arrangement-scope",
                      "GPLv2 §7 prevents distribution if obligations cannot be met together. It lacks GPLv3’s "
                      "three express mechanisms below. For these, a patent license is an express agreement "
                      "or commitment not to enforce a patent.")
        for key in ("knowing-patent-reliance", "selective-patent-extension", "discriminatory-patent-arrangement"):
            present = [s for s in sides if key in terms[s]]
            if classes.get(key) == "insufficient_evidence" and len(present) == 1:
                lines.append(f"{_CONTEXT_QUESTIONS[key]} Only one edition assessed here.")
                show(present[0], terms[present[0]][key])
                lines.append(f"    Check --attribute {key} for exceptions and limits.")
        other = [k for k in classes if classes[k] == "textual_treatment" and k not in delivery
                 and k not in shown
                 and k not in {"peer-source-directions", "designated-place-source-access"}]
        if other:
            lines.append("Other paired activities — " + _activity_index(other))
    lines.extend(closing)
    lines.append("The findings cover different circumstances. A missing term does not establish permission, "
                 "prohibition or equivalence. Use --detailed for all conditions, exceptions and source references.")
    return lines


def _common_grant_reading(pair, row):
    """Compare the same acts before presenting differently scoped assessment records."""
    key = row.get("attribute_id")
    if key not in {"commercial_use", "ai_training", "provide_competing_product"} or not _permission_scope_note(row):
        return ""
    grants = {
        "osi-mit-context-reuse-and-sale": ("osi-mit-reference-form", "express use, modification, distribution "
                                           "and sale subject to notice preservation"),
        "apache20-context-reuse-and-sale": ("apache-2.0-january-2004", "reproduction, preparation of defined "
                                            "Derivative Works and distribution under the license conditions"),
        "mpl20-context-reuse-and-sale": ("mozilla-public-license-2.0", "express use, modification and distribution "
                                         "of Contributions subject to the source and other conditions"),
        "osi-bsd2-context-reuse-and-sale": ("bsd-2-clause-documentary-notice", "use and redistribution subject "
                                           "to the applicable source or binary notice conditions"),
    }
    readings = []
    for side in ("left", "right"):
        profile = pair[side]
        records = [t for t in profile.get("context_terms", ()) if t["topic"] == "reuse-and-sale"]
        if len(records) != 1 or len(row[side]["facts"]) != 1:
            return ""
        record, = records
        ref = record.get("claim") or {}
        edition, reading = grants.get(ref.get("id"), (None, None))
        fact = row[side]["facts"][0]
        if (not edition or ref.get("revision") != 1 or not record.get("sources")
                or fact.get("scope", {}).get("licensing-attribute") != key
                or edition != profile.get("edition") or record.get("scope", {}).get("edition") != edition
                or fact.get("scope", {}).get("edition") != edition or fact.get("qualification") != "selected-sces"
                or (fact.get("projection") or {}).get("source_predicate") not in {"permission", "partial-coverage"}):
            return ""
        readings.append(f"{profile.get('compared_as') or profile['name']} — {reading} [{ref['id']}@1].")
        if edition == "osi-mit-reference-form" and key == "commercial_use":
            for term in profile["context_terms"]:
                if (term["topic"] == "copyright-duration" and term.get("sources")
                        and term.get("scope", {}).get("edition") == edition
                        and term.get("claim", {}).get("id") == "osi-mit-context-copyright-duration"
                        and term["claim"].get("revision") == 1):
                    readings.append("MIT grants permission free of charge. [osi-mit-context-copyright-duration@1]")
    conclusion = {
        "commercial_use": "Both grants support commercial reuse and redistribution of modified covered material "
                          "under their respective conditions. Check the particular business model and rights "
                          "outside each grant separately for both.",
        "ai_training": "Both address use of the covered software. Applying either grant to using code as "
                       "training input is an interpretation. Training-specific coverage remains unresolved "
                       "for both, including rights in separate data, models and outputs.",
        "provide_competing_product": "Both address distribution of covered software. Applying either grant to "
                                     "a component of a competing product is an interpretation. Neither finding "
                                     "resolves permission for the entire product or other material.",
    }[key]
    return " ".join([conclusion, *readings])


def _permission_scope_note(row):
    """An assessment gap is not an opposing term or evidence of a narrower grant."""
    if any(len(row[s]["facts"]) != 1 for s in ("left", "right")):
        return ""
    facts = [row[s]["facts"][0] for s in ("left", "right")]
    if (not all(f.get("qualification") == "selected-sces" for f in facts)
            or {(f.get("projection") or {}).get("source_predicate") for f in facts}
            != {"permission", "partial-coverage"}):
        return ""
    key = row.get("attribute_id")
    advice = {
        "ai_training": "Separate running or modifying covered software from rights in training data, "
                       "models and outputs.",
        "provide_competing_product": "Separate sale or distribution of the covered software from "
                                     "rights in the other parts of a competing product.",
        "commercial_use": "Compare the covered acts in the copyright grants before assessing "
                          "a particular business model.",
        "hosted_service_use": "Separate running the software from providing services, content or copies.",
    }.get(key, "Compare the same activity and materials.")
    return (advice + " Applying a general grant to a particular use requires interpretation. "
            "These different assessment scopes establish no permission advantage for either edition.")


def _matching_risk_terms(pair, key):
    """Match recorded descriptions, without transferring a duty between editions."""
    topic = {"warranty_disclaimer": "default-warranty", "liability_limit": "damages-coverage"}[key]
    if not _matching_descriptions(pair, topic):
        return []
    lines = []
    for item in (topic, "notice-content"):
        if not _matching_descriptions(pair, item):
            continue
        terms = [next(t for t in pair[s]["context_terms"] if t["topic"] == item) for s in ("left", "right")]
        if any(not t.get("claim") or not t.get("scope", {}).get("edition")
               or t["scope"]["edition"] != pair[s].get("edition")
               for t, s in zip(terms, ("left", "right"))):
            continue
        refs = ", ".join(f"{t['claim']['id']}@{t['claim']['revision']}" for t in terms)
        lines.append(f"  Matching findings in both editions — {terms[0]['statement']} [{refs}]")
    return lines


def _binary_source_absence(row):
    if row.get("attribute_id") != "source_disclosure":
        return ""
    expected = {"osi-mit-reference-form": "mit-osi-complete-20261216-source-disclosure-source-term",
                "apache-2.0-january-2004": "apache2-complete-20261216-source-disclosure-bounded-absence"}
    refs = []
    for side in ("left", "right"):
        if len(row[side]["facts"]) != 1:
            return ""
        fact, = row[side]["facts"]
        identifier = expected.pop(fact.get("scope", {}).get("edition"), None)
        ref = fact.get("claim") or {}
        if (not identifier or not fact.get("sources") or ref.get("id") != identifier or ref.get("revision") != 1
                or fact.get("qualification") != "selected-sces"
                or (fact.get("projection") or {}).get("source_predicate") != "explicit-absence"):
            return ""
        refs.append(identifier + "@1")
    return ("Neither the complete MIT form nor Apache §§1–9 expressly requires corresponding source delivery "
            "for binary redistribution. Notice duties still apply. This shared omission establishes no further "
            "permission. [" + ", ".join(refs) + "]")


def _marking_boundary(pair):
    for side in ("left", "right"):
        for term in pair[side].get("context_terms", ()):
            ref = term.get("claim") or {}
            if (term["topic"] == "notice-content" and ref.get("id") == "apache20-context-notice-content-scope"
                    and ref.get("revision") == 1 and term.get("scope", {}).get("edition") == "apache-2.0-january-2004"
                    and term.get("sources")):
                return ("Apache §4(b) requires prominent change notices on modified files. The derivative "
                        "Source limitation in §4(c) concerns preserving upstream notices. The narrower "
                        "assessment below establishes no Object exemption. [apache20-context-notice-content-scope@1]")
    return ""


_MARKING_SCOPE = ("Read --attribute mark_changes alongside --attribute notice-content. "
                  "A finding limited to source files leaves other forms of distribution open. "
                  "Check the full notice terms before shipping.")


_DISTRIBUTION_CORE = ("notice-content", "derivative-boundary", "notice-additions",
                      "secondary-and-later-versions", "noncompliance-reinstatement",
                      "patent-acts", "patent-litigation-termination", "support-responsibility")


def _distribution_followups(pair, terms, selected):
    """Keep the shipping and patent findings together. Index other decisions by scope."""
    if not {"reuse-and-sale", "default-warranty", "damages-coverage"} <= set(selected):
        return []
    followups = []
    for key in selected:
        if key in _DISTRIBUTION_CORE and all(key in terms[s] for s in terms):
            continue
        question = _CONTEXT_QUESTIONS.get(key)
        if not question:
            return []
        statuses = []
        for side in ("left", "right"):
            name = pair[side].get("compared_as") or pair[side]["name"]
            term = terms[side].get(key)
            if term is None:
                statuses.append(f"{name} unassessed")
            elif term["predicate"] == "explicit-absence":
                statuses.append(f"check what {name} leaves unspecified")
        note = " · " + ", ".join(statuses) if statuses else ""
        followups.append(f"  {question} [--attribute {key}]{note}")
    return followups


def _distribution_decisions(pair, classes, rows):
    """Keep linked distribution decisions together when the edition evidence spans them."""
    required = (*_LEADING_ACTIVITIES, "derivative-boundary", "organizational-scope",
                "brand-rights", "contribution-terms", "support-responsibility")
    if (any(classes.get(k) != "textual_treatment" for k in required)
            or classes.get("secondary-and-later-versions") not in {"textual_treatment", "insufficient_evidence"}
            or any(row["classification"] not in {"unresolved", "scope_difference", "insufficient_evidence",
                                                  "equivalent_findings"}
                   and not (key in {"mark_changes", "patent_grant"} and row["classification"] == "textual_treatment")
                   for key, row in rows.items())
            or _reuse_overview(pair, classes)):
        return []
    sides = ("left", "right")
    terms = {s: {t["topic"]: t for t in pair[s]["context_terms"]} for s in sides}
    if any(len(terms[s]) != len(pair[s]["context_terms"]) for s in sides):
        return []
    downstream = "secondary-and-later-versions"
    ordered = ("reuse-and-sale", "notice-content", "notice-additions", "derivative-boundary", downstream, "copyright-duration",
               "patent-acts", "patent-litigation-termination", "noncompliance-reinstatement",
               "contribution-terms", "contributor-identity", "organizational-scope", "brand-rights",
               "default-warranty", "damages-coverage", "support-responsibility",
               "legal-impediments", "litigation-forum", "license-document")
    selected = []
    for key in ordered:
        present = [s for s in sides if key in terms[s]]
        if (len(present) == 2 and classes.get(key) == "textual_treatment"
                and not _matching_descriptions(pair, key)):
            selected.append(key)
        elif (len(present) == 1 and key in {downstream, "notice-additions"}
              and classes.get(key) == "insufficient_evidence"):
            selected.append(key)
    if not set(required) <= set(selected) or downstream not in selected:
        return []
    followups = _distribution_followups(pair, terms, selected)
    if followups:
        selected = [k for k in _DISTRIBUTION_CORE if k in selected]
    notes = ["Check that the named edition governs your work and that the grantor holds the relevant rights. "
             "These are conditions to verify, not findings about your project."]
    common = _common_grant_reading(pair, rows.get("commercial_use", {})) if followups else ""
    if followups:
        notes.append("Which copyright permissions can you rely on for commercial reuse?")
        if common:
            notes.append(common)
        for side in sides:
            grant = terms[side]["reuse-and-sale"]
            ref = grant["claim"]
            name = pair[side].get("compared_as") or pair[side]["name"]
            notes.append(f"  {name} — {grant['statement']} [{ref['id']}@{ref['revision']}]")
            notes.extend("    " + q for q in (*grant["conditions"], *grant["limitations"]))
    for key, heading in (("commercial_use", "Can you use it commercially?"),
                         ("hosted_service_use", "Will you host it or give users a copy?")):
        row = rows.get(key)
        if (not row or row["classification"] == "equivalent_findings"
                or any(len(row[s]["facts"]) != 1 for s in sides)):
            continue
        if followups and key == "hosted_service_use":
            followups.insert(0, "  Hosting for others? Separate running the software from providing "
                             "services, content or copies. [--attribute hosted_service_use]")
            continue
        if not followups:
            notes.append(heading)
        if not common and (caution := _permission_scope_note(row)):
            notes.append(caution)
        for side in sides:
            fact = row[side]["facts"][0]
            ref = fact["claim"]
            name = pair[side].get("compared_as") or pair[side]["name"]
            status = "scope of this assessment" if common else _recorded_state(fact)
            notes.append(f"  {name} — {status}. {fact['statement']} [{ref['id']}@{ref['revision']}]")
        notes.append(f"  Check --attribute {key} for scope and conditions. "
                     "A partial answer leaves the broader question open.")
    # Preserve the source and executable routes together. The broad disclosure
    # label alone does not describe the limits on alternative executable terms.
    source, larger = _RELATED_CONTEXT["reciprocity_file"]
    binary = rows.get("redistribute_binary", {})
    disclosure = rows.get("source_disclosure", {})
    marking = rows.get("mark_changes", {})
    absence = _binary_source_absence(disclosure)
    if absence:
        notes.append(absence)
    for side in sides:
        name = pair[side].get("compared_as") or pair[side]["name"]
        if source in terms[side] and classes.get(source) == "insufficient_evidence":
            facts = binary.get(side, {}).get("facts", ())
            if len(facts) != 1 or facts[0]["state"] != "conditional":
                return []
            notes.append(f"{name} — shipping source, executables or a larger work")
            records = [terms[side][source]]
            delivery = disclosure.get(side, {}).get("facts", ())
            if len(delivery) == 1 and delivery[0]["state"] == "conditional":
                record = delivery[0]
                ref = record["claim"]
                notes.append("  Source delivery conditions: " + " ".join(record["conditions"])
                             + f" [{ref['id']}@{ref['revision']}]")
            records.append(facts[0])
            if larger in terms[side] and classes.get(larger) == "insufficient_evidence":
                records.append(terms[side][larger])
            for record in records:
                ref = record["claim"]
                notes.append(f"  {record['statement']} [{ref['id']}@{ref['revision']}]")
                if record is not facts[0]:
                    notes.append("  Conditions: " + " ".join(record["conditions"]))
            notes.append("  Check the definitions and exceptions with --attribute reciprocity_file and "
                         "--attribute redistribute_binary. These terms address only the material within their scope.")
        facts = disclosure.get(side, {}).get("facts", ())
        if (not absence and len(facts) == 1 and facts[0]["state"] in {"not_addressed", "explicit_absence"}
                and disclosure.get("classification") in {"scope_difference", "textual_treatment", "unresolved"}):
            fact = facts[0]
            ref = fact["claim"]
            statement = fact["statement"].replace("resolving source_disclosure.", "resolving this question.")
            notes.append(f"{name} — Source delivery. {statement} Conditions: {' '.join(fact['conditions'])} "
                         f"[{ref['id']}@{ref['revision']}]")
    if marking and marking["classification"] != "equivalent_findings":
        if boundary := _marking_boundary(pair):
            notes.append(boundary)
        notes.append("Marking changed files. " + _MARKING_SCOPE)
        findings = [f for side in sides for f in marking[side]["facts"]]
        # Neutral or repeated statements may hide different evidentiary states.
        expand = (any(f.get("state") not in {"conditional", "not_addressed", "explicit_absence"}
                      for f in findings)
                  or len({f["statement"] for f in findings}) != len(findings))
        for side in sides:
            name = pair[side].get("compared_as") or pair[side]["name"]
            facts = marking[side]["facts"]
            if not facts:
                notes.append(f"  {name} — No assessment available.")
            for fact in facts:
                ref = fact["claim"]
                statement = fact["statement"].replace("resolving mark_changes.", "resolving this question.")
                if expand:
                    state = fact.get("state", "unknown").replace("_", " ")
                    statement = f"Finding ({state}). {statement}"
                conditions = " Conditions: " + " ".join(fact["conditions"]) if fact.get("conditions") else ""
                notes.append(f"  {name} — {statement}{conditions} [{ref['id']}@{ref['revision']}]")
                if expand and fact.get("limitations"):
                    notes.append("    Limits: " + " ".join(fact["limitations"]))
    notes.extend(_activity_summary(pair, selected, classes, compact_labels=True, navigation=False,
                                   include_boundaries=True, decision_order=selected))
    if followups:
        risk = [terms[side].get(topic, {}) for side in sides for topic in ("default-warranty", "damages-coverage")]
        if (all(t.get("sources") and t.get("claim", {}).get("revision") == 1 for t in risk)
                and {t["claim"]["id"] for t in risk} == {
                    "mpl20-context-default-warranty", "mpl20-context-damages-coverage",
                    "apache20-context-default-warranty", "apache20-context-damages-coverage"}):
            notes.append("Both supply software as is by default. MPL §7 limits liability for Contributors and "
                         "permitted distributors. Apache §8 names Contributors. Distribution alone does not "
                         "establish Contributor status. Check exceptions, costs and enforceability with "
                         "--attribute default-warranty and --attribute damages-coverage. ["
                         + ", ".join(t["claim"]["id"] + "@1" for t in risk) + "]")
        notes.extend(["Before an affiliate brings a patent claim, check whose rights are at risk "
                      "under --attribute organizational-scope.",
                      "", "Other decisions to check before relying on this comparison",
                      "Use the same two licenses with the indicated option for the findings, exceptions and evidence.",
                      *followups])
    notes.append("These findings have different scopes. A missing assessment or silent text cannot establish "
                 "permission, a prohibition or equivalent rights. Use --detailed for the remaining terms, "
                 "conditions and evidence gaps.")
    return notes


def _comparison_review_caveat(pair):
    """Flag retained review wording, not provisional rights after cure."""
    def recorded(text):
        return _pending_review(text) or text.casefold().startswith((
            "this packet is provisional until separate research",
            "this packet is provisional until separate exact-record research",
            "the term premise is provisional until independent review",
            "this provisional successor is not selected production knowledge",
            "this is a provisional partial-coverage proposition"))

    for side in ("left", "right"):
        for row in pair["rows"]:
            for fact in row[side].get("facts", ()):
                if any(map(recorded, fact.get("limitations", ()))):
                    return True
    for profile in (pair["left"], pair["right"], *pair.get("related_evidence", ())):
        for field in ("facts", "context_terms", "version_elections"):
            for term in profile.get(field, ()):
                if any(map(recorded, term.get("limitations", ()))):
                    return True
    return False


def _comparison_body(pair, *, detailed=False, index_qualifications=False):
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
    if ranking := pair.get("answer_ranking"):
        if ranking["ahead"] is None:
            lines.append("These editions rank equally on your answers. Their terms may still differ.")
        else:
            position = "first" if ranking["ahead"] == pair["left"]["candidate_id"] else "second"
            reason = _RANKING_LABELS[ranking["ranking_basis"]]
            lines.append(f"On your answers, the {position} edition ranks higher because of {reason}. "
                         "This comparison alone cannot establish a recommendation.")
    if provisional:
        lines.append("Provisional profile descriptions. Use --policy with the pinned checkout for selected evidence.")
        lines.append("These summaries vary in detail. Differences in description alone do not establish different rights.")
    else:
        lines.append(f"Evidence: {pair['knowledge_revision']} [{pair['knowledge_qualification']}]")
        if not detailed and pair["knowledge_qualification"] == "selected-sces" and _comparison_review_caveat(pair):
            lines.append("Some records retain review or coverage caveats. See --detailed for their wording "
                         "and check the selected release for current review status.")
        versions = {r["topic"]: r["classification"] for r in pair.get("version_comparisons", ())}
        for side in ("left", "right"):
            lines.extend(_comparison_notice_lines(pair, side))
            if not focused and (detailed or pair["same_edition"]) and (side == "left" or not pair["same_edition"]):
                profile = _inspection_profile(pair, side)
                if (not detailed and not pair.get("identifier_notice") and profile.get("version_elections")
                        and pair["knowledge_qualification"] != "archive-observation"):
                    lines.extend(_version_scope_lines(profile))
                    lines.append("  Use --detailed for shared version options, conditions and evidence.")
                    continue
                for key in sorted({t["topic"] for t in pair[side].get("version_elections", ()) if t.get("topic")}):
                    label = _version_comparison_label(pair, side, key, versions)
                    lines.append(f"Inspect this version choice with --attribute {key} ({label}).")
                lines.extend(_inspection_lines(profile, terms=False))
        if not focused and not pair["same_edition"]:
            classifications = {r["topic"]: r["classification"] for r in pair.get("context_comparisons", ())}
            topics = sorted({t["topic"] for s in ("left", "right") for t in pair[s].get("context_terms", ())
                             if classifications.get(t["topic"]) != "equivalent_findings"})
            if topics and detailed:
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
        if pair["knowledge_qualification"] == "archive-observation":
            lines.append("Archive observations are unverified. Use --policy to verify the evidence.")
    if pair["same_edition"]:
        lines.append("Both identifiers resolve to the same edition. Unknown findings remain unknown.")
        lines.extend(_identifier_lines(pair))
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
    empty_focus = focused and not any(coverage.values()) and not provisional
    for side, observed in coverage.items():
        if not observed and not empty_focus and not (side == "right" and pair["same_edition"]):
            extent = "for this topic" if focused else "in this inventory"
            lines.append(f"No assessment recorded for {pair[side]['name']} {extent}.")
    paired = coverage["left"] & coverage["right"]
    if not paired and not pair["same_edition"] and any(coverage.values()):
        lines.append("No topic has evidence for both editions. One-sided findings cannot establish a difference.")
    priority = {key: i for i, key in enumerate(_PRIORITY_TOPICS)}

    def decision_differs(row):
        left, right = (row.get(side + "_evaluation", {}) for side in ("left", "right"))
        return (left.get("outcome") != right.get("outcome")
                or bool(left.get("rejected_grants")) != bool(right.get("rejected_grants"))
                or bool(left.get("applicability_confirmations")) != bool(right.get("applicability_confirmations")))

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
    if (not detailed and not pair["same_edition"] and paired
            and pair["knowledge_qualification"] == "selected-sces"
            and all(r["relevance"] == "other" and "requirement" not in r and not decision_differs(r) for r in rows)):
        decisions = (_copyleft_decisions(pair, classifications, by_topic) if versions
                     else _distribution_decisions(pair, classifications, by_topic))
        if decisions:
            if versions:
                links = _version_links(pair, versions)
                if classifications.get("library-relinking") == "textual_treatment":
                    decisions.extend(links)
                else:
                    decisions[:0] = links
            return "\n".join([*lines, "", *decisions])
    if topics and not detailed:
        # Build the general overview only when the decision view did not handle this pair.
        overview = _activity_summary(pair, topics, classifications)
        activity_notes[:0] = overview
        activity_count = len(overview)
    reuse = not detailed and _reuse_overview(pair, classifications)
    if reuse:
        activity_notes.extend(_reuse_boundaries(pair))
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
    detailed_rows = []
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
        return _overview_wording(key, fact["state"], text)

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
        # Budget the evidence before adding short navigation hints. A hint
        # must never displace a complete paired explanation.
        complete = _activity_summary(pair, topics, classifications, compact_labels=True, navigation=False)
        if sum(len(line.split()) for line in complete) <= 530:
            # Keep the distribution boundary with its downstream conditions.
            # If the complete account is too long, retain links to both topics.
            wider = _activity_summary(pair, topics, classifications, compact_labels=True,
                                      include_boundaries=True)
            patent_overview = (wider if sum(len(line.split()) for line in wider) <= 870 else
                               _activity_summary(pair, topics, classifications, compact_labels=True))

    file_links = {}
    deadlines = []
    if (activity_count and not detailed and not provisional and not focused and not reuse
            and not patent_overview and pair["knowledge_qualification"] == "selected-sces"
            and all(row["relevance"] == "other" and "requirement" not in row
                    and not decision_differs(row) for row in rows)):
        deadlines = _deadline_overview(pair, topics, classifications)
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
        # Keep a short fourth contrast when it spells out the actual
        # conditions and both complete findings fit the overview budget.
        short_conditions = (not detailed and paired and not provisional and shown == 3 and not followups
                            and kind == "conditional_difference" and row.get("comparison") == "different_conditions"
                            and all(len(row[s]["facts"]) == 1 for s in ("left", "right"))
                            and sum(len(line.split()) for line in lines) +
                            sum(len(value.split()) for s in ("left", "right") for fact in row[s]["facts"]
                                for value in (fact["statement"], *fact["conditions"])) <= 180)
        if not detailed and ((shown + len(followups) >= (3 if paired else 1) and not short_conditions)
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
            linking = ["combined-work-terms"]
            explanation = _activity_summary(pair, linking, classifications)
            # Choosing terms and enabling replacement are parts of the same
            # decision. Budget both together so shared caveats appear once.
            if ("library-relinking" in topics
                    and classifications.get("library-relinking") == "textual_treatment"
                    and not _matching_descriptions(pair, "library-relinking")):
                related = [*linking, "library-relinking"]
                joint = _activity_summary(pair, related, {k: classifications[k] for k in related},
                                          compact_labels=True, navigation=False)
                if sum(len(line.split()) for line in (*lines, *joint)) <= 490:
                    linking.append("library-relinking")
                    explanation = joint
                    whole = "whole-work-and-aggregation"
                    if whole in topics and pair["knowledge_qualification"] == "selected-sces":
                        keys = [*related, whole]
                        wider = _activity_summary(pair, keys, {k: classifications[k] for k in keys},
                                                  compact_labels=True, navigation=False, include_boundaries=True)
                        if (any(f"[--attribute {whole}]" in line for line in wider)
                                and sum(len(line.split()) for line in (*lines, *wider)) <= 790):
                            linking.append(whole)
                            explanation = wider
            lines.extend(["", *explanation])
            lines.append("For the broader file and whole-work assessments, check --attribute reciprocity_file "
                         "and --attribute reciprocity_work.")
            omitted += 1
            for activity in linking:
                topics.remove(activity)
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
        risk_match = (detailed and not provisional and kind == "scope_difference"
                      and key in {"warranty_disclaimer", "liability_limit"}
                      and all(len(row[s]["facts"]) == 1 and _risk_subject(row[s]["facts"][0])
                              and row[s]["facts"][0]["scope"].get("licensing-attribute") == key
                              for s in ("left", "right")))
        if risk_match:
            label = "risk provisions recorded for both editions"
        lines.append(f"\n{topic} [{label}{relevance}]")
        if key == "patent_grant" and not detailed and not provisional and all(
                any(f["state"] in {"permit", "conditional"} for f in row[s]["facts"])
                for s in ("left", "right")):
            lines.append("  A limit described for just one grant may also apply to the other. "
                         "Different levels of detail do not establish different patent rights.")
        if detailed and not provisional:
            detailed_rows.append(row)
            if absence := _binary_source_absence(row):
                lines.append("  " + absence)
            if reading := _common_grant_reading(pair, row):
                lines.append("  " + reading)
                lines.append("  The record labels below describe differently scoped questions. "
                             "They do not rank either grant.")
            elif caution := _permission_scope_note(row):
                lines.append("  " + caution)
            if key == "special_exception" and "combined-work-terms" in topics:
                lines.append("  Check each exception's activity. A route for combining works does not answer "
                             "whether technological measures are exempt or whether you may add an exception. "
                             "Partial coverage leaves the wider question open.")
            if risk_match:
                lines.extend(_matching_risk_terms(pair, key))
                lines.append("  These labels describe the text. Check notice preservation separately. "
                             "More detail in one record does not establish an extra duty.")
            if key == "mark_changes" and "notice-content" in topics:
                if boundary := _marking_boundary(pair):
                    lines.append("  " + boundary)
                lines.append("  " + _MARKING_SCOPE)
            for item in pair.get("related_evidence", ()):
                if (item["attribute_id"] == key and item.get("facts") and item.get("candidate_id")
                        and all(item["candidate_id"] != pair[s].get("candidate_id")
                                for s in ("left", "right"))):
                    lines.append("  A missing external text means it is absent from that finding’s "
                                 f"own sources. See separate evidence below for {item['name']}. "
                                 "Check its conditions before applying it to your combination.")
        if "requirement" in row:
            request = row["requirement"]
            lines.append(f"  Your answer: {request['state']}")
            for key_name in ("conditions", "context", "context_actions"):
                if request[key_name]:
                    lines.append(f"    {key_name}: " + json.dumps(request[key_name], ensure_ascii=False,
                                                                 sort_keys=True))
        if kind == "scope_difference" and not risk_match and not scope_warning:
            lines.append("  The findings may cover different circumstances. Check where their conditions overlap.")
            scope_warning = True
        for side in ("left", "right"):
            if side == "right" and pair["same_edition"] and row["left"] == row["right"]:
                continue
            name = pair[side]["name"]
            if deadlines and pair[side].get("compared_as"):
                name = pair[side]["compared_as"]
            elif not detailed and len(pair[side].get("identifiers", ())) == 1:
                name = min(name, pair[side]["identifiers"][0] or name, key=len)
            cell = row[side]
            if "requirement" in row:
                judgment = row[side + "_evaluation"]
                lines.append(f"  {name} [{judgment['outcome']}] {judgment['reason']}")
                for decision in judgment.get("applicability_confirmations", ()):
                    claim = decision["claim"]
                    scope = ", ".join(f"{k}={v}" for k, v in sorted(decision["context"].items()))
                    lines.append(f"    Term you marked applicable for {name} — {claim['id']}@{claim['revision']}"
                                 + (f" ({scope})" if scope else ""))
                    if not decision["matches_confirmation"]:
                        lines.append("    Your decision does not match the recorded scope or conditions.")
                    elif decision["evaluation_outcome"] == "conflict" and judgment["outcome"] != "conflict":
                        lines.append("    This term conflicts with your answer. Other findings leave it unresolved.")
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
                    if _automatic_termination(fact):
                        for term in pair[side].get("context_terms", ()):
                            ref = term.get("claim") or {}
                            if (term["topic"] == "noncompliance-reinstatement"
                                    and ref.get("id") == "mpl20-context-noncompliance-reinstatement-scope"
                                    and ref.get("revision") == 1 and term.get("conditions")
                                    and term.get("scope", {}).get("edition") == fact["scope"]["edition"]):
                                lines.append("    Read ‘permanent’ in the record above as ongoing reinstatement "
                                             "for this breach. It does not rule out later termination. "
                                             + term["statement"] + " " + " ".join(term["conditions"])
                                             + f" [{ref['id']}@1]")
                    if key == "reciprocity_file" and not provisional:
                        for term in pair[side].get("context_terms", ()):
                            if (term["topic"] == "whole-work-and-aggregation" and term.get("claim")
                                    and term.get("conditions") and term.get("scope", {}).get("edition")
                                    == pair[side].get("edition") and pair[side].get("edition")):
                                ref = term["claim"]
                                lines.append("    Read that file finding with the whole-work boundary — "
                                             + " ".join(term["conditions"]) + f" [{ref['id']}@{ref['revision']}]")
                else:
                    caution = {"unresolved": " (unresolved)", "not_addressed": " (text silent)",
                               "inapplicable": " (outside scope)"}.get(fact["state"], "")
                    if subject := _conditional_subject(fact):
                        caution = f" ({subject})"
                    statement = summarize(key, fact)
                    if not statement.strip() or not claim:
                        state = _recorded_state(fact).replace("_", " ")
                        statement = f"Recorded state: {state}" + (f". {statement}" if statement.strip() else "")
                    reference = (f"{claim['id']}@{claim['revision']}" if claim.get("id") and claim.get("revision")
                                 else "no claim reference")
                    lines.append(f"  {name}{caution} — {statement} ({reference})")
                    if kind == "scope_difference" and fact.get("applicability"):
                        lines.append("    Applies to: " + ", ".join(
                            f"{k}={v}" for k, v in sorted(fact["applicability"].items())))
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
                    links = _related_context_lines(pair, side, key, file_links=file_links)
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
                            if links and key == "reciprocity_file" and "requirement" not in row:
                                file_links[lines[-1]] = ("    For executable terms, check --attribute redistribute_binary "
                                                        f"[{ref.get('id', 'unbound')}@{ref.get('revision', '?')}].")
                            limit = {"termination_for_breach": 440, "reciprocity_work": 900}.get(related, 0)
                            if sum(map(len, finding["conditions"])) <= limit:
                                lines.extend("    " + term for term in finding["conditions"]
                                             if term not in finding["statement"])
        if key == "provide_license_text_with_copies" and not detailed and not provisional and paired:
            delivery_end = len(lines)
    if detailed:
        lines.extend(_related_evidence_lines(pair, shown=detailed_rows))
    if notice_links:
        lines[delivery_end:delivery_end] = notice_links
    for group in grouped.values():
        lines.extend(group)
    # Trade secondary navigation for complete delivery and cure terms only
    # when the combined evidence fits. Keep unrelated scope warnings.
    if deadlines and (not shown or sum(len(line.split()) for line in (*lines, *deadlines)) > 690):
        deadlines = []
    # Keep both primary file findings. Prefer explaining which files fall
    # within the grant alongside the event that can end it.
    loss = []
    trigger = "patent-litigation-termination"
    cure = "noncompliance-reinstatement"
    if (file_links and not deadlines and not patent_overview and activity_count
            and pair["knowledge_qualification"] == "selected-sces"
            and not any("requirement" in row for row in rows)
            and all(classifications.get(k) == "textual_treatment" and not _matching_descriptions(pair, k)
                    for k in (trigger, cure))
            and all(sum(t["topic"] == k for t in pair[side]["context_terms"]) == 1
                    for side in ("left", "right") for k in (trigger, cure))
            and sum(len(line.split()) for line in lines) >= 490):
        shorter = [file_links.get(line, line) for line in lines]
        boundary = "derivative-boundary"
        choices = [[trigger, cure], [trigger]]
        if (classifications.get(boundary) == "textual_treatment"
                and not _matching_descriptions(pair, boundary)
                and all(sum(t["topic"] == boundary for t in pair[side]["context_terms"]) == 1
                        for side in ("left", "right"))):
            choices.insert(0, [boundary, trigger])
        for keys in choices:
            example = _activity_summary(pair, keys, {k: classifications[k] for k in keys},
                                        compact_labels=True, navigation=False)
            if sum(len(line.split()) for line in (*shorter, *example)) <= (865 if boundary in keys else 690):
                lines = shorter
                loss = example
                remaining = [k for k in topics if k not in keys]
                if cure in remaining:
                    loss.append(f"{_CONTEXT_QUESTIONS[cure]} [--attribute {cure}]")
                    remaining.remove(cure)
                loss.extend(_activity_summary(pair, remaining, classifications,
                                              overview_words=0, navigation=False))
                break
    if loss:
        activity_notes[:activity_count] = loss
    elif deadlines:
        # Budget complete findings first. Restore the evidence gaps and
        # follow-up links from the full inventory outside that budget.
        overview = _activity_summary(pair, topics, classifications, compact_labels=True, navigation=False)
        if "whole-work-and-aggregation" in topics:
            wider = _activity_summary(pair, topics, classifications, compact_labels=True,
                                      navigation=False, include_boundaries=True)
            if sum(len(line.split()) for line in (*lines, *wider)) <= 1100:
                overview = wider
        if classifications.get("forward-source-offer") == "textual_treatment":
            overview.append("Forwarding offers? [--attribute forward-source-offer]")
        activity_notes[:activity_count] = overview
        followups = []
    elif patent_overview:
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
        activities = ", ".join(key.replace("_", " ") for key in conditional_topics)
        lines.append(f"The following checks have different recorded conditions ({activities}). "
                     "A change to the list of terms "
                     "you must preserve does not by itself establish a separate restriction on each activity. "
                     f"Check --attribute {conditional_topics[0]} for the exact conditions.")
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
    elif focused and pair["same_edition"]:
        if gaps:
            lines.append("This question remains open for this edition. No rights can be inferred from the gap.")
        return "\n".join(lines)
    elif empty_focus:
        lines.append("Neither edition has an assessment for this topic. No difference or equivalence is established.")
        return "\n".join(lines)
    elif focused and rows[0]["classification"] in {"equivalent_findings", "same_provisional_description"}:
        lines.append("The records match on this topic. Other topics were not compared.")
    elif (focused and not provisional and len(rows) == 1 and rows[0]["classification"] == "unresolved"
          and all(rows[0][side].get("facts") for side in ("left", "right"))):
        facts = [fact for side in ("left", "right") for fact in rows[0][side]["facts"]]
        if all(fact["state"] in {"not_addressed", "explicit_absence"}
               and fact.get("projection", {}).get("source_predicate") == "explicit-absence"
               for fact in facts):
            topic = ("a revenue threshold for commercial use"
                     if focused == "commercial_revenue_threshold" else "an express term on this topic")
            lines.append(f"Neither source finding identifies {topic} within its stated scope. "
                         "The labels describe how each omission was recorded. "
                         "They do not establish a practical difference or the same legal effect.")
        else:
            lines.append("Both editions have findings on this question. "
                         "Their practical effect remains unresolved.")
        lines.append("Unresolved effect (1 attribute). Silence does not establish rights or legal equivalence.")
        return "\n".join(lines)
    elif not any(r["classification"] not in {"equivalent_findings", "same_provisional_description",
                                              "insufficient_evidence", "unresolved"} for r in rows):
        lines.append("The evidence leaves this comparison open." + (
            " A term shown on one side may also apply on the other." if coverage["left"] != coverage["right"] else ""))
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
    if (index_qualifications and detailed and not focused
            and pair["knowledge_qualification"] == "selected-sces"):
        return _index_repeated_qualifications(lines)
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
    pair.pop("related_context_legal", None)
    # A focused absence can retain a separate condition from the same
    # edition. Never use that condition as a passage proving the absence.
    linked = {}
    for side in ("left", "right"):
        for term in pair[side].get("related_context_terms", ()):
            cells = linked.setdefault(term["topic"], {"left": {"facts": []}, "right": {"facts": []}})
            cells[side]["facts"].append(term)
    rows.extend(linked.values())
    contexts = {}
    for field, key in (("version_elections", "version_election_legal"), ("context_terms", "context_legal")):
        pair.pop(key, None)
        if not pair.get("focused_attribute") and any(pair[s].get(field) for s in ("left", "right")):
            contexts[key] = {s: {"facts": pair[s].get(field, [])} for s in ("left", "right")}
            rows.append(contexts[key])
    _publisher_passages(catalog, pair, rows, ("left", "right"))
    for topic, cells in linked.items():
        for side in ("left", "right"):
            if not cells[side]["facts"]:
                cells["legal"][side]["excerpt_status"] = "not_linked"
        pair.setdefault("related_context_legal", []).append({
            "attribute_id": topic, "classification": "separate edition condition", "legal": cells["legal"]})
    for key, context in contexts.items():
        pair[key] = context["legal"]
    # A referenced edition has its own trigger and text rights. Never
    # attribute its passages to either column of the comparison.
    _related_passages(catalog, pair)


def _related_passages(catalog, pair):
    pair.pop("related_legal", None)
    for item in pair.get("related_evidence", ()):
        if not pair.get("focused_context") and not pair.get("focused_attribute") and any(
                pair[s].get("candidate_id") == item["candidate_id"] for s in ("left", "right")):
            continue
        identifier = item.get("source_identifier")
        source = {"name": item["name"], "identifiers": [identifier] if identifier else []}
        related = {"related": {"facts": [*item["facts"], *item.get("context_terms", ())]}}
        _publisher_passages(catalog, {"related": source, "knowledge_qualification": pair["knowledge_qualification"]},
                            [related], ("related",))
        pair.setdefault("related_legal", []).append({
            "attribute_id": item["attribute_id"], "candidate_id": item["candidate_id"],
            "name": item["name"], "referenced_by": item["referenced_by"],
            "classification": "separate edition condition", "legal": related["legal"]})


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
            # A shared byte range may have a different locator for each topic.
            # Follow this topic's citation order, even when another topic was
            # first to introduce the range in the combined JSON export.
            passages = []
            for ref in refs:
                if type(ref.get("start")) is not int or type(ref.get("end")) is not int:
                    continue
                match = next((p for p in pool["passages"] if all(
                    ref.get(k) == p[k] for k in ("start", "end", "sha256"))), None)
                if match and not any(p["sha256"] == match["sha256"] and p["start"] == match["start"]
                                     for p in passages):
                    passages.append({**match, "locator": ref.get("locator", "")})
            status = pool["excerpt_status"]
            if not terms:
                status = "unassessed"
            elif not refs:
                status = "no_reference"
            elif not passages and status == "verified":
                status = "no_verified_subrange"
            cells[side] = {"references": refs, "passages": passages, "excerpt_status": status}
        yield {"attribute_id": topic,
               "question": _VERSION_QUESTIONS.get(topic) or _CONTEXT_QUESTIONS.get(
                   topic, topic.replace("-", " ").capitalize()),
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
    lines.extend(_identifier_lines(pair))
    excerpts = {}
    citations = {}
    if "version_election_legal" in pair:
        lines.append("Version choices depend on the applicable terms and notice. "
                     "No automatic switch is inferred.")
    context = []
    if "version_election_legal" in pair:
        rows = "context_comparisons" if pair.get("focused_context") else "version_comparisons"
        if pair.get(rows):
            context.extend(_legal_topics(pair, rows=rows, field="version_elections",
                                         legal="version_election_legal"))
        else:
            context.append({"attribute_id": "Version choices", "classification": "notice-dependent context",
                            "legal": pair["version_election_legal"]})
    if "context_legal" in pair and pair.get("context_comparisons"):
        context.extend(_legal_topics(pair))
    elif "context_legal" in pair:
        context.append({"attribute_id": "Additional terms", "classification": "activity-dependent context",
                        "legal": pair["context_legal"]})
    for row in [*context, *pair["rows"], *pair.get("related_context_legal", ()), *pair.get("related_legal", ())]:
        if not focused and row["classification"] in {
                "equivalent_findings", "same_provisional_description"}:
            continue
        related = "related" in row["legal"]
        if not focused and not related and not any(cell["references"] for cell in row["legal"].values()):
            continue
        title = row.get("question") or row["attribute_id"]
        lines.append(f"\n{title} [{row['classification']}]")
        if row["attribute_id"] == "whole-work-and-aggregation" and row["classification"] == "separate edition condition":
            lines.append("Check whether the whole-work terms apply. They do not classify a particular link.")
        if title != row["attribute_id"]:
            lines.append(f"--attribute {row['attribute_id']}")
        columns = []
        if related:
            origins = ", ".join(f"{ref['id']}@{ref['revision']}" for ref in row["referenced_by"])
            lines.append(f"Referenced by {origins}. Check this edition's own trigger before applying it.")
        for side in (("related",) if related else ("left", "right")):
            cell = row["legal"][side]
            column = [row["name"] if related else
                      pair[side]["compared_as"] if pair.get("identifier_notice") else pair[side]["name"]]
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
                    "not_linked": "No separate term linked here. This does not establish its absence.",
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
            columns.append(column if related else [piece for line in column for piece in wrap(line, 52) or [""]])
        if related:
            lines.extend(columns[0])
        else:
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


def _comparison_topics(pair, search=None):
    """Index the actual comparison rows without deciding any additional facts."""
    query = search.strip().casefold() if search is not None else ""
    require(search is None or query, "enter a topic to search for")
    entries = []
    for field, kind, questions in (("rows", "attribute", {}),
                                   ("context_comparisons", "activity", _CONTEXT_QUESTIONS),
                                   ("version_comparisons", "version", _VERSION_QUESTIONS)):
        for row in pair.get(field, ()):
            key = row["attribute_id"] if kind == "attribute" else row["topic"]
            status = row["classification"]
            if status in {"equivalent_findings", "edition_label_only", "same_provisional_description"}:
                continue
            question = row.get("question") or questions.get(key) or key.replace("_", " ").replace("-", " ")
            subjects = {}
            if kind == "attribute":
                for side in ("left", "right"):
                    labels = sorted({label for fact in row.get(side, {}).get("facts", ())
                                     if (label := _conditional_subject(fact))})
                    if labels:
                        subjects[side] = labels
            terms = f"{key} {question}".casefold()
            terms += "".join(f" {label}" for labels in subjects.values() for label in labels)
            if query and query not in terms and query not in terms.replace("-", " ").replace("_", " "):
                continue
            entries.append({"attribute_id": key, "kind": kind, "question": question, "classification": status})
            if subjects:
                entries[-1]["conditional_subjects"] = subjects
    return entries


def _topic_text(pair, entries):
    lines = [f"{pair['left']['name']} versus {pair['right']['name']} [{pair['knowledge_qualification']}]",
             "Inspect a topic with --attribute ID. Missing evidence leaves the legal effect open."]
    if not entries:
        lines.append("No matching topics to display. This does not establish legal equivalence.")
    for entry in entries:
        status = entry["classification"]
        label = _COMPARISON_LABELS.get(status, status.replace("_", " "))
        lines.append(f"{entry['question']} [--attribute {entry['attribute_id']}] ({label})")
        for side, labels in entry.get("conditional_subjects", {}).items():
            lines.append(f"  {pair[side]['name']}: " + ", ".join(labels))
    return "\n".join(_terminal_safe_text(line) for line in lines)


def compare_command(catalog, args):
    identifiers = args.identifiers
    attribute = getattr(args, "attribute", None)
    search = getattr(args, "find_topic", None)
    topics = getattr(args, "topics", False) or search is not None
    require(not topics or (attribute is None and not args.legal and not args.detailed),
            "use topic search separately from --attribute, --detailed or --legal")
    session, provenance = None, None
    if args.policy is not None or (catalog.root / ARCHIVED_SNAPSHOT).exists():
        snapshot, provenance = load_knowledge(catalog, args.policy)
        session = SelectionSession(snapshot)

    def compare(values):
        return _compare_loaded_pair(catalog, args, values, session, provenance,
                                    attribute=attribute, search=search, topics=topics)

    extra = getattr(args, "also", None)
    if not extra:
        output = compare(identifiers)
    else:
        # No partial output if any pair fails. Reuse only this invocation's snapshot.
        results = [compare(values) for values in (identifiers, *extra)]
        output = ({"format": "license-comparisons-v1", "pairs": [pair for pair, _ in results]},
                  None if args.json else "\n\n".join(text for _, text in results))
    if session is not None:
        session.snapshot.require_current_selection()
    return output


def _compare_loaded_pair(catalog, args, identifiers, session, provenance, *, attribute, search, topics):
    if session is not None:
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
            require(pair["rows"], "unknown comparison attribute in the provisional profiles. "
                    "Use --topics to list available IDs. For selected evidence, "
                    "retry with --policy PATH and the pinned policy checkout.")
            pair["focused_attribute"] = attribute
            pair["classifications"] = {pair["rows"][0]["classification"]: 1}
    pair["format"] = "license-comparison-v1"
    if topics:
        entries = _comparison_topics(pair, search)
        return {**pair, "topic_index": entries}, None if args.json else _topic_text(pair, entries)
    if args.legal:
        _comparison_passages(catalog, pair)
        return pair, None if args.json else _legal_view(pair)
    return pair, None if args.json else _pair_summary(pair, detailed=args.detailed or args.legal)


def _compare_remaining(session, values, *, attribute=None, include_excluded=False):
    remaining, leaders, scores = session.comparison_standings()
    if tuple(values) == ("tied",):
        require(not include_excluded, "name two editions when including excluded licenses")
        values = session.example_tied_pair(leaders)
    elif tuple(values) == ("requirement",):
        require(not include_excluded, "name two editions when including excluded licenses")
        require(attribute is None or attribute in session.definitions, "unknown comparison attribute")
        review = session.tied_requirement(leaders, attribute=attribute)
        require(review, "No contrasting conditions on a shared mandatory answer. Try compare tied.")
        values = [item["id"] for item in review["examples"]]
        attribute = review["attribute_id"]
    require(len(values) == 2, "use: compare FIRST SECOND or compare tied or compare requirement")
    pair = _identified_pair(session, values, attribute=attribute)
    ids = {pair[side]["candidate_id"] for side in ("left", "right")}
    if include_excluded:
        pair["eligibility"] = {side: session.comparison_eligibility(pair[side]["candidate_id"])
                               for side in ("left", "right")}
    else:
        require(ids <= remaining, "choose two remaining candidates or use --include-excluded to inspect exclusions")
    if attribute is None and len(ids) == 2 and ids <= scores.keys():
        pair["answer_ranking"] = session.comparison_ranking(
            scores, pair["left"]["candidate_id"], pair["right"]["candidate_id"])
    if len(ids) == 2 and not pair.get("focused_context"):
        options = [option for side in ("left", "right")
                   if pair[side]["candidate_id"] in remaining
                   for option in session.comparison_reviews(pair[side]["candidate_id"], attribute)]
        if options:
            pair["review_options"] = options
            left, right = (pair[s]["candidate_id"] for s in ("left", "right"))
            if ids <= remaining and any(option["kind"] == "grant" for option in options):
                checks = session.paired_grant_options(left, right, attribute)
                reviews = [{"left": left, "right": right, "attribute_id": key} for key in checks]
                if reviews and attribute:
                    pair["paired_grant_review"] = reviews[0]
                elif reviews:
                    pair["paired_grant_reviews"] = reviews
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
        else:
            limits = {reason: [attribute] for reason, keys in diagnosis.get("question_limits", {}).items()
                      if attribute in keys}
            if limits:
                preview["question_limits"] = limits
        # A tie can have a known cause without a question that resolves it.
        focused_reasons = {cause: keys for cause, keys in reasons.items() if keys}
        if attribute is None or focused_reasons or len(preview) > 2:
            preview["reasons"] = focused_reasons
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


def _format_assessments(report):
    shared = {k: v for k, v in report.items() if k not in {"assessments", "assessment_rows"}}
    lines = ["How the editions meet your active requirements and preferences"]
    for number, detail in enumerate(report["assessments"], 1):
        candidate = detail["candidate"]
        lines.append(f"  {number}. {candidate['name']} [{candidate['id']}] ({candidate['tier']})")
    for row in report["assessment_rows"]:
        outcomes = " | ".join(f"{i}. {cell['outcome']}"
                              + (" (partial answer)" if cell.get("partial_coverage") else "")
                              + (" (possible conflict)" if cell.get("possible_conflict") else "")
                              + (" (only restrictions recorded)" if cell.get("grant_evidence_gap") == "restriction_only" else "")
                              + (" (only permissions recorded)" if cell.get("restriction_evidence_gap") else "")
                              + (" (only a scoped omission recorded)" if cell.get("duty_evidence_gap") else "")
                              + (" *" if cell["grant_review"] else "")
                              for i, cell in enumerate(row["cells"], 1))
        lines.append(f"  {row['attribute_id']} ({row['strength']}, {row['requested']})  {outcomes}")
    if any(cell["grant_review"] for row in report["assessment_rows"] for cell in row["cells"]):
        lines.append("* Review the grant below. It may allow more than you intend. "
                     "Only reject a grant after checking its scope and conditions.")
    lines.append("Shared outcomes do not establish equivalent terms. Open findings remain unresolved.")
    if report["knowledge_qualification"] == "archive-observation":
        lines.insert(0, "Archive observations are unverified.")
    overview = "\n".join(_terminal_safe_text(line) for line in lines)
    return "\n\n".join([overview, *(_format_assessment({**shared, **d}) for d in report["assessments"])])


def _assessment_gap_lines(fact):
    reason = {
        "unresolved": "The evidence does not settle this question.",
        "not_addressed": "The reviewed text is silent here. Silence establishes neither permission nor prohibition.",
        "explicit_absence": "No express provision was identified within the stated scope.",
        "inapplicable": "This finding does not apply within the stated scope.",
    }.get(fact.get("state"))
    if reason:
        yield "  Evidence limit: " + reason
    explanation = fact.get("projection", {}).get("mapping_statement")
    if explanation and explanation != fact.get("statement"):
        yield "  Mapping: " + explanation
    seen = set()
    for edge in fact.get("sources", ()):
        source = edge.get("basis", {})
        locator = (edge.get("citation") or {}).get("locator")
        if source.get("kind") != "source" or not locator:
            continue
        line = (f"  Source ({edge.get('relation', 'reference')}): "
                f"{source['id']}@{source['revision']} · {locator}")
        if line not in seen:
            seen.add(line)
            yield line


def _format_assessment(report):
    view = _terminal_safe_data(report)
    candidate = view["candidate"]
    lines = [f"{candidate['name']} ({candidate['edition'] or 'edition unspecified'}) [{candidate['id']}]",
             f"Knowledge: {view['knowledge_revision']} [{view['knowledge_qualification']}]",
             f"Assessment: {candidate['tier']}",
             f"{view['candidate_count']} of {view['population_count']} candidates remain.", view["note"]]
    lines.extend(_choice_notice_lines(candidate))
    if any(item["id"] == candidate["id"] for item in view.get("decision_gap_candidates", ())):
        lines.append("No decision-supporting findings for this edition. Its eligibility does not establish a fit.")
    if view["knowledge_qualification"] == "selected-sces":
        lines.append(f"Inspect identity: license-index show --qualified --policy PATH {candidate['id']}")
        lines.append(f"Check other terms: license-index choose --policy PATH --profile {candidate['id']} "
                     "--attribute ID")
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
            if (row["outcome"] in {"unknown", "inapplicable"} or row.get("grant_evidence_gap")
                    or row.get("restriction_evidence_gap") or row.get("duty_evidence_gap")):
                lines.extend(_assessment_gap_lines(fact))
        if links := view.get("related_questions", {}).get(key):
            lines.append(f"  Separate findings from the same source do not settle {key} or change this score.")
            for link in links:
                lines.append(f"  {link['question']}  license-index choose --policy PATH "
                             f"--profile {candidate['id']} --attribute {link['attribute_id']}")
    return "\n".join(lines)


def _projected_gap_lines(report):
    lines = []
    for key, gap in report.get("projected_gaps", {}).items():
        lines.append(f"  {key}: {gap['outcome']} ({gap['strength']}, requested {gap['requested']})")
        lines.append("    " + gap["reason"])
        for fact in gap["evidence"]:
            predicate = (fact.get("projection") or {}).get("source_predicate")
            if predicate == "condition" and gap["direction"] in {"grant", "duty"} and (
                    gap["requested"] == "conditional" and fact["evaluation_outcome"] == "conditional"):
                lines.append("    This condition alone cannot establish the requested "
                             + ("permission." if gap["direction"] == "grant" else "duty."))
            _append_evaluated_evidence(lines, fact, "Finding")
    return [_terminal_safe_text(line) for line in lines]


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
    return lines + _projected_gap_lines(preview) + _projected_lines(preview["projected_result"])


def _projected_lines(projected):
    lines = []
    lines.append(f"With your other answers and no further confirmations, "
                f"{projected['candidate_count']} editions would remain "
                f"({projected['restored']} restored, {projected['newly_excluded']} newly excluded).")
    changes = projected.get("eligibility_changes", ())
    for item in changes[:5]:
        label = "Restored" if item["change"] == "restored" else "Newly excluded"
        reasons = ", ".join(f"{r['attribute_id']} {r['before']} to {r['after']}"
                            for r in item["mandatory_conflicts"])
        lines.append(_terminal_safe_text(f"  {label} {item['name']} [{item['candidate_id']}] "
                                         f"({item['projected_tier']}) — {reasons}"))
    if len(changes) > 5:
        lines.append(f"  {len(changes) - 5} more changes. See projected_result.eligibility_changes in JSON.")
    leaders = projected.get("demonstrated_leaders", ())
    if projected["status"] == "supported_with_uncertainty" and len(leaders) == 1:
        leader, = leaders
        count = projected["uncertain_alternatives_count"]
        noun = "edition" if count == 1 else "editions"
        lines.append(_terminal_safe_text(f"{leader['name']} [{leader['candidate_id']}] would lead on supported "
                                         f"matches. With open questions about {count} other {noun}, "
                                         "the evidence would not support a unique recommendation."))
    elif projected["recommended_id"]:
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
    lines.append("This preview cannot establish a recommendation for your original requirements.")
    previous = {}
    for proposal in report["proposals"]:
        action = proposal["action"]
        lines.append(f"  {proposal['number']}. {action['attribute_id']} ({action['strength']})")
        answer = session.answers[action["attribute_id"]]
        lines.append(f"    Current answer: {answer.state}")
        if action["state"] in {"prohibit", "explicit_absence"}:
            lines.append(f"    Proposed answer: {action['state']} only under the recorded conditions.")
        if answer.conditions:
            key = tuple(answer.conditions)
            if key in previous:
                lines.append(f"    Same requested conditions as item {previous[key]}.")
            else:
                previous[key] = proposal["number"]
                lines.extend("    Requested: " + term for term in key)
        if answer.context:
            lines.append("    Current scope: " + json.dumps(answer.context, sort_keys=True))
        lines.extend(_confirmation_notice(proposal))
        lines.extend("    Proposed: " + term for term in action["conditions"])
        if action["context"]:
            lines.append("    Scope: " + json.dumps(action["context"], sort_keys=True))
        if proposal.get("claim"):
            lines.append("    Evidence: " + json.dumps(proposal["claim"], sort_keys=True))
    lines.append(f"Edition assessment: {report['prior_tier']} to {report['projected_tier']}.")
    joint = report["joint_outcomes"]
    lines.append(f"Across {sum(joint.values())} currently remaining editions — "
                 f"support for every revised answer: {joint['supported']}, "
                 f"at least one conflict: {joint['conflict']}, still open: {joint['open']}.")
    lines.extend(_projected_gap_lines(report))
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


def _leading_terms(session, *, remaining=False):
    report = session.remaining_term_options() if remaining else session.leading_term_options()
    options = report["individual_options"]
    if remaining:
        header = (f"{len(options)} of {report['remaining_count']} remaining editions have one alternative "
                  "per open answer retaining all stated conditions. Added terms may narrow your rights. "
                  "Clearing confirmations can restore excluded editions.")
    else:
        header = (f"{len(options)} of {report['leader_count']} leading editions have one conditional "
                  "alternative per open answer without clearing prior decisions.")
    lines = [header, "These are alternatives to your requirements. They do not establish a recommendation "
             "or a combined match."]
    for item in options[:3]:
        numbers = ",".join(map(str, item["numbers"]))
        lines.append(f"  {item['name']} ({', '.join(item['attributes'])}) — "
                     f"consider {item['candidate_id']} {numbers}")
        if item.get("would_clear"):
            lines.append("    Would clear prior confirmations for " + ", ".join(item["would_clear"]) + ".")
    if len(options) > 3:
        group = "remaining" if remaining else "leaders"
        lines.append(f"Use --consider {group} terms --json with a saved interview for the full list.")
    lines.append("Your answers are unchanged.")
    return report, "\n".join(_terminal_safe_text(line) for line in lines)


def _consider_revision(session, response):
    pieces = response.split()
    if len(pieces) == 4 and pieces[3] == "individually" and "," in pieces[2]:
        _, identifier, numbers, _ = pieces
        report, lines = _combined_preview(session, identifier, numbers)
        for line in lines:
            _print_line(line)
        _print_line("Each accepted change takes effect immediately. Enter keeps the current answer. "
                    "The preview assumes all changes and no further confirmations.")
        progress = None
        for proposal in report["proposals"]:
            expected = {k: v for k, v in proposal.items() if k != "number"}
            if identifier not in session.remaining_ids():
                _print_line("This edition has been excluded. Stopping the review.")
                break
            menu = session.assess_candidate(identifier)["conditional_revisions"]
            if menu.count(expected) != 1:
                _print_line("The exact proposal is no longer unique or available. Check the assessment again.")
                break
            _print_line(f"Original option {proposal['number']}")
            progress = _review_replacement(session, identifier, expected) or progress
        return progress
    require(len(pieces) == 3, "use: consider CANONICAL_ID NUMBER")
    _, identifier, number = pieces
    if identifier in {"leaders", "remaining"} and number == "terms":
        _print_line(_leading_terms(session, remaining=identifier == "remaining")[1])
        return None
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
        _print_line(_terminal_safe_text(f"Review one at a time with 'consider {identifier} {number} individually'."))
        return None
    proposal, tied = _conditional_proposal(session, identifier, number)
    action = proposal["action"]
    key = action["attribute_id"]
    preview = _proposal_lines(session.preview_conditional_action(action, candidate_id=identifier))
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
    return _review_replacement(session, identifier, proposal, preview)


def _review_replacement(session, identifier, proposal, preview=None):
    action = proposal["action"]
    key = action["attribute_id"]
    if preview is None:
        preview = _proposal_lines(session.preview_conditional_action(action, candidate_id=identifier))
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
    confirmation = _review_opposing_terms(session.snapshot, key, action["state"], prior.strength,
                                          action["conditions"], action["context"])
    progress = session.revise(key, action["state"], conditions=action["conditions"], context=action["context"],
                              applicability_confirmation=confirmation)
    _print_line(f"{progress['candidate_count']} candidates remain.")
    return progress


_TIME_WORDS = re.compile(
    r"\b(?:hours?|days?|weeks?|months?|years?|trial periods?|evaluation periods?|"
    r"deadlines?|expir(?:e[sd]?|ing|ation|y))\b", re.IGNORECASE)


def _find_check_terms(options, command, words, *, periods=False, scope=False, page=1):
    """Search the displayed evidence without acting on a match or renumbering checks."""
    require(periods or words, "Add a word or phrase after scope." if scope else "Add a word or phrase after find.")
    offset = 8 * (page - 1)
    query = " ".join(words).casefold()
    if scope:
        query = query.replace("-", " ").replace("_", " ")
    hits = total = 0
    for total, check in enumerate(options, 1):
        term, = check["terms"]
        fields = [("finding", term["statement"]), *(("condition", s) for s in term["conditions"]),
                  *(("limit", s) for s in term["limitations"])]
        if scope:
            fields = [(f"scope {key}", value) for key, value in sorted(term["context"].items())]
        for field, text in fields:
            if not text:
                continue
            normalized = " ".join(text.split())
            match = _TIME_WORDS.search(normalized) if periods else None
            if scope:
                # Keep labels inspectable. Never use a substring to decide applicability.
                normalized = normalized.replace("-", " ").replace("_", " ")
            if not (match if periods else query in normalized.casefold()):
                continue
            hits += 1
            if offset < hits <= offset + 8:
                claim = term["claim"]
                _print_line(_terminal_safe_text(
                    f"  {command} {total}  {term['example']} ({check['attribute_id']}, {field}, "
                    f"{claim['id']}@{claim['revision']})"))
                if scope:
                    _print_line(_terminal_safe_text(f"    {text}"))
                if match:
                    start, end = max(0, match.start() - 85), match.end() + 65
                    excerpt = ("…" if start else "") + normalized[start:end] + ("…" if end < len(normalized) else "")
                    _print_line(_terminal_safe_text("    " + excerpt))
            break
    if periods:
        _print_line("Time wording can concern other duties. A missing match does not establish unlimited use.")
    summary = f"Text matches in {hits} of {total} checks. Inspect the full terms before deciding."
    if hits:
        summary += (" Numbers can change after an answer. To reopen a term, use "
                    + command + ("" if " on " in command else " on ATTRIBUTE") + " claim ID@REVISION.")
    _print_line(summary)
    if hits and command.startswith("check grant ") and " on " in command and " for " not in command:
        _print_line(f"To inspect several offers before the ranking changes, use {command} review NUMBER NUMBER [MORE ...].")
    if scope:
        _print_line("Scope labels identify terms to inspect. A match does not establish applicability.")
    if page > 1 and offset >= hits:
        _print_line("No matches on this page.")
    if hits > offset + 8:
        search = "periods" if periods else ("scope " if scope else "find ") + " ".join(words)
        prefix = "Showing the first 8. " if page == 1 else ""
        _print_line(_terminal_safe_text(f"{prefix}Next page: {command} page {page + 1} {search}"))
    if not hits:
        _print_line("Different wording or missing evidence can hide a relevant term.")


def _check_grant_shortlist(session, names, attribute):
    identifiers = [_edition_id(session, name) for name in names]
    require(attribute in session.definitions, "Unknown grant attribute.")
    checks = session.shortlist_grant_options(identifiers, attribute).get(attribute)
    require(checks, "Choose distinct remaining editions with one distinct reviewable grant each on this mandatory answer.")
    _print_line(_terminal_safe_text(session.definitions[attribute].question))
    _print_line("Decide separately for each grant. Enter leaves a grant open. "
                "Rejections take effect together after all checks.")
    decisions = []
    rejected = set()
    for number, (name, check) in enumerate(zip(names, checks, strict=True), 1):
        _print_line(f"{number} of {len(names)}  {_terminal_safe_text(name)}")
        item = _confirm_packages(check["terms"], "permit", None,
                                 requested_conditions=check["requested_conditions"], guided=True, grouped=True)
        if item:
            decisions.append(item)
            rejected.add(check["terms"][0]["candidate_id"])
    return _apply_grant_decisions(session, attribute, decisions, rejected)


def _apply_grant_decisions(session, attribute, decisions, rejected):
    answer = session.answers[attribute]
    if not decisions:
        _print_line("All grants remain open. Your answers are unchanged.")
        return None
    prior = answer.applicability_confirmation
    previous = prior if isinstance(prior, list) else [prior] if prior else []
    confirmations = [*previous, *decisions]
    trial = SelectionSession.from_checkpoint(session.snapshot, session.checkpoint())
    trial.revise(attribute, answer.state, applicability_confirmation=confirmations)
    require(trial.remaining_ids() == session.remaining_ids() - rejected,
            "The combined review would affect other evidence. Review the editions separately.")
    progress = session.revise(attribute, answer.state, applicability_confirmation=confirmations)
    _print_line(f"Excluded {len(rejected)} by your grant decisions. "
                f"{progress['candidate_count']} candidates remain.")
    return progress


def _show_grant_periods(session, checks=None, *, previous=()):
    examples = session.grant_period_examples() if checks is None else session.period_examples_from_checks(checks)
    _print_grant_periods([item for item in examples if item not in previous])


def _print_grant_periods(examples):
    if not examples:
        return
    _print_line("Time wording in leading permissions. Does it limit your intended use or a separate duty?")
    for item in _terminal_safe_data(examples):
        term = item["term"]
        _print_line(f"  check grant leaders {item['leader_check']}  {term['example']} "
                    f"({item['attribute_id']}, {item['field']}) mentions “{item['wording']}”.")


def _scope_groups(options):
    """Index actionable checks by exact recorded context, preserving list positions."""
    groups = {}
    examples = {}
    for number, check in enumerate(options, 1):
        term, = check["terms"]
        context = tuple(sorted(term["context"].items()))
        groups.setdefault(context, []).append(number)
        examples.setdefault(context, check)
    for context, numbers in sorted(groups.items(), key=lambda item: (len(item[1]), item[0])):
        yield context, numbers, examples[context]


def _scope_shortlist(session, attribute, examples):
    editions = [check["terms"][0]["candidate_id"] for check in examples.values()]
    return session.shortlist_grant_options(editions, attribute).get(attribute)


def _leading_grant_topics(session, checks, pair=None):
    topics = {}
    for check in checks:
        topics.setdefault(check["attribute_id"], []).append(check)
    if pair:
        topics = {key: topics[key] for key in pair["attribute_ids"]} | topics
    for key, options in topics.items():
        examples = {numbers[0]: check for _, numbers, check in _scope_groups(options)}
        eligible = _scope_shortlist(session, key, examples) == list(examples.values())
        yield key, options, len(examples), eligible


def _scope_grant_hint(session):
    """Highlight a paired check or time wording before unresolved scopes are skipped."""
    leaders = session.leading_check_records()
    pair = session.unresolved_grant_pair(leaders)
    if not pair:
        # Keep the full leader indices. A reporting deadline can appear
        # alongside a duration of use, so neither excludes an edition here.
        examples = [item for item in session.grant_period_examples(leaders)
                    if item["attribute_id"] == "use_software"]
        _print_grant_periods(examples)
        return examples
    left, right = pair["candidate_ids"]
    key = pair["attribute_ids"][0]
    options = list(session.grant_checks(leaders, attribute=key))
    command = f"check grant between {left} {right} on {key}"
    # A scope example represents only one edition. Never omit the other
    # grant just because the same scope label was used for both.
    if len(options) == 2 and len(list(_scope_groups(options))) == 2:
        command = f"check grant leaders on {key} review examples"
    names = " and ".join(row["name"] for row in leaders)
    _print_line(_terminal_safe_text(
        f"Two leaders still have evidence gaps. To review {key} for {names} now, type '{command}'. "
        "Reject only a grant that fails your requirement. You can leave both open."))
    return []


def _show_leading_grant_checks(session, *, previous=()):
    leaders = session.leading_check_records()
    checks = list(session.grant_checks(leaders))
    if not checks:
        return
    pair = session.unresolved_grant_pair(leaders)
    if pair:
        left, right = pair["candidate_ids"]
        key = pair["attribute_ids"][0]
        _print_line(_terminal_safe_text(
            f"Both leaders have unresolved requirements. Review both grants for {key} before choosing. "
            f"Type 'check grant between {left} {right} on {key}'."))
    _show_grant_periods(session, checks, previous=previous)
    _print_line("Review a mandatory permission for the top rank. Examples show one edition per scope. "
                "Other offers in that scope can have different terms. Only rejected grants change your answers.")
    reviewable = 0
    example_count = 0
    for key, options, count, eligible in _leading_grant_topics(session, checks, pair):
        reviewable += eligible
        if eligible:
            example_count += count
        action = "review examples" if eligible else "scopes"
        label = "scope" if count == 1 else "scopes"
        coverage = f"{count} {label}"
        if len(options) > count:
            coverage += f" across {len(options)} offers"
        _print_line(_terminal_safe_text(
            f"  {session.definitions[key].question} ({coverage})  check grant leaders on {key} {action}"))
    if reviewable > 1:
        _print_line(f"Pick one topic above or type 'check grant leaders review examples' "
                    f"({example_count} examples across {reviewable} topics now). "
                    "Rejections can change the list. Type 'stop' to return.")


def _review_leading_examples(session):
    reviewed = set()
    previous = None
    progress = None
    while True:
        leaders = session.leading_check_records()
        checks = session.grant_checks(leaders)
        pair = session.unresolved_grant_pair(leaders)
        for key, options, _, eligible in _leading_grant_topics(session, checks, pair):
            if not eligible or key in reviewed:
                continue
            reviewed.add(key)
            _print_line(_terminal_safe_text(f"Reviewing {key}. Type 'stop' to return. "
                                            "Earlier decisions remain in effect."))
            try:
                result = _review_scope_examples(session, key, options, command=f"check grant leaders on {key}",
                                                guided=True, previous=previous)
                previous = tuple(options[0]["requested_conditions"])
            except DataError as error:
                _print_line(str(error))
                return progress
            if result == "stop":
                return progress
            if result is not None:
                progress = result
                break  # Recompute leaders and example numbers after every exclusion.
        else:
            if not reviewed:
                _print_line("No grouped examples available. Use 'check grant leaders topics'.")
            return progress


def _review_scope_examples(session, attribute, options, *, command, guided=False, previous=None):
    options = list(options)
    groups = list(_scope_groups(options))
    examples = {numbers[0]: check for _, numbers, check in groups}
    require(examples, "No reviewable grant examples remain here.")
    checks = _scope_shortlist(session, attribute, examples)
    require(checks == list(examples.values()),
            "Use individual checks for a single example, repeated edition, shared claim or ambiguous grant.")
    conditions = checks[0]["requested_conditions"]
    require(all(c["requested_conditions"] == conditions for c in checks), "Review different requirements separately.")
    _print_line(session.definitions[attribute].question)
    _print_line("One example per scope. Each decision affects only the displayed edition. "
                "Numbers follow the full list of checks.")
    if len(examples) < len(options):
        differences = Counter()
        for _, numbers, example in groups:
            shown = example["terms"][0]
            for n in numbers[1:]:
                other = options[n - 1]["terms"][0]
                for field in ("conditions", "statement", "limitations"):
                    if other[field] != shown[field]:
                        differences[field] += 1
        _print_line(f"Showing {len(examples)} of {len(options)} offers. "
                    f"Back in the interview, type '{command} scopes' for the full index.")
        if differences:
            _print_line("Unshown offers with wording different from their scope example "
                        f"(counts can overlap) — conditions {differences['conditions']}, "
                        f"findings {differences['statement']}, limitations {differences['limitations']}.")
    if guided and conditions and tuple(conditions) == previous:
        _print_line("Same requirements as the previous topic. Type 'limits' to see them again. "
                    "Reject only a mismatch with your needs, not a wording difference. "
                    "Leave uncertain offers open.")
    else:
        _grant_guidance(conditions)
    for number, check in examples.items():
        _show_term(number, check["terms"][0])
    while True:
        reply = _read_line("Type 'reject grants' followed by the individual numbers to exclude, separated by spaces. "
                           "Enter leaves all grants open:").split()
        if not guided or reply != ["limits"]:
            break
        _grant_guidance(conditions)
    if not reply:
        return None
    if guided and reply == ["stop"]:
        return "stop"
    numbers = reply[2:]
    require(reply[:2] == ["reject", "grants"] and numbers
            and len(set(numbers)) == len(numbers)
            and all(re.fullmatch("[1-9][0-9]{0,8}", n) and int(n) in examples for n in numbers),
            "Use each displayed grant number at most once after 'reject grants'. No decision recorded.")
    selected = [examples[int(n)]["terms"][0] for n in numbers]
    return _apply_grant_decisions(session, attribute, [_grant_rejection(t, conditions) for t in selected],
                                  {t["candidate_id"] for t in selected})


def _check_scope_index(options, command, session=None, attribute=None):
    options = list(options)
    groups = list(_scope_groups(options))
    if not groups:
        _print_line("No single-term checks remain here. Other uncertainty may still apply.")
        return
    _print_line("Checks by recorded scope. Shared labels do not establish matching terms or applicability.")
    for context, numbers, check in groups:
        label = ", ".join(f"{key}={value}" for key, value in context) or "No scope recorded"
        spans = []
        for number in numbers:
            if spans and spans[-1][1] + 1 == number:
                spans[-1][1] = number
            else:
                spans.append([number, number])
        positions = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in spans)
        _print_line(_terminal_safe_text(f"  {label} ({len(numbers)})  #{positions}"))
        term, = check["terms"]
        field, text = ("statement", term["statement"]) if term.get("statement") else (
            "first condition", next(iter(term["conditions"]), ""))
        text = " ".join((text or "").split())
        detail = f" ({field})  {text}" if text else ""
        edition = term["edition"] or "unspecified"
        _print_line(_terminal_safe_text(f"    Example only  {command} {numbers[0]}  {term['example']} "
                                        f"(edition {edition}, ID {term['candidate_id']}){detail}"))
    if command.startswith("check grant ") and " for " not in command:
        examples = {numbers[0]: check for _, numbers, check in groups}
        eligible = (session is not None and len(groups) > 1
                    and _scope_shortlist(session, attribute, examples) == list(examples.values()))
        extra = f" Or inspect each example with {command} review examples." if eligible else ""
        terms = [option["terms"][0] for option in options]
        counts = Counter(term["candidate_id"] for term in terms)
        distinct = {(term["claim"]["id"], term["claim"]["revision"])
                    for term in terms if counts[term["candidate_id"]] == 1}
        if len(distinct) >= 2:
            _print_line(f"Inspect several with {command} review NUMBER NUMBER [MORE ...]." + extra)
            _print_line(f"Numbers change after edits. To keep the same editions, use check grant between "
                        f"FIRST_ID SECOND_ID on {attribute} or check grant among FIRST_ID SECOND_ID THIRD_ID "
                        f"on {attribute}.")
        else:
            _print_line("No distinct pair of individually reviewable grants here.")
    _print_line(f"Inspect one with {command} NUMBER. Refresh this list after each decision.")


def _check_conflict(session, response):
    parts = response.split()
    usage = ("use check conflict or check grant followed by [leaders | for EDITION] "
             "[topics | [on ATTRIBUTE] [NUMBER | [page N] find TEXT / scope TEXT / periods] | on ATTRIBUTE scopes | "
             "on ATTRIBUTE claim ID@REVISION]. For grants use check grant [leaders] on ATTRIBUTE review examples "
             "or review NUMBER NUMBER [MORE ...].")
    require(len(parts) >= 2 and parts[1] in ("conflict", "grant"), usage)
    checks = session.grant_checks if parts[1] == "grant" else session.conflict_checks
    grant = parts[1] == "grant"
    command = "check " + parts[1]
    args = parts[2:]
    if grant and args == ["leaders", "review", "examples"]:
        return _review_leading_examples(session)
    if args[:1] == ["between"]:
        require(grant and len(args) == 5 and args[3] == "on",
                "use: check grant between FIRST SECOND on ATTRIBUTE")
        return _check_grant_shortlist(session, args[1:3], args[4])
    if args[:1] == ["among"]:
        require(grant and len(args) >= 6 and args[-2] == "on",
                "use: check grant among FIRST SECOND THIRD [MORE ...] on ATTRIBUTE")
        return _check_grant_shortlist(session, args[1:-2], args[-1])
    identifier = None
    records = None
    if args[:1] == ["leaders"]:
        command += " leaders"
        args = args[1:]
        records = session.leading_check_records()
    elif args[:1] == ["for"]:
        require(len(args) >= 2, usage)
        identifier = _edition_id(session, args[1])
        command += f" for {identifier}"
        args = args[2:]
    if args == ["topics"]:
        counts = Counter()
        editions = {}
        for option in checks(records, candidate_id=identifier):
            key = option["attribute_id"]
            counts[key] += 1
            editions.setdefault(key, set()).add(option["terms"][0]["candidate_id"])
        if not counts:
            _print_line("No single-term checks remain here. Other uncertainty may still apply.")
            return None
        _print_line("Mandatory requirements with terms to inspect. Counts show review options, not exclusions.")
        for key in sorted(counts, key=lambda k: (-len(editions[k]), counts[k], k)):
            edition_count = len(editions[key])
            edition_label = "edition" if edition_count == 1 else "editions"
            term_label = "term" if counts[key] == 1 else "terms"
            _print_line(f"  {command} on {key}  {session.definitions[key].question} "
                        f"({edition_count} {edition_label}, {counts[key]} {term_label})")
        return None
    attribute = None
    if args[:1] == ["on"]:
        require(len(args) >= 2, usage)
        attribute = args[1]
        require(attribute in session.answers and session.answers[attribute].strength == "mandatory"
                and session.answers[attribute].state != "no_preference",
                "Choose an answered mandatory requirement. Use '" + command + " topics' to see available checks.")
        command += f" on {attribute}"
        args = args[2:]
    page = 1
    if args[:1] == ["page"]:
        require(len(args) >= 3 and re.fullmatch("[1-9][0-9]{0,8}", args[1])
                and args[2] in {"find", "scope", "periods"}, usage)
        page = int(args[1])
        args = args[2:]
    if args[:1] in (["find"], ["scope"]) or args == ["periods"]:
        return _find_check_terms(checks(records, candidate_id=identifier, attribute=attribute),
                                 command, args[1:], periods=args == ["periods"],
                                 scope=args[0] == "scope", page=page)
    scope = (" for this edition" if identifier else "") + (" on this requirement" if attribute else "")
    options = checks(records, candidate_id=identifier, attribute=attribute)
    if args == ["scopes"]:
        require(attribute, "Choose one mandatory attribute with on ATTRIBUTE scopes.")
        return _check_scope_index(options, command, session, attribute)
    if args == ["review", "examples"]:
        require(grant and identifier is None and attribute, "Use check grant [leaders] on ATTRIBUTE review examples.")
        return _review_scope_examples(session, attribute, options, command=command)
    if args[:1] == ["review"]:
        require(grant and identifier is None and attribute and len(args) >= 3
                and all(re.fullmatch("[1-9][0-9]{0,8}", n) for n in args[1:]),
                "Use check grant [leaders] on ATTRIBUTE review NUMBER NUMBER [MORE ...].")
        numbers = [int(n) for n in args[1:]]
        wanted = set(numbers)
        require(len(wanted) == len(numbers), "Select each grant number once.")
        # Resolve the entire list in one ranking before prompting. The
        # shortlist validator rejects ambiguous grants and shared claims.
        selected = {n: row["terms"][0]["candidate_id"]
                    for n, row in enumerate(options, 1) if n in wanted}
        require(len(selected) == len(numbers), "Check the numbers against the current list of grants.")
        return _check_grant_shortlist(session, [selected[n] for n in numbers], attribute)
    by_claim = args[:1] == ["claim"]
    if by_claim:
        require(attribute and len(args) == 2 and re.fullmatch(r"[^@\s]+@[1-9][0-9]*", args[1]), usage)
        matches = []
        for row in options:
            ref = row["terms"][0]["claim"]
            if args[1] == f"{ref['id']}@{ref['revision']}":
                matches.append(row)
        require(len(matches) <= 1, "More than one check matches. Focus on an edition and inspect its terms.")
        check = matches[0] if matches else None
    else:
        number = args[0] if args else "1"
        require(len(args) <= 1 and number.isdecimal() and len(number) <= 9 and int(number) > 0, usage)
        check = next((row for n, row in enumerate(options, 1) if n == int(number)), None)
    if not check:
        _print_line("No such single-term check remains. Other uncertainty may still apply.")
        return None
    key = check["attribute_id"]
    identifier = check["terms"][0]["candidate_id"]
    consequence = ("This offer may meet your needs. Rejecting it would rule out this edition." if grant else
                   "Confirming applicability would rule out this edition.")
    _print_line(f"Mandatory answer {key} = {session.answers[key].state}. {consequence}")
    view = {("grant_reviews" if grant else "pending_term_reviews"): [check]}
    progress, _ = _review_topic(session, identifier, view, key, grant, guided=True)
    if not progress and not by_claim:
        if next(options, None) is not None:
            _print_line(f"To leave this open and try the next check, type '{command} {int(number) + 1}'.")
        else:
            _print_line(f"No later single-term check{scope}. This question remains open.")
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
    if "evidence_query" in report:
        lines.append("Wording matches only. Check scope, exceptions and surrounding terms. "
                     "Missing wording does not establish absence.")
    for number, row in enumerate(rows, start + 1):
        rank = f"rank {row['rank']}" if row["rank"] is not None else "unranked"
        lines.append(f"{number}. {row['name']} ({row['edition'] or 'edition unspecified'}) "
                     f"[{row['id']}] — {rank}, {row['tier']}")
        lines.extend(_choice_notice_lines(row))
        if row["rank"] is not None and not row["mandatory_matches"] and not row["preference_matches"]:
            lines.append("   No confirmed matches.")
        if row["identifiers"]:
            lines.append("   Identifiers: " + ", ".join(row["identifiers"]))
        hits = sorted(row.get("evidence_matches", ()),
                      key=lambda hit: (hit["attribute_id"] not in row["outcomes"],
                                       "statement" not in hit["matched_fields"]))
        for hit in hits[:3]:
            fact = hit["fact"]
            claim = fact.get("claim")
            reference = f" [{claim['id']}@{claim['revision']}]" if claim else ""
            lines.append(f"   {hit['attribute_id']} ({fact['state']}){reference}")
            for field, positions in hit["matched_fields"].items():
                values = [fact[field]] if field == "statement" else fact[field]
                for i in positions:
                    lines.append(f"     {field}: " + _terminal_safe_text(values[i]))
        if len(hits) > 3:
            lines.append(f"   {len(hits) - 3} more findings match. Use --find-evidence with --json for all matches.")
        if row["possible_conflicts"]:
            lines.append("   Possible conflicts with mandatory answers: "
                         + ", ".join(row["possible_conflicts"]))
        gaps = row.get("mandatory_gaps", {})
        for reason, label in (("restriction_only", "Required permission unresolved (only restrictions recorded)"),
                              ("permission_only", "Required prohibition unresolved (only permissions recorded)"),
                              ("absence_only", "Required duty unresolved (only a scoped omission recorded)"),
                              ("unknown", "Required answer unresolved"),
                              ("inapplicable", "Required answer outside the assessed scope")):
            keys = [key for key, value in gaps.items() if value == reason]
            if keys:
                lines.append(f"   {label}: " + ", ".join(keys))
        for outcome, label in (("supported", "Supported"), ("conflict", "Preference conflicts"),
                               ("conditional", "Check conditions or scope"), ("unknown", "Unresolved"),
                               ("inapplicable", "Outside scope")):
            keys = [key for key, value in row["outcomes"].items() if value == outcome and key not in gaps]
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


def _browse_candidates(session, query, catalog, provenance, *, evidence=None, attribute=None):
    start, size = 0, 5
    report = session.browse_candidates(query, evidence=evidence, attribute=attribute)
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
            report = session.browse_candidates(response.partition(" ")[2], evidence=evidence, attribute=attribute)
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


def _format_profile_coverage(report):
    report = _terminal_safe_data(report)
    breadth = {int(n): count for n, count in report["licenses_by_substantive_topics"].items()}
    all_topics = breadth.get(report["attributes"], 0)
    total = sum(n * count for n, count in breadth.items())
    span = (f" Editions cover {min(breadth)} to {max(breadth)} topics with such findings."
            if len(breadth) > 1 else "")
    gaps = report["licenses_with_gaps"]
    lines = [f"{report['active_licenses']} active licenses · {report['attributes']} attributes · "
             f"{report['knowledge_revision']} ({report['knowledge_qualification']})",
             f"{report['licenses_with_all_cells_present']} licenses have every cell populated. "
             f"{all_topics} have a substantive finding on every topic.",
             f"{total} of {report['possible_cells']} cells have substantive findings.{span}",
             f"Across licenses, {gaps['unresolved']} include unresolved findings, "
             f"{gaps['not_addressed']} record textual silence, {gaps['inapplicable']} have inapplicable "
             f"findings and {gaps['missing']} have missing cells. These counts overlap.",
             "Terms include express absences. Conditions and partial coverage are subsets of terms.",
             "Partial means another finding is unresolved, silent or inapplicable in the same cell.",
             "Silence describes wording only. Mixed gaps combine several kinds of missing evidence.",
             report["scope"]]
    headings = ("Attribute", "Terms", "Conditions", "Partial", "Silence", "Unresolved", "Inapplicable",
                "Mixed gaps", "Missing")
    rows = [(key, *(str(counts[field]) for field in (
        "substantive", "with_conditions", "with_other_states", "not_addressed_only",
        "unresolved_only", "inapplicable_only", "mixed_gaps", "missing")))
        for key, counts in report["by_attribute"].items()]
    widths = [max(map(len, column)) for column in zip(headings, *rows)]
    for row in (headings, *rows):
        lines.append("  ".join(value.rjust(width) if i else value.ljust(width)
                               for i, (value, width) in enumerate(zip(row, widths))))
    return "\n".join(lines)


def choose_command(catalog, args):
    from functools import cache

    # Keep validation lazy so invalid combinations fail before any policy work.
    @cache
    def knowledge():
        return load_knowledge(catalog, args.policy)

    more = getattr(args, "also_answers", None)
    if getattr(args, "profile_coverage", False):
        require(not more and not args.topics_first and not args.include_excluded
                and all(getattr(args, key) is None for key in (
                    "answers", "profile", "against", "attribute", "candidates", "find_evidence",
                    "assess", "consider", "compare", "save_session", "resume")),
                "--profile-coverage describes the whole inventory. Use it separately from interviews and filters.")
        snapshot, _ = knowledge()
        result = {**snapshot.profile_coverage(), "knowledge_revision": snapshot.revision,
                  "knowledge_qualification": snapshot.qualification,
                  "question_vocabulary_qualification": snapshot.question_vocabulary_qualification}
        snapshot.require_current_selection()
        return result, None if args.json else _format_profile_coverage(result)
    if not more:
        with _terminal_evidence(lambda: knowledge()[0]):
            output = _choose_request(catalog, args, knowledge)
        snapshot, _ = knowledge()
        snapshot.require_current_selection()
        return output
    require(args.answers is not None and args.json, "--also-answers requires --answers and --json")
    require(args.save_session is None and args.resume is None,
            "--also-answers cannot save or resume a shared session")
    paths = [args.answers, *more]
    require(sum(str(p) == "-" for p in paths) <= 1, "use standard input only once")
    interviews = []
    for number, (path, actions) in enumerate(_batch_answers(paths, "Choose interview"), 1):
        request = copy(args)
        request.answers = path
        try:
            result, _ = _choose_request(catalog, request, knowledge, actions=actions)
        except (DataError, OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
            raise DataError(f"Choose interview {number}: {error}") from error
        interviews.append(result)
    snapshot, _ = knowledge()
    snapshot.require_current_selection()
    return {"knowledge_revision": snapshot.revision, "knowledge_qualification": snapshot.qualification,
            "interviews": interviews}, None


def _choose_request(catalog, args, knowledge, *, actions=None):
    detailed = False
    topics_first = getattr(args, "topics_first", False)
    consider = getattr(args, "consider", None)
    compare = getattr(args, "compare", None)
    include_excluded = getattr(args, "include_excluded", False)
    require(not include_excluded or compare is not None, "--include-excluded requires --compare")
    assess = getattr(args, "assess", None)
    search = getattr(args, "candidates", None)
    evidence = getattr(args, "find_evidence", None)
    if evidence is not None and search is None:
        search = ""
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
    require(attribute is None or getattr(args, "profile", None) is not None
            or compare is not None or evidence is not None,
            "--attribute requires --profile or --compare or --find-evidence")
    if getattr(args, "profile", None) is not None:
        require(args.answers is None, "--profile cannot be combined with --answers")
        require(resume is None, "--profile cannot be combined with --resume")
        require(args.profile != against, "choose two distinct canonical licenses")
    if isinstance(assess, list):
        require(len(set(assess)) == len(assess), "choose distinct editions to assess")
    snapshot, provenance = knowledge()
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
            comparison = session.compare_profiles(args.profile, against, attribute_id=attribute)
            return comparison, None if args.json else _format_profile_comparison(
                comparison, detailed=attribute is not None)
        profile = session.inspect_profile(args.profile)
        _attach_text_options(catalog, profile, provenance)
        if attribute is not None:
            cell = next((item for item in profile["cells"] if item["attribute_id"] == attribute), None)
            require(cell is not None, "choose an attribute listed by --profile")
            focused = {key: profile[key] for key in (
                "candidate_id", "name", "edition", "identifiers", "knowledge_revision",
                "knowledge_qualification", "question_vocabulary_qualification", "coverage_note")}
            focused["cell"] = cell
            if args.json:
                return focused, None
            lines = [f"{profile['name']} ({profile['edition'] or 'edition unspecified'}) [{args.profile}]",
                     f"Knowledge: {profile['knowledge_revision']} [{profile['knowledge_qualification']}]",
                     f"{cell['question']} [{attribute}]"]
            if cell["required_context_dimensions"]:
                lines.append("Check the applicable scope for each finding: "
                             + ", ".join(cell["required_context_dimensions"]))
            if not cell["facts"]:
                lines.append("No recorded finding. This question remains unresolved.")
            for fact in cell["facts"]:
                _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]}, "Finding")
            lines.append(profile["coverage_note"])
            return focused, "\n".join(_terminal_safe_text(line) for line in lines)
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
        lines.append("Add --attribute ID to inspect a listed question, its evidence and limits.")
        lines.extend(_text_option_lines(profile))
        return profile, "\n".join(lines)
    for action in (_answer_actions(args.answers) if actions is None else actions):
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
        if consider[0] in {"leaders", "remaining"} and consider[1] == "terms":
            report, text = _leading_terms(session, remaining=consider[0] == "remaining")
            return report, None if args.json else text
        if consider[0] == "tied" and consider[1] in session.definitions:
            report, text = _scoped_tie_preview(session, consider[1])
            return report, None if args.json else text
        if "," in consider[1]:
            report, lines = _combined_preview(session, *consider)
            return report, None if args.json else "\n".join(lines)
        proposal, tied = _conditional_proposal(session, *consider)
        preview = session.preview_conditional_action(proposal["action"], candidate_id=consider[0])
        report = {"knowledge_revision": snapshot.revision, "knowledge_qualification": snapshot.qualification,
                  "candidate_id": consider[0], "proposal": proposal, "tied_pair": list(tied) if tied else None,
                  "assumes_no_further_confirmations": True, **preview}
        if args.json:
            return report, None
        action = proposal["action"]
        lines = [f"{consider[0]} ({snapshot.qualification})",
                 f"Proposed {action['strength']} answer for {action['attribute_id']} across all editions ({action['state']})",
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
        report = session.browse_candidates(search, evidence=evidence, attribute=attribute)
        return report, None if args.json else "\n".join(_candidate_lines(_terminal_safe_data(report)))
    session.topics_first = topics_first
    if args.answers is None and not args.json and not (resume is not None and assess is not None):
        condition_browser = {}
        previous_copy = ()
        _print_line("Answer with a number or state. Type 'revise ATTRIBUTE STATE [mandatory|preference]', "
                    "'context ATTRIBUTE DIMENSION VALUE', 'remove ATTRIBUTE', or 'done'. "
                    "Type 'done detailed' for full evaluations of the displayed unresolved or tied examples.")
        _print_line("For a substantive answer, you can include its strength in one line, "
                    "such as 'mandatory 1' or 'preference permit'.")
        _print_line("Type 'skip topics' to mark no preference for several open questions at once.")
        _print_line("Type 'defer scope' to answer licensing questions first, or 'review scope' to return to details.")
        _print_line("Type 'candidates' to browse remaining editions or 'candidates TEXT' to search. "
                    "Use 'evidence TEXT' to find wording in their findings. "
                    "Use 'assess CANONICAL_ID' to inspect one license or 'review CANONICAL_ID' to check its terms.")
        _print_line("Type 'compare FIRST SECOND [ATTRIBUTE]' to compare two remaining licenses or 'compare tied' "
                    "to inspect an example pair of tied leaders.")
        _print_line("Type 'compare requirement' to check a mandatory condition across two tied leaders. "
                    "Add --attribute ID to choose the requirement.")
        _print_line("For two reviewable grants, type 'check grant between FIRST SECOND on ATTRIBUTE'.")
        _print_line("For a shortlist, type 'check grant among FIRST SECOND THIRD [MORE ...] on ATTRIBUTE'.")
        _print_line("Type 'compare --include-excluded FIRST SECOND [ATTRIBUTE]' to inspect a ruled-out license.")
        _print_line("Type 'generate' to start a draft with these choices as reminders. "
                    + ("Choose inputs will be saved before switching." if save is not None
                       else "No files will be written."))
        progress = session.progress()
        without_facts = progress["candidates_without_decision_facts"]
        if without_facts:
            noun = "candidate has" if without_facts == 1 else "candidates have"
            _print_line(
                f"{without_facts} {noun} no decision-supporting facts. "
                "This release cannot give a unique recommendation. Type done at any time "
                "to inspect the evidence gathered so far.")
            if progress.get("decision_gap_candidates"):
                example = progress["decision_gap_candidates"][0]
                _print_line(f"Inspect the gap for {example['name']} with 'assess {example['id']}'.")
        requested = None
        last_menu = None
        narrowed = False
        deferred = False
        scope_hint_shown = False
        early_periods = ()

        def defer_terms():
            nonlocal deferred
            deferred = True
            _print_line("Automatic checks for new answers deferred for this interview. "
                        "Existing decisions are unchanged. Use 'check conflict topics' for open checks or "
                        "'resume terms' for future answers.")

        while True:
            # Every edit returns the next adaptive question with the count.
            # Browsing and comparison leave this session state unchanged.
            question = requested or progress["next_question"]
            if question is not None:
                last_menu = None
            requested = None
            if session.topics_first and question and question.get("kind") == "applicability":
                _print_line("Scope details remain unresolved. No further distinguishing topic is pending.")
                if not scope_hint_shown:
                    early_periods = _scope_grant_hint(session)
                    scope_hint_shown = True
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
                menu = (session.checkpoint(), count, optional, session.topics_first)
                if last_menu == menu:
                    _print_line(f"{count} candidates remain. Type 'menu' to repeat the review options.")
                else:
                    last_menu = menu
                    _print_line(f"{count} candidates remain. "
                                "No further selected question separates them.")
                    if optional:
                        _print_line("A mandatory requirement may still rule out all remaining candidates.")
                        for item in _terminal_safe_data(optional):
                            _print_line(f"  ask {item['id']}  {item['question']}")
                    if count and next(session.conflict_checks(), None):
                        _print_line("An open term could rule out a candidate. Type 'check conflict' or 'check conflict for ID'.")
                    if count and next(session.grant_checks(), None):
                        _print_line("Check whether a permission covers your needs with 'check grant' or 'check grant for ID'.")
                        _show_leading_grant_checks(session, previous=early_periods)
                        early_periods = ()
                        _print_line("Search with 'check grant leaders periods' or 'check grant leaders scope TEXT'.")
                    if count == 0:
                        for line in _revision_lines(_terminal_safe_data(session.result()["revision_options"])):
                            _print_line(line)
                response = _read_line("Ask a question, revise an answer, remove it, type generate, or type done:")
                if response == "menu":
                    last_menu = None
                    continue
            if response in {"done", "done detailed"}:
                detailed = response == "done detailed"
                break
            if response in {"defer terms", "resume terms"} and response not in (question or {}).get("options", ()):
                if response == "defer terms":
                    defer_terms()
                else:
                    deferred = False
                    _print_line("Automatic checks resumed for new answers. Earlier checks remain open.")
                requested = question
                continue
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
            if response.startswith("evidence ") and response not in (question or {}).get("options", ()):
                phrase = response.partition(" ")[2]
                key = None
                if phrase.startswith("on "):
                    key, _, phrase = phrase[3:].partition(" ")
                if not phrase.strip() or key is not None and key not in session.definitions:
                    _print_line("Use 'evidence TEXT' or 'evidence on ATTRIBUTE TEXT' with a known attribute.")
                else:
                    _browse_candidates(session, "", catalog, provenance, evidence=phrase, attribute=key)
                requested = question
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
                    if focus and pieces[1:] == ["requirement", "--attribute"]:
                        pieces.pop()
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
                    progress = session.progress()
                    _print_line(str(error))
                continue
            if (response in ("check conflict", "check grant")
                    or response.startswith(("check conflict ", "check grant "))) and response not in (
                    question or {}).get("options", ()):
                try:
                    progress = _check_conflict(session, response) or progress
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
            if ((response == "conditional text" or response.startswith("conditional text "))
                    and "conditional" in question["options"] and response not in question["options"]):
                try:
                    conditions = _typed_conditions(response.removeprefix("conditional text"))
                except DataError as error:
                    _print_line(str(error))
                    requested = question
                    continue
                state, context = "conditional", {}
            elif (response.startswith("conditional from ") and "conditional" in question["options"]
                    and response not in question["options"]):
                source = response.removeprefix("conditional from ").strip()
                conditions = session.condition_texts().get(source)
                if not conditions:
                    _print_line("Choose an active answer with conditions. Type /conditions to see available text.")
                    requested = question
                    continue
                state, context = "conditional", {}
                _print_line(_copied_condition_notice(source, conditions, previous_copy))
                previous_copy = tuple(conditions)
            else:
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
            # New answers cannot need a second exclusion. Revising an earlier
            # answer can restore an edition, so revision paths use the full set.
            remaining = None
            if not deferred and strength == "mandatory" and progress["candidate_count"] < progress["population_count"]:
                remaining = session.remaining_ids()
                if not narrowed:
                    _print_line("New questions review only remaining editions. If edits bring an edition "
                                "back, use 'check conflict' to review its open terms.")
                    narrowed = True
            confirmation = None
            if not deferred:
                confirmation = _review_opposing_terms(snapshot, question["id"], state, strength,
                                                      conditions, context, remaining=remaining, defer=defer_terms)
            progress = session.answer(question["id"], state, strength=strength,
                                      conditions=conditions, context=context,
                                      applicability_confirmation=confirmation)
            _print_line(f"{progress['candidate_count']} candidates remain.")
    if assess is not None:
        identifiers = assess if isinstance(assess, list) else [assess]
        if len(identifiers) > 1:
            batch = session.assess_candidates(identifiers)
            for detail in batch["assessments"]:
                _attach_text_options(catalog, detail["candidate"], provenance)
            return batch, None if args.json else _format_assessments(batch)
        assessment = session.assess_candidate(identifiers[0])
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
    human = _format_selection(result, detailed=detailed)
    if provenance.get("legacy_question_vocabulary"):
        result["catalog_status"] = "unqualified-question-vocabulary; no selected licensing facts"
        human += ("\nThis qualified release predates the question catalog; "
                  "no license attribute or reusable clause is selected.")
    if save is not None:
        result["saved_session"] = _save_session(session, save)
        human += "\nChoose inputs saved to " + _terminal_safe_text(str(save))
    return result, human


def _offered_generation_scopes(library):
    from .generation_engine import offered_contexts
    return [tuple(context.items()) for context in offered_contexts(library)]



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
    from .generation_engine import scope_package_guidance
    guidance = scope_package_guidance(library, scopes)
    if guidance:
        _print_line("Package prompts describe starting options. Check the full terms before confirming.")
    for number, label in enumerate(_scope_menu_rows(scopes), 1):
        _print_line(f"  {number}. {label}")
        for item in guidance:
            if item["context"] == dict(scopes[number - 1]):
                _print_line(_terminal_safe_text(f"     [{item['package_rule']}] {item['message']}"))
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


def _show_proposed_confirmations(proposal):
    if proposal.get("required_confirmations"):
        _print_line("These choices would require confirmation before rendering. Nothing has been confirmed.")
        for item in proposal["required_confirmations"]:
            _print_line(_terminal_safe_text(_generation_notice(item)))


def _show_checked_templates(preview):
    core = preview.get("core_templates", {})
    extras = preview.get("extension_templates", {})
    if core:
        _print_line("Read each choice within these terms. Check who qualifies, when it applies "
                    "and what exceptions remain. Fields are unfilled.")
    for key in preview["member_clauses"]:
        if key in preview.get("replacement_templates", {}):
            continue
        if key in core:
            label, text = "Core wording", core[key]
        elif key in extras:
            label, text = "Optional wording", extras[key]
        else:
            continue
        _print_line(_terminal_safe_text(f"{label} template [{key}]"))
        _print_line(_terminal_safe_text(text, preserve_newlines=True))


def _package_permission_lines(preview):
    effects = preview.get("permission_effects", ())
    if not effects:
        return []
    return ["The proposed grant includes these uses even if you skip their questions."] + [
        _terminal_safe_text(f"  {effect['attribute']} — {_generation_notice(effect)}")
        for effect in effects]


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


def _show_restored_details(session, key):
    parameters = session.answers[key].get("parameters")
    if parameters:
        _print_line(f"  Active details for {key}: " + json.dumps(
            parameters, ensure_ascii=False, sort_keys=True, allow_nan=False))


def _show_generation_resume(session):
    _print_line("Draft inputs restored. Review the draft and confirm any declarations again.")
    status = session.answer_status()
    for key in sorted(status["active"]):
        _show_restored_details(session, key)
    if status["suspended"]:
        _print_line("Saved answers still set aside: " + ", ".join(status["suspended"]))
    for risk in session.analyze()["risks"]:
        _print_line(_generation_notice(risk))


def _show_generation_update(session, update):
    for key in update.get("cleared_answers", ()):
        _print_line(f"Cleared {key} because the scope changed.")
    for key in update.get("suspended_answers", ()):
        _print_line(f"Set aside your earlier answer to {key}. It no longer applies.")
    for key in update.get("restored_answers", ()):
        decision = session.answers[key]["decision"]
        _print_line(f"Restored {key} [{decision}]  {session.by_id[key].question}")
        _show_restored_details(session, key)
        _print_line(f"Use revise {key} <state> or remove {key} to change it.")
    for notice in update["new_notifications"]:
        _print_line(_generation_notice(notice))


def _screen_draft_text(catalog, snapshot, entities, package):
    """Discover exact representation digests independently of selected equivalence mappings."""
    if package.get("status") != "ready" or snapshot.qualification != "selected-sces":
        return None
    digest = sha256(package["LICENSE"].encode("utf-8")).hexdigest()
    require(digest == package["provenance.json"]["license_sha256"],
            "existing text search requires the reviewed LICENSE digest")
    by_id = {entity["id"]: entity for entity in entities}
    matches = []
    total = covered = checked = 0
    for candidate in sorted(snapshot.candidates, key=lambda c: c.id):
        if candidate.kind != "license" or candidate.state != "active":
            continue
        total += 1
        entity = by_id.get(candidate.id)
        if not entity:
            continue
        routes = catalog.edition_text_routes(entity, catalog.text_options(candidate.identifiers),
                                             catalog.publisher_sources(entity))
        covered += bool(routes)
        checked += len(routes)
        for route in routes:
            if route["sha256"] == digest:
                matches.append({"candidate_id": candidate.id, "name": candidate.name,
                                "edition": candidate.edition, **route})
    return {"license_sha256": digest, "active_editions": total, "editions_checked": covered,
            "editions_without_route": total - covered, "routes_checked": checked, "matches": matches}


def _draft_screen_lines(screen):
    lines = [f"Compared LICENSE with {screen['routes_checked']} catalog digests across "
             f"{screen['editions_checked']} of {screen['active_editions']} active editions."]
    if not screen["matches"]:
        lines.append("No matching digest found among those representations. Similar terms remain possible.")
    for match in _terminal_safe_data(screen["matches"]):
        ref = match["crosswalk_claim"]
        lines.append(f"Matching digest for {match['name']} [{match['candidate_id']}] "
                     f"({match['kind']}, {match['identifier']}, crosswalk {ref['id']}@{ref['revision']}). "
                     f"Inspect with --compare-profile {match['candidate_id']}.")
    if screen["matches"]:
        lines.append("A matching digest alone establishes neither legal equivalence nor reuse rights.")
    return lines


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


def _draft_risk_lines(risks):
    """Show each shared wording decision once, retaining its clause-level evidence."""
    groups = {}
    for risk in risks:
        identifier = risk.get("id", "")
        claim = risk.get("claim")
        qualification = risk.get("qualification")
        if (risk.get("kind") == "risk" and identifier.startswith("wording-risk:")
                and qualification in ("selected-sces", "synthetic")
                and risk.get("decision_sha256") and risk.get("text_sha256")
                and isinstance(claim, dict) and "id" in claim and "revision" in claim):
            key = (risk["decision_sha256"], qualification, risk["message"])
            groups.setdefault(key, []).append(risk)
        else:
            yield _generation_notice(risk)
    for (digest, qualification, message), affected in groups.items():
        label = "Selected SCES" if qualification == "selected-sces" else "Test fixture"
        yield f"{label} wording risk decision [{digest}]: {message}"
        for risk in affected:
            clause = risk["id"].removeprefix("wording-risk:")
            claim = risk["claim"]
            yield f"  {clause} [{claim['id']}@{claim['revision']}]"


def _preview_pending_terms(session, question, shown):
    """Show the current package once per interactive context, including after resume."""
    if question["kind"] != "attestation":
        return shown
    basis = sha256(encode({
        "catalog": session.library.confirmation_digest,
        "knowledge": session.knowledge_revision,
        "qualification": session.knowledge_qualification,
        "context": session.context, "category_answers": session.category_answers,
        "answers": session.answers, "variables": session.variables,
    })).hexdigest()
    if basis != shown:
        _preview_generation_choices(session, question, templates_only=True)
    return basis


def _preview_generation_choices(session, question, *, templates_only=False):
    """Let the author inspect the selected templates before making a declaration."""
    with session.library.composition_guard():
        package = session.package()
        if not templates_only:
            _preview_generation(package)
        review = package["review.json"]
        if (not question or question["kind"] != "attestation"
                or package["status"] != "incomplete"
                or review["unsupported_provisions"] or review["clause_conflicts"]
                or not review["issues"]
                or any(item["kind"] != "missing-attestation" for item in review["issues"])):
            return package
        if session.knowledge_qualification != "selected-sces" and not session.library.synthetic:
            return package
        clauses = [session.library.clauses[row["id"]] for row in package["provenance.json"]["clauses"]]
        if (not clauses or session.next_question() != question
                or not all(session.library._reuse_current(clause) for clause in clauses)):
            return package
        _print_line("Templates for the pending declarations. Fields are unfilled. "
                    "This preview cannot be installed and confirms nothing.")
        for clause in clauses:
            _print_line(_terminal_safe_text(f"Template [{clause['id']}]"))
            _print_line(_terminal_safe_text(clause["text"], preserve_newlines=True))
        return package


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
    for item in review["issues"]:
        _print_line(_generation_notice(item))
    for line in _draft_risk_lines(review["risks"]):
        _print_line(line)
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
                        + (value if isinstance(value, str) else encode(value).decode("utf-8")))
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
    if question["kind"] == "attestation":
        if question.get("authority_notice"):
            _print_line(question["authority_notice"])
        _print_line("Type 'preview' to inspect the available templates before confirming.")
        variables = question.get("applied_variables", session.variables)
        for name, label in (("OFFEROR_NAME", "Offeror"), ("RELEASE_ID", "Release")):
            if name in variables:
                _print_line(_terminal_safe_text(f"{label}: {variables[name]}"))
        for name in sorted(variables.keys() - {"OFFEROR_NAME", "RELEASE_ID", "COVERED_ROWS"}):
            _print_line(_terminal_safe_text(f"{name}: " + json.dumps(variables[name], ensure_ascii=False)))
    if question["kind"] == "attestation" and "COVERED_ROWS" in variables:
        files = variables["COVERED_ROWS"].split("\n")
        _print_line(f"Covered files: {len(files)}")
        if not session.attestations or "copyright_grant" in question.get("question_ids", ()):
            for i, path in enumerate(files, 1):
                _print_line(f"  [{i}] {path}")
            _print_line("To correct the list, use revise variable:COVERED_ROWS <value>.")
    _print_line(question.get("text", question.get("question", "")))
    if question.get("condition_choices"):
        _print_line("Available wording for this scope. Enter an exact phrase if it fits. "
                    "The full combination still needs checking.")
        for value in question["condition_choices"]:
            _print_line("  " + value)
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
        if question["id"] in {"unsupported:composition", "resolve:composition"}:
            _print_line("Use 'packages' or 'extensions' to check whether changing one answer "
                        "would select an available sequence. Keep any requirements that still apply.")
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


def _focus_references(report, findings):
    """Keep only third-edition links originating in this view of the existing edition."""
    claims = [finding.get("claim") for finding in findings if finding.get("claim")]
    linked = []
    for item in report.pop("related_evidence", ()):
        origins = [ref for ref in item["referenced_by"] if ref in claims]
        if origins:
            linked.append({**item, "referenced_by": origins})
    if linked:
        report["related_evidence"] = linked


def _focus_generation_profile(report, attribute, snapshot=None):
    if attribute is None:
        return report
    if "choose_evaluations" in report:
        report = {**report, "choose_evaluations": [
            row for row in report["choose_evaluations"] if row["answer"]["attribute_id"] == attribute]}
    rows = [row for row in report["decisions"] if row["attribute_id"] == attribute]
    extra = [row for row in report.get("additional_permissions", ()) if row["attribute_id"] == attribute]
    other = [row for row in report.get("other_edition_terms", ()) if row["attribute_id"] == attribute]
    observations = [row for row in report.get("other_edition_observations", ()) if row["attribute_id"] == attribute]
    if not (rows or extra or other or observations) and any(
            term["topic"] == attribute for key in ("context_terms", "version_elections")
            for term in report.get(key, ())):
        draft, edition, field = _focus_context({}, report, attribute)
        _focus_references(edition, edition[field])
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
                              "physical-object-code-source-option",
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
        filters = [key for key in ("mark_changes", "share_modifications", "redistribute_binary",
                                   "provide_license_text_with_copies") if key in available]
        if filters:
            focused["related_notice_attributes"] = filters
    if (related and report.get("knowledge_qualification") == "selected-sces" and report.get("license_sha256")
            and rows and rows[0]["draft_decision"] == "require" and rows[0].get("rendered_clauses")):
        # Additional triggers describe only this edition, never the draft.
        topics = {"physical-object-code-source-option", "modified-interface-notices",
                  "offer-modified-version-corresponding-source-to-interacting-remote-users"}
        terms = [term for term in report.get("context_terms", ())
                 if term["topic"] in related and term["topic"] in topics and term.get("claim")]
        findings = []
        if attribute == "preserve_copyright_notice":
            for field in ("decisions", "additional_permissions", "other_edition_terms", "other_edition_observations"):
                for row in report.get(field, ()):
                    if row["attribute_id"] in {"mark_changes", "share_modifications"} and row["facts"]:
                        findings.append({"attribute_id": row["attribute_id"], "facts": row["facts"]})
        if terms or findings:
            focused["related_edition_evidence"] = {"context_terms": terms, "attributes": findings}
    _link_source_records(focused, snapshot, attribute)
    # Preserve restrictions in the very same rendered grant. Sharing a
    # clause is a navigation link, not proof of a legal dependency.
    if report.get("license_sha256") and (extra or (rows and rows[0]["draft_decision"] == "permit")):
        linked = set((rows or extra)[0].get("rendered_clauses", ()))
        limits = []
        for decision in report["decisions"]:
            if decision["draft_decision"] not in ("prohibit", "conditional"):
                continue
            common = [key for key in decision.get("rendered_clauses", ()) if key in linked]
            if common:
                limits.append({"attribute_id": decision["attribute_id"],
                               "draft_decision": decision["draft_decision"],
                               "rendered_clauses": common})
        if limits:
            focused["same_clause_limits"] = limits
            keys = {item["attribute_id"] for item in limits}
            focused["same_clause_confirmations"] = [
                item for item in report.get("draft_confirmations", ())
                if attribute not in item["question_ids"] and keys.intersection(item["question_ids"])]
    _focus_references(focused, (rows or extra or other or observations)[0].get("facts", ()))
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
    related = report.get("related_edition_evidence", {})
    groups = {item["attribute_id"]: list(item["facts"]) for item in related.get("attributes", ())}
    for term in (*related.get("context_terms", ()), *report.get("related_context_terms", ())):
        groups.setdefault(term["topic"], []).append(term)
    extra = [{"topic": key, "right": {"facts": facts}} for key, facts in groups.items()]
    _publisher_passages(catalog, {"right": {**report, "compared_as": alias},
                                  "knowledge_qualification": report["knowledge_qualification"]},
                        [row, *extra], ("right",))
    report.pop("related_edition_legal", None)
    if extra:
        report["related_edition_legal"] = [{"topic": item["topic"], "edition": item["legal"]["right"]}
                                           for item in extra]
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
    _related_passages(catalog, report)


def _draft_notice_lines(comparison):
    """Keep literal navigation separate from qualified draft passages."""
    labels = {"mark_changes": "Changed-file", "patent_grant": "Patent",
              "trademark_use": "Trademark or mark", "promotional_name_use": "Promotional name"}
    topics = []
    for field in ("other_edition_terms", "other_edition_observations"):
        for row in comparison.get(field, ()):
            matches = row.get("draft_wording_matches")
            key = row["attribute_id"]
            if not matches or key not in labels:
                continue
            if not comparison.get("focused_attribute"):
                topics.append(key)
                continue
            if comparison["focused_attribute"] != key:
                continue
            caveat = ("No qualified draft finding establishes which changes trigger a notice."
                      if key == "mark_changes" else
                      "This search cannot establish a grant, prohibition, waiver or omission.")
            lines = [f"{labels[key]} wording in LICENSE. These are text matches only. " + caveat]
            for match in matches:
                label = _terminal_safe_text(f"{match['clause_id']}@{match['version']}")
                lines.append(f"  {label} (UTF-8 bytes {match['start']} to {match['end']}, end excluded)")
                lines.append("    " + _terminal_safe_text(match["text"]))
            return lines
    if topics:
        links = ", ".join("--compare-attribute " + key for key in sorted(topics))
        return ["Check wording in the draft with " + links + " (one at a time). "
                "The effect of that wording is unassessed."]
    return []


def _draft_restriction_overview(view, *, evidence=()):
    """Contrast linked draft choices with scoped permissions, without inferring overlap."""
    if (view.get("focused_attribute") or view.get("focused_context") or "legal" in view or not view.get("license_sha256")
            or view.get("comparison_basis") != "rendered_specification"
            or view.get("knowledge_qualification") != "selected-sces"):
        return []
    actions = {
        "redistribute_source": "sharing source code",
        "redistribute_binary": "shipping compiled copies",
        "share_modifications": "sharing modified copies",
        "commercial_redistribution": "redistributing commercially",
        "hosted_service_use": "hosting the software for others",
    }
    groups = {}
    for row in view["decisions"]:
        key = row["attribute_id"]
        facts = row["facts"]
        if (key not in actions or row["draft_decision"] != "prohibit" or not row.get("rendered_clauses")
                or not facts or not all(f.get("qualification") == "selected-sces" and (f.get("claim") or {}).get("id")
                    and f["state"] in {"permit", "conditional"}
                    and (f.get("projection") or {}).get("source_predicate") == "permission"
                    for f in facts)):
            continue
        groups.setdefault(tuple(row["rendered_clauses"]), []).append(key)
    if not groups:
        return []
    lines = ["Restrictions to check before adopting this draft"]
    for clauses, keys in groups.items():
        lines.append("  Your draft choices restrict the following activities under "
                     + ", ".join(clauses) + ".")
        for key in keys:
            lines.append(f"    {actions[key].capitalize()} [--compare-attribute {key}]")
    lines.append("The existing edition supports these activities in its own scope, possibly through "
                 "a broader grant. Check the conditions and exceptions below before relying on either "
                 "text. The scopes may differ.")
    restricted = {identifier for group in groups for identifier in group}
    for unit in evidence:
        if unit["id"] not in restricted or "license_utf8_range" not in unit:
            continue
        span = unit["license_utf8_range"]
        lines.append("  Check who may act, for what purpose, what sharing remains possible and "
                     "when permission ends. The decision labels below cannot express every exception.")
        activity = view.get("draft_context", {}).get("activity")
        if activity == "private-evaluation":
            lines.append("  [Reading guide] Does the grant cover production or only an acquisition decision? "
                         "Check the start date, deadline and any event ending permission early.")
        elif activity == "private-internal":
            lines.append("  [Reading guide] Which internal operations and development activities qualify? "
                         "Check when correction is possible and what happens after another violation.")
        lines.append(f"  Terms in LICENSE [{_terminal_safe_text(unit['id'])}@{_terminal_safe_text(unit['version'])}, "
                     f"UTF-8 bytes {span['start']} to {span['end']}, end excluded]")
        wording = _terminal_safe_text(unit["rendered_text"], preserve_newlines=True)
        lines.extend("    " + line for line in wording.split("\n"))
    return lines


def _draft_distribution_overview(view, *, private_mit=False):
    """Index rendered distribution duties without resolving mismatched scopes."""
    if (view.get("focused_attribute") or view.get("focused_context") or "legal" in view
            or not view.get("license_sha256") or view.get("comparison_basis") != "rendered_specification"
            or view.get("knowledge_qualification") != "selected-sces"):
        return []
    actions = {
        "source_disclosure": "Make source available",
        "preserve_copyright_notice": "Keep copyright notices",
        "provide_license_text_with_copies": "Include the license text with copies",
        "provide_coverage_statement": ("Check who must identify the covered material and supply the coverage "
                                       "statement. Keeping a copyright notice alone does not answer that question"),
    }
    rows = {row["attribute_id"]: row for row in view["decisions"]
            if row["draft_decision"] == "require" and row.get("rendered_clauses")}
    lines = []
    for key, action in actions.items():
        if key not in rows:
            continue
        row = rows[key]
        states = {fact["state"] for fact in row["facts"]}
        if private_mit and key == "provide_coverage_statement" and states == {"not_addressed"}:
            recipient = view["rendered_fields"]["RECIPIENT_ID"]
            action = (f"When offering the software, the draft requires the offeror to give {recipient} the "
                      "complete offer, including the readable coverage statement and a written record identifying "
                      "both parties, the release and any evaluation workflow")
            finding = ("MIT has no equivalent express delivery duty. Its copyright and permission notices still "
                       "apply to copies or substantial portions. Actual delivery, adequacy of the record and "
                       "authority remain unverified.")
        elif states == {"explicit_absence"}:
            finding = "The recorded text lacks this express duty in the assessed scope."
        elif states == {"not_addressed"}:
            finding = "The existing license leaves this question open."
        elif states == {"require"}:
            finding = "The edition also states a duty. Check its triggers and exceptions."
        elif states == {"conditional"}:
            finding = "The edition has conditions to check before relying on this term."
        else:
            finding = "Review the individual findings. A corresponding duty is uncertain."
        lines.append(f"  {action}. {finding} [--compare-attribute {key}]")
    if not lines:
        return []
    return ["Selected draft requirements. Check which party acts and what triggers each requirement.",
            *lines, "These are wording checks. They do not establish the same scope or legal effect. "
            "Silence establishes neither permission nor a waiver."]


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
    if any(f["state"] in {"explicit_absence", "not_addressed"} for f in row["facts"]):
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


def _rendered_field_lines(comparison):
    fields = comparison.get("rendered_fields")
    if not fields or not comparison.get("license_sha256"):
        return []
    lines = ["Details used in this draft only. Check who and what the offer covers."]
    for key, value in sorted(fields.items()):
        if key == "COVERED_ROWS":
            paths = value.split("\n")
            lines.append(f"  Covered files relative to the release root ({len(paths)})")
            lines.extend("    " + _terminal_safe_text(path) for path in paths[:3])
            if len(paths) > 3:
                lines.append(f"    {len(paths) - 3} more. See the full list in LICENSE.")
        else:
            label = key.replace("_", " ").capitalize()
            lines.append("  " + _terminal_safe_text(f"{label}: {value}"))
    return lines


def _party_check(view):
    context = view.get("draft_context") or {}
    if (context.get("rights-holder") == "requesting-individual-owner-to-rights-held"
            and context.get("activity") in {"private-evaluation", "private-internal"}
            and view.get("draft_confirmations")):
        lines = []
        prefix = "original-private-v2-" + context["activity"].removeprefix("private-")
        grant = next((u for u in view.get("draft_evidence", ()) if u.get("id") == prefix + "-grant"), {})
        if ("the parties, release and any evaluation workflow identified in their written delivery record"
                in grant.get("rendered_text", "") and any(
                    item.get("rule_id") == prefix + "-authority" and "both organizations" in item.get("message", "")
                    for item in view["draft_confirmations"])):
            lines.append("The draft requires the written delivery record to identify both parties "
                         "(offeror and recipient organization), the release and any evaluation workflow. "
                         "The confirmation says “both organizations”. Resolve that discrepancy before relying on it.")
        lines.append("Check party identity before relying on this draft. The selected rights holder is an "
                "individual. If the delivery record identifies an organization as offeror, confirm "
                "who holds the rights and who can grant them. The comparison cannot resolve that mismatch.")
        return lines
    return []


def _private_draft_basis(comparison):
    """Pair confirmed choices and rendered terms with linked edition evidence."""
    if (comparison.get("draft_status") != "ready" or comparison.get("knowledge_qualification") != "selected-sces"
            or "legal" in comparison
            or comparison.get("comparison_basis") != "rendered_specification"
            or any(comparison.get(k) for k in ("focused_attribute", "focused_context", "legal", "choose_evaluations",
                                               "additional_permissions", "inherent_effects"))):
        return None
    activity = (comparison.get("draft_context") or {}).get("activity")
    if activity not in {"private-evaluation", "private-internal"}:
        return None
    # Only these three-unit templates have this paragraph structure.
    prefix = "original-private-v2-" + activity.removeprefix("private-") + "-"
    units = comparison.get("draft_evidence", ())
    if [u["id"] for u in units] != [prefix + k for k in ("grant", "risk", "coverage")]:
        return None
    payload = bytearray()
    for unit in units:
        raw = unit["rendered_text"].encode()
        if (unit["version"] != "0.1.0" or sha256(raw).hexdigest() != unit.get("rendered_sha256")
                or unit.get("license_utf8_range") != {"start": len(payload), "end": len(payload) + len(raw)}):
            return None
        payload.extend(raw + b"\n\n")
    if sha256(payload[:-1]).hexdigest() != comparison.get("license_sha256"):
        return None
    paragraphs = units[0]["rendered_text"].split("\n\n")
    if len(paragraphs) != (6 if activity == "private-evaluation" else 7):
        return None
    view = _terminal_safe_data(comparison)
    confirmations = {item["rule_id"]: item["message"] for item in view.get("draft_confirmations", ())}
    if (len(view.get("draft_confirmations", ())) != 3
            or any(not item["message"] or not item.get("rule_sha256") or not item.get("basis_sha256")
                   or not (item.get("qualification") or {}).get("revision")
                   or item["qualification"].get("id") != item["rule_id"] + "-composition-requirement"
                   for item in view.get("draft_confirmations", ()))
            or set(confirmations) != {prefix + key for key in ("authority", "copies", "limits")}):
        return None
    rows = {r["attribute_id"]: r for r in view["decisions"]}
    prohibited = {"redistribute_binary", "redistribute_source", "commercial_redistribution",
                  "share_modifications", "hosted_service_use"}
    permitted = {"use_software", "commercial_use", "modify_software"}
    required = {"provide_coverage_statement", "termination_for_breach", "liability_limit", "warranty_disclaimer"}
    if set(rows) != prohibited | permitted | required or len(rows) != len(view["decisions"]):
        return None
    for key, row in rows.items():
        expected = "prohibit" if key in prohibited else "permit" if key in permitted else "require"
        if (row["draft_decision"] != expected or len(row["facts"]) != 1 or not row.get("rendered_clauses")
                or row.get("draft_parameters") or not row["facts"][0].get("claim")):
            return None
        fact = row["facts"][0]
        role = "risk" if key in {"warranty_disclaimer", "liability_limit"} else "grant"
        if (row["rendered_clauses"] != [prefix + role] or fact.get("qualification") != "selected-sces"
                or (key in prohibited | permitted and (fact["state"] not in {"conditional", "permit"}
                    or (fact.get("projection") or {}).get("source_predicate") != "permission"))):
            return None
    gaps = ("provide_coverage_statement", "termination_for_breach")
    if any(rows[k]["facts"][0]["state"] != "not_addressed" for k in gaps):
        return None
    terms = {t["topic"]: t for t in view.get("context_terms", ())}
    topics = {"reuse-and-sale", "notice-content", "organizational-scope", "default-warranty",
              "damages-coverage", "copyright-duration"}
    if (not topics <= terms.keys() or len(terms) != len(view.get("context_terms", ()))
            or any(not terms[key].get("sources") for key in topics)):
        return None

    return view, rows, terms, paragraphs, activity, units


def _private_mit_notes(view, rows, terms, paragraphs, activity, units):
    """Reading aids for the retained OSI response and the two checked draft forms."""
    digest = "sha256:b67e5882b04bbc343a9a2ec2fd9b8d04731086d9f63243ce130e238b1a1d03c2"
    if (view.get("edition") != "osi-mit-reference-form"
            or units[1]["rendered_sha256"] != "36e731e7562ef90ee32b27eb42f5448a295c5c88158f986a07aa9e64624e3403"
            or any(u.get("qualifications", {}).get("composition") !=
                   {"id": u["id"] + "-composition", "revision": 1, "kind": "claim"} for u in units)):
        return {}
    # Bind the complete grant with only its two variable positions restored.
    # A party name can itself occur in other paragraphs.
    fields = view.get("rendered_fields") or {}
    template = paragraphs.copy()
    for index, prefix, key in (
            (0, "The offeror identifies the recipient organization as ", "RECIPIENT_ID"),
            (4, "The organization may use these permissions only to decide whether to acquire "
                "the software for workflow ", "WORKFLOW_ID")):
        if index == 4 and activity == "private-internal":
            continue
        value = fields.get(key)
        if not value or not template[index].startswith(prefix + value):
            return {}
        template[index] = prefix + "{{" + key + "}}" + template[index][len(prefix + value):]
    expected = {"private-evaluation": "3e8373805d92e58a56268f530f1676db16e1953549f1f70bed7d4fd910ec3770",
                "private-internal": "5f25ccfd327f248f23dfa5867b33118665e81f604d49bff9ff593f9839466aaa"}
    if sha256("\n\n".join(template).encode()).hexdigest() != expected[activity]:
        return {}

    def bound(record, identifier):
        return (record.get("claim", {}).get("id") == identifier
                and record["claim"].get("revision") == 1
                and record.get("scope", {}).get("provenance") == digest
                and record["scope"].get("edition") == view["edition"]
                and any(s.get("basis") == {"id": "mit-osi-reference-record-395-terms", "kind": "source", "revision": 3}
                        and s.get("claim") == record["claim"] and digest in s.get("citation", {}).get("locator", "")
                        for s in record.get("sources", ())))

    for topic in ("copyright-duration", "notice-content", "reuse-and-sale", "default-warranty", "damages-coverage"):
        if not bound(terms[topic], "osi-mit-context-" + topic):
            return {}
    for key in ("provide_coverage_statement", "termination_for_breach", "hosted_service_use"):
        fact = rows[key]["facts"][0]
        if (not bound(fact, "mit-osi-complete-20261216-" + key.replace("_", "-") + "-source-term")
                or (key != "hosted_service_use"
                    and (fact.get("projection") or {}).get("source_predicate") != "explicit-absence")):
            return {}
    if activity == "private-evaluation":
        workflow = fields["WORKFLOW_ID"]
        purpose = (f"Evaluate only to decide whether to acquire the software for {workflow}. "
                   "Business procurement is allowed, production is forbidden. Day 31 is the last permitted "
                   "day unless permissions end earlier. A recipient violation ends them immediately.")
        workflow_note = "Verify the workflow identifier against the written record."
    else:
        if fields.get("WORKFLOW_ID"):
            return {}
        purpose = "The draft allows the recipient's own internal operations, including ordinary commercial use."
        workflow_note = ("This internal draft specifies no evaluation workflow. The generic delivery reference "
                         "does not establish an evaluation restriction.")
    return {
        "use": purpose + " Only employees acting for the recipient on systems it exclusively controls may "
               "exercise these permissions. Commercial operation under MIT is an interpretation of its broad "
               "grant, subject to notices. [osi-mit-context-reuse-and-sale@1]",
        "hosting": "MIT does not separately address hosting or network access. Applying its use grant to hosting "
                   "is an interpretation. The draft bars service for others even without copy transfer. Internal "
                   "hosting may fit only within the purpose, personnel, system and time limits.",
        "delivery": "MIT supplies YEAR and COPYRIGHT HOLDER placeholders. Its copy notice condition specifies "
                    "no equivalent file inventory, workflow or written delivery record. " + workflow_note +
                    " Delivery and adequacy remain unverified. Offeror failure does not trigger recipient "
                    "termination under this draft. Other consequences remain open. [osi-mit-context-notice-content@1]",
        "end": "MIT specifies no breach termination, breach notice, cure, reinstatement or scheduled expiry "
               "procedure. Neither automatic termination nor continued permission follows from that silence. "
               "[osi-mit-context-copyright-duration@1]",
        "risk": "The draft expressly continues both the warranty and liability exclusions after permissions end, "
                "to the extent allowed by law. MIT has no express survival term. Actual continuation under MIT, "
                "comparative scope and enforceability remain open. [osi-mit-context-default-warranty@1, "
                "osi-mit-context-damages-coverage@1]",
        "source": "OSI record 395, terms revision 3, " + digest +
                  ". Raw response byte ranges, end excluded. Copyright [391,580), grant [617,1070), "
                  "notice [1072,1206), warranty and liability [1208,1688). Textual omissions refer to the "
                  "complete rendered form in that response. These ranges do not establish correspondence "
                  "with earlier captures. Different response hashes alone do not prove changed terms.",
    }


def _private_draft_overview(comparison):
    basis = _private_draft_basis(comparison)
    if not basis:
        return None
    view, rows, terms, paragraphs, activity, units = basis
    notes = _private_mit_notes(*basis)

    def cite(record):
        claim = record["claim"]
        return f"[{claim['id']}@{claim['revision']}]"

    def omission(key, subject):
        # An unknown draft effect or an empty cell cannot support a textual absence.
        matches = [row for row in view.get("other_edition_observations", ())
                   if row["attribute_id"] == key]
        if len(matches) != 1 or len(matches[0]["facts"]) != 1:
            return []
        fact, = matches[0]["facts"]
        if (fact.get("qualification") != "selected-sces" or fact.get("state") != "not_addressed"
                or (fact.get("projection") or {}).get("source_predicate") != "explicit-absence"
                or not view.get("edition") or fact.get("scope", {}).get("edition") != view["edition"]
                or not fact.get("sources") or not fact.get("claim")):
            return []
        return [f"{name} has no express answer on {subject} within the assessed scope. {cite(fact)}"]

    def grant_text(start, end=None):
        # Compute offsets before terminal escaping and count encoded bytes.
        preceding = sum(len(p.encode()) + 2 for p in paragraphs[:start])
        part = "\n\n".join(paragraphs[start:end])
        return (f"Draft grant [{preceding}, {preceding + len(part.encode())}) — "
                + _terminal_safe_text(part, preserve_newlines=True))

    name = view.get("compared_as") or view["name"]
    lines = [f"Draft comparison with {name} [{view['candidate_id']}]",
             f"Evidence: {view['knowledge_revision']} (selected-sces). LICENSE SHA-256 {view['license_sha256']}",
             view["effect_limit"],
             "", "Before you switch",
             notes.get("use", "Your draft choices restrict external distribution and hosting for others. "
                       "Check the employee exception and the existing grant before switching."),
             "Draft ranges are UTF-8 bytes in LICENSE, end excluded. See --detailed for your confirmations "
             "about authority, copies and limits. They do not establish copyright ownership.",
             ("Can you deploy in production? Check the evaluation window and immediate termination terms."
              if activity == "private-evaluation" else
              "Can you keep operating internally? Check the single correction window and later violations."),
             grant_text(4), grant_text(1, 2), grant_text(3, 4),
             notes.get("end", f"{name} leaves termination for breach open.") + " "
             + cite(rows["termination_for_breach"]["facts"][0]),
             *omission("reinstatement_after_cure", "restoring rights after correction"),
             "Silence does not establish permission, a waiver or equivalent terms."]

    # Only share an identical final limitation across these adjacent findings.
    # Compare original strings before terminal escaping can collapse differences.
    limited = ("notice-content", "default-warranty", "damages-coverage")
    tails = [t["limitations"][-1:] for t in comparison["context_terms"] if t["topic"] in limited]
    shared_limit = len(tails) == len(limited) and bool(tails[0]) and all(tail == tails[0] for tail in tails)

    def existing(topic):
        term = terms[topic]
        limits = term["limitations"]
        if shared_limit and topic in limited:
            limits = limits[:-1]
        lines.append(f"{name} — " + " ".join([term["statement"], *term["conditions"], *limits,
                                              cite(term)]))

    lines.extend(["", "Who may use, change and copy the software under the existing license?"])
    # Keep each statement with its own citation. Share qualifications only
    # when both ordered lists match before terminal escaping.
    scope_topics = ("copyright-duration", "organizational-scope")
    duration, organization = (next(t for t in comparison["context_terms"] if t["topic"] == topic)
                              for topic in scope_topics)
    if all(duration[k] == organization[k] for k in ("conditions", "limitations")) and (
            duration["conditions"] or duration["limitations"]):
        for topic in scope_topics:
            term = terms[topic]
            lines.append(f"{name} — {term['statement']} {cite(term)}")
        common = terms["copyright-duration"]
        lines.append("For both findings above — " + " ".join([*common["conditions"], *common["limitations"]]))
    else:
        for topic in scope_topics:
            existing(topic)
    # The contextual grant and individual permission findings can have
    # different bounds. Group only identical, unescaped qualification lists.
    permissions = ("commercial_use", "redistribute_binary", "hosted_service_use")
    originals = [row["facts"][0] for row in comparison["decisions"] if row["attribute_id"] in permissions]
    # Action labels distinguish activities. Do not assume a common work,
    # edition or other boundary when the retained scopes differ.
    bounds = [{k: v for k, v in f.get("scope", {}).items() if k not in {"activity", "licensing-attribute"}}
              for f in originals]
    if any(bound != bounds[0] for bound in bounds[1:]):
        return None
    shared_fields = {field for field in ("conditions", "limitations")
                     if all(f.get(field) == originals[0].get(field) for f in originals)}

    def qualifications(fact, shared):
        for field in ("conditions", "limitations"):
            if fact.get(field) and (field in shared_fields) == shared:
                lines.append(f"  {field.capitalize()}: " + " ".join(fact[field]))

    def permission(key, label):
        fact = rows[key]["facts"][0]
        lines.append(f"{name} {label} — {fact['statement']} {cite(fact)}")
        qualifications(fact, False)

    permission("commercial_use", "commercial use")
    lines.extend(["", "Can you ship copies or run a service for others?", grant_text(2, 3)])
    existing("reuse-and-sale")
    permission("redistribute_binary", "binary redistribution")
    permission("hosted_service_use", "hosted service use")
    lines.append(notes.get("hosting", "Applying general use language to hosting is an interpretation. Check for an "
                           "express service clause separately. Distinguish running a service "
                           "for your own staff from operating one for customers."))
    commercial = rows["commercial_use"]["facts"][0]
    if any(commercial.get(field) for field in shared_fields):
        lines.append(f"{name} qualifications for commercial use, binary redistribution and hosted service use")
        qualifications(commercial, True)
    lines.extend(omission("source_disclosure", "supplying source with copies"))
    lines.extend(omission("network_source_offer", "offering source to remote users"))
    lines.extend(["", "What must the offeror deliver when offering the software?",
                  grant_text(0, 1),
                  "Draft coverage — " + _terminal_safe_text(units[2]["rendered_text"], preserve_newlines=True),
                  *_party_check(view),
                  "What notices must accompany copies under the existing license? "
                  "Check this separately from the offeror's delivery duty."])
    existing("notice-content")
    lines.append("Check any copyright placeholders separately. A notice alone does not identify "
                 "every covered file, the delivery workflow or a written record of delivery.")
    lines.append(f"If you omit a required notice, the {name} findings leave both automatic termination "
                 "and continued permission unresolved.")
    lines.append(notes.get("delivery", f"{name} leaves a separate coverage statement unresolved.")
                 + " "
                 + cite(rows["provide_coverage_statement"]["facts"][0]))
    lines.extend(["", "Who bears the risk?", "Draft wording — " + view["draft_evidence"][1]["rendered_text"]])
    existing("default-warranty")
    existing("damages-coverage")
    lines.append(notes.get("risk", "Check which warranty and liability terms continue after termination. "
                           "A disclaimer alone does not settle that question."))
    if notes:
        lines.append(notes["source"])
    if shared_limit:
        lines.append(f"For {name} notice, warranty and liability findings — "
                     + terms["notice-content"]["limitations"][-1])
    lines.append("Check the exact edition, work coverage and authority. Findings may retain provisional "
                 "qualifications. See --detailed for source limitations and unresolved questions.")
    locator = terms["reuse-and-sale"]["sources"][0].get("citation", {}).get("locator")
    if locator:
        lines.append(f"  {name} grant — {locator}")
    lines.append("\nDraft references in LICENSE (UTF-8 bytes, end excluded)")
    for unit in view["draft_evidence"]:
        span = unit["license_utf8_range"]
        lines.append(f"  {unit['id']}@{unit['version']} [{span['start']}, {span['end']})")
    lines.extend(_source_record_lines(view, draft=True))
    lines.append("Use --detailed or interactive compare-detailed ID for all terms, limitations and unassessed "
                 "effects. Inspect one topic with --compare-attribute ID.")
    return "\n".join(lines)


def _rendered_choice(row):
    """Separate the requested decision from the scope of the operative clause."""
    choice = row["draft_decision"]
    key = row["attribute_id"]
    if choice == "prohibit":
        if key in {"share_modifications", "redistribute_binary", "redistribute_source",
                   "commercial_redistribution"}:
            return ("restriction requested. Check who may exchange copies, including any employee "
                    "exception, before treating this as a ban on all sharing.")
        return "restriction requested. Check the grant for its scope and exceptions."
    if choice == "require":
        if key == "termination_for_breach":
            return ("breach termination requested. Check the trigger, correction window, any immediate "
                    "termination and what survives. This choice alone does not establish automatic termination.")
        if key in {"warranty_disclaimer", "liability_limit"}:
            return "risk allocation requested. See the clause for its limits and exceptions."
        return "requested duty. Check who must act, when and under which conditions."
    return choice


def _format_generation_profile(comparison, *, detailed=False):
    notice = "The existing edition refers to separate terms. Their effect on the draft is unassessed."
    hint = "Check --compare-attribute network_source_offer for the AGPL 3 conditions."
    if not detailed and (overview := _private_draft_overview(comparison)):
        if comparison.get("related_evidence"):
            return "\n".join((overview, notice, hint))
        return overview
    view = _terminal_safe_data(comparison)
    summary = _draft_distribution_summary(view)
    restrictions = _draft_restriction_overview(view, evidence=() if detailed else comparison.get("draft_evidence", ()))
    confirmations = []
    if view.get("draft_confirmations") and not summary:
        confirmations.append("You confirmed these points for the draft. The comparison does not verify them "
                     "or establish that the existing license has the same terms.")
        for confirmation in view["draft_confirmations"]:
            confirmations.append(f"  [{confirmation['rule_id']}] {confirmation['message']}")
            if (view["draft_context"].get("activity") == "private-internal"
                    and confirmation["rule_id"] == "original-private-v2-internal-authority"
                    and "evaluation workflow" in confirmation["message"]):
                confirmations.append("  You selected internal use. The reference to an evaluation workflow "
                                     "in this confirmation does not change that selection.")
    basis = _private_draft_basis(comparison) if detailed else None
    notes = _private_mit_notes(*basis) if basis else {}
    opening = []
    if notes and basis[4] == "private-internal":
        grant = basis[5][0]["id"]
        opening = [
            f"Internal use and sharing [{grant}]",
            notes.pop("use"),
            "Those employees may exchange copies with one another solely for that purpose on those systems. "
            "Other transfers and access by contractors or affiliates are outside the grant.",
            "There is no scheduled expiry. Only recipient violations count, including employees acting for "
            "the recipient. Offending acts are never authorized. A violation alone does not end compliant "
            "use before receipt of the offeror’s first written notice identifying a violation.",
            "Receipt starts one 768-hour correction period. Compliant activities may continue. Further notices "
            "cannot extend or restart it. Correction completes at the first moment from receipt onward when all "
            "terms are met and all practicable steps have been taken to correct every violation’s effects so far. "
            "Completion by the deadline, even at receipt, preserves permissions and immediately uses up the opportunity.",
            "Incomplete correction at the deadline ends all permissions then. Any violation after completion ends "
            "all permissions immediately, even before that deadline, without another notice or correction period. "
            "Stop all activities relying on permissions when they end. [--compare-attribute termination_for_breach]",
            notes.pop("end"),
            "Identify the offeror and recipient organization in the written record. The grant does not require "
            "an organizational offeror. Verify party identity, copyright authority and actual delivery separately.",
        ]
        if confirmations:
            confirmations.insert(0, "Original confirmation wording follows. Its organizational assumption "
                                 "does not establish a condition in the rendered grant.")
    lines = [f"Draft comparison with {view['name']} [{view['candidate_id']}]",
             *_rendered_field_lines(comparison),
             *opening,
             *restrictions,
             *(confirmations if restrictions else []),
             *_draft_distribution_overview(view, private_mit=bool(notes)),
             *_draft_notice_lines(comparison),
             *summary,
             *(_source_record_lines(view, draft=True) if "legal" not in view else []),
             f"Edition: {view.get('edition') or 'unspecified'}",
             f"Knowledge: {view['knowledge_revision']} ({view.get('knowledge_qualification', 'unverified')})",
             "Draft scope: " + json.dumps(view["draft_context"], sort_keys=True, ensure_ascii=False),
             view["note"]]
    lines.extend(_party_check(view))
    if notes:
        lines.extend(["How the draft changes the terms", *notes.values()])
    if view.get("choose_evaluations"):
        lines.append("Existing edition under your Choose answers. These results apply only to the edition.")
        for evaluation in view["choose_evaluations"]:
            answer = evaluation["answer"]
            lines.append(f"  {answer['attribute_id']} ({answer['strength']}, {answer['state']}) "
                         f"[{evaluation['outcome']}]: {evaluation['reason']}")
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
    if view.get("same_clause_limits"):
        lines.append("Read this permission with the limits in the same draft wording.")
        for limit in view["same_clause_limits"]:
            key = limit["attribute_id"]
            status = "prohibited" if limit["draft_decision"] == "prohibit" else "conditional"
            lines.append(f"  {key.replace('_', ' ').capitalize()} is {status} in your draft choices. "
                         f"Inspect with --compare-attribute {key}.")
        for item in view["same_clause_confirmations"]:
            lines.append(f"  You confirmed this draft limit [{item['rule_id']}] {item['message']}")
    if not restrictions:
        lines.extend(confirmations)
    if "legal" in view:
        topic = view.get("focused_attribute") or view["focused_context"]
        rows = [{"attribute_id": topic, "classification": "legal effect unassessed",
                 "legal": {"left": view["legal"]["draft"], "right": view["legal"]["edition"]}}]
        cells = [(cell, comparison["legal"][side]) for side, cell in view["legal"].items()]
        for item, original_item in zip(view.get("related_edition_legal", ()),
                                       comparison.get("related_edition_legal", ()), strict=True):
            cells.append((item["edition"], original_item["edition"]))
            rows.append({"attribute_id": item["topic"], "classification": "separate edition condition",
                         "legal": {"left": {"excerpt_status": "unassessed", "references": [], "passages": []},
                                   "right": item["edition"]}})
        for item, original_item in zip(view.get("related_legal", ()), comparison.get("related_legal", ()), strict=True):
            cells.append((item["legal"]["related"], original_item["legal"]["related"]))
        for cell, raw_cell in cells:
            for safe, original in zip(cell["passages"], raw_cell["passages"], strict=True):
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
            "related_legal": view.get("related_legal", ()),
            "rows": rows}))
        return "\n".join(lines)
    context_limit = (
        "These findings describe the existing edition. The draft may address the same subject "
        "in a separate decision or clause, but its effect under these conditions is unassessed. "
        "No gain or loss is established."
    )
    if view.get("focused_context"):
        topic = view["focused_context"]
        classification = view["context_comparisons"][0]["classification"]
        lines.append(_CONTEXT_QUESTIONS.get(topic, topic.replace("-", " ").capitalize()))
        lines.append(f"{topic} [{classification}] · {context_limit}")
        lines.extend(_focused_term_lines(view))
    elif not view.get("focused_attribute"):
        topics = [row["topic"] for key in ("version_comparisons", "context_comparisons")
                  for row in view.get(key, ())]
        if topics:
            lines.append(context_limit)
            decisions = {row["attribute_id"] for row in view["decisions"] if "draft_decision" in row}
            for topic, attribute in (("default-warranty", "warranty_disclaimer"),
                                     ("damages-coverage", "liability_limit")):
                if topic in topics and attribute in decisions:
                    lines.append(f"  For {topic}, also check the separate draft choice "
                                 f"with --compare-attribute {attribute}.")
            if view.get("version_comparisons"):
                lines.append("Check the applicable notice before switching versions.")
            lines.append("Inspect the evidence with --compare-attribute ID: " + ", ".join(topics))
            if detailed:
                lines.extend(_inspection_lines(view))
        else:
            lines.extend(_inspection_lines(view))
    if view.get("license_sha256"):
        lines.append(f"Rendered draft [{view['draft_status']}] SHA-256 {view['license_sha256']}")
    else:
        lines.append("Intent only. No license text was generated.")
    lines.append("A match compares recorded terms. It does not establish legal equivalence or compliance.")
    if view.get("effect_limit"):
        lines.append(view["effect_limit"])
    if view.get("related_evidence"):
        lines.append(notice)
        if detailed or view.get("focused_attribute") or view.get("focused_context"):
            lines.extend(_related_evidence_lines(view))
        else:
            lines.append(hint)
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
        if restrictions and counts["unknown"]:
            lines.append("Unknown means the comparison cannot establish how the existing terms apply "
                         "in this draft's scope. The draft may still address the question explicitly.")
        alternatives = [row["attribute_id"] for row in view["decisions"] if row.get("edition_conditional_terms")]
        if alternatives:
            lines.append("Existing terms to consider under their own conditions: " + ", ".join(alternatives))
    linked = {identifier for row in [*view["decisions"], *extra]
              for identifier in row.get("rendered_clauses", ())}
    for unit, original in zip(view.get("draft_evidence", ()), comparison.get("draft_evidence", ()), strict=True):
        lines.append(f"  Rendered clause {unit['id']}@{unit['version']} SHA-256 {unit['rendered_sha256']}")
        focused_clause = view.get("focused_attribute") and unit["id"] in linked
        full_clause = (detailed and "focused_attribute" not in view and "focused_context" not in view
                       and "legal" not in view and original.get("rendered_text"))
        if (focused_clause or full_clause) and "license_utf8_range" in unit:
            span = unit["license_utf8_range"]
            lines.append(f"    Draft wording from LICENSE (UTF-8 bytes {span['start']} to "
                         f"{span['end']}, end excluded)")
            wording = _terminal_safe_text(original["rendered_text"], preserve_newlines=True)
            lines.extend("    " + line for line in wording.split("\n"))
    for effect in view.get("inherent_effects", ()):
        lines.append("Additional effect of the generated grant: " + effect["message"])
    lines.extend(_text_option_lines(view))
    if view.get("question_vocabulary_qualification") == "frozen-source-unselected":
        lines.append("The question wording has no selected SCES claim of its own.")
    if not view["decisions"] and not extra and not other and not observations:
        lines.append("No explicit draft decisions to compare yet.")
    findings_start = len(lines)
    focused_terms = [*other, *observations] if detailed or view.get("focused_attribute") else ()
    for row in [*view["decisions"], *extra, *focused_terms]:
        if focused_terms and row is focused_terms[0]:
            lines.append("Existing edition only. No draft effect has been established for the following topics.")
        heading = (_COMPARISON_TOPICS.get(row["attribute_id"], row["question"])
                   if view.get("focused_attribute") and focused_terms else row["question"])
        lines.append(f"{heading} [{row['attribute_id']}]")
        if "rendered_permission" in row:
            lines.append("  The rendered grant includes this permission. You did not request it separately.")
        if "draft_scope_comparison" in row:
            lines.append(f"  Existing edition in draft scope [{row['draft_scope_comparison']}]: "
                         f"{row['draft_scope_explanation']}")
            if (row["comparison"] != row["draft_scope_comparison"]
                    or (view.get("focused_attribute") and row["explanation"] != row["draft_scope_explanation"])):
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
            choice = row["draft_decision"]
            if row.get("rendered_clauses") and view.get("comparison_basis") == "rendered_specification":
                choice = _rendered_choice(row)
            if (choice == "permit" and row.get("rendered_clauses")
                    and view.get("comparison_basis") == "rendered_specification"
                    and any(item.get("draft_decision") == "prohibit" and item.get("rendered_clauses")
                            for item in view["decisions"])):
                choice = ("permission requested within the draft's limits. Check the named users, "
                          "purpose, systems and duration in the grant before relying on this choice.")
            lines.append("  Draft: " + choice
                         + (" " + json.dumps(parameters, ensure_ascii=False) if parameters else ""))
        if not row["facts"]:
            lines.append("  No recorded finding for this question.")
        for fact in row["facts"]:
            lines.append("  Recorded: " + _recorded_state(fact) + " " + fact.get("statement", ""))
            if subject := _conditional_subject(fact):
                lines.append(f"    Subject: {subject}")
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
    if summary and (related := view.get("related_edition_evidence")):
        lines.append("Separate conditions in the existing edition. No comparison of the draft's effect "
                     "on these separate conditions is implied.")
        for item in related["attributes"]:
            for fact in item["facts"]:
                _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]},
                                           item["attribute_id"])
        if related["context_terms"]:
            lines.extend(_inspection_lines({"name": view["name"], "context_terms": related["context_terms"]}))
    if (detailed and view.get("knowledge_qualification") == "selected-sces"
            and not view.get("focused_attribute") and not view.get("focused_context")
            and findings_start < len(lines)):
        # Never index inside rendered wording, even when it looks like a qualification.
        intro = "\n".join(lines[:findings_start])
        if not re.search(r"\[Q[0-9]+\]", intro):
            return intro + "\n" + _index_repeated_qualifications(lines[findings_start:], draft_findings=True)
    return "\n".join(lines)


def _prior_term_reminder(row):
    text = ""
    if row.get("rejected_grants"):
        refs = ", ".join(f"{r['claim']['id']}@{r['claim']['revision']}" for r in row["rejected_grants"])
        text += f"  You rejected these existing grants: {refs}. Check the draft separately."
    if row.get("applicability_confirmations"):
        refs = ", ".join(f"{r['claim']['id']}@{r['claim']['revision']}"
                         for r in row["applicability_confirmations"])
        text += f"  You marked existing terms as applicable ({refs}). Review the draft separately."
    return text


def _selection_reminder(row):
    text = f"Choose {row['strength']} · {row['attribute_id']} = {row['requested']}"
    text += _prior_term_reminder(row)
    for key in ("conditions", "context", "context_actions"):
        if row[key]:
            text += f"  {key} " + json.dumps(row[key], sort_keys=True)
    return text


def _append_rejected_offers(lines, row):
    for offer in row.get("rejected_grant_evidence", ()):
        edition = f" ({offer['edition']})" if offer["edition"] else ""
        lines.append(f"  Existing offer from {offer['name']}{edition} [{offer['candidate_id']}]")
        lines.append(f"    Choose assessment for this answer [{offer['outcome']}] {offer['reason']}")
        for fact in offer["facts"]:
            _append_evaluated_evidence(lines, {**fact, "evaluation_outcome": fact["state"]},
                                       "Rejected grant")


def _conditional_package_terms(rows):
    """Show proposed directions even when a scope check prevents a verdict."""
    grouped = {}
    for row in rows:
        proposed = tuple(dict.fromkeys(
            item["decision"] + (" (included permission)" if item["included_permission"] else "")
            for item in row["sources"]))
        grouped.setdefault((row["requested"], proposed), []).append(row["attribute_id"])
    return [f"    {', '.join(keys)} — requested {request}, proposed {', '.join(terms)}"
            for (request, terms), keys in grouped.items()]


def _format_package_coverage(coverage):
    coverage = _terminal_safe_data(coverage)
    lines = [coverage["note"]]
    if not coverage["mandatory_count"]:
        return "No mandatory Choose requests to check."
    if coverage["unlinked_in_scope"]:
        lines.append("No linked decision in any core or extension in this scope for: " + ", ".join(coverage["unlinked_in_scope"]))
    elif not coverage["sequences_checked"]:
        lines.append("No package sequences in this scope.")
    elif not coverage["jointly_linked"]:
        lines.append("Separate options address these requests, but no single sequence links all of them.")
    previews = coverage.get("confirmation_previews", {})
    numbers = {key: n for n, key in enumerate(sorted(previews), 1)}
    for option in coverage["jointly_linked"]:
        target = " ".join([option["package_rule"], *option["extensions"]])
        lines.append("  Links every mandatory request: " + target)
        if option["different_label"]:
            lines.append("    Different labels: " + ", ".join(option["different_label"]))
        if option.get("conditional_decisions"):
            lines.append("    Check conditions before relying on these decisions")
            lines.extend(_conditional_package_terms(option["conditional_decisions"]))
        elif option["check_conditions"]:
            lines.append("    Check conditions: " + ", ".join(option["check_conditions"]))
        if option.get("confirmation_ids"):
            lines.append("    Review confirmations " +
                         ", ".join(str(numbers[key]) for key in option["confirmation_ids"]))
    if previews:
        lines.append("Check these terms before choosing a package. Your actual answers may change the "
                     "checks. Nothing has been confirmed.")
        for key, number in numbers.items():
            item = previews[key]
            claim = item["qualification"]
            lines.append(f"  {number}. {item['message']} [{key}, {claim['id']}@{claim['revision']}]")
    return "\n".join(lines)


def _format_package_selection(review):
    review = _terminal_safe_data(review)
    lines = [review["note"]]
    for row in review["mandatory"]:
        if row["status"] == "different_label":
            terms = ", ".join(item["decision"] + " [" + item["clause_id"] + "]" +
                              (" (included permission)" if item["included_permission"] else "")
                              for item in row["sources"])
            lines.append(f"  Mandatory {row['attribute_id']}: you requested {row['requested']}, "
                         f"package proposes {terms}.")
    missing = [row["attribute_id"] for row in review["mandatory"] if row["status"] == "no_linked_decision"]
    if missing:
        lines.append("  No package decision linked to mandatory requests: " + ", ".join(missing))
    grouped = {}
    for row in review["mandatory"]:
        if row["status"] != "check_conditions":
            continue
        details = tuple(row["conditions"]) + tuple(
            key + " " + json.dumps(row[key], sort_keys=True, ensure_ascii=False)
            for key in ("context", "context_actions") if row[key])
        links = tuple(dict.fromkeys(item["clause_id"] for item in row["sources"]))
        grouped.setdefault((details, links), []).append(row)
    for (details, links), rows in grouped.items():
        keys = [row["attribute_id"] for row in rows]
        lines.append("  Check mandatory conditions for " + ", ".join(keys) + " against " + ", ".join(links))
        lines.extend(_conditional_package_terms(rows))
        for detail in details:
            lines.append("    Your Choose request — " + detail)
    for row in review["mandatory"]:
        reminder = _prior_term_reminder(row)
        if not reminder:
            continue
        links = ", ".join(dict.fromkeys(item["clause_id"] for item in row["sources"]))
        target = f" [{links}]" if links else " [no linked clause]"
        lines.append(f"  {row['attribute_id']}{target}{reminder}")
        _append_rejected_offers(lines, row)
    if review.get("preferences"):
        lines.append("Preferences to review separately from mandatory coverage")
        for row in review["preferences"]:
            lines.append("  " + _selection_reminder({**row, "strength": "preference"}))
            if not row["sources"]:
                lines.append("    No package decision linked to this preference.")
            else:
                for source in row["sources"]:
                    included = " (included permission)" if source["included_permission"] else ""
                    lines.append(f"    Proposed {source['decision']}{included} [{source['clause_id']}]")
                if row["status"] == "check_conditions":
                    lines.append("    Check the requested scope and conditions against the wording.")
            _append_rejected_offers(lines, row)
    return "\n".join(lines)


def _format_selection_review(review, *, attribute=None):
    passages = {}
    if attribute is not None:
        row = next((r for r in review["decisions"] if r["attribute_id"] == attribute), None)
        if row is None:
            if attribute in review["inactive_answers"]:
                return "This Choose answer is inactive. Review its prerequisites in Choose."
            return "No active Choose request for this topic. Type 'review choose' to list requests."
        links = set(row.get("decision_clauses", ())) | set(row.get("rendered_clauses", ()))
        evidence = [unit for unit in review["draft_evidence"] if unit["id"] in links]
        passages = {unit["id"]: _terminal_safe_text(unit["rendered_text"], preserve_newlines=True)
                    for unit in evidence}
        review = {**review, "decisions": [row], "additional_terms": [], "inactive_answers": [],
                  "draft_evidence": evidence,
                  "mandatory_review": {reason: [attribute] for reason, keys in review["mandatory_review"].items()
                                       if attribute in keys},
                  "opposing_omissions": [item for item in review.get("opposing_omissions", ())
                                         if item["attribute_id"] == attribute],
                  "draft_confirmations": [item for item in review.get("draft_confirmations", ())
                                          if attribute in item["question_ids"]]}
    field_lines = _rendered_field_lines(review)
    review = _terminal_safe_data(review)
    lines = [review["note"], *field_lines]
    if not review.get("license_sha256"):
        lines.append("Intent only. No license text was generated.")
    if review.get("draft_context") or review.get("draft_evidence"):
        lines.append("Compare the requested scope with the draft scope: "
                     + json.dumps(review["draft_context"], sort_keys=True, ensure_ascii=False))
    prompts = {
        "text_withheld": "No draft text to check",
        "different_grant": "Rendered permission differs from the request",
        "different_decision": "Rendered decision differs from the request",
        "check_grant_conditions": "Check conditions on the rendered permission",
        "check_decision_conditions": "Compare the requested conditions and draft terms",
        "no_linked_wording": "No wording linked to the request",
        "intentional_omission": "Intentionally omitted in Generate",
        "inspect_wording": "Check the linked wording and scope",
    }
    if review.get("mandatory_review"):
        lines.append("Mandatory Choose requests")
        for item in review.get("opposing_omissions", ()):
            key = item["attribute_id"]
            if item["requested"] == "require":
                lines.append(f"  You required {key}, but the draft explicitly omits it.")
            else:
                lines.append(f"  You asked to omit {key}, but the draft requires it.")
            lines.append("    Review this decision and its scope before using the draft.")
        for reason, prompt in prompts.items():
            keys = review["mandatory_review"].get(reason)
            if keys:
                lines.append(f"  {prompt} — {', '.join(keys)}")
    if review.get("draft_confirmations"):
        lines.append("You confirmed these points in Generate. Check them against your Choose answers "
                     "and the full draft. They do not establish legal effect.")
        for item in review["draft_confirmations"]:
            lines.append(f"  [{item['rule_id']}] {item['message']} ({', '.join(item['question_ids'])})")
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
        if row.get("check_decision_conditions"):
            lines.append("  Check the triggers, scope and exceptions in the linked wording. "
                         "The labels alone cannot establish whether the terms conflict.")
        elif row["status"] == "different_label":
            lines.append("  The draft decision differs from your Choose answer.")
        links = dict.fromkeys([*row.get("decision_clauses", ()), *row.get("rendered_clauses", ())])
        for item in row.get("applicability_confirmations", ()):
            ref = item["claim"]
            lines.append(f"  Your applicability decision for {ref['id']}@{ref['revision']}")
            for key in ("context", "conditions", "overlap"):
                if item.get(key):
                    lines.append(f"    {key} " + json.dumps(item[key], sort_keys=True, ensure_ascii=False))
        for item in row.get("opposing_term_evidence", ()):
            edition = f" ({item['edition']})" if item["edition"] else ""
            lines.append(f"  Existing term from {item['name']}{edition} [{item['candidate_id']}]")
            lines.append(f"    Choose assessment for this answer [{item['outcome']}] {item['reason']}")
            for fact in item["facts"]:
                if not fact["matches_confirmation"]:
                    lines.append("    This decision does not match the recorded conditions or scope.")
                _append_evaluated_evidence(lines, fact, "Opposing term")
        _append_rejected_offers(lines, row)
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
    additions = review.get("additional_terms", ())
    if additions:
        lines.append("Additional terms in LICENSE without an active Choose requirement or preference")
        for row in additions:
            prior = {"unanswered": "unanswered", "inactive": "inactive",
                     "no_preference": "no preference"}[row["choose_status"]]
            lines.append(f"  {row['attribute_id']} (Choose: {prior})")
            if row.get("decision_clauses"):
                parameters = row["draft_parameters"]
                details = " " + json.dumps(parameters, sort_keys=True, ensure_ascii=False) if parameters else ""
                lines.append(f"    Draft decision: {row['draft_decision']}{details}")
            for effect in row.get("grant_effects", ()):
                lines.append("    Included permission: " + effect["message"])
            clauses = dict.fromkeys([*row.get("decision_clauses", ()), *row.get("rendered_clauses", ())])
            lines.append("    See " + ", ".join(clauses))
    for unit in review.get("draft_evidence", ()):
        span = unit["license_utf8_range"]
        lines.append(f"  {unit['id']}@{unit['version']} in LICENSE, UTF-8 bytes "
                     f"{span['start']} to {span['end']} (end excluded), SHA-256 {unit['rendered_sha256']}")
        if attribute is not None:
            lines.append(passages[unit["id"]])
    if attribute is not None and review.get("license_sha256"):
        if not passages:
            lines.append("No rendered clause is linked to this request. The legal effect remains open.")
        lines.append("Other terms may change the scope of this wording. Type 'preview' to check the full draft.")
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
    more = getattr(args, "also_answers", None)
    if more:
        require(args.answers is not None and args.json, "--also-answers requires --answers and --json")
        require(not any(getattr(args, key, None) for key in
                        ("write", "force", "archive", "save_session", "resume")),
                "--also-answers only supports independent read-only drafts")
        require(sum(str(path) == "-" for path in [saved, args.answers, *more]) <= 1,
                "use standard input only once")
    if saved is not None:
        require(str(saved) != "-" or (args.json and str(args.answers) != "-"),
                "use a Choose result file when standard input is needed for Generate answers")
    if args.write and args.force:
        target = args.archive if args.archive is not None else args.output
        for option, source in (("--answers", args.answers), ("--from-choose", saved),
                               ("--resume", getattr(args, "resume", None))):
            if source is None or (option != "--resume" and str(source) == "-"):
                continue
            try:
                same = target.samefile(source)
            except FileNotFoundError:
                continue
            require(not same, f"choose a ZIP destination separate from the {option} input")
    requests = _batch_answers([args.answers, *more], "Generate draft") if more else ()
    snapshot, provenance = load_knowledge(catalog, args.policy)
    selection = None
    if saved is not None:
        source = sys.stdin.buffer.read() if str(saved) == "-" else saved
        selection = SelectionSession.from_saved(snapshot, _licensing_json(source))
    if not more:
        with _terminal_evidence(lambda: snapshot):
            return _generate_with_knowledge(catalog, args, snapshot, provenance, selection)
    # Share only the validated catalog. Answers, variables and confirmations
    # belong to separate sessions, even when a path occurs more than once.
    library = _generation_library(args, provenance)
    with library.composition_guard():
        unavailable = library._unavailable_reuse()
    drafts = []
    for number, (path, actions) in enumerate(requests, 1):
        request = copy(args)
        request.answers = path
        try:
            result, _ = _generate_with_knowledge(catalog, request, snapshot, provenance, selection,
                                                 library=library, actions=actions)
        except (DataError, OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
            raise DataError(f"Generate draft {number}: {error}") from error
        drafts.append(result)
    with library.composition_guard():
        snapshot.require_current_selection()
        # A later draft may outlive an earlier draft's wording authorization.
        # Catalog queries can include hypothetical alternatives across the
        # library. Rendered packages identify their exact dependencies.
        changed = library._unavailable_reuse() - unavailable
        if changed:
            for number, draft in enumerate(drafts, 1):
                package = draft.get("package")
                require(package is not None and (package["LICENSE"] is None or not any(
                    row["id"] in changed for row in package["provenance.json"]["clauses"])),
                    f"Generate draft {number}: wording authorization expired or withdrawn during batch review")
    return {"knowledge_revision": snapshot.revision, "knowledge_qualification": snapshot.qualification,
            "drafts": drafts}, None


def _generation_action_value(action, *names):
    """Accept legacy aliases only if they describe the same JSON value."""
    supplied = [name for name in names if name in action]
    if not supplied:
        return None
    value = action[supplied[0]]
    for name in supplied[1:]:
        # Python equality would silently equate JSON true with 1.
        require(json.dumps(value, sort_keys=True) == json.dumps(action[name], sort_keys=True),
                f"conflicting generation fields {supplied[0]} and {name}")
    return value


def _package_review_command(session, option):
    step = option["next_step"]
    review = step.get("answer_review") or step.get("joint_answer_review")
    if not review:
        return None
    words = ["check"]
    for answer in review.get("answers", [review]):
        words.extend((answer["attribute"], answer["proposed"]))
    kind = "extensions" if option["extensions"] else "packages"
    digest = sha256(encode([session.checkpoint(), option])).hexdigest()
    return " ".join([*words, "--review", kind, digest])


def _checked_package_review(session, parts, selection):
    kind = parts[-2]
    require(kind in ("packages", "extensions"), "List packages or extensions again.")
    choices = session.package_choices if kind == "packages" else session.extension_choices
    command = "check " + " ".join(parts)
    # Regenerate the exact ordered plan and its disclosures at this revision.
    require(any(_package_review_command(session, option) == command for option in choices(selection=selection)),
            "The proposed package or draft changed. List packages or extensions again.")
    return session.preview_revisions(dict(zip(parts[:-3:2], parts[1:-3:2], strict=True)))


def _generation_library(args, provenance):
    from .clause_library import ClauseLibrary
    library_data = json.loads(provenance["clauses_bytes"])
    if args.policy is None:
        # The checked archive supplies the questionnaire vocabulary but
        # cannot authorize operative legal text without pinned SCES review.
        library_data = {**library_data, "clauses": [], "rules": [], "equivalences": []}
    return ClauseLibrary(library_data, selected_claims=provenance["claims"],
                         eligible_entities=provenance.get("entities", ()))


def _generate_with_knowledge(catalog, args, snapshot, provenance, selection, *, library=None, actions=None):
    from .generation_engine import GenerationError, GenerationSession
    expected = getattr(args, "expect_sha256", None)
    compare_id = getattr(args, "compare_profile", None)
    compare_attribute = getattr(args, "compare_attribute", None)
    require(not getattr(args, "detailed", False) or compare_id is not None, "--detailed requires --compare-profile")
    legal = getattr(args, "legal", False)
    require(not legal or (compare_id and compare_attribute),
            "--legal requires --compare-profile and --compare-attribute")
    require(compare_attribute is None or compare_id is not None, "--compare-attribute requires --compare-profile")
    if compare_id is not None:
        compare_id = _edition_id(SelectionSession(snapshot), compare_id)
    if compare_id is not None and args.answers is None and not args.json:
        # Catch an invalid command-line ID before collecting interactive answers.
        SelectionSession(snapshot).inspect_profile(compare_id)
    if library is None:
        library = _generation_library(args, provenance)
    context_option = getattr(args, "context", None)
    resume = getattr(args, "resume", None)
    save = getattr(args, "save_session", None)
    packages = getattr(args, "packages", False)
    core_rule = getattr(args, "check_package", None)
    require(core_rule is None or bool(core_rule.strip()), "supply a nonempty package rule ID")
    listing = packages or getattr(args, "extensions", False)
    extension = getattr(args, "check_extension", None)
    switch = getattr(args, "check_switch", None)
    revisit_skips = getattr(args, "revisit_skips", False)
    inspecting = bool(listing or extension or switch or core_rule)
    require(not revisit_skips or extension, "--revisit-skips requires --check-extension")
    if inspecting:
        require(args.json and args.policy is not None, "package and extension queries require --json and --policy")
        require(not args.write and not args.force and args.archive is None and save is None
                and expected is None, "package and extension queries are read-only")
        require(not getattr(args, "find_terms", None) and not legal
                and (not listing or compare_id is None),
                "use a specific package preview for comparisons and review searches "
                "or legal passages separately")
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
    for action in (_answer_actions(args.answers) if actions is None else actions):
        require(isinstance(action, dict), "answer action must be an object")
        question_id = _generation_action_value(action, "question_id", "attribute_id")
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
            require(not action.keys() & {"decision", "state", "value", "parameters"},
                    "remove cannot also supply a generation decision or parameters")
            session.remove(question_id)
            continue
        require(operation in {"answer", "revise"}, f"unknown generation action: {operation}")
        method = session.revise if operation == "revise" else session.answer
        method(question_id, _generation_action_value(action, "decision", "state", "value"),
               parameters=action.get("parameters"), **binding)
    if inspecting:
        result = {"knowledge_revision": snapshot.revision, "knowledge_qualification": snapshot.qualification,
                  "question_vocabulary_qualification": session.question_vocabulary_qualification,
                  "context": dict(session.context), "hypothetical": True}
        if (packages or listing) and selection is not None:
            result["package_coverage"] = session.package_coverage(selection)
        if packages:
            result["packages"] = session.package_choices(selection=selection)
        elif listing:
            result["extensions"] = session.extension_choices(selection=selection)
        else:
            if core_rule:
                preview = session.preview_package_decisions(core_rule)
            elif switch:
                preview = session.preview_package_switch(switch[0], extensions=switch[1:])
            else:
                preview = session.preview_package_decisions(
                    extension[0], extensions=extension[1:], revisit_skips=revisit_skips)
            changes = preview.pop("changes")
            result["preview"] = preview
            if selection is not None:
                result["package_selection_review"] = session.review_package_selection(selection, preview)
            # A JSON object can lose prerequisite order during serialization.
            result["actions"] = [{"action": "revise", "question_id": key, "decision": value}
                                 for key, value in changes.items()]
            if compare_id is not None:
                result["profile_comparison"] = _focus_generation_profile(
                    session.compare_revisions(changes, compare_id, selection=selection), compare_attribute, snapshot)
        return result, None
    if args.answers is None and not args.json:
        if resume is not None:
            _show_generation_resume(session)
        _print_line("Answer with a number or state. Type 'revise QUESTION STATE', "
                    "'remove QUESTION', 'preview' for the draft, 'package' for all files, or 'done' to finish.")
        _print_line("Use 'profiles' to find editions or 'compare ID [ATTRIBUTE]' "
                    "to review all decisions or one topic.")
        _print_line("Use 'compare-detailed ID' for all findings or 'compare-legal ID ATTRIBUTE' for available passages.")
        _print_line("Use 'terms ATTRIBUTE ...' to search only those draft choices.")
        _print_line("Type 'packages' to list core choices, then 'check package RULE_ID' to preview one.")
        _print_line("Type 'extensions' to list optional package combinations for this scope.")
        _print_line("Use 'check switch RULE_ID' to preview a different core or drop optional terms. "
                    "Append the destination package's exact EXTRA_IDs to include optional terms.")
        _print_line("Use 'scope' to review or replace the draft scope.")
        _print_line("Type 'check QUESTION STATE [QUESTION STATE ...]' to try choices without changing the draft.")
        _print_line("Use 'compare-checked ID [ATTRIBUTE]' to compare the preview before 'apply checked'.")
        reminders = {}
        if selection is not None:
            review = session.review_selection(selection)
            _print_line(review["note"])
            reminders = {row["attribute_id"]: row for row in review["decisions"]}
            _print_line("Type 'review choose' to list requests or 'review choose ATTRIBUTE' "
                        "to inspect the current linked wording.")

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
            if selection is not None and (response == "review choose" or response.startswith("review choose ")):
                topic = response[len("review choose"):].strip()
                if not topic:
                    _print_line("Active Choose requests — " + (", ".join(reminders) or "none"))
                else:
                    _print_line(_format_selection_review(session.review_selection(selection), attribute=topic))
                return True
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
                    "compare ", "compare-detailed ", "compare-legal ", "compare-checked ")):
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
                    report = (session.compare_revisions(checked[1], edition, selection=selection) if hypothetical
                              else session.compare_profile(edition, selection=selection))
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
                for line in _format_generation_profile(report, detailed=args_compare[0] == "compare-detailed").split("\n"):
                    _print_line(line)
                return True
            if response == "package":
                _preview_generation_files(session, selection)
                return True
            if response == "preview":
                package = _preview_generation_choices(session, question)
                if selection is not None:
                    _print_line(_format_selection_review(session._review_selection(selection, package)))
                return True
            try:
                if response in {"packages", "extensions"}:
                    core = response == "packages"
                    choices = session.package_choices if core else session.extension_choices
                    options = choices(selection=selection)
                    if selection is not None:
                        _print_line(_format_package_coverage(session.package_coverage(selection)))
                    if not options:
                        label = "core packages" if core else "package extensions"
                        _print_line(f"No {label} are available in this scope.")
                    for option in options:
                        rule, extras = option["package_rule"], option["extensions"]
                        step = option["next_step"]
                        if core:
                            if step["status"] == "current":
                                _print_line(_terminal_safe_text("Current core package — " + rule))
                            elif step["status"] == "review":
                                _print_line(_terminal_safe_text("Review " + rule + " — " + step["reason"]))
                            else:
                                _print_line(_terminal_safe_text("check package " + rule))
                                if step["cleared_declarations"]:
                                    _print_line("  Applying these changes would clear your confirmations.")
                        elif step["status"] == "current":
                            _print_line(_terminal_safe_text("Current draft — " + " ".join(extras)))
                            _print_line(_terminal_safe_text("  Check a return to core wording: check switch " + rule))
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
                        if review := step.get("answer_review") or step.get("joint_answer_review"):
                            answers = review.get("answers", [review])
                            command = _package_review_command(session, option)
                            for answer in answers:
                                proposed = answer["proposed"]
                                _print_line(_terminal_safe_text(
                                    f"  {answer['question']} Current answer: {answer['current']} → {proposed}."))
                                if proposed == "no_preference":
                                    _print_line("  This would withdraw your instruction. "
                                                "It would leave the legal effect open.")
                            _print_line(_terminal_safe_text(
                                f"  To inspect the changes for this sequence, type '{command}'."))
                            for field, label in (("suspended", "Answers set aside"),
                                                 ("inactive_changes", "Proposed answers that would be inactive")):
                                if review.get(field):
                                    _print_line(_terminal_safe_text(f"  {label}: " + ", ".join(review[field])))
                            if review["cleared_declarations"]:
                                _print_line("  Applying these changes would clear your confirmations.")
                            _print_line("  Keep your current specification if the changes would lose your intent.")
                        if switch := step.get("switch_preview"):
                            _print_line(_terminal_safe_text("  Preview replacement: check switch "
                                                            + " ".join((rule, *extras))))
                            if "previous_package_rule" in switch:
                                _print_line(_terminal_safe_text(
                                    "  This replaces the core " + switch["previous_package_rule"] + "."))
                            changes = ", ".join(f"{k} → {v}" for k, v in switch["changes"].items())
                            _print_line(_terminal_safe_text("  Proposed answers: " + changes))
                            if switch["cleared_parameters"]:
                                _print_line(_terminal_safe_text("  Would clear details for "
                                                                + ", ".join(switch["cleared_parameters"])))
                            if switch["cleared_declarations"]:
                                _print_line("  Applying this switch would clear your confirmations.")
                        if "package_selection_review" in option:
                            _print_line(_format_package_selection(option["package_selection_review"]))
                        for item in option["decisions"]:
                            suffix = " (included in the wording)" if item["inherent"] else ""
                            _print_line(_terminal_safe_text(
                                f"  {item['question']} {item['label']} [{item['attribute']}]{suffix}"))
                            if item["consequence"]:
                                _print_line(_terminal_safe_text("    " + item["consequence"]))
                        _show_proposed_confirmations(option)
                    if options:
                        _print_line("These checks leave your draft unchanged. Review the proposed choices "
                                    "before applying any changes.")
                    return True
                if response == "check" or response.startswith("check "):
                    checked = None
                    parts = response.split()[1:]
                    if len(parts) >= 5 and parts[-3] == "--review":
                        preview = _checked_package_review(session, parts, selection)
                    elif parts == ["linked"]:
                        preview = session.preview_linked_decisions()
                    elif parts[:1] == ["package"] and len(parts) <= 2 and "package" not in session.by_id:
                        preview = session.preview_package_decisions(*parts[1:])
                    elif parts[:1] == ["switch"] and "switch" not in session.by_id:
                        require(len(parts) >= 2, "use: check switch RULE_ID [EXTRA_ID ...]")
                        preview = session.preview_package_switch(parts[1], extensions=parts[2:])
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
                        if selection is not None:
                            _print_line(_format_package_selection(session.review_package_selection(selection, preview)))
                        label = "Extended package " if preview.get("extension_templates") else "Core package "
                        if "previous_extensions" in preview:
                            for key, old in preview.get("previous_decisions", {}).items():
                                _print_line(_terminal_safe_text(
                                    f"Replace optional decision {key}: {old} → {preview['changes'][key]}"))
                        if preview.get("withdrawn_decisions"):
                            _print_line("This switch would withdraw optional choices and may reopen skipped "
                                        "questions. No preference does not prohibit a use or require omission.")
                        if "previous_package_rule" in preview:
                            _print_line(_terminal_safe_text("Replacing core " + preview["previous_package_rule"]))
                            _print_line("Review all replacement wording. Even unchanged answers can have "
                                        "different conditions. Skipped questions may reopen.")
                            for key, state in preview["removed_expressions"].items():
                                _print_line(_terminal_safe_text(
                                    f"  Replacement no longer records {key} = {state}. "
                                    "This does not establish the opposite."))
                            for key in preview["member_clauses"]:
                                _print_line(_terminal_safe_text(f"Replacement template [{key}]"))
                                _print_line(_terminal_safe_text(preview["replacement_templates"][key]))
                        _print_line(label + preview["package_rule"] + " — "
                                    + ", ".join(preview["member_clauses"]))
                        _print_line("Review each proposed choice. Further questions and checks can still block rendering.")
                        _show_checked_templates(preview)
                        for line in _package_permission_lines(preview):
                            _print_line(line)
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
                    _show_proposed_confirmations(preview)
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

        shown_basis = None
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
            # A short declaration may refer to exceptions only present in the full text.
            shown_basis = _preview_pending_terms(session, question, shown_basis)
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
    from .generation_engine import scope_package_guidance
    result["offered_contexts"] = [dict(scope) for scope in _offered_generation_scopes(library)]
    result["scope_package_guidance"] = scope_package_guidance(library, result["offered_contexts"])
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
            session._compare_package(compare_id, package, selection=selection), compare_attribute, snapshot)
        if legal:
            _attach_generation_passages(catalog, result["profile_comparison"], args.compare_profile)
        _attach_text_options(catalog, result["profile_comparison"], provenance)
    screen = _screen_draft_text(catalog, snapshot, provenance.get("entities", ()), package)
    if screen is not None:
        result["existing_text_screen"] = screen
    if args.write:
        target = args.archive if args.archive is not None else args.output
        result["installation"] = session.install_archive(
            target, force=args.force, source_root=catalog.root, expected_package=package,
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
        sections.append(_format_generation_profile(result["profile_comparison"], detailed=getattr(args, "detailed", False)))
    if selection is not None:
        sections.append(_format_selection_review(result["selection_review"]))
    if candidates:
        sections.append(_format_draft_candidates(candidates))
    if "comparison_gaps" in result:
        sections.append(_format_search_gaps(result["comparison_gaps"]))
    if "term_search" in result:
        sections.append(_format_draft_candidates(result["term_search"]))
    if screen is not None:
        sections.extend(_draft_screen_lines(screen))
    sections.extend(_generation_sections(package))
    if "archive_sha256" in result:
        sections.append("ZIP SHA-256: " + result["archive_sha256"])
    if "installation" in result:
        sections.append("Installation: " + json.dumps(result["installation"], ensure_ascii=False))
    text = "\n\n".join(sections)
    if not args.write:
        session._require_current_package(package)
    return result, text
