"""Project an exact domain specification, draft and evidence from a validated answer state."""
from __future__ import annotations

from hashlib import sha256
import math
import re
from typing import Mapping, Sequence

from .clause_library import ClauseLibrary, _plain
from .licensing_framework import AttributeDefinition, KnowledgeSnapshot, DEFAULT_DECISION_LABELS
from .records import DataError, encode


class GenerationError(DataError):
    """Invalid generation input or an incomplete package installation."""


def _summary_inline(value):
    """Keep archive wording within one summary line, including in files."""
    def visible(character):
        code = ord(character)
        if (code < 32 or 127 <= code <= 159 or code in (0x2028, 0x2029)
                or 0x202a <= code <= 0x202e or 0x2066 <= code <= 0x2069):
            return f"\\u{code:04x}"
        return character
    return "".join(visible(character) for character in str(value))


_ALIASES = {"restrict": "prohibit", "omit": "explicit_absence", "skip": "no_preference"}
_CATEGORY_CHOICES = {"specify", "no_preference", "explicit_absence"}


def _check(condition, message):
    if not condition:
        raise GenerationError(message)


def _normalize(value):
    return _ALIASES.get(value, value)


def _parameter_applies(rule, choice):
    allowed = rule.get("required_when", ())
    return choice not in {"no_preference", "explicit_absence"} and (
        not allowed or choice in allowed)


def _validate_parameter(value, rule, label, *, trusted_pattern=True):
    kind = rule["type"]
    if kind == "string":
        _check(isinstance(value, str) and value.strip() == value and bool(value)
               and value.isprintable(),
               f"{label} needs nonempty, single-line text")
        _check("min" not in rule or len(value) >= rule["min"],
               f"{label} is shorter than the minimum length")
        _check("max" not in rule or len(value) <= rule["max"],
               f"{label} exceeds the maximum length")
        if "pattern" in rule:
            _check(trusted_pattern,
                   f"{label} has an unverified format constraint; use --policy with the pinned SCES checkout")
            _check(re.fullmatch(rule["pattern"], value) is not None,
                   f"{label} does not match the required format")
        return value
    _check(type(value) in {int, float}
           and (type(value) is int or math.isfinite(value)),
           f"{label} requires a finite number")
    if kind == "integer":
        _check(type(value) is int, f"{label} requires an integer")
    _check("min" not in rule or value >= rule["min"],
           f"{label} is below the minimum")
    _check("max" not in rule or value <= rule["max"],
           f"{label} exceeds the maximum")
    return value


def _authority_notice(context, rule):
    """Surface a party mismatch without amending the attestation being confirmed."""
    expected = {
        "private-evaluation": "original-private-v2-evaluation-authority",
        "private-internal": "original-private-v2-internal-authority",
        "private-recipient-group-operations": "trial-group-operations-authority",
    }.get(context.get("activity"))
    if (not expected or rule.get("id") != expected
            or context.get("rights-holder") != "requesting-individual-owner-to-rights-held"
            or "both organizations" not in rule.get("message", "")):
        return ""
    return ("You selected an individual rights holder. This confirmation refers to both organizations. "
            "Check the offeror, the recipient organization and who has authority to grant rights. "
            "If the statement is inaccurate or uncertain, choose 'cannot_confirm'.")


def _available_package_cores(library, context):
    """Share the scope and current wording checks with package planning."""
    available = {row["id"]: row for row in library._applicable_wordings(context)}
    matched, _, _ = library.package_profile_rules(available, context=context)
    return available, [rule for rule in matched if set(rule["member_clause_ids"]) <= available.keys()]


def offered_contexts(library):
    """List distinct clause contexts in stable order without promising a complete package."""
    scopes = {tuple(sorted({
        **row["applicability"],
        **{key: value for key, value in row["selected_scope"].items()
           if key == "representation"},
    }.items())) for row in library.clauses.values()}
    return [dict(scope) for scope in sorted(scopes)]


def scope_package_guidance(library, scopes):
    """Describe complete cores in each exact starting scope, without applying answers."""
    results = []
    with library.composition_guard():
        for scope in scopes:
            context = dict(scope)
            _, rules = _available_package_cores(library, context)
            for rule in sorted(rules, key=lambda row: row["id"]):
                results.append({"context": dict(context), "package_rule": rule["id"],
                                "message": rule["message"], "rule_sha256": rule["rule_sha256"],
                                "qualification": _plain(rule["qualification"])})
    return results


def wording_options(library, context, definitions):
    """Inventory individual choices, independent of traversal and joint composition."""
    available = library.available_expressions(context)
    return {definition.id: [state for state in definition.options
                            if (definition.id, state) in available]
            for definition in definitions}



class Composition:
    """Domain projection shared by qualification and application sessions."""

    def __init__(self, definitions: Sequence[AttributeDefinition], library: ClauseLibrary,
                 *, knowledge_revision: str | None = None, allow_synthetic: bool = False,
                 context: Mapping[str, str] | None = None,
                 category_prompts: Mapping[str, str] | None = None,
                 question_vocabulary_qualification: str | None = None):
        knowledge_qualification = None
        validated_inventory = None
        catalog_revision = None
        self._snapshot = definitions if isinstance(definitions, KnowledgeSnapshot) else None
        if self._snapshot is not None:
            snapshot = definitions
            knowledge_qualification = snapshot.qualification
            if knowledge_qualification == "selected-sces" and not snapshot._validated_export:
                knowledge_qualification = "unverified"
            elif knowledge_qualification == "selected-sces":
                validated_inventory = (snapshot._validated_claims_digest,
                                       snapshot._validated_entities_digest)
            definitions = snapshot.definitions
            vocabulary_qualification = snapshot.question_vocabulary_qualification
            if vocabulary_qualification == "selected-sces" and not snapshot._validated_export:
                vocabulary_qualification = "unverified"
            _check(question_vocabulary_qualification is None or
                   question_vocabulary_qualification == vocabulary_qualification,
                   "explicit question vocabulary qualification differs from snapshot")
            question_vocabulary_qualification = vocabulary_qualification
            _check(knowledge_revision is None or knowledge_revision == snapshot.revision,
                   "explicit knowledge revision differs from snapshot")
            knowledge_revision = snapshot.revision
            catalog_revision = snapshot._catalog_revision
        self.definitions = tuple(definitions)
        self.by_id = {definition.id: definition for definition in self.definitions}
        _check(len(self.by_id) == len(self.definitions) and bool(self.definitions),
               "generation requires unique shared attribute definitions")
        variable_sources = {}
        for definition in self.definitions:
            names = set(definition.parameters)
            if "conditional" in definition.options:
                names.add("condition")
            for name in names:
                variable = f"{definition.id}_{name}".upper()
                source = (definition.id, name)
                _check(variable not in variable_sources or variable_sources[variable] == source,
                       f"ambiguous license text variable {variable}: "
                       f"{variable_sources.get(variable)} and {source}")
                variable_sources[variable] = source
        self._parameter_variables = frozenset(variable_sources)
        self._parameter_variable_sources = tuple(sorted(variable_sources.items()))
        # A successor selection can retain its predecessor’s frozen catalog.
        # The validated claim and entity digests still bind the active release.
        _check(library.knowledge_revision == (catalog_revision or knowledge_revision),
               "clause library and attribute knowledge revisions differ")
        _check(not library.synthetic or allow_synthetic,
               "synthetic clause library cannot be used as production knowledge")
        self.library = library
        self._validated_library_records = (
            library, library.clauses, library.rules, library.equivalences,
            library.selected_claims, library.eligible_entities, library.synthetic,
        )
        self.knowledge_revision = knowledge_revision
        self.knowledge_qualification = ("synthetic" if library.synthetic else
                                        knowledge_qualification or "unverified")
        self.question_vocabulary_qualification = (
            question_vocabulary_qualification or self.knowledge_qualification)
        if validated_inventory is None and self.question_vocabulary_qualification == "selected-sces":
            self.question_vocabulary_qualification = "unverified"
        if (self.question_vocabulary_qualification == "synthetic"
                and not (allow_synthetic and self.knowledge_qualification == "synthetic")):
            self.question_vocabulary_qualification = "unverified"
        _check(self.question_vocabulary_qualification in {
            "selected-sces", "archive-observation", "synthetic", "unverified",
            "unqualified-working-tree", "frozen-source-unselected"
        }, "invalid question vocabulary qualification")
        self._validated_inventory = validated_inventory
        self._require_selected_library()
        self.library.validate_rule_references(self.definitions)
        self.context = self._checked_context({"material": "software"} if context is None else context)
        self.category_prompts = {} if category_prompts is None else dict(category_prompts)
        defined_categories = {item.category for item in self.definitions}
        _check(set(self.category_prompts) <= defined_categories
               and all(isinstance(value, str) and value.strip()
                       for value in self.category_prompts.values()),
               "invalid category question prompts")
        # Preserve the original API order for specifications and exact-match
        # fingerprints. Presentation overrides affect only the interview.
        self._spec_categories = tuple(sorted(
            defined_categories,
            key=lambda category: (
                min(item.complexity for item in self.definitions
                    if item.category == category), category)))
        self.categories = tuple(self.category_prompts) + tuple(
            category for category in self._spec_categories if category not in self.category_prompts)
        self.category_answers: dict[str, str] = {}
        self.answers: dict[str, dict] = {}
        self.variables: dict[str, str] = {}
        self.attestations: dict[str, str] = {}
        self.attestation_basis: dict[str, str] = {}
        self.history: list[dict] = []
        self.revision = 0
        self.focus_category: str | None = None

    def _require_selected_library(self):
        if self._snapshot is not None:
            self._snapshot.require_current_selection()
        if self.knowledge_qualification == "selected-sces":
            _check(self._validated_inventory is not None
                   and self._validated_inventory == (
                       self.library.selected_claims_digest,
                       self.library.eligible_entities_digest),
                   "clause library evidence is not from the same validated selection")
        bound = self._validated_library_records
        _check(self.library is bound[0]
               and self.library.clauses is bound[1]
               and self.library.rules is bound[2]
               and self.library.equivalences is bound[3]
               and self.library.selected_claims is bound[4]
               and self.library.eligible_entities is bound[5]
               and self.library.synthetic == bound[6],
               "clause library records changed after session validation")

    def _current_attestation_basis(self, rule_id):
        rule = next(row for row in self.library.rules if row["id"] == rule_id)
        notice = _authority_notice(self.context, rule)
        return sha256(encode({
            "rule_id": rule_id, "rule_sha256": rule["rule_sha256"],
            **({"authority_notice": notice} if notice else {}),
            "knowledge_revision": self.knowledge_revision,
            "knowledge_qualification": self.knowledge_qualification,
            "catalog_revision": self.library.knowledge_revision,
            "catalog_and_evidence": self.library.confirmation_digest,
            "category_answers": self.category_answers,
            "answers": self.answers, "variables": self.variables,
            "context": self.context,
        })).hexdigest()

    def _attestation_answer(self, rule_id):
        answer = self.attestations.get(rule_id)
        if answer is None or self.attestation_basis.get(rule_id) != self._current_attestation_basis(rule_id):
            return None
        return answer

    def _active_answers(self):
        return {identifier: record["decision"] for identifier, record in self.answers.items()
                if self.category_answers.get(self.by_id[identifier].category) == "specify"}

    def _active_records(self):
        pending = {identifier: record for identifier, record in self.answers.items()
                   if self.category_answers.get(self.by_id[identifier].category) == "specify"}
        active = {}
        while pending:
            states = {identifier: record["decision"] for identifier, record in active.items()}
            ready = sorted(identifier for identifier in pending
                           if self.by_id[identifier].applies(states, self.by_id))
            if not ready:
                break
            for identifier in ready:
                active[identifier] = pending.pop(identifier)
        return active

    def _effective_decisions(self):
        return {identifier: record["decision"]
                for identifier, record in self._active_records().items()}

    def _has_effective_answer(self, identifier):
        record = self._active_records().get(identifier)
        return record is not None and record["decision"] != "no_preference"

    def _rule_decisions(self):
        """Include intentional category omissions when matching qualified rules."""
        decisions = self._effective_decisions()
        for definition in self.definitions:
            if (self.category_answers.get(definition.category) == "explicit_absence"
                    and "explicit_absence" in definition.options):
                decisions[definition.id] = "explicit_absence"
        return decisions

    def _structural_issues(self):
        """Catch intent conflicts that follow from the choices themselves."""
        decisions = self._effective_decisions()
        recorded = self._active_answers()
        rows = []
        patterns = (
            ("use-commercial", "use_software", {"prohibit"}, "commercial_use",
             {"permit", "conditional"},
             "Commercial use is a form of use, but general use is prohibited."),
            ("use-competing-product", "use_software", {"prohibit"},
             "competing_product_use", {"permit", "conditional"},
             "Use in a competing product is allowed while general use is prohibited."),
            ("use-hosted-service", "use_software", {"prohibit"},
             "hosted_service_use", {"permit", "conditional"},
             "Running the software as a service is allowed while general use is prohibited."),
            ("modify-share", "modify_software", {"prohibit"},
             "share_modifications", {"permit", "conditional"},
             "Sharing modified versions is allowed while modification is prohibited."),
            ("copyright-modification", "copyright_grant", {"permit"},
             "modify_software", {"prohibit"},
             "The combined copyright grant allows modification while modification is prohibited."),
            ("copyright-source-sharing", "copyright_grant", {"permit"},
             "redistribute_source", {"prohibit"},
             "The combined copyright grant allows distribution while source sharing is prohibited."),
            ("copyright-binary-sharing", "copyright_grant", {"permit"},
             "redistribute_binary", {"prohibit"},
             "The combined copyright grant allows distribution while binary sharing is prohibited."),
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
            # A skipped follow-up has no operative term to contradict its
            # parent. Keep the skip for restoration if the parent returns.
            if recorded[identifier] == "no_preference":
                continue
            parents = sorted(set(self.by_id[identifier].activate_when)
                             | set(self.by_id[identifier].activate_any))
            rows.append({
                "id": f"inactive-dependent-{identifier}", "kind": "contradiction",
                "message": (f"The earlier answer for {identifier.replace('_', ' ')} no longer "
                            "applies after a related choice changed. Revisit that choice."),
                "question_ids": [*parents, identifier],
                "qualification": "structural-logic",
            })
        return rows

    def _exception_targets(self, active):
        return {key: row["decision"] for key, row in sorted(active.items())
                if key != "special_exception" and row["decision"] in {"prohibit", "conditional", "require"}}

    @staticmethod
    def _exception_reference(active):
        record = active.get("special_exception")
        if not record or record["decision"] != "permit":
            return None
        value = record["parameters"].get("affected_restriction")
        if isinstance(value, str) and value.startswith("attribute:"):
            return value.removeprefix("attribute:")
        return None

    def _pending_parameters(self):
        active = self._active_records()
        for identifier, record in sorted(active.items()):
            definition = self.by_id[identifier]
            for name, rule in sorted(definition.parameters.items()):
                if (record["decision"] in rule.get("required_when", ())
                        and name not in record["parameters"]):
                    yield identifier, name, rule
                elif (identifier, name) == ("special_exception", "affected_restriction"):
                    target = self._exception_reference(active)
                    if target is not None and target not in self._exception_targets(active):
                        yield identifier, name, {**rule, "reason": (
                            f"The linked choice attribute:{target} is not an active restriction, duty or "
                            "condition. Review the target or revise the exception.")}

    def _consequences(self, definition):
        # The catalog is explanatory prose, not selected legal evidence unless
        # its exact vocabulary has its own validated qualification.
        if self.question_vocabulary_qualification not in {"selected-sces", "synthetic"}:
            return {}
        return dict(definition.consequences)

    def _option_labels(self, definition):
        labels = {option: DEFAULT_DECISION_LABELS.get(option, option.replace("_", " "))
                  for option in definition.options}
        if self.question_vocabulary_qualification in {"selected-sces", "synthetic"}:
            labels.update(definition.option_labels)
        return labels

    def _wording_links(self, definitions):
        targets = {item.id for item in definitions}
        links = self.library.pending_wording_links(self._effective_decisions(), self.context, targets)
        rows = [{"attribute": key, "decision": value,
                 "question": self.by_id[key].question,
                 "label": self._option_labels(self.by_id[key])[value],
                 "linked_to": [{"attribute": source, "decision": state} for source, state in triggers]}
                for (key, value), triggers in sorted(links.items())
                if value in self.by_id[key].options]
        return {"wording_links": rows} if rows else {}

    def _omission_conflicts(self):
        """Find terms shared by every available wording for an active choice."""
        omitted = [item for item in self.definitions
                   if self.category_answers.get(item.category) == "explicit_absence"]
        if not omitted:
            return []
        return [{**row, "category": self.by_id[row["attribute"]].category}
                for row in self._wording_links(omitted).get("wording_links", ())
                if row["decision"] not in {"explicit_absence", "no_preference"}]

    def _revision_targets(self, identifiers):
        """Point to the recorded choice when one omission controls several attributes."""
        targets = []
        for identifier in identifiers:
            definition = self.by_id.get(identifier)
            if definition and self.category_answers.get(definition.category) == "explicit_absence":
                identifier = f"category:{definition.category}"
            if identifier not in targets:
                targets.append(identifier)
        return targets

    def _package_guidance(self, rule, rendered_ids, decisions):
        """Describe missing core choices without assuming an optional extension."""
        core = set(rule["member_clause_ids"])
        missing = core.difference(rendered_ids)
        linked = set()
        if missing:
            with self.library.composition_guard():
                available = {row["id"]: row for row in self.library._applicable_wordings(self.context)}
                if core <= available.keys():
                    for identifier in missing:
                        row = available[identifier]
                        linked.update((key, value) for key, value in row["expresses"]
                                      if key not in row["inherent_permissions"]
                                      and decisions.get(key) != value and key in self.by_id
                                      and value in self.by_id[key].options)
        # When an unreviewed combination of extensions is the problem,
        # point back to the extras instead of proposing another extension.
        keys = {key for key, _ in linked}
        if not missing:
            keys.update(key for identifier in set(rendered_ids) - core
                        for key, _ in self.library.clauses[identifier]["expresses"]
                        if key in self.by_id)
        targets = set()
        for key in keys or rule["question_ids"]:
            category = self.by_id[key].category
            targets.add(key if self.category_answers.get(category) == "specify"
                        else f"category:{category}")
        return {"question_ids": sorted(targets),
                "linked_decisions": [{"attribute": key, "decision": value}
                                     for key, value in sorted(linked)]}

    @staticmethod
    def _checked_context(context):
        _check(isinstance(context, Mapping), "invalid generation context")
        result = dict(context)
        _check(all(isinstance(key, str) and key.strip() and isinstance(value, str) and value.strip()
                   for key, value in result.items()), "invalid generation context")
        return result

    def _all_variables(self):
        variables = dict(self.variables)
        for identifier, record in self._active_records().items():
            for name, value in record["parameters"].items():
                variables[f"{identifier}_{name}".upper()] = str(value)
        return variables

    def _applied_variables(self, composition):
        """Show exactly the template fields used by the selected units."""
        values = self._all_variables()
        names = {name for clause in composition["clauses"]
                 for name in self.library.clauses[clause["id"]]["variables"]}
        return {name: values[name] for name in sorted(names)}

    def _composition_constraints(self, decisions):
        # A category omission also covers its skipped follow-up questions.
        # Keep these constraints out of the user's individual answer history.
        # Specifications contain only operative choices. Recover explicit
        # skips from active answers without changing the specification.
        constraints = {key: value for key, value in self._effective_decisions().items()
                       if value == "no_preference"}
        constraints.update(decisions)
        for definition in self.definitions:
            if self.category_answers.get(definition.category) == "explicit_absence":
                constraints[definition.id] = "explicit_absence"
            elif self.category_answers.get(definition.category) == "no_preference":
                constraints[definition.id] = "no_preference"
        return constraints

    def _composition_inputs(self, decisions):
        required_variables = {
            f"{identifier}_{name}".upper()
            for identifier, record in self._active_records().items()
            if record["decision"] not in {"no_preference", "explicit_absence"}
            for name in record["parameters"]}
        variables = self._all_variables()
        return dict(decisions=self._composition_constraints(decisions), variables=variables,
                    context=self.context, required_variables=required_variables,
                    unavailable_variables=self._parameter_variables - variables.keys())

    def _compose(self, decisions):
        inputs = self._composition_inputs(decisions)
        constraints = inputs["decisions"]
        composition = self.library._compose_unchecked(**inputs)
        unresolved_rules = []
        for rule in self.library.unresolved_rules(self._rule_decisions(), context=self.context):
            unresolved_rules.append({
                "kind": "unresolved-rule-context", "rule_id": rule["id"],
                "missing_context": rule["missing_context"],
                "question_ids": rule["question_ids"],
                "reason": (f"Selected composition rule {rule['id']} needs context for "
                           + ", ".join(rule["missing_context"]) + "."),
            })
        rejected = next((item for item in composition["unsupported"]
                         if item.get("kind") == "rejected-sequence"), None)
        if rejected:
            composition["unsupported"].remove(rejected)
        composition["unsupported"][:0] = unresolved_rules
        if composition["text"] is None and not rejected:
            unused = {name for item in composition["unsupported"]
                      for name in item.get("unused_parameters", ())}
            for identifier, record in self._active_records().items():
                if record["decision"] in {"no_preference", "explicit_absence"}:
                    continue
                for name in record["parameters"]:
                    if f"{identifier}_{name}".upper() in unused:
                        composition["unsupported"].append({
                            "attribute": identifier, "parameter": name,
                            "reason": (f"No selected qualified clause incorporates the stated "
                                       f"{name.replace('_', ' ')} for {identifier.replace('_', ' ')}."),
                        })
            return composition
        rendered_ids = [clause["id"] for clause in composition["clauses"]]
        selected_ids = rejected["clause_ids"] if rejected else rendered_ids
        package_rules, unresolved_packages, uncovered_members = self.library.package_profile_rules(
            selected_ids, context=self.context)
        if uncovered_members:
            composition["unsupported"].append({
                "kind": "unmatched-package-profile", "clause_ids": uncovered_members,
                "reason": "No qualified package profile applies to these selected clauses in the requested scope.",
            })
        for rule in unresolved_packages:
            composition["unsupported"].append({
                "kind": "unresolved-package-profile", "rule_id": rule["id"],
                "missing_context": rule["missing_context"],
                "reason": (f"Package profile {rule['id']} needs context for "
                           + ", ".join(rule["missing_context"]) + ".")})
        for rule in package_rules:
            allowed = [rule["member_clause_ids"], *rule.get("package_extensions", ())]
            if not any(selected_ids == list(sequence) for sequence in allowed):
                composition["unsupported"].append({
                    "kind": "incomplete-package-profile", "rule_id": rule["id"],
                    "required_clause_ids": list(rule["member_clause_ids"]),
                    "rendered_clause_ids": rendered_ids,
                    **({"candidate_clause_ids": selected_ids} if rejected else {}),
                    **self._package_guidance(rule, selected_ids, constraints),
                    "reason": rule["message"],
                })
        if rejected:
            if not composition["unsupported"]:
                composition["unsupported"].append(rejected)
            return composition
        # A caller-supplied dimension cannot silently disappear from the
        # composed text's selected evidence. The software material default is
        # intrinsic to this generator; every other supplied dimension needs
        # an exact qualified clause scope until a reviewed immateriality rule
        # exists in the composition vocabulary.
        requested_scope = set(self.context)
        if self.context.get("material") == "software":
            requested_scope.discard("material")
        unassessed = sorted({dimension
                             for clause in composition["clauses"]
                             for dimension in requested_scope
                             if dimension not in clause["applicability"]
                             and dimension not in clause["selected_scope"]})
        if unassessed:
            composition["unsupported"].append({
                "context_dimensions": unassessed,
                "reason": ("No qualified clause assesses every requested context dimension: "
                           + ", ".join(unassessed) + ".")})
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

    def _alternative_checks(self, spec, digest, applied_variables, candidate_id=None):
        """Apply the same whole-draft test to package offers and edition comparisons."""
        if digest is None:
            return
        intent = {k: spec[k] for k in ("decisions", "category_decisions", "context")}
        if applied_variables:
            intent["applied_variables"] = applied_variables
        if "attestations" in spec:
            # Rendering adds the basis digest after the intent is recorded.
            intent["attestations"] = [{k: v for k, v in item.items() if k != "basis_sha256"}
                                      for item in spec["attestations"]]
        fingerprint = sha256(encode(intent)).hexdigest()
        for row in self.library.equivalences:
            if candidate_id is not None and row["entity_id"] != candidate_id:
                continue
            differences = []
            if row["spec_sha256"] != fingerprint:
                differences.append("specification")
            if row["text_route"]["sha256"] != digest:
                differences.append("rendered_text")
            if not self.library.equivalence_applies(row, spec["context"]):
                differences.append("scope")
            yield row, differences

    def specification(self):
        records = self._active_records()
        decisions = []
        relationships = {"grants": [], "restrictions": [], "requirements": [],
                         "conditional_terms": [], "explicit_omissions": [],
                         "definitions": [], "conditions": [], "exceptions": [],
                         "remedies": []}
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
            if record["decision"] == "conditional":
                relationships["conditions"].append({
                    "term": definition.id,
                    "parameters": dict(sorted(record["parameters"].items())),
                })
            # Question activation is a UI prerequisite, not a legal condition.
            if definition.category == "exceptions" and record["decision"] != "explicit_absence":
                relationships["exceptions"].append(definition.id)
            if definition.category == "termination" and record["decision"] != "explicit_absence":
                relationships["remedies"].append(definition.id)
        target = self._exception_reference(records)
        if target in self._exception_targets(records):
            relationships["exception_targets"] = {"special_exception": target}
        specification = {"schema_version": "1.0.0", "kind": "custom-license-draft",
                "knowledge_revision": self.knowledge_revision,
                "context": dict(sorted(self.context.items())),
                "category_decisions": [
                    {"category": category, "decision": self.category_answers[category]}
                    for category in self._spec_categories if category in self.category_answers],
                "decisions": decisions,
                "relationships": relationships,
                "unanswered_categories": [category for category in self._spec_categories
                                          if category not in self.category_answers]}
        skipped = sorted(key for key, record in records.items()
                         if record["decision"] == "no_preference")
        if skipped:
            specification["no_preference_attributes"] = skipped
        active_attestations = [
            {"rule_id": rule["id"], "answer": self._attestation_answer(rule["id"])}
            for rule in self.library.matching_rules(
                self._rule_decisions(), context=self.context)
            if rule["kind"] == "require_attestation"
            and self._attestation_answer(rule["id"]) is not None]
        if active_attestations:
            specification["attestations"] = sorted(
                active_attestations, key=lambda row: row["rule_id"])
        return specification

    @staticmethod
    def _scope_reviews(decisions):
        """Ask about overlapping actors and activities without inferring a conflict."""
        duties = {"require", "conditional"}
        allowed = {"permit", "conditional"}
        # A ban on either making or sharing changes affects downstream duties.
        # Distribution in general is barred here only if both forms are barred.
        changed = ("modify_software", "share_modifications")
        sharing = ("redistribute_source", "redistribute_binary")
        checks = (
            ("hosting", ("hosted_service_use",), 1, "network_source_offer", duties,
             "You barred hosted use but requested a network source offer. Which operators "
             "may host the software, and when should they offer source to users?"),
            ("network-sharing", ("redistribute_source", "share_modifications"), 1,
             "network_source_offer", duties,
             "You restricted sharing source or changed versions but requested a network source offer. "
             "Which version should remote users receive, and who may supply it under those limits?"),
            ("commercial", ("commercial_use",), 1, "commercial_redistribution", allowed,
             "You barred commercial use but allowed some commercial distribution. "
             "May a distributor sell copies even when customers cannot use them commercially?"),
            ("source", ("redistribute_source",), 1, "source_disclosure", duties,
             "You barred source sharing but requested source access for recipients of binaries. "
             "Who can provide the source, and how may recipients obtain it?"),
            ("changes", changed, 1, "mark_changes", duties,
             "You restricted making or sharing changes but requested a change notice. "
             "Who may share a changed version and when should the notice accompany it?"),
            ("changed-files", changed, 1, "reciprocity_file", duties,
             "You restricted making or sharing changes but requested same-license terms for "
             "changed files. Which distributions should trigger that duty?"),
            ("commercial-copies", sharing, 2, "commercial_redistribution", allowed,
             "You barred both source and binary sharing. What form of the software should "
             "recipients be able to distribute in a commercial product?"),
            ("modified-copies", sharing, 2, "share_modifications", allowed,
             "You barred both source and binary sharing. How should recipients be able "
             "to share a changed version?"),
            ("copyright-notices", sharing, 2, "preserve_copyright_notice", duties,
             "You barred both source and binary sharing. On which permitted copies should "
             "recipients keep the original copyright notices?"),
            ("author-credit", sharing, 2, "give_attribution", duties,
             "You barred both source and binary sharing. When may recipients share the "
             "software and where should they credit the authors?"),
            ("notice-attributions", sharing, 2, "carry_notice_attributions", duties,
             "You barred both source and binary sharing. Which distributors may pass on "
             "copies with the supplied attribution notices?"),
            ("distributed-changes", sharing, 2, "mark_changes", duties,
             "You barred both source and binary sharing. What form of a changed version "
             "may recipients share with a description of their changes?"),
            ("distributed-files", sharing, 2, "reciprocity_file", duties,
             "You barred both source and binary sharing. How may recipients distribute "
             "changed files under the same license?"),
            ("combined-work", sharing, 2, "reciprocity_work", duties,
             "You barred both source and binary sharing. Which recipients can share a combined "
             "program, and when must they apply the same license to the whole program?"),
            ("training", ("use_software",), 1, "ai_training", allowed,
             "You barred ordinary use but allowed some AI training. May trainers run the software, "
             "or may they only process its contents as training material?"),
            ("promotion-marks", ("promotional_name_use",), 1, "trademark_use", allowed,
             "You barred promotion using authors’ or copyright holders’ names. Which other names "
             "or marks may recipients use to promote a derived product?"),
            ("promotion-names", ("trademark_use",), 1, "promotional_name_use", allowed,
             "You barred use of names or marks to promote a derived product. May recipients use "
             "authors’ names only for the original software, or also for derived products?"),
            ("copyright-changes", ("share_modifications",), 1, "copyright_grant", allowed,
             "You barred sharing changed versions. Does the right to distribute under your "
             "copyright grant cover only unmodified copies?"),
        )
        for key, restrictions, minimum_bans, target, states, message in checks:
            if decisions.get(target) not in states:
                continue
            barred = [k for k in restrictions if decisions.get(k) == "prohibit"]
            if len(barred) < minimum_bans:
                continue
            yield {"id": "scope-review-" + key, "kind": "risk",
                   "qualification": "procedural-uncertainty",
                   "question_ids": [*barred, target], "message": message}

    def analyze(self):
        self._require_selected_library()
        decisions = self._effective_decisions()
        issues = self._structural_issues()
        risks = list(self._scope_reviews(decisions))
        # Warn while the relevant choices are fresh. Keep recording independent
        # decisions and leave the final package check to the composer.
        constraints = self._composition_constraints(decisions)
        for narrow, parents, effect in self.library.pending_grant_conflicts(constraints, self.context):
            targets = self._revision_targets([narrow, *parents])
            risks.append({
                "id": f"grant-scope-conflict:{narrow}:" + ":".join(parents),
                "kind": "risk", "qualification": "procedural-uncertainty",
                "question_ids": targets,
                "message": (f"{effect} The available wording in this scope cannot also express "
                            "your narrower choice. You can keep recording your intentions or "
                            "revise either choice. No answers have changed."),
            })
        for row in self._omission_conflicts():
            category, key = row["category"], row["attribute"]
            triggers = [source["attribute"] for source in row["linked_to"]]
            risks.append({
                "id": f"omitted-wording:{category}:{key}:{row['decision']}",
                "kind": "risk", "qualification": "procedural-uncertainty",
                "question_ids": [f"category:{category}", *triggers],
                "message": (f"You chose to omit {category.replace('_', ' ')} provisions. "
                            f"The available wording for {', '.join(triggers)} includes "
                            f"{key.replace('_', ' ')} ({row['label']}). "
                            "Review either choice or retain the specification without drafting text."),
            })
        # A skipped category can contain a required part of an otherwise
        # selected clause. Only shared, non-optional terms need attention.
        skipped = {item.id for item in self.definitions
                   if self.category_answers.get(item.category) == "no_preference"}
        if skipped and any(value != "no_preference" for value in decisions.values()):
            links = self.library.pending_wording_links(decisions, self.context, skipped)
            for category in sorted({self.by_id[key].category for key, _ in links}):
                terms = [f"{key.replace('_', ' ')} ({value.replace('_', ' ')})"
                         for key, value in sorted(links) if self.by_id[key].category == category]
                risks.append({
                    "id": f"skipped-wording:{category}", "kind": "risk",
                    "qualification": "procedural-uncertainty",
                    "question_ids": [f"category:{category}"],
                    "message": (f"You skipped {category.replace('_', ' ')}. The available wording "
                                "for your other choices also needs an explicit decision on "
                                + ", ".join(terms) + ". Reopen this category only if those terms "
                                "fit your plans. No answers have changed."),
                })
        for identifier, name, rule in self._pending_parameters():
            issues.append({"kind": "missing-prerequisite", "attribute": identifier,
                           "parameter": name, "message": rule.get("reason", rule["prompt"]),
                           "question_ids": [f"parameter:{identifier}:{name}"]})
        active = self._active_records()
        exception = active.get("special_exception")
        if (exception and exception["decision"] == "permit"
                and "affected_restriction" in exception["parameters"]):
            target = self._exception_reference(active)
            if target is None:
                risks.append({"id": "unlinked-exception", "kind": "risk",
                              "qualification": "procedural-uncertainty",
                              "message": "The exception describes its target in free text. Check that the "
                                         "restriction exists and still matches after each revision."})
            elif target in self._exception_targets(active):
                risks.append({"id": "exception-scope", "kind": "risk",
                              "qualification": "procedural-uncertainty",
                              "question_ids": ["special_exception", target],
                              "message": f"Review who can invoke the exception to {target} and when. "
                                         "A link between choices does not verify their legal effect."})
        if decisions.get("copyright_grant") == "prohibit" and any(
                decisions.get(activity) in {"permit", "conditional"}
                for activity in ("modify_software", "redistribute_source", "redistribute_binary")):
            risks.append({"id": "copyright-scope", "kind": "risk",
                          "message": "You declined the combined express copyright grant while permitting some copying-related activity. Review which specific rights the draft must grant and their scope.",
                          "qualification": "procedural-uncertainty"})
        for identifier, record in active.items():
            if record["decision"] == "conditional" and not record["parameters"]:
                issues.append({"kind": "ambiguous-condition", "attribute": identifier,
                               "message": "Specify the condition or scope of this choice.",
                               "question_ids": [identifier]})
        for rule in self.library.matching_rules(self._rule_decisions(), context=self.context):
            item = {"id": rule["id"], "kind": rule["kind"],
                    "message": rule["message"],
                    "question_ids": list(rule["question_ids"]),
                    "qualification": ("synthetic" if self.library.synthetic else
                                      "selected-sces" if self.knowledge_qualification == "selected-sces"
                                      else self.knowledge_qualification),
                    "claim": rule["qualification"]}
            if rule["kind"] == "require_answer" and all(
                    self._has_effective_answer(identifier)
                    for identifier in rule["question_ids"]):
                continue
            if rule["kind"] == "require_attestation":
                answer = self._attestation_answer(rule["id"])
                if answer == "confirm":
                    continue
                item["kind"] = ("declined-attestation" if answer == "cannot_confirm"
                                else "missing-attestation")
                issues.append(item)
                continue
            if rule["kind"] == "risk":
                risks.append(item)
            else:
                issues.append(item)
        for rule in self.library.unresolved_rules(self._rule_decisions(), context=self.context):
            issues.append({"id": f"unresolved-rule-context:{rule['id']}",
                           "kind": "unresolved-rule-context",
                           "message": (f"Selected composition rule {rule['id']} needs context for "
                                       + ", ".join(rule["missing_context"]) + "."),
                           "missing_context": rule["missing_context"],
                           "question_ids": rule["question_ids"],
                           "claim": rule["qualification"]})
        for category, identifier, message in (
                ("warranty", "omitted-warranty",
                 "You asked to omit a contractual warranty disclaimer. Review the exposure you intend for contributors and recipients; legal effect depends on applicable law."),
                ("liability", "omitted-liability",
                 "You asked to omit a contractual liability limit. Review the exposure you intend for contributors and recipients; legal effect depends on applicable law.")):
            if self.category_answers.get(category) == "explicit_absence" or any(
                    self.by_id[key].category == category and value == "explicit_absence"
                    for key, value in decisions.items()):
                risks.append({"id": identifier, "kind": "risk", "message": message,
                              "qualification": "procedural-uncertainty"})
        termination_message = None
        if self.category_answers.get("termination") == "explicit_absence":
            termination_message = ("You asked to omit a contractual termination or "
                                   "reinstatement procedure. Review how rights should end or be restored.")
        elif decisions.get("termination_for_breach") == "explicit_absence":
            termination_message = ("You asked to omit a termination-for-breach procedure. "
                                   "Review how rights should end after a violation.")
        elif decisions.get("reinstatement_after_cure") == "explicit_absence":
            termination_message = ("You chose to omit reinstatement after a recipient cures "
                                   "a violation. Review whether your requested termination "
                                   "provision can be constructed and how rights should be restored.")
        if termination_message:
            risks.append({"id": "omitted-termination", "kind": "risk",
                          "message": termination_message,
                          "qualification": "procedural-uncertainty"})
        conditional_reviews = {
            "commercial_use": "Specify who qualifies for commercial use, how recipients can check eligibility, and what happens if they stop qualifying.",
            "patent_grant": "Identify whose patent claims are covered, which uses qualify, and when recipients could lose permission.",
            "trademark_use": "Name the marks, who can authorize their use, and which uses need separate permission.",
            "reciprocity_file": "Identify which changed files must keep these terms and check for conflicting obligations on those files.",
            "reciprocity_work": "Define the boundary of the combined work and check whether other components can be distributed on the requested terms.",
            "ai_training": "Clarify whether the condition covers code, data, or both and how recipients can tell which training activities qualify.",
            "termination_for_breach": "Describe the breach, how recipients receive notice, when rights end, and whether a correction can preserve them.",
        }
        for identifier, record in self._active_records().items():
            if record["decision"] == "conditional" and identifier in conditional_reviews:
                risks.append({"id": f"conditional-scope-{identifier}", "kind": "risk",
                              "message": conditional_reviews[identifier],
                              "qualification": "procedural-uncertainty"})
            if "patent" in identifier and record["decision"] == "permit":
                risks.append({"id": f"patent-grant-{identifier}", "kind": "risk",
                              "message": "You selected a patent grant. Review its intended scope and recipients.",
                              "qualification": "procedural-uncertainty"})
            if "trademark" in identifier and record["decision"] == "permit":
                risks.append({"id": f"trademark-grant-{identifier}", "kind": "risk",
                              "message": "You selected trademark permission. Review the exact uses you intend to allow.",
                              "qualification": "procedural-uncertainty"})
            if identifier == "governing_law" and record["decision"] == "require":
                risks.append({
                    "id": "governing-law-scope", "kind": "risk",
                    "qualification": "procedural-uncertainty",
                    "message": ("Review the chosen jurisdiction with a legal professional. "
                                "Check how its rules could affect the offeror and recipients "
                                "in other locations, especially warranty and liability terms.")})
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
        # Missing metadata cannot establish absence. Report catalog gaps
        # immediately, once per decision. Composition still checks joint
        # compatibility and rechecks reuse at the time of rendering.
        omitted = {definition.id: (
            f"category:{definition.category}"
            if self.category_answers.get(definition.category) == "explicit_absence"
            else definition.id)
            for definition in self.definitions
            if decisions.get(definition.id) == "explicit_absence"
            or self.category_answers.get(definition.category) == "explicit_absence"}
        if omitted:
            recorded = {attribute for attribute, state in self.library.available_expressions(self.context)
                        if state == "explicit_absence"}
            missing = omitted.keys() - recorded
            for target in sorted({omitted[key] for key in missing}):
                label = target.removeprefix("category:").replace("_", " ")
                if target.startswith("category:"):
                    attributes = sorted(key for key in missing if omitted[key] == target)
                    if attributes != [label]:
                        label += " (" + ", ".join(attributes) + ")"
                risks.append({
                    "id": "unverified-omission-" + target.replace(":", "-"),
                    "kind": "risk", "qualification": "procedural-uncertainty",
                    "message": ("No currently reusable wording in this scope supports "
                                f"the requested omission of {label}. "
                                "You can keep this specification, but a draft cannot be issued "
                                "with that choice. No preference leaves the question open."),
                })
        # Notifications depend on the final decisions, not the path through
        # the interactive questionnaire. This also stabilizes review.json.
        risks.sort(key=lambda item: item["id"])
        return {"issues": issues, "risks": risks,
                "unanswered_categories": [category for category in self._spec_categories
                                          if category not in self.category_answers]}

    def _summary(self, specification):
        lines = ["Custom license draft — plain-language decision summary",
                 "This summary describes your choices, not a legal interpretation.", ""]
        for row in specification["decisions"]:
            definition = self.by_id[row["attribute"]]
            label = self._option_labels(definition)[row["decision"]]
            consequence = self._consequences(definition).get(row["decision"])
            lines.append(f"{_summary_inline(definition.question)} {_summary_inline(label)}.")
            if consequence:
                lines.append(f"  Drafting note: {_summary_inline(consequence)}")
            for key, value in row["parameters"].items():
                lines.append(f"  {_summary_inline(key.replace('_', ' ').title())}: "
                             f"{_summary_inline(value)}")
        for category in self._spec_categories:
            if self.category_answers.get(category) == "explicit_absence":
                lines.append(f"No provision requested for {_summary_inline(category.replace('_', ' '))}.")
        if specification.get("attestations"):
            messages = {rule["id"]: rule["message"] for rule in self.library.rules
                        if rule["kind"] == "require_attestation"}
            lines.extend(["", "Your answers to the draft confirmations",
                          "These answers have not been independently verified."])
            for row in specification["attestations"]:
                lines.append(_summary_inline(messages[row["rule_id"]]))
                lines.append("  Confirmed." if row["answer"] == "confirm" else "  Unable to confirm.")
        return "\n".join(lines).rstrip() + "\n"

    def package(self):
        """Preview all package content without writing files."""
        with self.library.composition_guard():
            return self._package_locked()

    def _package_locked(self):
        self._require_selected_library()
        spec = self.specification()
        analysis = self.analyze()
        decisions = {row["attribute"]: row["decision"] for row in spec["decisions"]}
        composition = self._compose(decisions)
        if (self.knowledge_qualification != "selected-sces"
                and not self.library.synthetic and composition["text"] is not None):
            composition["unsupported"].append({
                "reason": "Production license text requires pinned-policy-selected knowledge."})
            composition["text"] = None
            composition["clauses"] = []
        unanswered = [definition.id for definition in self.definitions
                      if self.category_answers.get(definition.category) == "specify"
                      and definition.applies(self._effective_decisions(), self.by_id)
                      and definition.id not in self._active_records()]
        incomplete = bool(analysis["unanswered_categories"] or unanswered or any(
            issue["kind"] not in {"unresolved-rule-context", "declined-attestation"}
            for issue in analysis["issues"]))
        declined_attestation = any(issue["kind"] == "declined-attestation"
                                   for issue in analysis["issues"])
        unsupported = bool(composition["unsupported"] or composition["conflicts"])
        status = ("incomplete" if incomplete else
                  "unsupported" if unsupported or declined_attestation else "ready")
        if self.library.synthetic and status == "ready":
            status = "synthetic-test-only"
        summary = self._summary(spec)
        effects = self.library.permission_disclosures(
            (row["id"] for row in composition["clauses"]), spec)
        summary += self.library.permission_summary(effects)
        license_text = composition["text"] if status in {"ready", "synthetic-test-only"} else None
        rendered_sha256 = (sha256(license_text.encode("utf-8")).hexdigest()
                           if license_text is not None else None)
        applied = self._applied_variables(composition)
        equivalents = sorted((_plain(row) for row, differences in
                              self._alternative_checks(spec, rendered_sha256, applied)
                              if not differences),
                             key=lambda row: (row["identifier"], row["entity_id"]))
        provenance = {
            "schema_version": "1.0.0", "knowledge_revision": self.knowledge_revision,
            "clause_library_version": self.library.version,
            **({"catalog_revision": self.library.knowledge_revision}
               if self.library.knowledge_revision != self.knowledge_revision else {}),
            "qualification": self.knowledge_qualification,
            "question_vocabulary_qualification": self.question_vocabulary_qualification,
            "clauses": [{key: value for key, value in clause.items() if key != "text"}
                        for clause in composition["clauses"]],
            "applied_variables": applied,
            "composition_rules": [
                {"id": rule["id"], "version": rule["version"],
                 "rule_sha256": rule["rule_sha256"],
                 "qualification": rule["qualification"]}
                for rule in (self.library.matching_rules(
                    self._rule_decisions(), context=self.context)
                    + self.library.package_profile_rules(
                        [clause["id"] for clause in composition["clauses"]],
                        context=self.context)[0])],
            "license_sha256": rendered_sha256,
        }
        # The intent fingerprint stays independent of template substitutions.
        # Bind the delivered specification to the actual rendering without
        # exporting unused values left behind by earlier answers.
        if license_text is not None:
            fields = {name: value for name, value in provenance["applied_variables"].items()
                      if name in self.variables}
            if fields:
                spec["rendered_fields"] = fields
                summary += "\nDetails used in this draft\n"
                for name, value in fields.items():
                    label = name.replace("_", " ").capitalize()
                    if name == "COVERED_ROWS":
                        summary += "Covered files relative to the release root\n"
                        summary += "".join(f"  - {_summary_inline(path)}\n"
                                           for path in value.split("\n"))
                    else:
                        summary += f"{label}: {_summary_inline(value)}\n"
            for item in spec.get("attestations", ()):
                item["basis_sha256"] = self.attestation_basis[item["rule_id"]]
        report = {
            "schema_version": "1.0.0", "status": status,
            "issues": analysis["issues"],
            "risks": [*analysis["risks"], *effects, *self.library.wording_risk_disclosures(
                clause["id"] for clause in composition["clauses"])],
            "unanswered_categories": analysis["unanswered_categories"],
            "unanswered_attributes": unanswered,
            "unsupported_provisions": composition["unsupported"],
            "clause_conflicts": composition["conflicts"],
            "compatibility": "Not assessed for this custom draft.",
            "enforceability": "Not assessed; jurisdiction-specific professional review may be needed.",
            "external_recognition": "No SPDX identifier, OSI approval, or other recognition is asserted.",
        }
        package = {"status": status, "LICENSE": license_text, "license.json": spec,
                   "summary.txt": summary, "provenance.json": provenance,
                   "review.json": report, "existing_alternatives": equivalents,
                   "existing_alternative": equivalents[0] if len(equivalents) == 1 else None}
        from .generated_schema import validate_generated_package
        from .records import SCHEMA_ROOT
        validate_generated_package(
            package, SCHEMA_ROOT, library=self.library, expected_composition=composition)
        self._require_selected_library()
        # The lock excludes concurrent withdrawal through the final output
        # check. If a deadline passed while rendering, recompute without it.
        if license_text is not None and not all(
                self.library._reuse_current(self.library.clauses[row["id"]])
                for row in composition["clauses"]):
            return self._package_locked()
        return package
