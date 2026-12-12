"""Versioned, qualified clause composition for generated license drafts.

This module contains no legal language. A clause is usable only when its exact
bytes, meaning and reuse references are present in a validated SCES selection.
Synthetic fixtures exercise the mechanism but must be identified as synthetic.
"""

from __future__ import annotations

from hashlib import sha256
from copy import deepcopy
import json
import re
from typing import Mapping

from .records import DataError, OPAQUE_ID


class ClauseError(DataError):
    """A clause library or composition request failed a safety gate."""


_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
_ATTRIBUTE_ID = re.compile(r"[a-z][a-z0-9_]*\Z")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_VARIABLE = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
_DECISIONS = {"permit", "prohibit", "require", "conditional", "explicit_absence"}
_RULE_KINDS = {"contradiction", "risk", "require_answer", "allow-composition"}
_BINDING_SCHEMA = "software-commons/clause-qualification-v1"
_MEANING_PREDICATES = {"clause-meaning"}


def _check(condition, message):
    if not condition:
        raise ClauseError(message)


def _claim_key(ref):
    _check(isinstance(ref, dict) and ref.get("kind") == "claim"
           and isinstance(ref.get("id"), str) and _ID.fullmatch(ref["id"])
           and type(ref.get("revision")) is int and ref["revision"] >= 1,
           f"invalid exact claim reference: {ref!r}")
    return ref["id"], ref["revision"]


def _claim_row(item):
    _check(isinstance(item, dict), "selected claim must be an object")
    if isinstance(item.get("claim"), dict):
        row = {**item, **item["claim"]}
    else:
        row = item
    _claim_key(row)
    return row


def _pair(row):
    _check(isinstance(row, dict) and isinstance(row.get("attribute"), str)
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


class ClauseLibrary:
    """Validate and render a deterministic, evidence-gated clause set.

    `selected_claims` must be full rows from the pinned, checked qualified
    export. Exact references alone cannot qualify production clauses. The
    machine-readable claim value binds its role, exact text and source.
    """

    def __init__(self, data: Mapping, *, selected_claims=(), eligible_entities=(), synthetic=False):
        _check(isinstance(data, Mapping) and data.get("schema_version") == "1.0.0",
               "unsupported clause library schema")
        self.version = data["schema_version"]
        self.knowledge_revision = data.get("knowledge_revision")
        _check(isinstance(self.knowledge_revision, str) and self.knowledge_revision,
               "clause library requires a pinned knowledge revision")
        self._synthetic_mode = bool(synthetic)
        self.selected_claims = {_claim_key(_claim_row(item)): _claim_row(item)
                                for item in selected_claims}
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
        self._check_cycles()
        self._clause_inventory_pin = _fingerprint(self.clauses)
        self.rules = tuple(self._validate_rule(row) for row in data.get("rules", ()))
        _check(len({row["id"] for row in self.rules}) == len(self.rules),
               "duplicate composition rule")
        self._rule_pins = {row["id"]: row["rule_sha256"] for row in self.rules}
        self._rule_inventory_pin = _fingerprint(self.rules)
        self.equivalences = tuple(self._validate_equivalence(row)
                                  for row in data.get("equivalences", ()))

    @property
    def synthetic(self):
        """The qualification mode is fixed when the library is validated."""
        return self._synthetic_mode

    def _selected(self, ref, label, *, role=None, target=None, subject=None):
        key = _claim_key(ref)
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
            binding = json.loads(claim["value"])
        except (KeyError, TypeError, ValueError) as error:
            raise ClauseError(f"{label}: selected claim lacks a machine-readable clause binding") from error
        _check(isinstance(binding, dict) and binding.get("schema") == _BINDING_SCHEMA
               and binding.get("role") == role
               and all(binding.get(field) == value for field, value in target.items()),
               f"{label}: selected claim does not bind this exact target")
        scope = claim.get("scope")
        _check(isinstance(scope, dict), f"{label}: selected claim lacks clause scope")
        if target.get("target_kind") == "clause":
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
        return ref

    def _validate_clause(self, raw):
        _check(isinstance(raw, dict), "clause must be an object")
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
            identity_key = _claim_key(identity_ref)
            identity = self.selected_claims.get(identity_key)
            _check(isinstance(identity, dict) and identity.get("subject") == f"e-{entity_id}"
                   and identity.get("predicate") == "clause-identity"
                   and identity.get("polarity") == "affirmative",
                   f"{identifier}: accepted clause identity is not selected")
            subject = f"e-{entity_id}"
        qualifications = raw.get("qualifications")
        _check(isinstance(qualifications, dict),
               f"{identifier}: meaning and reuse qualifications are required")
        source = raw.get("source")
        _check(isinstance(source, dict) and bool(source),
               f"{identifier}: clause source provenance is required")
        expresses = tuple(_pair(pair) for pair in raw.get("expresses", ()))
        _check(len(expresses) == len({attribute for attribute, _ in expresses}),
               f"{identifier}: conflicting or duplicate decision binding")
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
        applicability = raw.get("applicability", {})
        _check(isinstance(applicability, dict)
               and all(isinstance(key, str) and key and isinstance(value, str) and value
                       for key, value in applicability.items()),
               f"{identifier}: invalid applicability")
        record_digest = _fingerprint({
            "id": identifier, "version": version, "text": text,
            "text_sha256": digest, "expresses": list(expresses),
            "requires": list(requires), "excludes": list(excludes),
            "order": order, "variables": list(variables),
            "applicability": applicability, "source": source,
            "reuse_scope": raw["reuse_scope"],
            "entity_id": raw.get("entity_id", entity["id"]),
        })
        binding_target = {"target_kind": "clause", "target_id": identifier,
                          "target_version": version, "text_sha256": digest,
                          "record_sha256": record_digest, "source": source}
        for role in ("meaning", "reuse", "composition"):
            self._selected(qualifications.get(role), f"{identifier} {role}",
                           role=role, target=binding_target, subject=subject)
        return {
            "id": identifier, "version": version, "text": text,
            "text_sha256": digest, "record_sha256": record_digest,
            "order": order, "expresses": expresses,
            "requires": requires, "excludes": excludes, "variables": variables,
            "qualifications": qualifications,
            "source": source, "applicability": applicability,
            "entity_id": entity["id"],
        }

    def _validate_rule(self, raw):
        _check(isinstance(raw, dict), "composition rule must be an object")
        identifier = raw.get("id")
        _check(isinstance(identifier, str) and _ID.fullmatch(identifier)
               and isinstance(raw.get("version"), str)
               and _VERSION.fullmatch(raw["version"])
               and raw.get("kind") in _RULE_KINDS
               and isinstance(raw.get("message"), str) and raw["message"].strip(),
               "invalid composition rule")
        when = tuple(_pair(row) for row in raw.get("when", ()))
        _check(when, f"rule {identifier} needs an activation condition")
        _check(len(when) == len({attribute for attribute, _ in when}),
               f"rule {identifier} has conflicting activation conditions")
        question_ids = tuple(raw.get("question_ids", ()))
        _check(all(isinstance(value, str) and _ATTRIBUTE_ID.fullmatch(value)
                   for value in question_ids), f"rule {identifier} has invalid question IDs")
        _check(raw["kind"] in {"risk", "allow-composition"} or bool(question_ids),
               f"rule {identifier} requires targeted question IDs")
        profile_clauses = ()
        template_sha256 = None
        omissions = ()
        omitted_categories = ()
        questionnaire_answers = None
        disclosures = ()
        _check(raw["kind"] == "allow-composition" or not raw.get("profile_disclosures"),
               f"rule {identifier}: only a whole-license profile may disclose composed effects")
        if raw["kind"] == "allow-composition":
            questionnaire_answers = raw.get("questionnaire_answers")
            if questionnaire_answers is not None:
                _check(isinstance(questionnaire_answers, dict) and questionnaire_answers
                       and all(isinstance(key, str) and
                               (_ATTRIBUTE_ID.fullmatch(key) or
                                (key.startswith("category:") and
                                 _ATTRIBUTE_ID.fullmatch(key.removeprefix("category:"))))
                               and isinstance(value, str) and value.strip() == value and value
                               for key, value in questionnaire_answers.items()),
                       f"rule {identifier}: invalid exact questionnaire answers")
                questionnaire_answers = dict(sorted(questionnaire_answers.items()))
            omission_rows = raw.get("omissions", ())
            _check(isinstance(omission_rows, (list, tuple)),
                   f"rule {identifier}: omissions must be a list")
            omissions = tuple(_pair(row) for row in omission_rows)
            _check(all(decision == "explicit_absence" for _, decision in omissions)
                   and len(omissions) == len({attribute for attribute, _ in omissions})
                   and {attribute for attribute, _ in omissions}.isdisjoint(
                       attribute for attribute, _ in when),
                   f"rule {identifier}: invalid or conflicting explicit omissions")
            category_rows = raw.get("omitted_categories", ())
            _check(isinstance(category_rows, (list, tuple))
                   and all(isinstance(category, str)
                           and _ATTRIBUTE_ID.fullmatch(category)
                           for category in category_rows)
                   and len(category_rows) == len(set(category_rows)),
                   f"rule {identifier}: invalid omitted categories")
            omitted_categories = tuple(category_rows)
            refs = raw.get("clauses")
            _check(isinstance(refs, list) and bool(refs)
                   and all(isinstance(ref, dict)
                           and all(isinstance(ref.get(key), str) for key in
                                   ("id", "version", "text_sha256", "record_sha256"))
                           for ref in refs),
                   f"rule {identifier}: exact ordered clause records are required")
            profile_clauses = tuple(ref["id"] for ref in refs)
            _check(len(set(profile_clauses)) == len(profile_clauses),
                   f"rule {identifier}: duplicate profile clause")
            for ref in refs:
                clause = self.clauses.get(ref["id"])
                _check(clause is not None and all(clause[key] == ref[key] for key in
                                                  ("version", "text_sha256", "record_sha256")),
                       f"rule {identifier}: profile clause bytes or record changed")
            ordered = tuple(sorted(profile_clauses,
                                   key=lambda key: (self.clauses[key]["order"], key)))
            _check(profile_clauses == ordered,
                   f"rule {identifier}: profile clause order changed")
            template = "\n\n".join(self.clauses[key]["text"].rstrip()
                                    for key in profile_clauses).rstrip() + "\n"
            template_sha256 = sha256(template.encode("utf-8")).hexdigest()
            _check(raw.get("template_sha256") == template_sha256,
                   f"rule {identifier}: whole profile template digest changed")
            expressed = {pair for key in profile_clauses
                         for pair in self.clauses[key]["expresses"]}
            _check(set(when) == expressed
                   and all(decision != "explicit_absence" for _, decision in when),
                   f"rule {identifier}: profile decisions differ from clauses")
            disclosure_rows = raw.get("profile_disclosures", ())
            _check(isinstance(disclosure_rows, (list, tuple)),
                   f"rule {identifier}: profile disclosures must be a list")
            disclosures = tuple(disclosure_rows)
            _check(len({row.get("id") for row in disclosures if isinstance(row, dict)})
                   == len(disclosures),
                   f"rule {identifier}: duplicate or malformed profile disclosure")
            for disclosure in disclosures:
                _check(isinstance(disclosure, dict)
                       and set(disclosure) == {"id", "related_answers", "requires_all",
                                               "applies_to", "delivery_alternatives",
                                               "summary", "consequence",
                                               "application_prerequisites", "attribute_limits",
                                               "recipient_reliance"}
                       and isinstance(disclosure["id"], str)
                       and _ID.fullmatch(disclosure["id"]),
                       f"rule {identifier}: invalid profile disclosure")
                related = disclosure["related_answers"]
                requirements = disclosure["requires_all"]
                delivery = disclosure["delivery_alternatives"]
                prerequisites = disclosure["application_prerequisites"]
                applicability = disclosure["applies_to"]
                limits = disclosure["attribute_limits"]
                reliance = disclosure["recipient_reliance"]
                _check(isinstance(related, list) and bool(related)
                       and all(isinstance(attribute, str)
                               and _ATTRIBUTE_ID.fullmatch(attribute)
                               for attribute in related)
                       and len(related) == len(set(related))
                       and all(any((attribute, decision) in when
                                   for decision in ("permit", "conditional"))
                               for attribute in related)
                       and isinstance(requirements, list) and bool(requirements)
                       and all(isinstance(attribute, str)
                               and _ATTRIBUTE_ID.fullmatch(attribute)
                               for attribute in requirements)
                       and len(requirements) == len(set(requirements))
                       and all((attribute, "require") in when for attribute in requirements)
                       and set(related).isdisjoint(requirements)
                       and isinstance(applicability, dict)
                       and set(applicability) == {"event", "quantifier", "material"}
                       and all(isinstance(value, str) and _ATTRIBUTE_ID.fullmatch(value)
                               for value in applicability.values())
                       and isinstance(delivery, list) and bool(delivery)
                       and all(isinstance(item, str) and _ATTRIBUTE_ID.fullmatch(item)
                               for item in delivery)
                       and len(delivery) == len(set(delivery))
                       and isinstance(prerequisites, list) and bool(prerequisites)
                       and all(isinstance(item, str) and item.strip() == item and item
                               for item in prerequisites)
                       and all(isinstance(disclosure[field], str)
                               and disclosure[field].strip() == disclosure[field]
                               and disclosure[field]
                               for field in ("summary", "consequence")),
                       f"rule {identifier}: disclosure differs from exact profile decisions")
                _check(isinstance(limits, list)
                       and all(isinstance(item, dict)
                               and set(item) == {"attribute", "scope"}
                               and isinstance(item["attribute"], str)
                               and any(attribute == item["attribute"]
                                       for attribute, _ in (*when, *omissions))
                               and isinstance(item["scope"], str)
                               and item["scope"].strip() == item["scope"]
                               and item["scope"] for item in limits)
                       and len({item["attribute"] for item in limits}) == len(limits),
                       f"rule {identifier}: invalid profile attribute limit")
                _check(isinstance(reliance, dict)
                       and set(reliance) == {"when", "evidence_source", "requires_all",
                                             "effect", "onward_distribution"}
                       and all(isinstance(reliance[field], str)
                               and _ATTRIBUTE_ID.fullmatch(reliance[field])
                               for field in ("when", "evidence_source"))
                       and isinstance(reliance["requires_all"], list)
                       and bool(reliance["requires_all"])
                       and all(isinstance(item, str) and _ATTRIBUTE_ID.fullmatch(item)
                               for item in reliance["requires_all"])
                       and len(reliance["requires_all"])
                           == len(set(reliance["requires_all"]))
                       and all(isinstance(reliance[field], str)
                               and reliance[field].strip() == reliance[field]
                               and reliance[field]
                               for field in ("effect", "onward_distribution")),
                       f"rule {identifier}: invalid recipient reliance condition")
        profile_key, profile_version = raw.get("profile_key"), raw.get("profile_version")
        if not self.synthetic:
            _check(isinstance(profile_key, str) and _ID.fullmatch(profile_key)
                   and isinstance(profile_version, str) and _VERSION.fullmatch(profile_version),
                   f"rule {identifier}: exact composition profile key and version are required")
        rule_record = {
            "id": identifier, "version": raw["version"], "kind": raw["kind"],
            "when": list(when), "message": raw["message"],
            "question_ids": list(question_ids),
            "profile_key": profile_key, "profile_version": profile_version,
            "profile_entity_id": raw.get("profile_entity_id"),
        }
        if raw["kind"] == "allow-composition":
            rule_record.update(clauses=refs, template_sha256=template_sha256,
                               omissions=list(omissions),
                               omitted_categories=list(omitted_categories),
                               profile_disclosures=list(disclosures))
            if questionnaire_answers is not None:
                rule_record["questionnaire_answers"] = questionnaire_answers
        rule_digest = _fingerprint(rule_record)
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
            identity = self.selected_claims.get(_claim_key(profile.get("identity_claim")))
            _check(isinstance(identity, dict) and identity.get("subject") == f"e-{profile_id}"
                   and identity.get("predicate") == "composition-profile-identity"
                   and identity.get("polarity") == "affirmative",
                   f"rule {identifier}: composition profile identity is not selected")
            subject = f"e-{profile_id}"
        self._selected(raw.get("qualification"), f"rule {identifier}",
                       role="composition",
                       target={"target_kind": "composition-rule", "target_id": identifier,
                               "target_version": raw["version"],
                               "rule_sha256": rule_digest,
                               "profile_entity_id": raw.get("profile_entity_id"),
                               "profile_key": profile_key,
                               "profile_version": profile_version},
                       subject=subject)
        return {"id": identifier, "version": raw["version"], "kind": raw["kind"],
                "when": when, "message": raw["message"],
                "question_ids": question_ids, "qualification": raw["qualification"],
                "rule_sha256": rule_digest,
                "profile_key": profile_key, "profile_version": profile_version,
                "profile_entity_id": raw.get("profile_entity_id"),
                "clauses": profile_clauses, "template_sha256": template_sha256,
                "omissions": omissions, "omitted_categories": omitted_categories,
                "profile_disclosures": json.dumps(list(disclosures), sort_keys=True,
                                                  separators=(",", ":"),
                                                  ensure_ascii=False, allow_nan=False),
                "questionnaire_answers": questionnaire_answers}

    def _validate_equivalence(self, raw):
        _check(isinstance(raw, dict) and isinstance(raw.get("spec_sha256"), str)
               and _HEX.fullmatch(raw["spec_sha256"])
               and isinstance(raw.get("entity_id"), str) and raw["entity_id"]
               and isinstance(raw.get("identifier"), str) and raw["identifier"],
               "invalid exact existing-license equivalence")
        route = raw.get("text_route")
        _check(isinstance(route, dict) and route.get("identifier") == raw["identifier"]
               and isinstance(route.get("sha256"), str) and _HEX.fullmatch(route["sha256"]),
               "existing-license equivalence needs an exact authoritative text route")
        entity = self.eligible_entities.get(raw["entity_id"])
        if not self.synthetic:
            _check(isinstance(entity, dict) and entity.get("kind") == "license"
                   and entity.get("state") == "active",
                   "existing-license equivalence requires an accepted license entity")
        self._selected(raw.get("qualification"), "existing-license equivalence",
                       role="equivalence",
                       target={"target_kind": "license-equivalence",
                               "target_id": raw["entity_id"],
                               "identifier": raw["identifier"],
                               "spec_sha256": raw["spec_sha256"],
                               "text_route": route},
                       subject=f"e-{raw['entity_id']}" if not self.synthetic else None)
        try:
            # JSON normalization strips caller-defined copy hooks and nested aliases.
            return json.loads(json.dumps(raw, sort_keys=True, allow_nan=False))
        except (TypeError, ValueError, OverflowError) as error:
            raise ClauseError("invalid exact existing-license equivalence") from error

    def _check_cycles(self):
        pending = set()
        done = set()

        def visit(identifier):
            _check(identifier not in pending, f"cyclic clause dependency at {identifier}")
            if identifier in done:
                return
            pending.add(identifier)
            for dependency in self.clauses[identifier]["requires"]:
                visit(dependency)
            pending.remove(identifier)
            done.add(identifier)

        for identifier in self.clauses:
            visit(identifier)

    def _check_rule_inventory_pin(self):
        """Keep validated rule records and claim bindings fixed after load."""
        try:
            current = _fingerprint(self.rules)
        except (TypeError, ValueError, OverflowError) as error:
            raise ClauseError("validated composition rule inventory changed") from error
        _check(current == self._rule_inventory_pin,
               "validated composition rule inventory changed")

    def matching_rules(self, decisions):
        self._check_rule_inventory_pin()
        return [deepcopy(rule) for rule in self.rules if _match(rule["when"], decisions)]

    def _check_profile_rule_pin(self, rule):
        """Reject live record changes after its exact SCES binding was checked."""
        try:
            record = {
                "id": rule["id"], "version": rule["version"], "kind": rule["kind"],
                "when": list(rule["when"]), "message": rule["message"],
                "question_ids": list(rule["question_ids"]),
                "profile_key": rule["profile_key"],
                "profile_version": rule["profile_version"],
                "profile_entity_id": rule["profile_entity_id"],
                "clauses": [{key: self.clauses[identifier][key] for key in
                             ("id", "version", "text_sha256", "record_sha256")}
                            for identifier in rule["clauses"]],
                "template_sha256": rule["template_sha256"],
                "omissions": list(rule["omissions"]),
                "omitted_categories": list(rule["omitted_categories"]),
                "profile_disclosures": json.loads(rule["profile_disclosures"]),
            }
            if rule["questionnaire_answers"] is not None:
                record["questionnaire_answers"] = rule["questionnaire_answers"]
        except (KeyError, TypeError, ValueError, IndexError) as error:
            raise ClauseError("validated whole-license profile rule changed") from error
        _check(rule["rule_sha256"] == self._rule_pins.get(rule["id"])
               and _fingerprint(record) == self._rule_pins[rule["id"]],
               "validated whole-license profile rule changed")

    def compose(self, decisions: Mapping[str, str], *, variables=None, context=None,
                omitted_categories=(), questionnaire_answers=None):
        """Return text and provenance, or explicit unsupported and conflict items."""
        self._check_rule_inventory_pin()
        try:
            current_clauses = _fingerprint(self.clauses)
        except (TypeError, ValueError, OverflowError) as error:
            raise ClauseError("validated clause inventory changed") from error
        _check(current_clauses == self._clause_inventory_pin,
               "validated clause inventory changed")
        variables = {} if variables is None else dict(variables)
        context = {} if context is None else dict(context)
        _check(isinstance(omitted_categories, (list, tuple, set, frozenset))
               and all(isinstance(category, str)
                       and _ATTRIBUTE_ID.fullmatch(category)
                       for category in omitted_categories)
               and len(set(omitted_categories)) == len(omitted_categories),
               "invalid explicit category omissions")
        category_omissions = set(omitted_categories)
        attribute_omissions = {(key, value) for key, value in decisions.items()
                               if value == "explicit_absence"}
        _check(all(isinstance(key, str) and isinstance(value, str)
                   and value.strip() and value == value.strip()
                   and not any(ord(character) < 32 or ord(character) == 127
                               for character in value)
                   for key, value in variables.items()),
               "template variables must be explicit, single-line text")
        requested = {(key, value) for key, value in decisions.items()
                     if value not in {"no_preference", "explicit_absence"}}
        if not requested:
            return {"text": None, "clauses": [],
                    "unsupported": [{"reason": "No operative licensing provision was selected."}],
                    "conflicts": []}
        eligible = [row for row in self.clauses.values()
                    if all(decisions.get(attribute) == decision
                           for attribute, decision in row["expresses"])
                    and all(context.get(key) == value
                            for key, value in row["applicability"].items())]
        choices = {
            pair: tuple(sorted((row["id"] for row in eligible if pair in row["expresses"]),
                               key=lambda identifier: (
                                   len(set(self.clauses[identifier]["variables"]) - variables.keys()),
                                   self.clauses[identifier]["order"], identifier)))
            for pair in requested
        }
        unsupported = [
            {"attribute": pair[0], "decision": pair[1],
             "reason": "No qualified reusable clause expresses this decision in this scope."}
            for pair in sorted(requested) if not choices[pair]
        ]
        if unsupported:
            return {"text": None, "clauses": [], "unsupported": unsupported,
                    "conflicts": []}

        def closure(initial):
            expanded = set(initial)
            pending = list(initial)
            while pending:
                identifier = pending.pop()
                clause = self.clauses[identifier]
                if (any(decisions.get(attribute) != decision
                        for attribute, decision in clause["expresses"])
                        or any(context.get(key) != value
                               for key, value in clause["applicability"].items())):
                    return None
                for dependency in clause["requires"]:
                    if dependency not in expanded:
                        expanded.add(dependency)
                        pending.append(dependency)
            if any(set(self.clauses[identifier]["excludes"]) & expanded
                   for identifier in expanded):
                return None
            return frozenset(expanded)

        failed = set()
        visits = 0
        exhausted = False

        def search(selected):
            nonlocal visits, exhausted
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
                return selected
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

        profiles = sorted((rule for rule in self.rules
                           if rule["kind"] == "allow-composition"
                           and set(rule["when"]) == requested
                           and set(rule["omissions"]) == attribute_omissions
                           and set(rule["omitted_categories"]) == category_omissions
                           and (rule["questionnaire_answers"] is None
                                or rule["questionnaire_answers"] == questionnaire_answers)),
                          key=lambda rule: (rule["profile_key"] or "", rule["id"]))
        applied_profile = None
        if profiles:
            for profile in profiles:
                self._check_profile_rule_pin(profile)
            eligible_ids = {row["id"] for row in eligible}
            viable = [profile for profile in profiles
                      if frozenset(profile["clauses"]) <= eligible_ids
                      and closure(frozenset(profile["clauses"])) == frozenset(profile["clauses"])]
            if len(viable) > 1:
                return {"text": None, "clauses": [], "unsupported": [],
                        "conflicts": [{"rules": [rule["id"] for rule in viable],
                                       "reason": "Multiple qualified whole-license profiles match; the request needs a distinguishing decision."}]}
            expanded = frozenset(viable[0]["clauses"]) if viable else None
            applied_profile = viable[0] if viable else None
        elif not self.synthetic or any(rule["kind"] == "allow-composition"
                                       for rule in self.rules):
            return {"text": None, "clauses": [],
                    "unsupported": [{"reason":
                        "No selected whole-license composition profile covers these decisions."}],
                    "conflicts": []}
        else:
            expanded = search(frozenset())
        if expanded is None:
            if exhausted:
                return {"text": None, "clauses": [],
                        "unsupported": [{"reason": "Qualified clause search limit reached; narrow the specification."}],
                        "conflicts": []}
            return {"text": None, "clauses": [], "unsupported": [],
                    "conflicts": [{"attributes": sorted(attribute for attribute, _ in requested),
                                   "reason": "No compatible qualified clause composition expresses all decisions."}]}
        ordered = sorted((self.clauses[identifier] for identifier in expanded),
                         key=lambda row: (row["order"], row["id"]))
        if applied_profile is not None:
            current_template = ("\n\n".join(row["text"].rstrip() for row in ordered)
                                .rstrip() + "\n")
            if (tuple(row["id"] for row in ordered) != applied_profile["clauses"]
                    or sha256(current_template.encode("utf-8")).hexdigest()
                    != applied_profile["template_sha256"]):
                return {"text": None, "clauses": [], "unsupported": [],
                        "conflicts": [{"rule": applied_profile["id"],
                                       "reason": "Qualified whole-license template changed after validation."}]}
        missing_variables = sorted({variable for clause in ordered
                                    for variable in clause["variables"] if variable not in variables})
        if missing_variables:
            unsupported.append({"variables": missing_variables,
                                "reason": "Required license text fields have not been supplied."})
        unused_variables = sorted(set(variables) -
                                  {name for clause in ordered for name in clause["variables"]})
        if applied_profile is not None and unused_variables:
            unsupported.append({"variables": unused_variables,
                                "reason": "Supplied license text fields are not used by this qualified composition."})
        if unsupported:
            return {"text": None, "clauses": [], "unsupported": unsupported,
                    "conflicts": []}
        def fill(match):
            return variables[match.group(1)]
        rendered = []
        for clause in ordered:
            filled = _VARIABLE.sub(fill, clause["text"])
            rendered.append({
                "id": clause["id"], "version": clause["version"],
                "text_sha256": clause["text_sha256"],
                "record_sha256": clause["record_sha256"],
                "rendered_sha256": sha256(filled.encode("utf-8")).hexdigest(),
                "qualifications": deepcopy(clause["qualifications"]),
                "source": deepcopy(clause["source"]),
                "applicability": deepcopy(clause["applicability"]), "text": filled,
            })
        text = "\n\n".join(row["text"].rstrip() for row in rendered).rstrip() + "\n"
        return {"text": text, "clauses": rendered, "unsupported": [], "conflicts": [],
                "applied_rule": deepcopy(applied_profile)}
