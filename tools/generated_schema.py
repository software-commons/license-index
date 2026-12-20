"""Offline validation of generated package members against the shipped schemas.

The three generated-license schemas use this bounded JSON Schema subset. Unknown
validation keywords fail closed so a future schema revision cannot silently
outgrow the portable validator.
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

from .records import DataError, unique_fields


_FILES = {
    "license.json": "generated-license-spec-v1.schema.json",
    "provenance.json": "generated-license-provenance-v1.schema.json",
    "review.json": "generated-license-review-v1.schema.json",
}
_KEYWORDS = {"$schema", "$id", "$defs", "$ref", "title", "description",
             "type", "required", "additionalProperties", "properties", "items",
             "enum", "const", "pattern", "minLength", "minItems",
             "minProperties", "minimum", "maximum", "anyOf", "oneOf",
             "allOf", "if", "then", "uniqueItems"}


def _fails(message):
    raise DataError(f"generated package schema: {message}")


def _same(left, right):
    return type(left) is type(right) and left == right


_JSON_TYPES = {"object": dict, "array": list, "string": str}


def _type_matches(value, kind):
    if kind in _JSON_TYPES:
        return isinstance(value, _JSON_TYPES[kind])
    if kind == "integer":
        return type(value) is int
    if kind == "number":
        return type(value) in (int, float)
    if kind == "boolean":
        return type(value) is bool
    return kind == "null" and value is None


def _check(schema, value, definitions, path):
    # String leaves dominate the offline evidence inventory. Only the
    # exact, unconstrained schema can finish here. All siblings still apply.
    if isinstance(value, str) and schema == {"type": "string"}:
        return
    if not isinstance(schema, dict) or not schema.keys() <= _KEYWORDS:
        _fails(f"unsupported schema keyword at {path}")
    if "$ref" in schema:
        ref = schema["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/$defs/"):
            _fails(f"nonlocal schema reference at {path}")
        key = ref[len("#/$defs/"):]
        if key not in definitions:
            _fails(f"missing local definition at {path}")
        _check(definitions[key], value, definitions, path)
        if len(schema) == 1:
            return
    for condition in schema.get("allOf", ()):
        _check(condition, value, definitions, path)
    if "if" in schema:
        try:
            _check(schema["if"], value, definitions, path)
        except DataError:
            pass
        else:
            if "then" in schema:
                _check(schema["then"], value, definitions, path)
    if "type" in schema:
        kind = schema["type"]
        if kind not in {"object", "array", "string", "integer", "number", "boolean", "null"}:
            _fails(f"unsupported schema type at {path}")
        if not _type_matches(value, kind):
            _fails(f"{path} must be {kind}")
    if "const" in schema and not _same(value, schema["const"]):
        _fails(f"{path} differs from required constant")
    if "enum" in schema and not any(_same(value, item) for item in schema["enum"]):
        _fails(f"{path} has an unsupported value")
    for keyword, expected in (("anyOf", False), ("oneOf", True)):
        if keyword in schema:
            choices = schema[keyword]
            if not isinstance(choices, list) or not choices:
                _fails(f"invalid {keyword} at {path}")
            matches = 0
            for choice in choices:
                try:
                    _check(choice, value, definitions, path)
                    matches += 1
                except DataError:
                    pass
            if (matches != 1 if expected else matches == 0):
                _fails(f"{path} fails {keyword}")
    if isinstance(value, dict):
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            _fails(f"{path} has too few properties")
        for key in schema.get("required", ()):
            if key not in value:
                _fails(f"{path} lacks {key}")
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        if not properties and extra is True:
            return
        for key, item in value.items():
            if key in properties:
                _check(properties[key], item, definitions, f"{path}.{key}")
            elif extra is False:
                _fails(f"{path} has unsupported property {key}")
            elif isinstance(extra, dict):
                _check(extra, item, definitions, f"{path}.{key}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            _fails(f"{path} has too few items")
        if schema.get("uniqueItems") and any(
                _same(left, right) for index, left in enumerate(value)
                for right in value[index + 1:]):
            _fails(f"{path} has duplicate items")
        if "items" in schema:
            for index, item in enumerate(value):
                _check(schema["items"], item, definitions, f"{path}[{index}]")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            _fails(f"{path} is too short")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            _fails(f"{path} fails its pattern")
    if type(value) in (int, float) and "minimum" in schema and value < schema["minimum"]:
        _fails(f"{path} is below its minimum")
    if type(value) in (int, float) and "maximum" in schema and value > schema["maximum"]:
        _fails(f"{path} exceeds its maximum")


def validate_package_consistency(package, *, library=None):
    """Enforce relationships that individual JSON member schemas cannot check."""
    spec = package["license.json"]
    provenance = package["provenance.json"]
    review = package["review.json"]
    status = review["status"]
    if package.get("status") != status:
        _fails("package and review status disagree")
    if spec["knowledge_revision"] != provenance["knowledge_revision"]:
        _fails("specification and provenance name different knowledge revisions")
    if spec["unanswered_categories"] != review["unanswered_categories"]:
        _fails("unanswered categories differ from the review")
    categories = {row["category"]: row["decision"] for row in spec["category_decisions"]}
    if (len(categories) != len(spec["category_decisions"])
            or set(categories).intersection(spec["unanswered_categories"])):
        _fails("a category has multiple answer states")
    decisions = {row["attribute"]: row for row in spec["decisions"]}
    if len(decisions) != len(spec["decisions"]):
        _fails("duplicate attribute decision")
    skipped = set(spec.get("no_preference_attributes", ()))
    if skipped.intersection(decisions):
        _fails("a skipped attribute also has an operative decision")
    if (skipped | decisions.keys()).intersection(review["unanswered_attributes"]):
        _fails("an answered attribute is still open in the review")
    if any(categories.get(row["category"]) != "specify" for row in decisions.values()):
        _fails("operative decision outside a specified category")

    links = spec["relationships"]
    for name, state in (("grants", "permit"), ("restrictions", "prohibit"),
                        ("requirements", "require"), ("conditional_terms", "conditional"),
                        ("explicit_omissions", "explicit_absence")):
        expected = [key for key, row in decisions.items() if row["decision"] == state]
        if links[name] != expected:
            _fails(f"{name} differ from operative decisions")
    for name, category in (("exceptions", "exceptions"), ("remedies", "termination")):
        expected = [key for key, row in decisions.items()
                    if row["category"] == category and row["decision"] != "explicit_absence"]
        if links[name] != expected:
            _fails(f"{name} differ from operative decisions")
    exception = decisions.get("special_exception", {})
    ref = exception.get("parameters", {}).get("affected_restriction")
    targets = {}
    if exception.get("decision") == "permit" and isinstance(ref, str) and ref.startswith("attribute:"):
        key = ref.removeprefix("attribute:")
        if decisions.get(key, {}).get("decision") in {"prohibit", "conditional", "require"}:
            targets["special_exception"] = key
    if links.get("exception_targets", {}) != targets:
        _fails("exception target differs from the declared restriction")
    definitions = [{"term": f"{key}.{name}", "used_by": key, "value": value}
                   for key, row in decisions.items() for name, value in sorted(row["parameters"].items())]
    conditions = [{"term": key, "parameters": row["parameters"]} for key, row in decisions.items()
                  if row["decision"] == "conditional"]
    for name, expected in (("definitions", definitions), ("conditions", conditions)):
        # JSON booleans and numbers must not compare equal through Python coercion.
        if json.dumps(links[name], sort_keys=True) != json.dumps(expected, sort_keys=True):
            _fails(f"{name} differ from the declared parameters")

    applied = provenance["applied_variables"]
    for definition in definitions:
        variable = definition["term"].replace(".", "_").upper()
        if variable in applied and applied[variable] != str(definition["value"]):
            _fails("applied clause variable differs from decision parameter")

    complete = status in {"ready", "synthetic-test-only"}
    if complete:
        if (not isinstance(package.get("LICENSE"), str) or not package["LICENSE"].strip()
                or not provenance["clauses"] or not isinstance(package.get("summary.txt"), str)
                or not package["summary.txt"].strip()):
            _fails("completed package lacks draft text, clauses or summary")
        if any(review[name] for name in ("issues", "unanswered_categories", "unanswered_attributes",
                                         "unsupported_provisions", "clause_conflicts")):
            _fails("completed package still has outstanding review items")
        if any(item["answer"] != "confirm" or not item.get("basis_sha256")
               for item in spec.get("attestations", ())):
            _fails("completed package lacks a confirmed attestation basis")
        if status == "ready" and provenance["qualification"] != "selected-sces":
            _fails("ready package requires selected knowledge")
        if library is not None and library.synthetic != (status == "synthetic-test-only"):
            _fails("package status differs from library qualification")
    elif package["LICENSE"] is not None:
        _fails("incomplete or unsupported package exposes license text")


def validate_generated_package(package, root: Path, *, library=None,
                               expected_composition=None):
    """Validate the exact populated JSON members before serializing a ZIP."""
    for member, filename in _FILES.items():
        path = Path(root) / "schemas" / "domain" / filename
        try:
            schema = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
        except (OSError, ValueError, UnicodeError) as error:
            raise DataError(f"generated package schema unavailable: {filename}") from error
        _check(schema, package[member], schema.get("$defs", {}), member)
    spec = package["license.json"]
    provenance = package["provenance.json"]
    text = package["LICENSE"]
    if provenance["license_sha256"] != (sha256(text.encode("utf-8")).hexdigest()
                                        if text is not None else None):
        _fails("license digest differs from package text")
    if "rendered_fields" in spec or expected_composition is not None:
        parameters = {f"{row['attribute']}_{key}".upper()
                      for row in spec["decisions"] for key in row["parameters"]}
        fields = {key: value for key, value in provenance["applied_variables"].items()
                  if key not in parameters and text is not None}
        if spec.get("rendered_fields") != (fields or None):
            _fails("rendered fields differ from applied clause variables")
    if expected_composition is not None:
        expected_rows = [{key: value for key, value in row.items() if key != "text"}
                         for row in expected_composition["clauses"]]
        expected_text = (expected_composition["text"]
                         if package["status"] in {"ready", "synthetic-test-only"} else None)
        if (package["provenance.json"]["clauses"] != expected_rows
                or package["LICENSE"] != expected_text):
            _fails("package text or provenance differs from trusted composition")
    validate_package_consistency(package, library=library)
    if library is not None:
        rows = (expected_composition["clauses"] if expected_composition is not None
                else package["provenance.json"]["clauses"])
        clause_ids = [row["id"] for row in rows]
        effects = library.permission_disclosures(clause_ids, spec)
        observed = [row for row in package["review.json"]["risks"]
                    if row.get("id", "").startswith("grant-effect:")]
        if observed != effects or library.permission_summary(effects) not in package["summary.txt"]:
            _fails("inherent permission notices differ from the exact composition")
        expected = library.wording_risk_disclosures(clause_ids)
        actual = [row for row in package["review.json"]["risks"]
                  if row.get("id", "").startswith("wording-risk:")]
        if actual != expected:
            _fails("review.json bounded wording-risk disclosures differ from selected clauses")


def validate_licensing_snapshot(snapshot, root: Path):
    """Check offline observations against the shipped snapshot contract."""
    path = Path(root) / "schemas/domain/licensing-snapshot-v1.schema.json"
    try:
        schema = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    except (OSError, ValueError, UnicodeError) as error:
        raise DataError("licensing snapshot schema unavailable") from error
    _check(schema, snapshot, schema.get("$defs", {}), "licensing snapshot")
