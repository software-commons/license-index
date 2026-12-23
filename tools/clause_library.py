"""Versioned, qualified clause composition for generated license drafts.

This module contains no legal language. A clause is usable only when its exact
bytes, meaning and reuse references are present in a validated SCES selection.
Synthetic fixtures exercise the mechanism but must be identified as synthetic.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from threading import RLock
from types import MappingProxyType
from collections.abc import Mapping

from .clause_records import (_CLAUSE_FIELDS, _RULE_FIELDS, _OPTIONAL_RULE_FIELDS,
                             _WINDOWS_DEVICE_STEMS)
from .licensing_framework import checked_inventory_keys, selected_inventory_digest
from .records import DataError, OPAQUE_ID, unique_fields


class ClauseError(DataError):
    """A clause library or composition request failed a safety gate."""


_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
_ATTRIBUTE_ID = re.compile(r"[a-z][a-z0-9_]*\Z")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_VARIABLE = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")


def _render_clause_text(clause, variables):
    """Exact unit between separators, after substituting the applied fields."""
    return _VARIABLE.sub(lambda match: variables[match.group(1)], clause["text"]).rstrip()


_DECISIONS = {"permit", "prohibit", "require", "conditional", "explicit_absence"}
_RULE_KINDS = {"contradiction", "risk", "require_answer",
               "require_attestation", "package_profile"}
_BINDING_SCHEMA = "software-commons/clause-qualification-v1"
_RISK_DECISION_SCHEMA = "software-commons/bounded-wording-risk-v1"
_MEANING_PREDICATES = {"clause-meaning"}
_CLAUSE_SCOPE_METADATA = {"clause-id", "clause-version", "text-revision",
                          "reuse-action", "rights-holder", "authority", "edition", "provenance",
                          "representation", "revision", "spec-revision"}
_RULE_SCOPE_METADATA = {
    "profile-key", "profile-version", "rule-id", "rule-version",
    "spec-revision", "authority", "edition", "representation", "revision", "provenance",
    "source-revision", "source-commit", "source-artifact", "wiki-revision"}
_EQUIVALENCE_SCOPE_METADATA = {
    "edition", "representation", "revision", "provenance",
    "source-revision", "source-commit", "source-artifact", "wiki-revision"}
# These selected source constraints may qualify a caller's situation. Internal
# claim/record IDs are checked against frozen catalog records, never supplied
# as user context that could disable a contradiction or prerequisite rule.
_CONTEXT_SCOPE_METADATA = {"edition", "representation", "revision", "provenance",
                           "source-revision", "source-commit", "source-artifact",
                           "wiki-revision"}
_REQUIRED_CONTEXT_SCOPE = {"representation"}


def _selected_scope_applies(scope, context):
    return all((context.get(key) == value if key in _REQUIRED_CONTEXT_SCOPE
                else context.get(key) in (None, value))
               for key, value in scope.items())


def _check(condition, message):
    if not condition:
        raise ClauseError(message)


def _check_identity_scope(entity, identity, expected, label):
    """A stable entity key cannot widen the explicit scope of its selected identity."""
    for scope in (entity.get("identity_scope", {}), identity.get("scope", {})):
        _check(isinstance(scope, Mapping) and all(
            field not in scope or scope[field] == value for field, value in expected.items()
        ), f"{label}: identity scope does not cover this key and version")


def _claim_key(ref):
    if not (isinstance(ref, dict) and ref.get("kind") == "claim"
            and isinstance(ref.get("id"), str) and _ID.fullmatch(ref["id"])
            and type(ref.get("revision")) is int and ref["revision"] >= 1):
        raise ClauseError(f"invalid exact claim reference: {ref!r}")
    return ref["id"], ref["revision"]


def _claim_ref_key(ref):
    _check(isinstance(ref, dict) and ref.keys() == {"kind", "id", "revision"},
           f"invalid exact claim reference: {ref!r}")
    return _claim_key(ref)


def _claim_row(item):
    _check(isinstance(item, dict), "selected claim must be an object")
    if isinstance(item.get("claim"), dict):
        row = {**item, **item["claim"]}
    else:
        row = item
    return row


def _pair(row):
    _check(isinstance(row, dict) and row.keys() <= {"attribute", "decision", "direction"}
           and isinstance(row.get("attribute"), str)
           and _ATTRIBUTE_ID.fullmatch(row["attribute"])
           and row.get("decision") in _DECISIONS,
           f"invalid clause decision binding: {row!r}")
    return row["attribute"], row["decision"]


def _match(conditions, decisions):
    return all(decisions.get(attribute) == decision for attribute, decision in conditions)


def _fingerprint(value):
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return sha256(payload).hexdigest()


def _freeze(value):
    if type(value) in (str, int, bool, float) or value is None:
        return value
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _plain(value):
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _root_path_problem(rows, contract):
    """Keep coverage rows unambiguous on both case-sensitive and Windows filesystems."""
    if len(rows) > contract["max_rows"]:
        return f"use at most {contract['max_rows']} paths"
    if rows != sorted(set(rows)):
        return "use each file path once in sorted order"
    folded = {row.casefold() for row in rows}
    if len(folded) != len(rows):
        return "file paths must remain distinct when case is ignored"
    for number, row in enumerate(rows, 1):
        if len(row) > contract["max_path_length"]:
            return f"path {number} exceeds {contract['max_path_length']} characters"
        parts = row.split("/")
        for part in parts:
            if not re.fullmatch(r"[A-Za-z0-9._-]+", part) or part in {".", ".."}:
                return (f"path {number} needs a release-relative file path with / separators "
                        "and ASCII letters, digits, dots, underscores or hyphens in each name. "
                        "Remove empty, . and .. segments")
            if part.endswith(".") or part.split(".", 1)[0].casefold() in _WINDOWS_DEVICE_STEMS:
                return f"path {number} contains a trailing dot or a reserved device name"
        if any("/".join(parts[:index]).casefold() in folded for index in range(1, len(parts))):
            return f"path {number} uses another listed file as a directory"
    return None


class ClauseLibrary:
    """Validate and render a deterministic, evidence-gated clause set.

    `selected_claims` must be full rows from the pinned, checked qualified
    export. Exact references alone cannot qualify production clauses. The
    machine-readable claim value binds its role, exact text and source.
    """

    _SEALED_RECORDS = frozenset({
        "selected_claims_digest", "eligible_entities_digest", "selected_claims",
        "eligible_entities", "clauses", "rules", "equivalences",
        "knowledge_revision", "version", "synthetic", "_risk_lock", "confirmation_digest",
        "_withdrawn_risk_claims", "_sealed",
    })

    def __setattr__(self, name, value):
        if self.__dict__.get("_sealed", False) and name in self._SEALED_RECORDS:
            raise AttributeError(f"validated clause library {name} is read-only")
        object.__setattr__(self, name, value)

    def __init__(self, data: Mapping, *, selected_claims=(), eligible_entities=(), synthetic=False):
        selected_claims = tuple(selected_claims)
        eligible_entities = tuple(eligible_entities)
        self.selected_claims_digest = selected_inventory_digest(selected_claims, claims=True)
        self.eligible_entities_digest = selected_inventory_digest(eligible_entities, claims=False)
        self._load_checked(data, selected_claims, eligible_entities, synthetic)
        # Content fingerprints omit qualification references. Bind both the
        # references and the inventories they resolve against, once per library.
        self.confirmation_digest = _fingerprint({
            "selected_claims": self.selected_claims_digest,
            "eligible_entities": self.eligible_entities_digest,
            "clauses": {key: [row["record_sha256"], _plain(row["qualifications"])]
                        for key, row in self.clauses.items()},
            "rules": {row["id"]: [row["rule_sha256"], _plain(row["qualification"])]
                      for row in self.rules},
            "equivalences": _plain(self.equivalences),
        })
        self.selected_claims = _freeze(self.selected_claims)
        self.eligible_entities = _freeze(self.eligible_entities)
        self.clauses = _freeze(self.clauses)
        self.rules = _freeze(self.rules)
        self.equivalences = _freeze(self.equivalences)
        self._sealed = True

    @classmethod
    def validate_archive(cls, data, definitions, *, selected_claims, eligible_entities):
        """Check a local decode without retaining a second frozen inventory."""
        cls.validate_catalog(data, definitions, selected_claims=selected_claims,
                             eligible_entities=eligible_entities)

    @classmethod
    def validate_catalog(cls, data, definitions, *, selected_claims, eligible_entities):
        """Check all catalog references and return only the revision and counts."""
        # Projection binds the same complete inventories on the snapshot.
        # This object cannot render or escape to a composition session.
        # Every usable library still binds and seals its own inputs in __init__.
        selected_claims = tuple(selected_claims)
        eligible_entities = tuple(eligible_entities)
        checked_inventory_keys(selected_claims, claims=True)
        checked_inventory_keys(eligible_entities, claims=False)
        temporary = cls.__new__(cls)
        temporary._load_checked(data, selected_claims, eligible_entities, False)
        temporary.validate_rule_references(definitions)
        return temporary.knowledge_revision, len(temporary.clauses), len(temporary.rules)

    def _load_checked(self, data, selected_claims, eligible_entities, synthetic):
        _check(isinstance(data, Mapping) and data.get("schema_version") == "1.0.0",
               "unsupported clause library schema")
        self.version = data["schema_version"]
        self.knowledge_revision = data.get("knowledge_revision")
        _check(isinstance(self.knowledge_revision, str) and self.knowledge_revision,
               "clause library requires a pinned knowledge revision")
        self.synthetic = bool(synthetic)
        self._risk_lock = RLock()
        self.selected_claims = {_claim_key(row): row for row in map(_claim_row, selected_claims)}
        # An adverse rights claim or withdrawn decision can invalidate live
        # sessions immediately; a durable release correction is still required.
        self._withdrawn_risk_claims = set()
        self.eligible_entities = {row["id"]: row for row in eligible_entities}
        self.clauses = {}
        for raw in data.get("clauses", ()):
            clause = self._validate_clause(raw)
            _check(clause["id"] not in self.clauses, f"duplicate clause: {clause['id']}")
            self.clauses[clause["id"]] = clause
        for clause in self.clauses.values():
            for dependency in (*clause["requires"], *clause["excludes"]):
                _check(dependency in self.clauses,
                       f"{clause['id']}: missing clause dependency {dependency}")
            if clause["supporting"]:
                _check(any(clause["id"] in other["requires"] and not other["supporting"]
                           for other in self.clauses.values()),
                       f"{clause['id']}: supporting clause needs an operative parent")
        self._check_cycles()
        self.rules = tuple(self._validate_rule(row) for row in data.get("rules", ()))
        _check(len({row["id"] for row in self.rules}) == len(self.rules),
               "duplicate composition rule")
        # Match the shared namespace used by the per-record catalog loader.
        for rule in self.rules:
            _check(rule["id"] not in self.clauses, f"duplicate clause catalog ID: {rule['id']}")
        self._check_package_scopes()
        if not self.synthetic:
            selected_rule_refs = {key for key, claim in self.selected_claims.items()
                                  if claim.get("predicate") == "rule-composition"}
            catalog_rule_refs = {_claim_ref_key(rule["qualification"]) for rule in self.rules}
            _check(catalog_rule_refs == selected_rule_refs,
                   "clause library omits or duplicates a selected composition rule")
        self.equivalences = tuple(self._validate_equivalence(row)
                                  for row in data.get("equivalences", ()))

    def _check_package_scopes(self):
        """Reject impossible packages and declarations detached from their package scope."""
        packages = {}
        for rule in self.rules:
            if rule["kind"] != "package_profile":
                continue
            profile = (rule["profile_entity_id"], rule["profile_key"], rule["profile_version"])
            for sequence in (rule["member_clause_ids"], *rule.get("package_extensions", ())):
                scope = dict(rule["applicability"])
                decisions = set()
                for key in sequence:
                    clause = self.clauses[key]
                    for dimension, value in clause["applicability"].items():
                        _check(scope.setdefault(dimension, value) == value,
                               f"rule {rule['id']}: package scope conflicts with {key} on {dimension}")
                    decisions.update(clause["expresses"])
                if all(profile):
                    packages.setdefault(profile, []).append((scope, decisions))
        for rule in self.rules:
            if rule["kind"] != "require_attestation":
                continue
            profile = (rule["profile_entity_id"], rule["profile_key"], rule["profile_version"])
            # A profile may offer several independent sequences. Rules triggered
            # by choices outside those sequences are checked at decision time.
            scopes = [scope for scope, decisions in packages.get(profile, ())
                      if decisions.issuperset(rule["when"])]
            if scopes:
                _check(any(all(key not in scope or scope[key] == value
                               for key, value in rule["applicability"].items()) for scope in scopes),
                       f"rule {rule['id']}: confirmation scope conflicts with every matching package")

    def _selected(self, ref, label, *, role=None, target=None, subject=None):
        key = _claim_ref_key(ref)
        _check(key in self.selected_claims,
               f"{label}: claim {key[0]} revision {key[1]} is not in the validated selection")
        claim = self.selected_claims[key]
        if self.synthetic and "predicate" not in claim:
            return ref
        predicates = {
            "meaning": _MEANING_PREDICATES,
            "reuse": {"clause-reuse"},
            "composition": ({"rule-composition"}
                            if target.get("target_kind") == "composition-rule"
                            else {"clause-composition"}),
            "equivalence": {"license-equivalence"},
        }
        _check(role in predicates and claim.get("predicate") in predicates[role],
               f"{label}: selected claim has the wrong predicate for {role}")
        _check(subject is not None and claim.get("subject") == subject,
               f"{label}: selected claim has the wrong subject")
        categories = {
            "meaning": {"normative", "derived"},
            "reuse": {"normative", "derived"},
            "composition": {"normative", "derived"},
            "equivalence": {"normative", "derived"},
        }
        _check(claim.get("polarity") == "affirmative"
               and claim.get("category") in categories[role],
               f"{label}: selected claim is not an affirmative {role} finding")
        try:
            binding = json.loads(claim["value"], object_pairs_hook=unique_fields)
        except (KeyError, TypeError, ValueError, DataError) as error:
            raise ClauseError(f"{label}: selected claim lacks a machine-readable clause binding") from error
        _check(isinstance(binding, dict) and binding.get("schema") == _BINDING_SCHEMA
               and binding.get("role") == role
               and all(binding.get(field) == value for field, value in target.items()),
               f"{label}: selected claim does not bind this exact target")
        scope = claim.get("scope")
        _check(isinstance(scope, dict), f"{label}: selected claim lacks clause scope")
        _check(all(isinstance(key, str) and key and isinstance(value, str) and value
                   for key, value in scope.items()),
               f"{label}: selected claim has invalid scope values")
        # A meaning or composition finding limited to quotation cannot qualify
        # a generator that composes and redistributes this clause text.
        _check(scope.get("reuse-action", "compose") == "compose",
               f"{label}: selected {role} reuse-action does not qualify composition")
        if target.get("target_kind") == "clause":
            if "spec-revision" in scope:
                _check(scope["spec-revision"] == target["record_sha256"],
                       f"{label}: selected {role} spec revision differs from clause record")
            _check(scope.get("clause-id") == target["target_id"]
                   and scope.get("clause-version") == target["target_version"],
                   f"{label}: selected claim scope does not match the clause")
            if role == "meaning":
                _check(scope.get("text-revision") == target["text_sha256"]
                       and all(isinstance(scope.get(field), str) and scope[field]
                               for field in ("material", "activity")),
                       f"{label}: selected meaning scope is incomplete")
            elif role == "reuse":
                _check(scope.get("text-revision") == target["text_sha256"]
                       and scope.get("reuse-action") == "compose"
                       and isinstance(scope.get("rights-holder"), str)
                       and bool(scope["rights-holder"]),
                       f"{label}: selected reuse scope is incomplete")
        if role == "composition":
            if target.get("target_kind") == "clause" and "text-revision" in scope:
                _check(scope["text-revision"] == target["text_sha256"],
                       f"{label}: selected composition text revision differs from clause")
            _check(scope.get("spec-revision") == target.get("record_sha256", target.get("rule_sha256")),
                   f"{label}: selected composition scope does not match the record")
            if target.get("target_kind") == "composition-rule":
                _check(scope.get("profile-key") == target["profile_key"]
                       and scope.get("profile-version") == target["profile_version"]
                       and scope.get("rule-id") == target["target_id"]
                       and scope.get("rule-version") == target["target_version"],
                       f"{label}: selected composition rule scope does not match the profile")
        if role == "reuse":
            _check(binding.get("reuse_scope") == "compose",
                   f"{label}: selected claim does not qualify composition rights")
        conditional = claim.get("modality") == "conditional" or bool(claim.get("conditions"))
        if role == "reuse" and conditional:
            self._bounded_reuse_prerequisite(claim, binding, target, label)
        else:
            _check(not conditional,
                   f"{label}: conditional {role} finding requires a checked prerequisite gate")
        if role == "composition":
            _check((claim["category"] == "normative" and claim.get("modality") == "permitted")
                   or (claim["category"] == "derived" and claim.get("modality") == "descriptive"),
                   f"{label}: selected composition finding does not permit this clause assembly")
        if role == "reuse":
            _check((claim["category"] == "normative"
                    and claim.get("modality") in {"permitted", "conditional"})
                   or (claim["category"] == "derived" and claim.get("modality") == "descriptive"
                       and not conditional),
                   f"{label}: selected reuse finding does not permit composition")
        if role == "equivalence":
            _check(claim["category"] == "derived" and claim.get("modality") == "descriptive",
                   f"{label}: selected claim does not establish positive equivalence")
        return claim

    def _bounded_reuse_prerequisite(self, reuse, binding, target, label):
        """Require a separately selected, exact-byte owner risk acceptance."""
        prerequisites = binding.get("reuse_prerequisites")
        _check(reuse.get("category") == "normative"
               and reuse.get("modality") == "conditional"
               and isinstance(reuse.get("conditions"), list) and reuse["conditions"]
               and isinstance(prerequisites, list) and len(prerequisites) == 1,
               f"{label}: conditional reuse needs one selected bounded-risk prerequisite")
        prerequisite = prerequisites[0]
        _check(isinstance(prerequisite, dict)
               and prerequisite.keys() == {"kind", "claim"}
               and prerequisite["kind"] == "selected-bounded-risk",
               f"{label}: invalid bounded-risk prerequisite")
        key = _claim_ref_key(prerequisite["claim"])
        required_condition = (
            f"Selected bounded project risk acceptance {key[0]} revision {key[1]} "
            "applies to this exact wording and commercial composition.")
        _check(reuse["conditions"] == [required_condition],
               f"{label}: reuse conditions differ from the checked prerequisite")
        decision = self.selected_claims.get(key)
        _check(isinstance(decision, dict)
               and decision.get("predicate") == "project-risk-acceptance"
               and decision.get("category") == "documented"
               and decision.get("modality") == "descriptive"
               and decision.get("polarity") == "affirmative"
               and decision.get("subject") == reuse["subject"],
               f"{label}: bounded-risk decision is not selected for this clause")
        try:
            value = json.loads(decision["value"], object_pairs_hook=unique_fields)
        except (KeyError, TypeError, ValueError, DataError) as error:
            raise ClauseError(f"{label}: invalid bounded-risk decision binding") from error
        _check(isinstance(value, dict)
               and value.keys() == {"schema", "decision", "decision_sha256",
                                    "target_id", "target_version", "text_sha256",
                                    "uses", "owner_rights", "external_rights",
                                    "adverse_claims"}
               and value["schema"] == _RISK_DECISION_SCHEMA
               and value["decision"] == "accept-bounded-risk"
               and isinstance(value["decision_sha256"], str)
               and _HEX.fullmatch(value["decision_sha256"])
               and value["target_id"] == target["target_id"]
               and value["target_version"] == target["target_version"]
               and value["text_sha256"] == target["text_sha256"]
               and value["uses"] == ["compose", "commercial-redistribute"]
               and value["owner_rights"] == "rights-held-only"
               and value["external_rights"] == "uncertain"
               and value["adverse_claims"] == [],
               f"{label}: bounded-risk decision does not cover exact text and use")
        scope = decision.get("scope")
        _check(isinstance(scope, dict)
               and scope.get("clause-id") == target["target_id"]
               and scope.get("clause-version") == target["target_version"]
               and scope.get("text-revision") == target["text_sha256"]
               and scope.get("reuse-action") == "compose"
               and scope.get("rights-holder") == reuse["scope"]["rights-holder"]
               and scope.get("decision-revision") == value["decision_sha256"],
               f"{label}: bounded-risk decision scope differs from clause")
        _check(self._decision_current(decision),
               f"{label}: bounded-risk decision review has expired")

    def withdraw_bounded_risk(self, ref):
        """Stop use in this library and its live sessions after contrary evidence."""
        key = _claim_ref_key(ref)
        decision = self.selected_claims.get(key)
        _check(decision is not None and decision.get("predicate") == "project-risk-acceptance",
               "cannot withdraw an unselected bounded-risk decision")
        with self._risk_lock:
            self._withdrawn_risk_claims.add(key)

    @contextmanager
    def composition_guard(self):
        """Linearize a package with process-local bounded-risk withdrawal."""
        with self._risk_lock:
            yield

    @staticmethod
    def _decision_current(decision):
        due = decision.get("revalidation", {}).get("due")
        if not isinstance(due, str):
            return False
        try:
            deadline = datetime.fromisoformat(due.replace("Z", "+00:00"))
        except ValueError:
            return False
        return deadline.tzinfo is not None and datetime.now(timezone.utc) < deadline

    def _reuse_current(self, clause):
        """Recheck dated prerequisites for long-lived generation sessions."""
        reuse = self.selected_claims.get(_claim_ref_key(
            _plain(clause["qualifications"]["reuse"])))
        if reuse is None or reuse.get("modality") != "conditional":
            return True
        binding = json.loads(reuse["value"], object_pairs_hook=unique_fields)
        ref = binding["reuse_prerequisites"][0]["claim"]
        key = _claim_ref_key(ref)
        decision = self.selected_claims.get(key)
        return (key not in self._withdrawn_risk_claims and decision is not None
                and self._decision_current(decision))

    def wording_risk_disclosures(self, clause_ids):
        """Expose selected bounded-risk decisions used by rendered clauses."""
        disclosures = []
        for identifier in sorted(set(clause_ids)):
            clause = self.clauses[identifier]
            reuse = self.selected_claims.get(_claim_ref_key(
                _plain(clause["qualifications"]["reuse"])))
            if reuse is None or reuse.get("modality") != "conditional":
                continue
            binding = json.loads(reuse["value"], object_pairs_hook=unique_fields)
            ref = binding["reuse_prerequisites"][0]["claim"]
            decision = self.selected_claims[_claim_ref_key(ref)]
            value = json.loads(decision["value"], object_pairs_hook=unique_fields)
            disclosures.append({
                "id": f"wording-risk:{identifier}", "kind": "risk",
                "message": ("This wording is composed under an owner-held grant and a bounded "
                            "project risk decision. Third-party wording rights remain uncertain. "
                            "Stop affected use if a competing claim is identified."),
                "qualification": "selected-sces" if not self.synthetic else "synthetic",
                "claim": _plain(ref),
                "decision_sha256": value["decision_sha256"],
                "text_sha256": value["text_sha256"],
            })
        return disclosures

    def validate_variable(self, name, value, *, context=None, clause_ids=None,
                          any_match=False):
        """Check exact contracts for applicable or selected clause units."""
        context = {} if context is None else context
        contracts = [clause["variable_contracts"][name]
                     for clause in self.clauses.values()
                     if name in clause["variables"]
                     and (clause_ids is None or clause["id"] in clause_ids)
                     and all(context.get(key) == expected
                             for key, expected in clause["applicability"].items())
                     and _selected_scope_applies(clause["selected_scope"], context)]
        _check(contracts, f"unrecognized license text variable in this scope: {name}")
        _check(isinstance(value, str) and value.strip() == value
               and bool(value) and all(char == "\n" or char.isprintable()
                                   for char in value),
               "template variables must be explicit single-line text or a qualified path list")

        def problem(contract):
            if contract["kind"] == "identifier-token":
                if (len(value) > contract["max_length"]
                        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", value)):
                    return "value must be a single identifier token"
            elif contract["kind"] == "root-path-list":
                return _root_path_problem(value.split("\n"), contract)
            elif value not in contract["values"]:
                return "value is outside the qualified exact choices"
            return None

        if any_match and len(contracts) > 1:
            errors = set()
            for contract in contracts:
                error = problem(contract)
                if error is None:
                    return
                errors.add(error)
            if len(errors) == 1 and all(c["kind"] == "root-path-list" for c in contracts):
                raise ClauseError(f"{name}: {errors.pop()}")
            raise ClauseError(f"{name}: value is outside the applicable qualified choices")
        for contract in contracts:
            error = problem(contract)
            if error:
                raise ClauseError(f"{name}: {error}")

    def _validate_clause(self, raw):
        _check(isinstance(raw, dict), "clause must be an object")
        _check(raw.keys() <= (_CLAUSE_FIELDS | {"variable_contracts", "supporting"}
                              | ({"synthetic_entity"} if self.synthetic else set())),
               "unsupported clause fields require qualified construction rules")
        identifier, version = raw.get("id"), raw.get("version")
        _check(isinstance(identifier, str) and _ID.fullmatch(identifier)
               and isinstance(version, str) and _VERSION.fullmatch(version),
               "clause needs a stable ID and semantic version")
        text = raw.get("text")
        _check(isinstance(text, str) and text.strip() and "\x00" not in text,
               f"{identifier}: clause text is missing or invalid")
        digest = sha256(text.encode("utf-8")).hexdigest()
        _check(raw.get("text_sha256") == digest,
               f"{identifier}: clause text digest mismatch")
        _check(raw.get("reuse_scope") == "compose",
               f"{identifier}: exact clause composition rights are not recorded")
        if self.synthetic:
            entity = raw.get("synthetic_entity")
            _check(isinstance(entity, dict) and entity.get("kind") == "clause"
                   and entity.get("clause_key") == identifier
                   and entity.get("state") == "active"
                   and isinstance(entity.get("id"), str) and entity["id"],
                   f"{identifier}: explicit synthetic clause entity is required")
            subject = f"e-{entity['id']}"
        else:
            entity_id = raw.get("entity_id")
            _check(isinstance(entity_id, str) and OPAQUE_ID.fullmatch(entity_id),
                   f"{identifier}: accepted clause entity ID is required")
            entity = self.eligible_entities.get(entity_id)
            _check(isinstance(entity, dict) and entity.get("kind") == "clause"
                   and entity.get("state") == "active"
                   and entity.get("clause_key") == identifier,
                   f"{identifier}: no matching accepted clause entity")
            identity_ref = entity.get("identity_claim")
            identity_key = _claim_ref_key(identity_ref)
            identity = self.selected_claims.get(identity_key)
            _check(isinstance(identity, dict) and identity.get("subject") == f"e-{entity_id}"
                   and identity.get("predicate") == "clause-identity"
                   and identity.get("polarity") == "affirmative",
                   f"{identifier}: accepted clause identity is not selected")
            _check_identity_scope(entity, identity, {"clause-id": identifier, "clause-version": version},
                                  identifier)
            subject = f"e-{entity_id}"
        qualifications = raw.get("qualifications")
        _check(isinstance(qualifications, dict)
               and qualifications.keys() == {"meaning", "reuse", "composition"},
               f"{identifier}: exactly meaning, reuse, and composition qualifications are required")
        source = raw.get("source")
        _check(isinstance(source, dict) and bool(source),
               f"{identifier}: clause source provenance is required")
        expresses = tuple(_pair(pair) for pair in raw.get("expresses", ()))
        supporting = raw.get("supporting", False)
        _check(type(supporting) is bool, f"{identifier}: invalid supporting clause marker")
        if supporting:
            _check(not expresses, f"{identifier}: supporting clause cannot express one")
        elif not self.synthetic:
            _check(bool(expresses),
                   f"{identifier}: operative clause must express a qualified decision")
        _check(len(expresses) == len({attribute for attribute, _ in expresses}),
               f"{identifier}: conflicting or duplicate decision binding")
        conditional_directions = {}
        for pair in raw.get("expresses", ()):
            if pair["decision"] == "conditional":
                direction = pair.get("direction")
                _check(self.synthetic or direction in {"grant", "duty"},
                       f"{identifier}: conditional decision needs a qualified grant or duty direction")
                if direction is not None:
                    _check(direction in {"grant", "duty"},
                           f"{identifier}: invalid conditional decision direction")
                    conditional_directions[pair["attribute"]] = direction
            else:
                _check("direction" not in pair,
                       f"{identifier}: direction belongs only to a conditional decision")
        _check(isinstance(raw.get("requires", []), list)
               and isinstance(raw.get("excludes", []), list),
               f"{identifier}: clause dependencies must be JSON arrays")
        requires = tuple(raw.get("requires", ()))
        excludes = tuple(raw.get("excludes", ()))
        for value in (*requires, *excludes):
            _check(isinstance(value, str) and _ID.fullmatch(value) and value != identifier,
                   f"{identifier}: invalid clause dependency")
        _check(not set(requires) & set(excludes),
               f"{identifier}: requires and excludes the same clause")
        order = raw.get("order")
        _check(type(order) is int and 0 <= order <= 1_000_000,
               f"{identifier}: invalid clause order")
        _check(isinstance(raw.get("variables", []), list),
               f"{identifier}: clause variables must be a JSON array")
        variables = tuple(raw.get("variables", ()))
        _check(len(variables) == len(set(variables))
               and all(isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", value)
                       for value in variables)
               and set(variables) == set(_VARIABLE.findall(text)),
               f"{identifier}: placeholder declaration mismatch")
        # No free-form format expansion or hidden substitutions are permitted.
        _check("{{" not in _VARIABLE.sub("", text)
               and "}}" not in _VARIABLE.sub("", text),
               f"{identifier}: malformed template placeholder")
        contracts = raw.get("variable_contracts", {})
        _check(isinstance(contracts, dict) and
               (set(contracts) == set(variables) if not self.synthetic
                else set(contracts) <= set(variables)),
               f"{identifier}: each production placeholder needs an exact qualified contract")
        if self.synthetic:
            contracts = {**{name: {"kind": "identifier-token", "max_length": 80}
                            for name in variables}, **contracts}
        for name, contract in contracts.items():
            _check(isinstance(contract, dict) and contract.get("kind") in
                   {"identifier-token", "enum", "root-path-list"},
                   f"{identifier}: invalid variable contract for {name}")
            if contract["kind"] == "identifier-token":
                _check(contract.keys() == {"kind", "max_length"}
                       and type(contract["max_length"]) is int
                       and 1 <= contract["max_length"] <= 80,
                       f"{identifier}: invalid identifier token contract for {name}")
            elif contract["kind"] == "root-path-list":
                _check(contract.keys() == {"kind", "max_rows", "max_path_length"}
                       and type(contract["max_rows"]) is int
                       and 1 <= contract["max_rows"] <= 10000
                       and type(contract["max_path_length"]) is int
                       and 1 <= contract["max_path_length"] <= 1024,
                       f"{identifier}: invalid root path list contract for {name}")
            else:
                values = contract.get("values")
                _check(contract.keys() == {"kind", "values"}
                       and isinstance(values, list) and 1 <= len(values) <= 32
                       and len(values) == len(set(values))
                       and all(isinstance(value, str) and value
                               and value == value.strip() and value.isprintable()
                               for value in values),
                       f"{identifier}: invalid exact-choice contract for {name}")
        applicability = raw.get("applicability", {})
        _check(isinstance(applicability, dict)
               and all(isinstance(key, str) and key and isinstance(value, str) and value
                       for key, value in applicability.items()),
               f"{identifier}: invalid applicability")
        record_digest = _fingerprint({
            "id": identifier, "version": version, "text": text,
            "text_sha256": digest, "expresses": list(expresses),
            **({"supporting": True} if supporting else {}),
            "requires": list(requires), "excludes": list(excludes),
            "order": order, "variables": list(variables),
            **({"variable_contracts": contracts} if raw.get("variable_contracts") else {}),
            "applicability": applicability, "source": source,
            "reuse_scope": raw["reuse_scope"],
            "entity_id": raw.get("entity_id", entity["id"]),
            **({"conditional_directions": conditional_directions}
               if conditional_directions else {}),
        })
        binding_target = {"target_kind": "clause", "target_id": identifier,
                          "target_version": version, "text_sha256": digest,
                          "record_sha256": record_digest, "source": source}
        raw_meanings = qualifications["meaning"]
        meaning_refs = (raw_meanings if isinstance(raw_meanings, list) else [raw_meanings])
        _check(bool(meaning_refs) and len(meaning_refs) == len({
            _claim_ref_key(ref) for ref in meaning_refs}),
            f"{identifier}: meaning qualifications must be distinct exact claims")
        meanings = tuple(self._selected(
            ref, f"{identifier} meaning", role="meaning",
            target=binding_target, subject=subject) for ref in meaning_refs)
        if supporting and not self.synthetic:
            _check(len(meanings) == 1 and meanings[0].get("category") == "derived"
                   and meanings[0].get("modality") == "descriptive"
                   and "expression" not in json.loads(meanings[0]["value"]),
                   f"{identifier}: supporting text needs one documentary meaning without a decision")
        selected = {role: self._selected(
            qualifications.get(role), f"{identifier} {role}", role=role,
            target=binding_target, subject=subject)
            for role in ("reuse", "composition")}
        # The frozen record digest covers catalog applicability. A selected
        # composition claim can additionally require an owner-rights context;
        # enforce that condition at runtime without changing the reviewed record.
        # A narrower use may be inherent in an expressly selected broad grant.
        # Require an exact reviewed composition binding for each such permission.
        inherent = {}
        if not self.synthetic:
            composition = selected["composition"]
            policy = json.loads(composition["value"], object_pairs_hook=unique_fields)
            if "inherent_permissions" in policy:
                rows = policy["inherent_permissions"]
                _check(composition["category"] == "derived" and isinstance(rows, list)
                       and 0 < len(rows) < len(expresses),
                       f"{identifier}: invalid inherent permission evidence")
                for row in rows:
                    _check(isinstance(row, dict)
                           and row.keys() == {"attribute", "requires", "message"},
                           f"{identifier}: invalid inherent permission record")
                    attr, parents, message = row["attribute"], row["requires"], row["message"]
                    _check(isinstance(attr, str) and (attr, "permit") in expresses
                           and attr not in inherent and isinstance(parents, list) and parents
                           and all(isinstance(p, str) and (p, "permit") in expresses
                                   for p in parents) and len(set(parents)) == len(parents)
                           and isinstance(message, str) and message.strip() and message.isprintable(),
                           f"{identifier}: unsupported inherent permission")
                    inherent[attr] = row
                _check(all(set(row["requires"]).isdisjoint(inherent) for row in rows),
                       f"{identifier}: an inherent permission needs explicit parent grants")
        runtime_applicability = dict(applicability)
        if not self.synthetic:
            holder = selected["composition"]["scope"].get("rights-holder")
            if holder is not None:
                _check(runtime_applicability.get("rights-holder", holder) == holder,
                       f"{identifier}: catalog rights holder conflicts with selected composition scope")
                runtime_applicability["rights-holder"] = holder
        scope_guard = {}
        if not self.synthetic:
            decisions = {decision for _, decision in expresses}
            # Each normative direction in the generated specification requires
            # its own selected meaning evidence for this exact clause text.
            modalities = set()
            if "permit" in decisions:
                modalities.add("permitted")
            if "prohibit" in decisions:
                modalities.add("prohibited")
            if "require" in decisions:
                modalities.add("required")
            modalities.update("permitted" if direction == "grant" else "required"
                              for direction in conditional_directions.values())
            if modalities:
                available = {claim.get("modality") for claim in meanings
                             if claim.get("category") == "normative"}
                _check(modalities <= available,
                       f"{identifier}: selected meaning does not support expressed decision direction")
            # Every supplied meaning must agree with its own decision. More
            # than one expression or meaning needs an individual exact binding;
            # a whole-clause digest cannot disambiguate those relationships.
            strict_expression = len(expresses) > 1 or len(meanings) > 1
            seen_expressions = []
            for meaning in meanings:
                binding = json.loads(meaning["value"], object_pairs_hook=unique_fields)
                expression = binding.get("expression")
                if strict_expression or expression is not None:
                    _check(isinstance(expression, dict)
                           and expression in raw["expresses"],
                           f"{identifier}: each meaning must bind one exact expressed decision")
                else:
                    expression = raw["expresses"][0] if raw["expresses"] else None
                if expression is None:
                    continue
                direction = expression.get("direction")
                expected = ({"permit": "permitted", "prohibit": "prohibited",
                             "require": "required", "explicit_absence": "conditional"}
                            .get(expression["decision"])
                            or ("permitted" if direction == "grant" else "required"))
                if meaning.get("category") == "normative":
                    _check(meaning.get("modality") == expected,
                           f"{identifier}: selected meaning differs from bound decision direction")
                if len(expresses) > 1:
                    _check(expression not in seen_expressions,
                           f"{identifier}: duplicate exact meaning binding")
                seen_expressions.append(expression)
            if len(expresses) > 1:
                _check(len(seen_expressions) == len(raw["expresses"]),
                       f"{identifier}: each expressed decision needs an exact meaning binding")
                normative = [json.loads(claim["value"], object_pairs_hook=unique_fields)
                             .get("expression") for claim in meanings
                             if claim.get("category") == "normative"]
                _check(all(expression in normative for expression in raw["expresses"]),
                       f"{identifier}: each operative expression needs normative meaning evidence")
            # Documentary source scope need not become a questionnaire
            # answer, but an explicit conflicting context cannot receive text.
            for claim in (*meanings, selected["reuse"], selected["composition"]):
                for field in _CONTEXT_SCOPE_METADATA | {"rights-holder"}:
                    value = claim["scope"].get(field)
                    if value is not None:
                        _check(field not in scope_guard or scope_guard[field] == value,
                               f"{identifier}: selected clause scope conflicts across claims")
                        scope_guard[field] = value
            if "rights-holder" in applicability:
                _check(scope_guard.get("rights-holder") == applicability["rights-holder"],
                       f"{identifier}: catalog rights holder conflicts with selected reuse scope")
            for meaning in meanings:
                meaning_scope = meaning["scope"]
                _check(all(applicability.get(field) == meaning_scope[field]
                           for field in ("material", "activity")),
                       f"{identifier}: catalog applicability does not match selected meaning scope")
            scoped_claims = tuple(("meaning", row) for row in meanings) + (
                ("reuse", selected["reuse"]), ("composition", selected["composition"]))
            for role, claim in scoped_claims:
                scope = claim["scope"]
                _check(all(runtime_applicability.get(field) == value
                           for field, value in scope.items()
                           if (field not in _CLAUSE_SCOPE_METADATA
                               or (role != "reuse" and field == "rights-holder"))),
                       f"{identifier}: catalog applicability omits selected {role} scope")
        return {
            "id": identifier, "version": version, "text": text,
            "text_sha256": digest, "record_sha256": record_digest,
            "order": order, "expresses": expresses, "inherent_permissions": inherent,
            "supporting": supporting,
            "conditional_directions": conditional_directions,
            "requires": requires, "excludes": excludes, "variables": variables,
            "variable_contracts": contracts, "qualifications": qualifications,
            "source": source, "applicability": runtime_applicability,
            "selected_scope": scope_guard,
            "entity_id": entity["id"],
        }

    def _validate_rule(self, raw):
        _check(isinstance(raw, dict), "composition rule must be an object")
        _check(raw.keys() <= _RULE_FIELDS | _OPTIONAL_RULE_FIELDS,
               "unsupported composition rule fields require qualified construction rules")
        identifier = raw.get("id")
        _check(isinstance(identifier, str) and _ID.fullmatch(identifier)
               and isinstance(raw.get("version"), str)
               and _VERSION.fullmatch(raw["version"])
               and raw.get("kind") in _RULE_KINDS
               and isinstance(raw.get("message"), str) and raw["message"].strip(),
               "invalid composition rule")
        when_rows = raw.get("when", ())
        _check(all(isinstance(row, dict) and "direction" not in row
                   for row in when_rows),
               f"rule {identifier}: activation direction is unsupported")
        when = tuple(_pair(row) for row in when_rows)
        package_profile = raw["kind"] == "package_profile"
        _check(not when if package_profile else bool(when),
               f"rule {identifier} has invalid activation for its kind")
        _check(len(when) == len({attribute for attribute, _ in when}),
               f"rule {identifier} has conflicting activation conditions")
        members = raw.get("member_clause_ids")
        extensions = raw.get("package_extensions", [])
        if "package_extensions" in raw:
            _check(package_profile and isinstance(extensions, list) and bool(extensions),
                   f"rule {identifier}: expected a nonempty list of exact package extensions")
        if package_profile:
            _check(isinstance(members, list) and len(members) >= 2
                   and all(isinstance(value, str) and value in self.clauses
                           for value in members)
                   and len(set(members)) == len(members),
                   f"rule {identifier}: package members must be distinct catalog clauses")
            _check(members == sorted(members, key=lambda value: (
                self.clauses[value]["order"], value)),
                f"rule {identifier}: package members differ from renderer order")
            # An extension names the entire reviewed sequence. Two reviewed
            # extensions never implicitly authorize their combination.
            seen = set()
            for sequence in extensions:
                _check(isinstance(sequence, list)
                       and all(isinstance(c, str) and c in self.clauses for c in sequence)
                       and len(sequence) == len(set(sequence))
                       and set(members) < set(sequence)
                       and tuple(sequence) not in seen,
                       f"rule {identifier}: invalid or duplicate package extension")
                _check(sequence == sorted(sequence, key=lambda c: (self.clauses[c]["order"], c)),
                       f"rule {identifier}: extension differs from renderer order")
                included = set(sequence)
                _check(all(set(self.clauses[c]["requires"]) <= included
                           and not included.intersection(self.clauses[c]["excludes"])
                           for c in sequence),
                       f"rule {identifier}: incompatible extension dependencies")
                seen.add(tuple(sequence))
        else:
            _check(members is None,
                   f"rule {identifier}: only package profiles may list member clauses")
        _check(isinstance(raw.get("question_ids", []), list),
               f"rule {identifier}: question IDs must be a JSON array")
        question_ids = tuple(raw.get("question_ids", ()))
        _check(all(isinstance(value, str) and _ATTRIBUTE_ID.fullmatch(value)
                   for value in question_ids), f"rule {identifier} has invalid question IDs")
        _check(raw["kind"] == "risk" or bool(question_ids),
               f"rule {identifier} requires targeted question IDs")
        profile_key, profile_version = raw.get("profile_key"), raw.get("profile_version")
        if not self.synthetic:
            _check(isinstance(profile_key, str) and _ID.fullmatch(profile_key)
                   and isinstance(profile_version, str) and _VERSION.fullmatch(profile_version),
                   f"rule {identifier}: exact composition profile key and version are required")
        fingerprint = {
            "id": identifier, "version": raw["version"], "kind": raw["kind"],
            "when": list(when), "message": raw["message"],
            "question_ids": list(question_ids),
            "profile_key": profile_key, "profile_version": profile_version,
            "profile_entity_id": raw.get("profile_entity_id"),
        }
        if package_profile:
            fingerprint["member_clause_ids"] = members
            if extensions:
                fingerprint["package_extensions"] = extensions
        rule_digest = _fingerprint(fingerprint)
        subject = None
        if not self.synthetic:
            profile_id = raw.get("profile_entity_id")
            _check(isinstance(profile_id, str) and OPAQUE_ID.fullmatch(profile_id),
                   f"rule {identifier}: accepted composition profile is required")
            profile = self.eligible_entities.get(profile_id)
            _check(isinstance(profile, dict) and profile.get("kind") == "composition-profile"
                   and profile.get("state") == "active"
                   and profile.get("profile_key") == profile_key,
                   f"rule {identifier}: no matching accepted composition profile")
            identity = self.selected_claims.get(_claim_ref_key(profile.get("identity_claim")))
            _check(isinstance(identity, dict) and identity.get("subject") == f"e-{profile_id}"
                   and identity.get("predicate") == "composition-profile-identity"
                   and identity.get("polarity") == "affirmative",
                   f"rule {identifier}: composition profile identity is not selected")
            _check_identity_scope(profile, identity,
                                  {"profile-key": profile_key, "profile-version": profile_version},
                                  f"rule {identifier}")
            subject = f"e-{profile_id}"
        selected = self._selected(
            raw.get("qualification"), f"rule {identifier}", role="composition",
            target={"target_kind": "composition-rule", "target_id": identifier,
                    "target_version": raw["version"], "rule_sha256": rule_digest,
                    "profile_entity_id": raw.get("profile_entity_id"),
                    "profile_key": profile_key, "profile_version": profile_version},
            subject=subject)
        applicability = ({} if self.synthetic else {
            key: value for key, value in selected["scope"].items()
            if key not in _RULE_SCOPE_METADATA})
        selected_scope = ({} if self.synthetic else {
            key: value for key, value in selected["scope"].items()
            if key in _CONTEXT_SCOPE_METADATA})
        result = {"id": identifier, "version": raw["version"], "kind": raw["kind"],
                "when": when, "message": raw["message"],
                "question_ids": question_ids, "qualification": raw["qualification"],
                "rule_sha256": rule_digest,
                "applicability": applicability,
                "selected_scope": selected_scope,
                "profile_key": profile_key, "profile_version": profile_version,
                "profile_entity_id": raw.get("profile_entity_id")}
        if package_profile:
            result["member_clause_ids"] = tuple(members)
            if extensions:
                result["package_extensions"] = tuple(tuple(seq) for seq in extensions)
        return result

    def _validate_equivalence(self, raw):
        _check(isinstance(raw, dict) and raw.keys() == {
                   "spec_sha256", "entity_id", "identifier", "text_route", "qualification"}
               and isinstance(raw.get("spec_sha256"), str)
               and _HEX.fullmatch(raw["spec_sha256"])
               and isinstance(raw.get("entity_id"), str) and raw["entity_id"]
               and isinstance(raw.get("identifier"), str) and raw["identifier"],
               "invalid exact existing-license equivalence")
        route = raw.get("text_route")
        _check(isinstance(route, dict) and route.keys() == {"identifier", "sha256"}
               and route.get("identifier") == raw["identifier"]
               and isinstance(route.get("sha256"), str) and _HEX.fullmatch(route["sha256"]),
               "existing-license equivalence needs an exact authoritative text route")
        entity = self.eligible_entities.get(raw["entity_id"])
        if not self.synthetic:
            _check(isinstance(entity, dict) and entity.get("kind") == "license"
                   and entity.get("state") == "active",
                   "existing-license equivalence requires an accepted license entity")
        selected = self._selected(raw.get("qualification"), "existing-license equivalence",
                                  role="equivalence",
                                  target={"target_kind": "license-equivalence",
                                          "target_id": raw["entity_id"],
                                          "identifier": raw["identifier"],
                                          "spec_sha256": raw["spec_sha256"],
                                          "text_route": route},
                                  subject=f"e-{raw['entity_id']}" if not self.synthetic else None)
        result = dict(raw)
        if not self.synthetic:
            # The selected equivalence must identify the canonical edition
            # and exact source revision, independently of caller context.
            identity = entity.get("identity_scope")
            _check(isinstance(identity, Mapping)
                   and all(isinstance(identity.get(key), str) and identity[key]
                           for key in ("edition", "revision")),
                   "existing-license equivalence needs canonical edition and revision")
            _check(all(selected["scope"].get(key) == identity[key]
                       for key in ("edition", "revision")),
                   "existing-license equivalence scope differs from canonical edition or revision")
            result["applicability"] = {
                key: value for key, value in selected["scope"].items()
                if key not in _EQUIVALENCE_SCOPE_METADATA}
            result["selected_scope"] = {
                key: value for key, value in selected["scope"].items()
                if key in _CONTEXT_SCOPE_METADATA}
        return result

    @staticmethod
    def equivalence_applies(row, context):
        return (all(context.get(key) == value
                    for key, value in row.get("applicability", {}).items())
                and _selected_scope_applies(row.get("selected_scope", {}), context))

    def _check_cycles(self):
        pending = set()
        done = set()
        for root in self.clauses:
            if root in done:
                continue
            pending.add(root)
            stack = [(root, iter(self.clauses[root]["requires"]))]
            while stack:
                identifier, dependencies = stack[-1]
                dependency = next(dependencies, None)
                if dependency is None:
                    pending.remove(identifier)
                    done.add(identifier)
                    stack.pop()
                else:
                    _check(dependency not in pending,
                           f"cyclic clause dependency at {dependency}")
                    if dependency not in done:
                        pending.add(dependency)
                        stack.append((dependency,
                                      iter(self.clauses[dependency]["requires"])))

    @staticmethod
    def _package_members(rule):
        members = set(rule["member_clause_ids"])
        for seq in rule.get("package_extensions", ()):
            members.update(seq)
        return members

    def _partition_rules(self, decisions, context, *, clause_ids=()):
        context = {} if context is None else context
        clause_ids = frozenset(clause_ids)
        matched = []
        unresolved = []
        for rule in self.rules:
            if rule["kind"] == "package_profile":
                if not clause_ids.intersection(self._package_members(rule)):
                    continue
            elif not _match(rule["when"], decisions):
                continue
            if any(key in context and context[key] != value
                   for key, value in rule["applicability"].items()):
                continue
            selected_representation = rule["selected_scope"].get("representation")
            if (selected_representation is not None
                    and "representation" in context
                    and context["representation"] != selected_representation):
                # Distinct qualified source/binary rule forms are alternatives.
                continue
            _check(not any(key != "representation" and key in context
                           and context[key] != value
                           for key, value in rule["selected_scope"].items()),
                   f"rule {rule['id']}: selected rule scope conflicts with frozen evidence")
            missing = sorted({key for key in rule["applicability"] if key not in context}
                             | {key for key in _REQUIRED_CONTEXT_SCOPE
                                if key in rule["selected_scope"] and key not in context})
            if missing:
                item = {"id": rule["id"], "kind": rule["kind"],
                        "missing_context": missing,
                        "question_ids": list(rule["question_ids"]),
                        "qualification": _plain(rule["qualification"])}
                if rule["kind"] == "package_profile":
                    item["member_clause_ids"] = list(rule["member_clause_ids"])
                    if "package_extensions" in rule:
                        item["package_extensions"] = _plain(rule["package_extensions"])
                unresolved.append(item)
            else:
                matched.append(_plain(rule))
        return matched, unresolved

    def validate_rule_references(self, definitions):
        """Reject selected rules the shared questionnaire cannot activate or target."""
        definitions = tuple(definitions)
        by_id = {definition.id: definition for definition in definitions}
        _check(len(by_id) == len(definitions),
               "composition rule vocabulary has duplicate attributes")
        for clause in self.clauses.values():
            if not self.synthetic:
                for attribute, decision in clause["expresses"]:
                    definition = by_id.get(attribute)
                    _check(definition is not None and decision in definition.options,
                           f"clause {clause['id']}: expressed decision is absent from the vocabulary")
            for attribute, direction in clause["conditional_directions"].items():
                definition = by_id.get(attribute)
                _check(definition is not None and "conditional" in definition.options,
                       f"clause {clause['id']}: conditional question is absent from the vocabulary")
                expected = definition.direction
                if expected is None:
                    expected = ("grant" if "permit" in definition.options
                                and "require" not in definition.options else
                                "duty" if "require" in definition.options
                                and "permit" not in definition.options else None)
                _check(expected == direction,
                       f"clause {clause['id']}: conditional direction differs from the vocabulary")
        for rule in self.rules:
            for attribute, decision in rule["when"]:
                _check(attribute in by_id and decision in by_id[attribute].options,
                       f"rule {rule['id']}: activation decision is absent from the vocabulary")
            for identifier in rule["question_ids"]:
                _check(identifier in by_id,
                       f"rule {rule['id']}: target question is absent from the vocabulary")

    def matching_rules(self, decisions, *, context=None):
        return self._partition_rules(decisions, context)[0]

    def unresolved_rules(self, decisions, *, context=None):
        """Return decision-matching rules whose applicability cannot be decided."""
        return self._partition_rules(decisions, context)[1]

    def package_profile_rules(self, clause_ids, *, context=None):
        """Return exact package rules touched by a proposed clause set."""
        clause_ids = frozenset(clause_ids)
        touched = {identifier for rule in self.rules
                   if rule["kind"] == "package_profile"
                   for identifier in self._package_members(rule) if identifier in clause_ids}
        matched, unresolved = self._partition_rules({}, context, clause_ids=clause_ids)
        matched = [row for row in matched if row["kind"] == "package_profile"]
        unresolved = [row for row in unresolved if row["kind"] == "package_profile"]
        covered = {identifier for rule in (*matched, *unresolved)
                   for identifier in self._package_members(rule) if identifier in clause_ids}
        # An incompatible caller context must not disable every package rule
        # for a selected member and silently permit a partial license.
        return matched, unresolved, sorted(touched - covered)

    def compose(self, decisions: Mapping[str, str], *, variables=None, context=None,
                required_variables=(), unavailable_variables=()):
        """Expose only synthetic rendering; production text needs session gates."""
        if not self.synthetic:
            return {"text": None, "clauses": [], "conflicts": [],
                    "unsupported": [{"reason": (
                        "Use GenerationSession.package with a validated knowledge "
                        "snapshot to apply all composition and contradiction gates.")}] }
        return self._compose_unchecked(
            decisions, variables=variables, context=context,
            required_variables=required_variables,
            unavailable_variables=unavailable_variables)

    def _compose_unchecked(self, decisions: Mapping[str, str], *, variables=None,
                           context=None, required_variables=(),
                           unavailable_variables=()):
        with self.composition_guard():
            return self._compose_locked(
                decisions, variables=variables, context=context,
                required_variables=required_variables,
                unavailable_variables=unavailable_variables)

    @staticmethod
    def _answers_cover_clause(row, decisions):
        for attribute, decision in row["expresses"]:
            if decisions.get(attribute) == decision:
                continue
            linked = row["inherent_permissions"].get(attribute)
            if (linked is None or decisions.get(attribute) != "no_preference"
                    or not all(decisions.get(key) == "permit" for key in linked["requires"])):
                return False
        return True

    def _unavailable_reuse(self):
        """Propagate a failed reuse check to every clause that requires it."""
        return self._with_dependents(key for key, row in self.clauses.items()
                                     if not self._reuse_current(row))

    def _with_dependents(self, blocked):
        unavailable = set(blocked)
        if unavailable:
            parents = {}
            for key, row in self.clauses.items():
                for dependency in row["requires"]:
                    parents.setdefault(dependency, []).append(key)
            pending = list(unavailable)
            while pending:
                for parent in parents.get(pending.pop(), ()):
                    if parent not in unavailable:
                        unavailable.add(parent)
                        pending.append(parent)
        return unavailable

    def _required_units(self, row):
        pending = [row["id"]]
        seen = set()
        while pending:
            identifier = pending.pop()
            if identifier not in seen:
                seen.add(identifier)
                unit = self.clauses[identifier]
                pending.extend(unit["requires"])
                yield unit

    def _scope_failures(self, context):
        """Keep missing or mismatched scope separate from unassessed dimensions."""
        dimensions = set(context)
        if context.get("material") == "software":
            dimensions.discard("material")
        outside = self._with_dependents(
            key for key, row in self.clauses.items()
            if any(context.get(k) != v for k, v in row["applicability"].items())
            or not _selected_scope_applies(row["selected_scope"], context))
        unassessed = self._with_dependents(
            key for key, row in self.clauses.items()
            if dimensions - row["applicability"].keys() - row["selected_scope"].keys())
        return outside, unassessed

    def _applicable_wordings(self, context):
        outside, unassessed = self._scope_failures(context)
        unavailable = self._unavailable_reuse() | outside | unassessed
        for row in self.clauses.values():
            if row["id"] not in unavailable:
                yield row

    def available_expressions(self, context):
        """Return current in-scope choices without promising joint composition."""
        with self.composition_guard():
            return frozenset(pair for row in self._applicable_wordings(context)
                             for pair in row["expresses"])

    def scope_gaps(self, unsupported, decisions, context):
        """Identify dimensions blocking every usable wording for a requested decision."""
        pairs = {(item["attribute"], item["decision"]) for item in unsupported
                 if "attribute" in item and "decision" in item}
        missing, different = set(), set()
        if not pairs:
            return missing, different
        unavailable = self._unavailable_reuse()
        by_pair = {}
        for row in self.clauses.values():
            matched = pairs.intersection(row["expresses"])
            if not matched or row["id"] in unavailable or not self._answers_cover_clause(row, decisions):
                continue
            absent, mismatch = set(), set()
            for unit in self._required_units(row):
                required = set(unit["applicability"]) | (_REQUIRED_CONTEXT_SCOPE & unit["selected_scope"].keys())
                absent.update(required - context.keys())
                mismatch.update(key for scope in (unit["applicability"], unit["selected_scope"])
                                for key, value in scope.items() if key in context and context[key] != value)
            for pair in matched:
                if pair in by_pair:
                    prior = by_pair[pair]
                    by_pair[pair] = prior[0] & absent, prior[1] & mismatch
                else:
                    by_pair[pair] = absent, mismatch
        for absent, mismatch in by_pair.values():
            missing.update(absent)
            different.update(mismatch)
        return missing, different

    def pending_wording_links(self, decisions, context, targets):
        """Find shared terms of current wording alternatives for unanswered questions."""
        if not decisions or not targets:
            return {}
        requested = set(decisions.items())
        common = {}
        with self.composition_guard():
            available = {row["id"]: row for row in self._applicable_wordings(context)}
            for identifier, row in available.items():
                triggers = requested.intersection(row["expresses"])
                if not triggers:
                    continue
                # Follow only required clauses and package cores. An optional
                # extension must never become a suggested prerequisite.
                pending = [identifier]
                seen = set()
                terms = set()
                while pending:
                    member = pending.pop()
                    if member in seen:
                        continue
                    seen.add(member)
                    rules, unresolved, uncovered = self.package_profile_rules([member], context=context)
                    if member not in available or unresolved or uncovered:
                        terms.clear()
                        break
                    unit = available[member]
                    pending.extend(unit["requires"])
                    for rule in rules:
                        pending.extend(rule["member_clause_ids"])
                    terms.update((key, state) for key, state in unit["expresses"]
                                 if key in targets and key not in unit["inherent_permissions"])
                for trigger in triggers:
                    common[trigger] = common.get(trigger, terms) & terms
        links = {}
        for trigger, terms in sorted(common.items()):
            for term in terms:
                links.setdefault(term, []).append(trigger)
        return links

    def linked_decisions(self, pair, decisions, context):
        """Explain common wording constraints, without selecting a clause or changing answers."""
        common = None
        with self.composition_guard():
            for row in self._applicable_wordings(context):
                if pair not in row["expresses"]:
                    continue
                missing = {(key, value) for unit in self._required_units(row)
                           for key, value in unit["expresses"]
                           if decisions.get(key) != value and key not in unit["inherent_permissions"]}
                common = missing if common is None else common & missing
                if not common:
                    break
        return sorted(common or ())

    def conflicting_grants(self, unsupported, decisions, context):
        """Find shared effects per parent and the other decisions explained by those grants."""
        parents = {item["attribute"] for item in unsupported
                   if item.get("decision") == "permit" and decisions.get(item.get("attribute")) == "permit"}
        return self._shared_grant_conflicts(parents, decisions, context)

    def pending_grant_conflicts(self, decisions, context):
        """Check active grants before the user finishes the other categories."""
        parents = {key for key, value in decisions.items() if value == "permit"}
        effects, _ = self._shared_grant_conflicts(parents, decisions, context)
        return effects

    def _shared_grant_conflicts(self, parents, decisions, context):
        if not parents or not set(decisions.values()) & {"prohibit", "conditional", "explicit_absence"}:
            return [], set()
        common = {}
        with self.composition_guard():
            for row in self._applicable_wordings(context):
                matched = {key for key, value in row["expresses"] if decisions.get(key) == value}
                for parent in parents & matched:
                    conflicts = {(key, tuple(sorted(effect["requires"])), effect["message"])
                                 for key, effect in row["inherent_permissions"].items()
                                 if parent in effect["requires"]
                                 and all(decisions.get(p) == "permit" for p in effect["requires"])
                                 and decisions.get(key) in {"prohibit", "conditional", "explicit_absence"}}
                    if parent in common:
                        prior, shared = common[parent]
                        conflicts &= prior
                        covered = matched & shared
                    else:
                        covered = matched
                    common[parent] = conflicts, covered
        effects, explained = set(), set()
        for conflicts, covered in common.values():
            if conflicts:
                effects.update(conflicts)
                explained.update(covered)
        return sorted(effects), explained

    @staticmethod
    def permission_summary(effects):
        """Render each permission next to its own individual choice warning."""
        if not effects:
            return ""
        lines = ["", "Effects of the broader permissions you selected"]
        for item in effects:
            lines.append("- " + item["message"])
            if item["individual_answer"] != "permit":
                lines.append("  You did not separately request this permission.")
        return "\n".join(lines) + "\n"

    def permission_disclosures(self, clause_ids, specification):
        """Keep the selected wording's effects distinct from recorded user choices."""
        given = {row["attribute"]: row["decision"] for row in specification["decisions"]}
        skipped = set(specification.get("no_preference_attributes", ()))
        return [{"id": f"grant-effect:{identifier}:{attribute}", "kind": "risk",
                 "attribute": attribute, "requires": list(item["requires"]),
                 "individual_answer": ("no_preference" if attribute in skipped else given.get(attribute)),
                 "message": item["message"],
                 "claim": _plain(self.clauses[identifier]["qualifications"]["composition"])}
                for identifier in clause_ids
                for attribute, item in sorted(self.clauses[identifier]["inherent_permissions"].items())]

    def _compose_locked(self, decisions: Mapping[str, str], *, variables=None,
                        context=None, required_variables=(),
                        unavailable_variables=(), plan_only=False):
        """Internal renderer; GenerationSession applies the production gates."""
        variables = {} if variables is None else dict(variables)
        context = {} if context is None else dict(context)
        _check(all(isinstance(key, str) and isinstance(value, str)
                   and value.strip() and value == value.strip()
                   and all(char == "\n" or char.isprintable() for char in value)
                   for key, value in variables.items()),
               "template variables must be explicit single-line text or a qualified path list")
        required_variables = frozenset(required_variables)
        unavailable_variables = frozenset(unavailable_variables)
        _check(not required_variables & unavailable_variables
               and all(isinstance(name, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", name)
                       for name in unavailable_variables),
               "invalid unavailable license text variables")
        _check(all(isinstance(name, str) and (name in variables or plan_only)
                   for name in required_variables),
               "required decision parameters must have explicit values")
        requested = {(key, value) for key, value in decisions.items()
                     if value != "no_preference"}
        # A clause can impose duties beyond the decisions it advertises.
        # Silence in its metadata cannot verify an intentional omission.
        if not any(value != "explicit_absence" for _, value in requested):
            return {"text": None, "clauses": [],
                    "unsupported": [{"reason": "No operative licensing provision was selected."}],
                    "conflicts": []}
        outside, unchecked = self._scope_failures(context)
        unanswered = self._with_dependents(key for key, row in self.clauses.items()
                                            if not self._answers_cover_clause(row, decisions))
        applicable = [row for key, row in self.clauses.items()
                      if key not in unanswered and key not in outside]
        requested_scope = set(context)
        if context.get("material") == "software":
            requested_scope.discard("material")
        # Every selected clause must assess each caller-supplied dimension.
        # Filter before search so a generic earlier clause cannot conceal a
        # qualified scoped alternative for the same decision.
        potential = [row for row in applicable if row["id"] not in unchecked]
        # Validate each variable only against a composition that uses it.
        # A revised answer can leave an old value in session state while a
        # different qualified alternative no longer needs that variable.
        unavailable = self._unavailable_reuse()
        reusable = [row for row in potential if row["id"] not in unavailable]
        eligible = [row for row in reusable if not set(row["variables"]) & unavailable_variables]
        choices = {
            pair: tuple(sorted((row["id"] for row in eligible if pair in row["expresses"]),
                               key=lambda identifier: (
                                   -len(set(self.clauses[identifier]["variables"]) & required_variables),
                                   len(set(self.clauses[identifier]["variables"]) - variables.keys()),
                                   self.clauses[identifier]["order"], identifier)))
            for pair in requested
        }
        unsupported = []
        for pair in sorted(requested):
            if choices[pair]:
                continue
            unassessed = sorted({dimension
                                 for row in applicable if pair in row["expresses"]
                                 for unit in self._required_units(row)
                                 for dimension in requested_scope
                                 if dimension not in unit["applicability"]
                                 and dimension not in unit["selected_scope"]}) if not any(
                                     pair in row["expresses"] for row in potential) else []
            blockers = []
            if unassessed:
                reason = ("No qualified clause assesses every requested context dimension: "
                          + ", ".join(unassessed) + ".")
            elif any(pair in row["expresses"] for row in reusable):
                reason = "Available qualified clauses require a detail for an inactive licensing choice."
            elif any(pair in row["expresses"] for row in potential):
                reason = ("Reuse authorization is no longer current for matching wording or "
                          "a required supporting clause. Keep the specification until reuse "
                          "is verified or select another supported provision.")
            elif pair[1] == "explicit_absence":
                reason = (f"The available wording does not verify the requested omission "
                          f"of {pair[0].replace('_', ' ')} in this scope. Revise the choice "
                          "or keep the specification without generating text.")
            else:
                # An exact expression can exist but require another answer.
                # Never call two choices legally contradictory on this basis.
                alternatives = [
                    {key for unit in self._required_units(row) for key, value in unit["expresses"]
                     if key != pair[0] and decisions.get(key) not in (None, "no_preference", value)}
                    for identifier, row in self.clauses.items()
                    if pair in row["expresses"] and identifier not in outside
                    and identifier not in unchecked and identifier not in unavailable
                ]
                if alternatives and all(alternatives):
                    blockers = sorted(set.union(*alternatives))
                    reason = (f"Each available wording for {pair[0].replace('_', ' ')} would change "
                              "at least one of these choices: " + ", ".join(blockers)
                              + ". Review the combination. No answers have changed.")
                elif alternatives:
                    reason = ("Wording exists for this choice but also depends on other answers. "
                              "Review the linked decisions and package requirements.")
                else:
                    reason = "No qualified reusable clause expresses this decision in this scope."
            item = {"attribute": pair[0], "decision": pair[1], "reason": reason}
            if blockers:
                item["different_answers"] = blockers
            if unassessed:
                item["context_dimensions"] = unassessed
            unsupported.append(item)
        if unsupported:
            return {"text": None, "clauses": [], "unsupported": unsupported,
                    "conflicts": []}

        # Each recursive search step resolves a requested decision or a
        # required variable. Bound that depth before Python's stack limit so
        # oversized specifications return an explicit unsupported result.
        if len(requested) + len(required_variables) > 256:
            return {"text": None, "clauses": [],
                    "unsupported": [{"reason": "Qualified clause search depth limit reached; narrow the specification."}],
                    "conflicts": []}
        unused_parameters_seen = set()
        field_errors = None

        def closure(initial, *, exact_package=False):
            expanded = set(initial)
            pending = list(initial)
            while pending:
                identifier = pending.pop()
                clause = self.clauses[identifier]
                if (set(clause["variables"]) & unavailable_variables
                        or not self._reuse_current(clause)):
                    return None
                if (not self._answers_cover_clause(clause, decisions)
                        or any(context.get(key) != value
                               for key, value in clause["applicability"].items())
                        or not _selected_scope_applies(clause["selected_scope"], context)
                        or any(dimension not in clause["applicability"]
                               and dimension not in clause["selected_scope"]
                               for dimension in requested_scope)):
                    return None
                for dependency in clause["requires"]:
                    if dependency not in expanded:
                        expanded.add(dependency)
                        pending.append(dependency)
            if exact_package and expanded != initial:
                return None
            if any(set(self.clauses[identifier]["excludes"]) & expanded
                   for identifier in expanded):
                return None
            return frozenset(expanded)

        def ready(expanded):
            # Only a complete, allowed sequence can justify asking the author
            # for identifying fields. Never combine fields from competing paths.
            nonlocal field_errors
            missing = {variable for identifier in expanded
                       for variable in self.clauses[identifier]["variables"]
                       if variable not in variables}
            invalid = set()
            for identifier in sorted(expanded):
                for name in sorted(self.clauses[identifier]["variables"]):
                    if name in missing:
                        continue
                    try:
                        self.validate_variable(name, variables[name],
                                               context=context, clause_ids={identifier})
                    except ClauseError:
                        invalid.add(name)
            if not missing and not invalid:
                return True
            # Prefer retaining supplied values, then asking fewer questions.
            cost = (len(invalid), len(missing))
            if field_errors is None or cost < field_errors[0]:
                field_errors = cost, missing, invalid, expanded
            return False

        failed = set()
        visits = 0
        exhausted = False

        rejected_sequence = None

        def ordered_ids(members):
            return sorted(members, key=lambda key: (self.clauses[key]["order"], key))

        def accepts_sequence(matched, members):
            order = ordered_ids(members)
            return all(any(order == list(sequence) for sequence in
                           (rule["member_clause_ids"], *rule.get("package_extensions", ())))
                       for rule in matched)

        def search(selected):
            nonlocal visits, exhausted, rejected_sequence
            if selected in failed:
                return None
            visits += 1
            if visits > 50_000:
                exhausted = True
                return None
            covered = {pair for identifier in selected
                       for pair in self.clauses[identifier]["expresses"]}
            remaining = requested - covered
            if not remaining:
                unused = required_variables - {variable for identifier in selected
                                               for variable in self.clauses[identifier]["variables"]}
                if unused:
                    # A second qualified clause may express the same decision
                    # while incorporating a different required parameter.
                    additions = sorted(
                        (row for row in eligible if row["id"] not in selected
                         and set(row["variables"]) & unused),
                        key=lambda row: (-len(set(row["variables"]) & unused),
                                         row["order"], row["id"]))
                    for row in additions:
                        expanded = closure(selected | {row["id"]})
                        if expanded is None:
                            continue
                        result = search(expanded)
                        if result is not None:
                            return result
                        if exhausted:
                            break
                    unused_parameters_seen.update(unused)
                    failed.add(selected)
                    return None
                # A locally matching clause can prevent an otherwise valid
                # package. Try all qualified alternatives before reporting it.
                matched, pending, uncovered = self.package_profile_rules(selected, context=context)
                if not pending and not uncovered:
                    if accepts_sequence(matched, selected):
                        if ready(selected):
                            return selected
                        failed.add(selected)
                        return None
                    # Two required units may express the same choice. Covering
                    # every decision can therefore leave a package incomplete.
                    # Add only mandatory members, never optional extensions.
                    core = selected.union(*(r["member_clause_ids"] for r in matched))
                    if core != selected and accepts_sequence(matched, core):
                        # Newly included units may trigger other package rules.
                        rules, unresolved, missing = self.package_profile_rules(core, context=context)
                        if not unresolved and not missing and accepts_sequence(rules, core):
                            expanded = closure(core, exact_package=True)
                            if expanded is not None and ready(expanded):
                                return expanded
                if rejected_sequence is None:
                    rejected_sequence = selected
                failed.add(selected)
                return None
            pair = min(remaining, key=lambda item: (len(choices[item]), item))
            for identifier in choices[pair]:
                expanded = closure(selected | {identifier})
                if expanded is None:
                    continue
                result = search(expanded)
                if result is not None:
                    return result
                if exhausted:
                    break
            failed.add(selected)
            return None

        expanded = search(frozenset())
        if expanded is None:
            if exhausted:
                return {"text": None, "clauses": [],
                        "unsupported": [{"reason": "Qualified clause search limit reached; narrow the specification."}],
                        "conflicts": []}
            if field_errors is not None:
                _, missing, invalid, candidate = field_errors
                if plan_only and not invalid:
                    return {"planned_ids": ordered_ids(candidate)}
                return {"text": None, "clauses": [],
                        "unsupported": [{"variables": sorted(invalid or missing),
                                         "reason": ("No compatible qualified clause accepts the supplied value in this scope."
                                                    if invalid else "Required license text fields have not been supplied.")}],
                        "conflicts": []}
            if rejected_sequence is not None:
                order = ordered_ids(rejected_sequence)
                return {"text": None, "clauses": [], "conflicts": [],
                        "unsupported": [{"kind": "rejected-sequence", "clause_ids": order,
                                         "reason": "The selected clauses lack a matching package profile."}]}
            if unused_parameters_seen:
                return {"text": None, "clauses": [],
                        "unsupported": [{"unused_parameters": sorted(unused_parameters_seen),
                                         "reason": "No compatible qualified clause incorporates every stated decision parameter."}],
                        "conflicts": []}
            return {"text": None, "clauses": [], "unsupported": [],
                    "conflicts": [{"attributes": sorted(attribute for attribute, _ in requested),
                                   "reason": "No compatible qualified clause composition expresses all decisions."}]}
        if plan_only:
            return {"planned_ids": ordered_ids(expanded)}
        ordered = [self.clauses[key] for key in ordered_ids(expanded)]
        missing_variables = sorted({variable for clause in ordered
                                    for variable in clause["variables"] if variable not in variables})
        if missing_variables:
            unsupported.append({"variables": missing_variables,
                                "reason": "Required license text fields have not been supplied."})
        if unsupported:
            return {"text": None, "clauses": [], "unsupported": unsupported,
                    "conflicts": []}
        rendered = []
        for clause in ordered:
            # The catalog pin covers its exact source text. A rendered unit
            # covers exactly the segment emitted between license separators.
            emitted = _render_clause_text(clause, variables)
            rendered.append({
                "id": clause["id"], "version": clause["version"],
                "text_sha256": clause["text_sha256"],
                "record_sha256": clause["record_sha256"],
                "rendered_sha256": sha256(emitted.encode("utf-8")).hexdigest(),
                "qualifications": _plain(clause["qualifications"]),
                "source": _plain(clause["source"]),
                "applicability": _plain(clause["applicability"]),
                "selected_scope": _plain(clause["selected_scope"]), "text": emitted,
            })
        text = "\n\n".join(row["text"] for row in rendered) + "\n"
        if "{{" in text or "}}" in text:
            return {"text": None, "clauses": [],
                    "unsupported": [{"reason": "Rendered license text contains an unresolved template placeholder."}],
                    "conflicts": []}
        return {"text": text, "clauses": rendered, "unsupported": [], "conflicts": []}
