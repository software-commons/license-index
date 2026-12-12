"""Adaptive custom-license specification and evidence-gated draft generation.

The questionnaire elicits intent. It does not turn unqualified legal prose into
facts. The separate clause library is the sole authority for emitted legal text.
"""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import re
from typing import Mapping, Sequence
from zipfile import ZipFile, ZipInfo, ZIP_STORED

from .clause_library import ClauseError, ClauseLibrary
from .li_install import InstallError, write_license
from .licensing_framework import AttributeDefinition
from .records import DataError, encode


class GenerationError(DataError):
    """Invalid generation input or an incomplete package installation."""


_ALIASES = {"restrict": "prohibit", "omit": "explicit_absence", "skip": "no_preference"}
_CATEGORY_CHOICES = {"specify", "no_preference", "explicit_absence"}
def _check(condition, message):
    if not condition:
        raise GenerationError(message)


def _normalize(value):
    return _ALIASES.get(value, value)


def _validate_parameter(value, rule, label):
    kind = rule["type"]
    if kind == "string":
        _check(isinstance(value, str) and value.strip() == value and bool(value)
               and not any(ord(char) < 32 or ord(char) == 127 for char in value),
               f"{label} needs nonempty, single-line text")
        _check("min" not in rule or len(value) >= rule["min"],
               f"{label} is shorter than the minimum length")
        _check("max" not in rule or len(value) <= rule["max"],
               f"{label} exceeds the maximum length")
        if "pattern" in rule:
            _check(re.fullmatch(rule["pattern"], value) is not None,
                   f"{label} does not match the required format")
        return value
    _check(type(value) in {int, float} and math.isfinite(value),
           f"{label} requires a finite number")
    if kind == "integer":
        _check(type(value) is int, f"{label} requires an integer")
    _check("min" not in rule or value >= rule["min"],
           f"{label} is below the minimum")
    _check("max" not in rule or value <= rule["max"],
           f"{label} exceeds the maximum")
    return value


class GenerationSession:
    """Machine-readable session; CLI and future website share this state model."""

    def __init__(self, definitions: Sequence[AttributeDefinition], library: ClauseLibrary,
                 *, knowledge_revision: str | None = None, allow_synthetic: bool = False,
                 context: Mapping[str, str] | None = None,
                 category_prompts: Mapping[str, str] | None = None):
        if hasattr(definitions, "definitions") and hasattr(definitions, "revision"):
            snapshot = definitions
            definitions = snapshot.definitions
            _check(knowledge_revision is None or knowledge_revision == snapshot.revision,
                   "explicit knowledge revision differs from snapshot")
            knowledge_revision = snapshot.revision
        self.definitions = tuple(definitions)
        self.by_id = {definition.id: definition for definition in self.definitions}
        _check(len(self.by_id) == len(self.definitions) and bool(self.definitions),
               "generation requires unique shared attribute definitions")
        _check(not library.synthetic or allow_synthetic,
               "synthetic clause library cannot be used as production knowledge")
        self.library = library
        self.knowledge_revision = knowledge_revision
        self.clause_knowledge_revision = library.knowledge_revision
        self.context = {"material": "software"} if context is None else dict(context)
        _check(all(isinstance(key, str) and key and isinstance(value, str) and value
                   for key, value in self.context.items()), "invalid generation context")
        self.category_prompts = {} if category_prompts is None else dict(category_prompts)
        defined_categories = {item.category for item in self.definitions}
        _check(set(self.category_prompts) <= defined_categories
               and all(isinstance(value, str) and value.strip()
                       for value in self.category_prompts.values()),
               "invalid category question prompts")
        self.categories = tuple(self.category_prompts) + tuple(sorted(
            defined_categories - self.category_prompts.keys(),
            key=lambda category: (
                min(item.complexity for item in self.definitions
                    if item.category == category), category)))
        self.category_answers: dict[str, str] = {}
        self.answers: dict[str, dict] = {}
        self.variables: dict[str, str] = {}
        self.history: list[dict] = []
        self.revision = 0
        self.focus_category: str | None = None

    @classmethod
    def from_snapshot(cls, snapshot, library: ClauseLibrary, *, allow_synthetic=False,
                      category_prompts=None):
        return cls(snapshot, library, allow_synthetic=allow_synthetic,
                   category_prompts=category_prompts)

    def _active_answers(self):
        return {identifier: record["decision"] for identifier, record in self.answers.items()
                if self.category_answers.get(self.by_id[identifier].category) == "specify"}

    def _active_records(self):
        pending = {identifier: record for identifier, record in self.answers.items()
                   if self.category_answers.get(self.by_id[identifier].category) == "specify"}
        active = {}
        while pending:
            states = {identifier: record["decision"] for identifier, record in active.items()}
            ready = [identifier for identifier in pending
                     if self.by_id[identifier].applies(states)]
            if not ready:
                break
            for identifier in ready:
                active[identifier] = pending.pop(identifier)
        return active

    def _effective_decisions(self):
        return {identifier: record["decision"]
                for identifier, record in self._active_records().items()}

    def _structural_issues(self):
        """Catch intent conflicts that follow from the choices themselves."""
        decisions = self._effective_decisions()
        recorded = self._active_answers()
        rows = []
        patterns = (
            ("use-commercial", "use_software", {"prohibit"}, "commercial_use",
             {"permit", "conditional"},
             "Commercial use is a form of use, but general use is prohibited."),
            ("commercial-sharing", "commercial_use", {"prohibit"},
             "commercial_redistribution", {"permit", "conditional"},
             "Commercial use is prohibited while commercial redistribution is allowed."),
            ("modify-share", "modify_software", {"prohibit"},
             "share_modifications", {"permit", "conditional"},
             "Sharing modified versions is allowed while modification is prohibited."),
            ("binary-source", "redistribute_binary", {"prohibit"},
             "source_disclosure", {"require", "conditional"},
             "Source disclosure is required for binary sharing while binary sharing is prohibited."),
            ("termination-reinstatement", "termination_for_breach", {"explicit_absence"},
             "reinstatement_after_cure", {"permit", "require", "conditional"},
             "Reinstatement is requested but termination is deliberately omitted."),
        )
        for identifier, left, left_states, right, right_states, message in patterns:
            if decisions.get(left) in left_states and decisions.get(right) in right_states:
                rows.append({"id": identifier, "kind": "contradiction",
                             "message": message, "question_ids": [left, right],
                             "qualification": "structural-logic"})
        effective = set(self._active_records())
        for identifier in sorted(recorded.keys() - effective):
            parents = sorted(set(self.by_id[identifier].activate_when)
                             | set(self.by_id[identifier].activate_any))
            rows.append({
                "id": f"inactive-dependent-{identifier}", "kind": "contradiction",
                "message": (f"The earlier answer for {identifier.replace('_', ' ')} no longer "
                            "applies after a related choice changed. Revisit that choice."),
                "question_ids": [*parents, identifier],
                "qualification": "structural-logic",
            })
        if decisions.get("copyright_grant") == "prohibit":
            for activity in ("use_software", "modify_software", "redistribute_source",
                             "redistribute_binary"):
                if decisions.get(activity) in {"permit", "conditional"}:
                    rows.append({"id": f"copyright-{activity}", "kind": "contradiction",
                                 "message": "A copyright grant is prohibited while an operative use or sharing grant is requested.",
                                 "question_ids": ["copyright_grant", activity],
                                 "qualification": "structural-logic"})
        return rows

    def _pending_parameters(self):
        for identifier, record in sorted(self._active_records().items()):
            definition = self.by_id[identifier]
            for name, rule in sorted(definition.parameters.items()):
                if (record["decision"] in rule.get("required_when", ())
                        and name not in record["parameters"]):
                    yield identifier, name, rule

    def _question(self, definition, *, kind="attribute"):
        return {"id": definition.id, "kind": kind, "category": definition.category,
                "text": definition.question, "options": list(definition.options),
                "option_labels": dict(definition.option_labels),
                "consequences": dict(definition.consequences),
                "complexity": definition.complexity}

    def next_question(self):
        """Select the next applicable question from the shared definitions."""
        decisions = self._effective_decisions()
        if self._structural_issues():
            issue = self._structural_issues()[0]
            return {"id": f"resolve:{issue['id']}", "kind": "resolution",
                    "text": issue["message"], "question_ids": issue["question_ids"],
                    "options": ["revise", "remove"]}
        for rule in self.library.matching_rules(decisions):
            if rule["kind"] == "require_answer":
                for identifier in rule["question_ids"]:
                    definition = self.by_id.get(identifier)
                    if definition and identifier not in self._active_records() \
                            and self.category_answers.get(definition.category) == "specify" \
                            and definition.applies(decisions):
                        question = self._question(definition)
                        question["reason"] = rule["message"]
                        return question
        for identifier, name, parameter in self._pending_parameters():
            return {"id": f"parameter:{identifier}:{name}", "kind": "parameter",
                    "category": self.by_id[identifier].category,
                    "text": parameter["prompt"], "attribute": identifier,
                    "parameter": name, "type": parameter["type"],
                    "reason": "This detail is needed to express your conditional choice."}
        eligible = [definition for definition in self.definitions
                    if self.category_answers.get(definition.category) == "specify"
                    and definition.id not in self._active_records()
                    and definition.applies(decisions)]
        focused = [definition for definition in eligible
                   if definition.category == self.focus_category]
        if focused:
            definition = min(focused, key=lambda item: (item.complexity, item.id))
            return self._question(definition)
        for category in self.categories:
            if category not in self.category_answers:
                return {"id": f"category:{category}", "kind": "category",
                        "category": category,
                        "text": self.category_prompts.get(
                            category,
                            f"Do you want to set terms about {category.replace('_', ' ')}?"),
                        "options": ["specify", "no_preference", "explicit_absence"],
                        "option_labels": {
                            "specify": "Yes, ask me about this",
                            "no_preference": "No preference; skip details",
                            "explicit_absence": "Deliberately omit provisions in this category"},
                        "complexity": 1}
        if eligible:
            definition = min(eligible, key=lambda item: (item.complexity,
                                                        self.categories.index(item.category), item.id))
            return self._question(definition)
        composition = self._compose(decisions)
        qualified_conditions = self._profile_condition_attributes(composition)
        for identifier, record in sorted(self._active_records().items()):
            if (record["decision"] != "conditional" or record["parameters"]
                    or identifier in qualified_conditions):
                continue
            details = [definition for definition in self.definitions
                       if identifier in definition.activate_when
                       and "conditional" in definition.activate_when[identifier]
                       and self.category_answers.get(definition.category) == "specify"
                       and definition.applies(decisions)]
            if details and any(definition.id not in self._active_records()
                               for definition in details):
                continue
            if not any(definition.id in self._active_records()
                       and self._active_records()[definition.id]["decision"]
                           not in {"no_preference", "explicit_absence"}
                       for definition in details):
                return {"id": f"condition:{identifier}", "kind": "condition",
                        "attribute": identifier,
                        "text": "What exact condition or scope should apply to this choice?",
                        "reason": "A conditional provision needs a stated condition."}
        for rule in self.library.matching_rules(decisions):
            if rule["kind"] == "contradiction":
                return {"id": f"resolve:{rule['id']}", "kind": "resolution",
                        "text": rule["message"], "question_ids": list(rule["question_ids"]),
                        "options": ["revise"]}
        for item in composition["unsupported"]:
            missing = item.get("variables", ())
            if missing:
                name = missing[0]
                return {"id": f"variable:{name}", "kind": "variable", "variable": name,
                        "text": f"What exact value should appear for {name.replace('_', ' ').lower()}?",
                        "reason": "The selected qualified clause requires this text field."}
        if composition["conflicts"]:
            return {"id": "resolve:composition", "kind": "resolution",
                    "text": composition["conflicts"][0]["reason"],
                    "question_ids": sorted({attribute for item in composition["conflicts"]
                                            for attribute in item.get("attributes", ())}),
                    "options": ["revise"]}
        if composition["unsupported"]:
            return {"id": "unsupported:composition", "kind": "unsupported",
                    "text": composition["unsupported"][0]["reason"],
                    "question_ids": sorted({item["attribute"] for item in composition["unsupported"]
                                            if "attribute" in item}),
                    "options": ["revise", "stop"]}
        return None

    def answer(self, question_id: str, decision, *, parameters: Mapping | None = None):
        """Answer or revise a decision and return new contextual notifications."""
        before = {risk["id"] for risk in self.analyze()["risks"]}
        if question_id.startswith("category:"):
            category = question_id.partition(":")[2]
            _check(category in self.categories, f"unknown category: {category}")
            choice = _normalize(decision)
            _check(choice in _CATEGORY_CHOICES, f"invalid category choice: {choice}")
            self.category_answers[category] = choice
            self.focus_category = category if choice == "specify" else None
            stored = {"question": question_id, "decision": choice}
        elif question_id.startswith("parameter:"):
            _, identifier, name = question_id.split(":", 2)
            _check(identifier in self._active_records(),
                   f"attribute {identifier} is not active")
            rule = self.by_id[identifier].parameters.get(name)
            _check(rule is not None, f"unknown parameter: {name}")
            value = _validate_parameter(decision, rule, question_id)
            self.answers[identifier]["parameters"][name] = value
            stored = {"question": question_id, "value": value}
        elif question_id.startswith("condition:"):
            identifier = question_id.partition(":")[2]
            _check(identifier in self._active_records()
                   and self.answers[identifier]["decision"] == "conditional",
                   "condition question is not currently applicable")
            value = _validate_parameter(decision, {"type": "string"}, question_id)
            self.answers[identifier]["parameters"]["condition"] = value
            stored = {"question": question_id, "value": value}
        elif question_id.startswith("variable:"):
            name = question_id.partition(":")[2]
            _check(re.fullmatch(r"[A-Z][A-Z0-9_]*", name) is not None,
                   "invalid license text variable")
            _check(isinstance(decision, str) and decision.strip() == decision
                   and bool(decision) and not any(ord(char) < 32 or ord(char) == 127
                                              for char in decision),
                   "license text value must be explicit single-line text")
            self.variables[name] = decision
            stored = {"question": question_id, "value": decision}
        else:
            definition = self.by_id.get(question_id)
            _check(definition is not None, f"unknown licensing attribute: {question_id}")
            _check(self.category_answers.get(definition.category) == "specify"
                   and definition.applies(self._effective_decisions()),
                   f"question {question_id} is not currently applicable")
            choice = _normalize(decision)
            _check(choice in definition.options, f"invalid decision for {question_id}: {choice}")
            supplied = {} if parameters is None else dict(parameters)
            _check(set(supplied) <= set(definition.parameters),
                   f"unknown parameter for {question_id}")
            validated = {name: _validate_parameter(value, definition.parameters[name],
                                                   f"{question_id}.{name}")
                         for name, value in supplied.items()}
            self.answers[question_id] = {"decision": choice, "parameters": validated}
            self.focus_category = definition.category
            stored = {"question": question_id, "decision": choice,
                      "parameters": dict(validated)}
        self.revision += 1
        self.history.append({"revision": self.revision, **stored})
        after = self.analyze()["risks"]
        return {"revision": self.revision, "next_question": self.next_question(),
                "new_notifications": [risk for risk in after if risk["id"] not in before],
                "state": self.state()}

    def revise(self, question_id, decision, *, parameters=None):
        return self.answer(question_id, decision, parameters=parameters)

    def remove(self, question_id):
        """Withdraw a recorded attribute answer, including an inactive child."""
        _check(question_id in self.answers, f"no recorded answer for {question_id}")
        before = {risk["id"] for risk in self.analyze()["risks"]}
        del self.answers[question_id]
        self.revision += 1
        self.history.append({"revision": self.revision, "question": question_id,
                             "action": "remove"})
        after = self.analyze()["risks"]
        return {"revision": self.revision, "next_question": self.next_question(),
                "new_notifications": [risk for risk in after if risk["id"] not in before],
                "state": self.state()}

    def _all_variables(self):
        variables = dict(self.variables)
        for identifier, record in self._active_records().items():
            for name, value in record["parameters"].items():
                variables[f"{identifier}_{name}".upper()] = str(value)
        return variables

    def _compose(self, decisions):
        questionnaire_answers = {
            **{f"category:{category}": choice
               for category, choice in self.category_answers.items()},
            **{identifier: record["decision"]
               for identifier, record in self.answers.items()}}
        composition = self.library.compose(
            decisions, variables=self._all_variables(), context=self.context,
            omitted_categories=tuple(category for category, choice in
                                     self.category_answers.items()
                                     if choice == "explicit_absence"),
            questionnaire_answers=questionnaire_answers)
        if composition["text"] is None:
            return composition
        declared = {name for row in composition["clauses"]
                    for name in self.library.clauses[row["id"]]["variables"]}
        for identifier, record in self._active_records().items():
            if record["decision"] in {"no_preference", "explicit_absence"}:
                continue
            for name in record["parameters"]:
                variable = f"{identifier}_{name}".upper()
                if variable not in declared:
                    composition["unsupported"].append({
                        "attribute": identifier, "parameter": name,
                        "reason": (f"No selected qualified clause incorporates the stated "
                                   f"{name.replace('_', ' ')} for {identifier.replace('_', ' ')}."),
                    })
        if composition["unsupported"]:
            composition["text"] = None
            composition["clauses"] = []
        return composition

    def _specification_with_composition(self):
        records = self._active_records()
        decisions = []
        relationships = {"grants": [], "restrictions": [], "requirements": [],
                         "conditional_terms": [], "explicit_omissions": [],
                         "definitions": [], "conditions": [], "questionnaire_dependencies": [], "exceptions": [],
                         "remedies": [], "application_prerequisites": [],
                         "act_specific_effects": [], "recipient_reliance": []}
        bucket = {"permit": "grants", "prohibit": "restrictions",
                  "require": "requirements", "conditional": "conditional_terms",
                  "explicit_absence": "explicit_omissions"}
        for definition in sorted(self.definitions, key=lambda item: (item.category, item.id)):
            record = records.get(definition.id)
            if record is None or record["decision"] == "no_preference":
                continue
            item = {"attribute": definition.id, "category": definition.category,
                    "decision": record["decision"],
                    "parameters": dict(sorted(record["parameters"].items()))}
            decisions.append(item)
            relationships[bucket[record["decision"]]].append(definition.id)
            for name, value in sorted(record["parameters"].items()):
                relationships["definitions"].append({
                    "term": f"{definition.id}.{name}", "value": value,
                    "used_by": definition.id,
                })
            if record["decision"] == "conditional" and record["parameters"]:
                relationships["conditions"].append({
                    "term": definition.id,
                    "parameters": dict(sorted(record["parameters"].items())),
                })
            if record["decision"] != "explicit_absence":
                for parent, states in definition.activate_when.items():
                    if parent in records and records[parent]["decision"] in states:
                        relationships["questionnaire_dependencies"].append({
                            "term": definition.id, "qualifies": parent,
                        })
                if definition.activate_any:
                    matched = sorted(parent for parent, states in definition.activate_any.items()
                                     if parent in records and records[parent]["decision"] in states)
                    if matched:
                        relationships["questionnaire_dependencies"].append({
                            "term": definition.id, "qualifies_any": matched,
                        })
            if (definition.category == "exceptions"
                    and record["decision"] != "explicit_absence"):
                relationships["exceptions"].append(definition.id)
            if (definition.category == "termination"
                    and record["decision"] != "explicit_absence"):
                relationships["remedies"].append(definition.id)
        profile_disclosures = []
        unanswered_categories = [category for category in self.categories
                                 if category not in self.category_answers]
        composition = self._compose({row["attribute"]: row["decision"]
                                     for row in decisions})
        if not unanswered_categories:
            if composition["text"] is not None and composition.get("applied_rule"):
                for disclosure in json.loads(
                        composition["applied_rule"]["profile_disclosures"]):
                    detail = dict(disclosure)
                    profile_disclosures.append(detail)
                    relationships["conditions"].append({
                        "profile_disclosure": detail["id"],
                        "applies_to": dict(detail["applies_to"]),
                        "related_answers": list(detail["related_answers"]),
                        "requires_all": list(detail["requires_all"]),
                        "delivery_alternatives": list(detail["delivery_alternatives"]),
                        "statement": detail["summary"],
                    })
                    relationships["act_specific_effects"].append({
                        "profile_disclosure": detail["id"],
                        "consequence": detail["consequence"],
                    })
                    relationships["recipient_reliance"].append({
                        "profile_disclosure": detail["id"],
                        **detail["recipient_reliance"],
                    })
                    relationships["application_prerequisites"].extend(
                        {"profile_disclosure": detail["id"], "check": check}
                        for check in detail["application_prerequisites"])
                    for limit in detail["attribute_limits"]:
                        for decision in decisions:
                            if decision["attribute"] == limit["attribute"]:
                                decision["profile_scope"] = limit["scope"]
        spec = {"schema_version": "1.0.0", "kind": "custom-license-draft",
                "knowledge_revision": self.knowledge_revision,
                "context": dict(sorted(self.context.items())),
                "category_decisions": [
                    {"category": category, "decision": self.category_answers[category]}
                    for category in self.categories if category in self.category_answers],
                "decisions": decisions,
                "relationships": relationships,
                "profile_disclosures": profile_disclosures,
                "unanswered_categories": unanswered_categories}
        return spec, composition

    def specification(self):
        spec, _ = self._specification_with_composition()
        return spec

    @staticmethod
    def _profile_condition_attributes(composition):
        if composition["text"] is None or not composition.get("applied_rule"):
            return set()
        return {attribute
                for disclosure in json.loads(
                    composition["applied_rule"]["profile_disclosures"])
                for attribute in disclosure["related_answers"]}

    def analyze(self):
        decisions = self._effective_decisions()
        issues = self._structural_issues()
        risks = []
        for identifier, name, rule in self._pending_parameters():
            issues.append({"kind": "missing-prerequisite", "attribute": identifier,
                           "parameter": name, "message": rule["prompt"],
                           "question_ids": [f"parameter:{identifier}:{name}"]})
        active = self._active_records()
        qualified_conditions = self._profile_condition_attributes(self._compose(decisions))
        for identifier, record in active.items():
            relevant_detail = any(
                identifier in definition.activate_when
                and "conditional" in definition.activate_when[identifier]
                and definition.id in active
                and active[definition.id]["decision"]
                    not in {"no_preference", "explicit_absence"}
                for definition in self.definitions
            )
            if (record["decision"] == "conditional" and not record["parameters"]
                    and not relevant_detail and identifier not in qualified_conditions):
                issues.append({"kind": "ambiguous-condition", "attribute": identifier,
                               "message": "Specify the condition or scope of this choice.",
                               "question_ids": [identifier]})
        for rule in self.library.matching_rules(decisions):
            if rule["kind"] == "allow-composition":
                continue
            item = {"id": rule["id"], "kind": rule["kind"],
                    "message": rule["message"],
                    "question_ids": list(rule["question_ids"]),
                    "qualification": "synthetic" if self.library.synthetic else "selected-sces",
                    "claim": rule["qualification"]}
            if rule["kind"] == "require_answer" and all(
                    identifier in self._active_records() for identifier in rule["question_ids"]):
                continue
            if rule["kind"] == "risk":
                risks.append(item)
            else:
                issues.append(item)
        for category, identifier, message in (
                ("warranty", "omitted-warranty",
                 "This draft will contain no contractual warranty disclaimer. Review the exposure you intend for contributors and recipients; legal effect depends on applicable law."),
                ("liability", "omitted-liability",
                 "This draft will contain no contractual liability limit. Review the exposure you intend for contributors and recipients; legal effect depends on applicable law."),
                ("termination", "omitted-termination",
                 "This draft will contain no contractual termination or reinstatement procedure. Review how rights should end or be restored.")):
            if self.category_answers.get(category) == "explicit_absence" or any(
                    self.by_id[key].category == category and value == "explicit_absence"
                    for key, value in decisions.items()):
                risks.append({"id": identifier, "kind": "risk", "message": message,
                              "qualification": "procedural-uncertainty"})
        for identifier, record in self._active_records().items():
            if "patent" in identifier and record["decision"] == "permit":
                risks.append({"id": f"patent-grant-{identifier}", "kind": "risk",
                              "message": "You selected a patent grant. Review its intended scope and recipients.",
                              "qualification": "procedural-uncertainty"})
            if "trademark" in identifier and record["decision"] == "permit":
                risks.append({"id": f"trademark-grant-{identifier}", "kind": "risk",
                              "message": "You selected trademark permission. Review the exact uses you intend to allow.",
                              "qualification": "procedural-uncertainty"})
            if (identifier == "commercial_use" and record["decision"] == "prohibit"):
                risks.append({"id": "commercial-adoption", "kind": "risk",
                              "message": "A commercial-use restriction may limit intended adoption and needs precise scope.",
                              "qualification": "procedural-uncertainty"})
            if identifier.startswith("reciprocity_") and record["decision"] == "require":
                risks.append({"id": f"compatibility-{identifier}", "kind": "risk",
                              "message": "Compatibility with other license terms has not been assessed for this reciprocal choice.",
                              "qualification": "procedural-uncertainty"})
            if identifier.startswith("ai_") and record["decision"] == "prohibit":
                risks.append({"id": f"emerging-use-{identifier}", "kind": "risk",
                              "message": "Review the boundaries and practical effect of this AI-use restriction.",
                              "qualification": "procedural-uncertainty"})
        return {"issues": issues, "risks": risks,
                "unanswered_categories": [category for category in self.categories
                                          if category not in self.category_answers]}

    def state(self):
        return {"revision": self.revision, "knowledge_revision": self.knowledge_revision,
                "clause_knowledge_revision": self.clause_knowledge_revision,
                "context": dict(sorted(self.context.items())),
                "category_answers": dict(sorted(self.category_answers.items())),
                "answers": {key: {"decision": value["decision"],
                                  "parameters": dict(value["parameters"])}
                            for key, value in sorted(self.answers.items())},
                "variables": dict(sorted(self.variables.items())),
                "next_question": self.next_question_summary(),
                "analysis": self.analyze()}

    def next_question_summary(self):
        # This method intentionally avoids calling next_question recursively from state().
        pending = [category for category in self.categories
                   if category not in self.category_answers]
        return {"pending_categories": pending, "answered_attributes": len(self._active_records())}

    def _summary(self, specification, *, qualification):
        lines = ["Custom license draft — plain-language decision summary",
                 "This summary describes your choices, not a legal interpretation.", ""]
        for row in specification["decisions"]:
            definition = self.by_id[row["attribute"]]
            label = definition.option_labels.get(row["decision"], row["decision"].replace("_", " "))
            consequence = definition.consequences.get(row["decision"])
            if "profile_scope" in row:
                scope_label = ("Synthetic profile scope" if qualification == "synthetic"
                               else "Qualified profile scope")
                lines.append(f"{scope_label}: {row['profile_scope']}")
            else:
                lines.append(f"{definition.question} {label}.")
                if consequence:
                    lines.append(f"  Intended effect: {consequence}")
            for key, value in row["parameters"].items():
                lines.append(f"  {key.replace('_', ' ').title()}: {value}")
        for category in self.categories:
            if self.category_answers.get(category) == "explicit_absence":
                lines.append(f"No provision requested for {category.replace('_', ' ')}.")
        for disclosure in specification["profile_disclosures"]:
            lines.append(f"Combined condition: {disclosure['summary']}")
            lines.append(f"  Act-specific consequence: {disclosure['consequence']}")
            reliance = disclosure["recipient_reliance"]
            lines.append(f"  Deficient-copy reliance: {reliance['effect']}")
            lines.append(f"  Onward distribution: {reliance['onward_distribution']}")
            for check in disclosure["application_prerequisites"]:
                lines.append(f"  Application check: {check}")
        return "\n".join(lines).rstrip() + "\n"

    def package(self):
        """Preview all package content without writing files."""
        spec, composition = self._specification_with_composition()
        analysis = self.analyze()
        unanswered = [definition.id for definition in self.definitions
                      if self.category_answers.get(definition.category) == "specify"
                      and definition.applies(self._effective_decisions())
                      and definition.id not in self._active_records()]
        incomplete = bool(analysis["unanswered_categories"] or unanswered or analysis["issues"])
        unsupported = bool(composition["unsupported"] or composition["conflicts"])
        status = "incomplete" if incomplete else ("unsupported" if unsupported else "ready")
        if self.library.synthetic and status == "ready":
            status = "synthetic-test-only"
        summary = self._summary(
            spec, qualification="synthetic" if self.library.synthetic else "selected-sces")
        semantic_fingerprint = sha256(encode({
            "decisions": spec["decisions"], "category_decisions": spec["category_decisions"],
            "context": spec["context"]})).hexdigest()
        equivalents = json.loads(encode(sorted(
            (row for row in self.library.equivalences
             if row["spec_sha256"] == semantic_fingerprint),
            key=lambda row: (row["identifier"], row["entity_id"]))))
        provenance = {
            "schema_version": "1.0.0", "knowledge_revision": self.knowledge_revision,
            "clause_knowledge_revision": self.clause_knowledge_revision,
            "clause_library_version": self.library.version,
            "qualification": "synthetic" if self.library.synthetic else "selected-sces",
            "clauses": [{key: value for key, value in clause.items() if key != "text"}
                        for clause in composition["clauses"]],
            "applied_variables": {
                name: self._all_variables()[name]
                for name in sorted({name for clause in composition["clauses"]
                                    for name in self.library.clauses[clause["id"]]["variables"]})
            },
            "composition_rules": [
                {"id": rule["id"], "version": rule["version"],
                 "rule_sha256": rule["rule_sha256"],
                 "qualification": rule["qualification"]}
                for rule in (composition.get("applied_rule"),)
                if rule is not None and status in {"ready", "synthetic-test-only"}],
            "license_sha256": sha256(composition["text"].encode("utf-8")).hexdigest()
                              if status in {"ready", "synthetic-test-only"} else None,
        }
        report = {
            "schema_version": "1.0.0", "status": status,
            "issues": analysis["issues"], "risks": analysis["risks"],
            "unanswered_categories": analysis["unanswered_categories"],
            "unanswered_attributes": unanswered,
            "unsupported_provisions": composition["unsupported"],
            "clause_conflicts": composition["conflicts"],
            "application_prerequisites": spec["relationships"]["application_prerequisites"],
            "recipient_reliance": spec["relationships"]["recipient_reliance"],
            "act_specific_effects": spec["relationships"]["act_specific_effects"],
            "compatibility": "Not assessed for this custom draft.",
            "enforceability": "Not assessed; jurisdiction-specific professional review may be needed.",
            "external_recognition": "No SPDX identifier, OSI approval, or other recognition is asserted.",
        }
        license_text = composition["text"] if status in {"ready", "synthetic-test-only"} else None
        return {"status": status, "LICENSE": license_text, "license.json": spec,
                "summary.txt": summary, "provenance.json": provenance,
                "review.json": report, "existing_alternatives": equivalents,
                "existing_alternative": equivalents[0] if len(equivalents) == 1 else None}

    to_dict = state
    result = package

    def _package_files(self, *, allow_synthetic=False):
        package = self.package()
        permitted = {"ready"} | ({"synthetic-test-only"} if allow_synthetic else set())
        _check(package["status"] in permitted, "package is incomplete or unsupported")
        return {
            "LICENSE": package["LICENSE"].encode("utf-8"),
            "license.json": encode(package["license.json"]),
            "summary.txt": package["summary.txt"].encode("utf-8"),
            "provenance.json": encode(package["provenance.json"]),
            "review.json": encode(package["review.json"]),
        }

    def package_archive(self, *, allow_synthetic=False):
        """Return reproducible ZIP bytes containing the complete package."""
        files = self._package_files(allow_synthetic=allow_synthetic)
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            for name, content in files.items():
                info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content, compress_type=ZIP_STORED)
        return buffer.getvalue()

    def install_archive(self, output: Path, *, force=False, dry_run=False,
                        allow_synthetic=False):
        """Publish the whole package as one protected atomic file write."""
        data = self.package_archive(allow_synthetic=allow_synthetic)
        output = Path(output)
        _check(output.suffix.lower() == ".zip", "package archive needs a .zip target")
        preserved = write_license(output, data, force=force, dry_run=dry_run)
        return {"output": str(output), "dry_run": dry_run,
                "written": not dry_run, "sha256": sha256(data).hexdigest(),
                "preserved_output": str(preserved) if preserved else None}

    def install_package(self, directory: Path, *, force=False, dry_run=False,
                        allow_synthetic=False):
        """Install each previewed file with the existing protected file writer."""
        files = self._package_files(allow_synthetic=allow_synthetic)
        directory = Path(directory)
        _check(directory.is_dir() and not directory.is_symlink(),
               "package output must be an existing regular directory")
        for name, content in files.items():
            target = directory / name
            write_license(target, content, force=force, dry_run=True)
            if not force and (target.exists() or target.is_symlink()):
                raise InstallError(f"Output already exists: {target}. Use --force to replace it.")
        if dry_run:
            return {"dry_run": True, "files": [str(directory / name) for name in files],
                    "sha256": {name: sha256(content).hexdigest()
                               for name, content in files.items()}}
        written = []
        preserved = {}
        try:
            for name, content in files.items():
                old = write_license(directory / name, content, force=force)
                written.append(str(directory / name))
                if old is not None:
                    preserved[name] = str(old)
        except (InstallError, OSError) as error:
            raise GenerationError(f"Package installation stopped after {written}: {error}") from error
        return {"dry_run": False, "written": written, "preserved": preserved,
                "sha256": {name: sha256(content).hexdigest()
                           for name, content in files.items()}}
