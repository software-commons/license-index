"""Shared, evidence-aware attributes for license selection and construction.

The SCES payload is the authority for production facts. This module only projects
explicitly tagged, selected claims; it never infers normative meaning from prose.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from collections import Counter, deque
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import MappingProxyType

from .records import DataError, OPAQUE_ID, decode, encode, require, unique_fields


ATTRIBUTE_SCHEMA = "software-commons/license-attribute-v1"
ATTRIBUTE_BINDING_SCHEMA = "software-commons/attribute-binding-v1"
ATTRIBUTE_STATES = frozenset({
    "permit", "prohibit", "require", "conditional", "explicit_absence",
    "not_addressed", "unresolved", "inapplicable",
})
SUBSTANTIVE_STATES = ATTRIBUTE_STATES - {"not_addressed", "unresolved", "inapplicable"}
DECISION_STATES = SUBSTANTIVE_STATES | {"no_preference"}
_ID = re.compile(r"[a-z][a-z0-9_]*")
MAX_EXACT_NUMBER_DIGITS = 1024
MAX_ACTIVATION_DEPTH = 64


def exact_json_number(raw: str):
    """Preserve a catalog or answer JSON number, or reject lossy conversion."""
    exact = Decimal(raw)
    if not exact.is_finite():
        raise ValueError("non-finite numeric value")
    if exact != 0 and exact.adjusted() >= MAX_EXACT_NUMBER_DIGITS:
        raise ValueError("numeric value exceeds the supported decimal size")
    if exact == exact.to_integral_value():
        return int(exact)
    try:
        approximate = float(exact)
    except OverflowError as error:
        raise ValueError("numeric value cannot be represented exactly") from error
    if not math.isfinite(approximate) or Decimal(str(approximate)) != exact:
        raise ValueError("numeric value cannot be represented exactly")
    return approximate


_PREDICATE_STATES = {
    "permission": {"permit", "conditional"},
    "restriction": {"prohibit", "conditional"},
    "condition": {"require", "conditional"},
    "warranty-disclaimer": {"conditional", "require"},
    "liability-limitation": {"conditional", "require"},
    "notice-obligation": {"require", "conditional"},
    "source-disclosure": {"require", "conditional"},
    "reciprocity": {"require", "conditional"},
    "attribution": {"require", "conditional"},
    "patent-grant": {"permit", "conditional"},
    "explicit-absence": {"explicit_absence", "not_addressed", "inapplicable"},
    # A complete source may address part of a compound question while leaving
    # the practical answer open. A selected review can preserve that gap.
    # Textual non-addressing remains unknown to selection; the predicate
    # describes the bounded source assessment, not an express denial.
    # A bounded search found no rule for the precise object and act.
    # This cannot establish permission, a duty, or an explicit exemption.
    "textual-omission": {"not_addressed"},
    "partial-coverage": {"unresolved", "not_addressed"},
}


_NORMATIVE_MODALITIES_BY_STATE = {
    "permit": {"permitted"},
    "prohibit": {"prohibited"},
    "require": {"required"},
    "conditional": {"conditional"},
    # The pinned SCES contract requires normative modalities to differ from
    # descriptive. Selected explicit-absence findings are conditional and
    # retain their claim-local conditions when projected.
    "explicit_absence": {"conditional"},
    "not_addressed": {"conditional"},
    "inapplicable": {"conditional"},
    "unresolved": {"conditional"},
}


def _modality_supports_state(claim, state):
    """Keep SCES modality attached to the exact projected decision."""
    if claim.get("category") == "derived":
        return claim.get("modality") == "descriptive"
    return claim.get("modality") in _NORMATIVE_MODALITIES_BY_STATE.get(state, ())


def checked_inventory_keys(rows, *, claims):
    """Validate identities before any claim or entity rows are indexed."""
    def identity(row):
        require(isinstance(row, dict), "selected inventory row must be an object")
        item = row.get("claim", row) if claims else row
        require(isinstance(item, dict) and isinstance(item.get("id"), str),
                "selected inventory row lacks an identity")
        if claims:
            require(type(item.get("revision")) is int,
                    "selected claim lacks a revision")
            return item["id"], item["revision"]
        return item["id"]
    keys = [identity(row) for row in rows]
    require(len(set(keys)) == len(keys), "duplicate selected inventory identity")
    return keys


def selected_inventory_digest(rows, *, claims):
    """Bind a consumer's complete selected claim or entity rows, independent of order."""
    values = tuple(rows)
    keys = checked_inventory_keys(values, claims=claims)
    ordered = [row for _, row in sorted(zip(keys, values), key=lambda pair: pair[0])]
    # Preserve records.encode's exact array bytes without materializing a second
    # copy of the whole inventory as indented Unicode and then UTF-8.
    batch_size = 256
    if len(ordered) <= batch_size:
        return sha256(encode(ordered)).hexdigest()
    digest = sha256(b"[\n")
    for offset in range(0, len(ordered), batch_size):
        batch = encode(ordered[offset:offset + batch_size])
        require(batch.startswith(b"[\n") and batch.endswith(b"\n]\n"),
                "unexpected selected inventory encoding")
        if offset:
            digest.update(b",\n")
        digest.update(memoryview(batch)[2:-3])
    digest.update(b"\n]\n")
    return digest.hexdigest()


def _nonempty(value, label):
    require(isinstance(value, str) and bool(value.strip()), f"invalid {label}")
    return value


def _freeze(value):
    """Detach nested input collections so selected facts cannot change in place."""
    if type(value) in (str, int, bool, float) or value is None:
        return value
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _plain(value):
    """Return ordinary JSON-compatible copies at the public serialization edge."""
    if type(value) in (str, int, bool, float) or value is None:
        return value
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _question_direction(definition):
    if definition.direction is not None:
        return definition.direction
    options = set(definition.options)
    if "permit" in options and "require" not in options:
        return "grant"
    if "require" in options and "permit" not in options:
        return "duty"
    return None


# Application-controlled meanings used whenever question wording is unverified.
DEFAULT_DECISION_LABELS = {
    "permit": "Allow this",
    "prohibit": "Do not allow this",
    "restrict": "Restrict this",
    "require": "Make this required",
    "conditional": "Set conditions for this",
    "explicit_absence": "Leave this provision out",
    "no_preference": "No preference; skip",
}


@dataclass(frozen=True)
class AttributeDefinition:
    id: str
    category: str
    question: str
    complexity: int
    options: tuple[str, ...]
    activate_when: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    activate_any: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    option_labels: Mapping[str, str] = field(default_factory=dict)
    consequences: Mapping[str, str] = field(default_factory=dict)
    parameters: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    direction: str | None = None
    _compile_patterns: bool = field(default=True, repr=False, compare=False)

    def __post_init__(self):
        require(bool(_ID.fullmatch(self.id)), f"invalid attribute ID: {self.id!r}")
        _nonempty(self.category, "attribute category")
        _nonempty(self.question, "attribute question")
        require(type(self.complexity) is int and 1 <= self.complexity <= 10,
                f"invalid complexity for {self.id}")
        require(bool(self.options) and len(set(self.options)) == len(self.options)
                and set(self.options) <= DECISION_STATES and "no_preference" in self.options,
                f"invalid options for {self.id}")
        for label, activation in (("activate_when", self.activate_when),
                                  ("activate_any", self.activate_any)):
            require(all(_ID.fullmatch(key) and values and set(values) <= DECISION_STATES
                        for key, values in activation.items()),
                    f"invalid {label} rule for {self.id}")
        require(self.direction in {None, "grant", "duty"},
                f"invalid question direction for {self.id}")
        require(set(self.option_labels) <= set(self.options)
                and all(isinstance(value, str) and value.strip()
                        for value in self.option_labels.values()),
                f"invalid option labels for {self.id}")
        require(set(self.consequences) <= set(self.options)
                and all(isinstance(value, str) and value.strip()
                        for value in self.consequences.values()),
                f"invalid consequences for {self.id}")
        for name, rule in self.parameters.items():
            require(bool(_ID.fullmatch(name)) and isinstance(rule, dict)
                    and rule.keys() <= {"type", "required_when", "prompt", "min", "max", "pattern"}
                    and rule.get("type") in {"string", "number", "integer"}
                    and isinstance(rule.get("prompt"), str) and rule["prompt"].strip()
                    and isinstance(rule.get("required_when", []), (tuple, list))
                    and set(rule.get("required_when", ())) <= set(self.options),
                    f"invalid parameter rule for {self.id}.{name}")
            require(all(rule[key] is not None for key in ("min", "max", "pattern")
                        if key in rule),
                    f"null parameter bound or pattern for {self.id}.{name}")
            lower, upper = rule.get("min"), rule.get("max")
            if rule["type"] == "string":
                require(all(bound is None or (type(bound) is int and bound >= 0)
                            for bound in (lower, upper)),
                        f"string parameter bounds must be nonnegative lengths: {self.id}.{name}")
                pattern = rule.get("pattern")
                require(pattern is None or isinstance(pattern, str),
                        f"invalid string parameter pattern: {self.id}.{name}")
                if pattern is not None and self._compile_patterns:
                    try:
                        re.compile(pattern)
                    except (re.error, OverflowError, ValueError) as error:
                        raise DataError(f"invalid parameter regex for {self.id}.{name}: {error}") from error
            else:
                require("pattern" not in rule,
                        f"numeric parameter cannot have a regex: {self.id}.{name}")
                for bound in (lower, upper):
                    require(bound is None or (type(bound) is int if rule["type"] == "integer"
                                              else (type(bound) is int or
                                                    (type(bound) is float and math.isfinite(bound)))),
                            f"invalid numeric parameter bound: {self.id}.{name}")
            require(lower is None or upper is None or lower <= upper,
                    f"parameter min exceeds max: {self.id}.{name}")
        object.__setattr__(self, "options", tuple(self.options))
        for name in ("activate_when", "activate_any", "option_labels", "consequences", "parameters"):
            object.__setattr__(self, name, _freeze(getattr(self, name)))

    @classmethod
    def from_dict(cls, data: Mapping, *, compile_patterns: bool = True):
        require(isinstance(data, dict), "attribute definition must be an object")
        required = {"id", "category", "question", "complexity", "options"}
        optional = {"activate_when", "activate_any", "option_labels", "consequences", "parameters", "direction"}
        require(required <= data.keys() and data.keys() <= required | optional,
                "invalid attribute definition fields")
        activation = data.get("activate_when", {})
        alternatives = data.get("activate_any", {})
        require(isinstance(activation, dict), "activate_when must be an object")
        require(isinstance(alternatives, dict), "activate_any must be an object")
        require(isinstance(data["options"], list), "attribute options must be a list")
        require(isinstance(data.get("parameters", {}), dict),
                "attribute parameters must be an object")
        require(all(isinstance(values, (list, str))
                    for values in (*activation.values(), *alternatives.values())),
                "activation values must be states or state lists")
        return cls(
            id=data["id"], category=data["category"], question=data["question"],
            complexity=data["complexity"], options=tuple(data["options"]),
            activate_when={key: (values,) if isinstance(values, str) else tuple(values)
                           for key, values in activation.items()},
            activate_any={key: (values,) if isinstance(values, str) else tuple(values)
                          for key, values in alternatives.items()},
            option_labels=data.get("option_labels", {}),
            consequences=data.get("consequences", {}),
            parameters=data.get("parameters", {}), direction=data.get("direction"),
            _compile_patterns=compile_patterns,
        )

    def to_dict(self):
        return {
            "id": self.id, "category": self.category, "question": self.question,
            "complexity": self.complexity, "options": list(self.options),
            "activate_when": {key: list(values) for key, values in self.activate_when.items()},
            "activate_any": {key: list(values) for key, values in self.activate_any.items()},
            "option_labels": dict(self.option_labels),
            "consequences": dict(self.consequences),
            "parameters": _plain(self.parameters), "direction": self.direction,
        }

    def prerequisite_matches(self, key: str, state: str | None,
                             parents: Mapping[str, "AttributeDefinition"] | None = None,
                             *, states: tuple[str, ...] | None = None) -> bool:
        if states is None:
            states = self.activate_when.get(key, self.activate_any.get(key, ()))
        if state in states:
            return True
        if state != "conditional":
            return False
        # A catalog-only caller has no parent definition to inspect. Preserve
        # the v1.1 catalog's conditional activation for that public API, while
        # engine callers supply the parent map for direction-aware matching.
        if parents is None:
            return bool({"permit", "require"} & set(states))
        if key not in parents:
            return False
        direction = _question_direction(parents[key])
        return ((direction == "grant" and "permit" in states)
                or (direction == "duty" and "require" in states))

    def applies(self, answers: Mapping[str, str],
                parents: Mapping[str, "AttributeDefinition"] | None = None) -> bool:
        return (all(self.prerequisite_matches(key, answers.get(key), parents,
                                              states=states)
                    for key, states in self.activate_when.items())
                and (not self.activate_any or any(
                    self.prerequisite_matches(key, answers.get(key), parents,
                                              states=states)
                    for key, states in self.activate_any.items())))


def _licensing_json(source: Path | bytes):
    try:
        return json.loads(source if isinstance(source, bytes)
                          else Path(source).read_bytes(),
                          parse_float=exact_json_number,
                          object_pairs_hook=unique_fields)
    except (ValueError, UnicodeError, InvalidOperation, OverflowError) as error:
        raise DataError(f"invalid licensing catalog JSON: {error}") from error


def _check_activation_graph(definitions):
    """Check DAG and a supported path depth before recursive search code runs."""
    by_id = {item.id: item for item in definitions}
    require(len(by_id) == len(definitions), "duplicate licensing attribute ID")
    parents = {item.id: set(item.activate_when) | set(item.activate_any)
               for item in definitions}
    require(all(needed <= by_id.keys() and key not in needed
                for key, needed in parents.items()),
            "unknown or cyclic direct activation prerequisite")
    children = {key: [] for key in by_id}
    remaining = {key: len(needed) for key, needed in parents.items()}
    for child, needed in parents.items():
        for parent in needed:
            children[parent].append(child)
    depths = {key: 1 for key in by_id}
    ready = deque(sorted(key for key, count in remaining.items() if count == 0))
    visited = 0
    while ready:
        identifier = ready.popleft()
        visited += 1
        require(depths[identifier] <= MAX_ACTIVATION_DEPTH,
                f"licensing question activation exceeds supported depth {MAX_ACTIVATION_DEPTH}")
        for child in children[identifier]:
            depths[child] = max(depths[child], depths[identifier] + 1)
            remaining[child] -= 1
            if remaining[child] == 0:
                ready.append(child)
    require(visited == len(by_id), "cyclic licensing question activation")


def load_definitions(path: Path | bytes, *,
                     compile_patterns: bool = True) -> tuple[AttributeDefinition, ...]:
    data = _licensing_json(path)
    require(isinstance(data, dict) and data.get("version") in {"1.0.0", "1.1.0", "1.2.0"}
            and isinstance(data.get("attributes"), list),
            "unsupported licensing attribute definitions")
    require(data["version"] != "1.0.0"
            or all(not isinstance(row, dict) or not row.get("activate_any")
                   for row in data["attributes"]),
            "activate_any requires question framework 1.1.0")
    definitions = tuple(AttributeDefinition.from_dict(
        row, compile_patterns=compile_patterns) for row in data["attributes"])
    _check_activation_graph(definitions)
    by_id = {definition.id: definition for definition in definitions}
    for definition in definitions:
        for parent, states in (*definition.activate_when.items(),
                               *definition.activate_any.items()):
            options = set(by_id[parent].options)
            direction = _question_direction(by_id[parent])
            require(bool(options & set(states))
                    or ("conditional" in options and
                        ((direction == "grant" and "permit" in states)
                         or (direction == "duty" and "require" in states))),
                    f"unreachable licensing question activation: {definition.id} via {parent}")
    return definitions


def load_category_prompts(path: Path | bytes, *, compile_patterns: bool = True) -> dict[str, str]:
    """Read versioned category gates from the same question framework."""
    data = _licensing_json(path)
    prompts = data.get("categories", {})
    require(isinstance(prompts, dict) and prompts,
            "missing licensing category questions")
    definitions = load_definitions(path, compile_patterns=compile_patterns)
    categories = {definition.category for definition in definitions}
    require(set(prompts) == categories
            and all(isinstance(value, str) and value.strip() for value in prompts.values()),
            "category questions must cover every licensing category")
    return dict(prompts)


def load_attribute_bindings(path: Path | bytes, revision: str, *,
                            selected_claims=()) -> tuple[dict, ...]:
    """Load legacy bindings and any bindings carried by selected mapping claims."""
    declared = _declared_attribute_bindings(path, revision, selected_claims=selected_claims)
    return _selected_mapping_bindings(selected_claims, declared)


def _declared_attribute_bindings(path, revision, *, selected_claims):
    """Read only the manifest. The projector expands the selected mappings itself."""
    data = _licensing_json(path)
    require(isinstance(data, dict) and data.keys() == {
        "schema_version", "knowledge_revision", "bindings"
    } and data["schema_version"] == "1.0.0"
            and data["knowledge_revision"] == revision
            and isinstance(data["bindings"], list),
            "invalid or mismatched reviewed attribute binding manifest")
    # A frozen legacy header may contain mappings not chosen by this exact
    # active release. Keep them inert; explicit projector bindings still fail
    # closed when their mapping claim is unselected.
    selected_keys = {
        (claim.get("id"), claim.get("revision"))
        for item in selected_claims for claim in (item.get("claim", item),)
    }
    declared = []
    for binding in data["bindings"]:
        require(isinstance(binding, dict)
                and _exact_claim_ref(binding.get("claim"))
                and _exact_claim_ref(binding.get("mapping_claim")),
                "invalid legacy attribute binding references")
        ref = binding["mapping_claim"]
        if (ref["id"], ref["revision"]) in selected_keys:
            declared.append(binding)
    return tuple(declared)


def _exact_claim_ref(value):
    return (isinstance(value, dict)
            and value.keys() == {"kind", "id", "revision"}
            and value.get("kind") == "claim"
            and isinstance(value.get("id"), str) and bool(value["id"])
            and type(value.get("revision")) is int and value["revision"] >= 1)


def _selected_mapping_bindings(claims, declared, *, parsed=None):
    """Project every selected mapping claim, including ones absent from the old manifest.

    The mapping claim itself records the complete binding. The normal binding
    projector below still checks its selected source, subject, modality, scope,
    premise dependency, and exact structured value before admitting a fact.
    """
    bindings = list(declared)
    declared_refs = set()
    for binding in bindings:
        if isinstance(binding, dict) and isinstance(binding.get("mapping_claim"), dict):
            ref = binding["mapping_claim"]
            if isinstance(ref.get("id"), str) and type(ref.get("revision")) is int:
                declared_refs.add((ref["id"], ref["revision"]))
    seen = set()
    for item in claims:
        claim = item.get("claim", item)
        if claim.get("predicate") != "attribute-mapping":
            continue
        key = claim.get("id"), claim.get("revision")
        require(isinstance(key[0], str) and key[0]
                and type(key[1]) is int and key[1] > 0 and key not in seen,
                "invalid or duplicate selected attribute mapping identity")
        seen.add(key)
        try:
            value = decode(claim["value"].encode("utf-8"))
        except (KeyError, AttributeError, ValueError, UnicodeError) as error:
            raise DataError(f"invalid selected attribute mapping value: {key}") from error
        require(isinstance(value, dict) and value.keys() == {
                    "schema", "source_claim", "attribute_id", "state",
                    "conditions", "applicability"}
                and value["schema"] == ATTRIBUTE_BINDING_SCHEMA,
                f"unsupported selected attribute mapping value: {key}")
        require(_exact_claim_ref(value["source_claim"]),
                f"invalid selected attribute mapping source reference: {key}")
        if parsed is not None:
            parsed[key] = value
        if key not in declared_refs:
            bindings.append({
                "claim": value["source_claim"],
                "mapping_claim": {"kind": "claim", "id": key[0], "revision": key[1]},
                "attribute_id": value["attribute_id"], "state": value["state"],
                "conditions": value["conditions"],
                "applicability": value["applicability"],
            })
    return tuple(bindings)


@dataclass(frozen=True)
class AttributeFact:
    state: str
    conditions: tuple[str, ...] = ()
    applicability: Mapping[str, str] = field(default_factory=dict)
    scope: Mapping[str, str] = field(default_factory=dict)
    claim: Mapping[str, object] | None = None
    statement: str = ""
    limitations: tuple[str, ...] = ()
    sources: tuple[Mapping[str, object], ...] = ()
    qualification: str = "synthetic"
    projection: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self):
        require(self.state in ATTRIBUTE_STATES, f"invalid attribute fact state: {self.state}")
        require(all(isinstance(value, str) and value.strip() for value in self.conditions),
                "invalid fact conditions")
        require(all(isinstance(key, str) and isinstance(value, str)
                    for key, value in self.applicability.items()), "invalid applicability")
        require(self.qualification in {"selected-sces", "archive-observation", "synthetic"},
                "invalid attribute qualification")
        if self.qualification in {"selected-sces", "archive-observation"}:
            require(self.claim is not None and self.statement,
                    "selected fact requires its exact claim and statement")
            require(isinstance(self.claim, dict) and self.claim.get("kind") == "claim"
                    and isinstance(self.claim.get("id"), str)
                    and type(self.claim.get("revision")) is int
                    and self.claim["revision"] > 0,
                    "invalid selected claim reference")
            require(self.projection.get("kind") in {"direct-tagged-claim", "reviewed-binding"}
                    and self.projection.get("source_predicate") in _PREDICATE_STATES,
                    "selected fact requires an identified source term direction")
            require(all(isinstance(edge, Mapping)
                        and isinstance(edge.get("owner_claim"), Mapping)
                        and edge["owner_claim"].get("kind") == "claim"
                        and isinstance(edge.get("relation"), str) and edge["relation"]
                        and isinstance(edge.get("basis"), Mapping)
                        for edge in self.sources),
                    "selected fact sources require owning claims and dependency roles")
            if self.projection["kind"] == "reviewed-binding":
                mapping = self.projection.get("mapping_claim", {})
                require(isinstance(mapping, dict)
                        and mapping.get("kind") == "claim"
                        and isinstance(mapping.get("id"), str) and mapping["id"]
                        and type(mapping.get("revision")) is int
                        and mapping["revision"] > 0,
                        "reviewed binding lost its selected mapping claim")
        for name in ("conditions", "applicability", "scope", "claim", "limitations",
                     "sources", "projection"):
            object.__setattr__(self, name, _freeze(getattr(self, name)))

    def to_dict(self):
        return {
            "state": self.state, "conditions": list(self.conditions),
            "applicability": dict(self.applicability), "scope": dict(self.scope),
            "claim": _plain(self.claim) if self.claim else None,
            "statement": self.statement, "limitations": list(self.limitations),
            "sources": _plain(self.sources),
            "qualification": self.qualification,
            "projection": _plain(self.projection),
        }


def choice_notices(entities, claims):
    """Project documentary invitations separately from all decision facts."""
    active = {"e-" + row["id"]: row for row in entities
              if row.get("kind") == "license" and row.get("state") == "active"}
    notes = {}
    for item in claims:
        claim = item.get("claim", item)
        if (claim.get("predicate") != "application-procedure"
                or claim.get("value") != "recipient-choice-of-other-license"
                or claim.get("subject") not in active):
            continue
        entity = active[claim["subject"]]
        identity = entity.get("identity_scope", {})
        scope = claim.get("scope", {})
        digest = scope.get("source-revision", "")
        if (not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                or identity.get("revision") not in (digest, digest[7:])
                or identity.get("source-revision", digest) != digest
                or any(scope.get(key) != digest for key in ("revision", "provenance"))
                or any(not identity.get(key) or identity[key] != scope.get(key)
                       for key in ("edition", "authority"))):
            continue
        ref = {key: claim[key] for key in ("kind", "id", "revision")}
        edges = item.get("dependencies", ())
        require(claim.get("category") == "documented" and claim.get("modality") == "descriptive"
                and claim.get("polarity") == "affirmative"
                and scope.get("activity") == "select-license-for-application"
                and claim.get("statement") and claim.get("limitations")
                and len(edges) == 1 and edges[0].get("claim") == ref
                and edges[0].get("relation") == "support"
                and edges[0].get("basis", {}).get("kind") == "source"
                and edges[0].get("citation", {}).get("modality") == "descriptive"
                and edges[0]["citation"].get("locator"),
                "invalid documentary choice notice or source")
        require(entity["id"] not in notes, "ambiguous documentary choice notice")
        notes[entity["id"]] = dict(claim=ref, source=edges[0]["basis"],
                                   locator=edges[0]["citation"]["locator"],
                                   statement=claim["statement"], conditions=claim["conditions"],
                                   limitations=claim["limitations"], scope=scope)
    return notes


_VERSION_ELECTIONS = {
    "version-election", "elect-agplv3-or-a-later-fsf-published-agpl-version",
    "stated-later-edition-election", "choose-gplv2-or-fsf-published-later-version",
    "stated-later-library-edition-election", "software-later-revision-election",
    "unnumbered-version-choice", "proxy-version-acceptance",
}

# Contextual clauses have no catalog state. Only project exact predicate and
# modality combinations, without giving the clause a vote in selection.
_CONTEXT_TERMS = {
    "network-interaction-without-copy-transfer-falls-outside-conveying-definition":
        ("explicit-absence", "conditional"),
    "offer-modified-version-corresponding-source-to-interacting-remote-users":
        ("source-disclosure", "required"),
    "include-corresponding-source-of-gplv3-work-incorporated-through-section-13":
        ("source-disclosure", "required"),
    "gplv3-retained-on-gpl-part-and-agpl-network-rules-apply-to-combination":
        ("condition", "conditional"),
    "modified-source-date-notice": ("notice-obligation", "required"),
    "distribute-covered-source-under-mpl-inform-recipients-and-preserve-source-rights":
        ("reciprocity", "required"),
    "make-covered-source-available-and-inform-executable-recipients-under-section-3-2-a":
        ("source-disclosure", "required"),
    "choose-larger-work-terms-while-complying-with-mpl-for-covered-software":
        ("permission", "conditional"),
    "additional-secondary-license-distribution-for-eligible-covered-software-in-a-larger-work":
        ("permission", "conditional"),
    "preserve-substance-of-covered-source-license-notices-subject-to-factual-correction":
        ("restriction", "prohibited"),
    "organizational-scope": ("condition", "conditional"),
    "copyright-duration": ("permission", "conditional"),
    "patent-litigation-termination": ("condition", "conditional"),
    "derivative-boundary": ("condition", "conditional"),
    "contribution-terms": ("condition", "conditional"),
    "noncompliance-reinstatement": ("condition", "conditional"),
    "notice-additions": ("permission", "conditional"),
    "voluntary-support": ("permission", "conditional"),
    "default-warranty": ("warranty-disclaimer", "conditional"),
    "damages-coverage": ("liability-limitation", "conditional"),
    "patent-acts": ("patent-grant", "conditional"),
    "notice-content": ("notice-obligation", "conditional"),
    "contributor-identity": ("condition", "conditional"),
    "designated-place-source-access": ("condition", "conditional"),
    "source-contents": ("condition", "conditional"),
    "physical-object-code-source-option": ("source-disclosure", "required"),
    "written-source-offer": ("condition", "conditional"),
    "forward-source-offer": ("condition", "conditional"),
    "source-format": ("condition", "conditional"),
    "installation-information": ("condition", "conditional"),
    "acceptance-and-sublicensing": ("condition", "conditional"),
    "copy-fees-and-recipients": ("condition", "conditional"),
    "modified-interface-notices": ("condition", "conditional"),
    "running-and-contractors": ("condition", "conditional"),
    "verbatim-copy-notices": ("condition", "conditional"),
    "whole-work-and-aggregation": ("condition", "conditional"),
    "patent-arrangement-scope": ("condition", "conditional"),
    "brand-rights": ("condition", "conditional"),
    "support-responsibility": ("condition", "conditional"),
    "secondary-and-later-versions": ("condition", "conditional"),
    "legal-impediments": ("condition", "conditional"),
    "litigation-forum": ("condition", "conditional"),
    "license-document": ("condition", "conditional"),
    "reuse-and-sale": ("condition", "conditional"),
    "promotional-names": ("condition", "conditional"),
    "supplementary-terms": ("condition", "conditional"),
    "library-version-choice": ("condition", "conditional"),
    "combined-work-terms": ("condition", "conditional"),
    "library-relinking": ("condition", "conditional"),
    "library-header-material": ("condition", "conditional"),
    "library-input-dependency": ("condition", "conditional"),
    "side-by-side-libraries": ("condition", "conditional"),
    "geographical-distribution-limit": ("permission", "conditional"),
    "incorporation-permission-request": ("condition", "conditional"),
    "discriminatory-patent-arrangement": ("restriction", "prohibited"),
    "incidental-peer-receipt": ("permission", "conditional"),
    "knowing-patent-reliance": ("condition", "conditional"),
    "peer-source-directions": ("condition", "conditional"),
    "selective-patent-extension": ("condition", "conditional"),
    "technological-measures": ("condition", "conditional"),
}


@dataclass(frozen=True)
class LicenseCandidate:
    id: str
    name: str
    edition: str
    identifiers: tuple[str, ...]
    facts: Mapping[str, tuple[AttributeFact, ...]]
    state: str = "active"
    kind: str = "license"
    choice_notice: Mapping | None = None
    # Rebuilt only from the separate claims and entities during full replay.
    # A serialized v1 snapshot cannot supply or authorize a version election.
    version_elections: tuple[Mapping, ...] = field(default=(), repr=False, compare=False)
    context_terms: tuple[Mapping, ...] = field(default=(), repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "identifiers", tuple(self.identifiers))
        object.__setattr__(self, "facts", _freeze(self.facts))
        object.__setattr__(self, "choice_notice", _freeze(self.choice_notice))
        object.__setattr__(self, "version_elections", _freeze(self.version_elections))
        object.__setattr__(self, "context_terms", _freeze(self.context_terms))

    def inspection_fields(self):
        return {k: _plain(items) for k, items in (
            ("version_elections", self.version_elections), ("context_terms", self.context_terms)
        ) if items}

    def documentary_fields(self):
        return {"choice_notice": _plain(self.choice_notice)} if self.choice_notice else {}

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "edition": self.edition,
            "identifiers": list(self.identifiers), "state": self.state,
            "kind": self.kind,
            **self.documentary_fields(),
            "facts": {key: [fact.to_dict() for fact in values]
                      for key, values in sorted(self.facts.items())},
        }


@dataclass(frozen=True)
class KnowledgeSnapshot:
    revision: str
    definitions: tuple[AttributeDefinition, ...]
    candidates: tuple[LicenseCandidate, ...]
    qualification: str
    source_commit: str | None = None
    question_vocabulary_qualification: str | None = None
    _catalog_revision: str | None = field(default=None, init=False, repr=False, compare=False)
    _validated_export: bool = field(default=False, init=False, repr=False, compare=False)
    _validated_claims_digest: str | None = field(default=None, init=False, repr=False, compare=False)
    _validated_entities_digest: str | None = field(default=None, init=False, repr=False, compare=False)
    _selected_deadline: datetime | None = field(default=None, init=False, repr=False, compare=False)

    def profile_coverage(self):
        """Count each active license and attribute once, regardless of overlapping evidence."""
        self.require_current_selection()
        states = Counter()
        topics = {d.id: Counter() for d in self.definitions}
        licenses = complete = findings = 0
        breadth = Counter()
        edition_gaps = Counter()
        for candidate in self.candidates:
            if candidate.kind != "license" or candidate.state != "active":
                continue
            licenses += 1
            present = substantive = 0
            gaps = set()
            for definition in self.definitions:
                facts = candidate.facts.get(definition.id, ())
                topic = topics[definition.id]
                if not facts:
                    topic["missing"] += 1
                    gaps.add("missing")
                    continue
                present += 1
                findings += len(facts)
                distinct = {fact.state for fact in facts}
                state = next(iter(distinct)) if len(distinct) == 1 else "mixed"
                states[state] += 1
                gaps.update(distinct - SUBSTANTIVE_STATES)
                if distinct & SUBSTANTIVE_STATES:
                    substantive += 1
                    topic["substantive"] += 1
                    if any(f.state in SUBSTANTIVE_STATES and (f.state == "conditional" or f.conditions)
                           for f in facts):
                        topic["with_conditions"] += 1
                    if distinct - SUBSTANTIVE_STATES:
                        topic["with_other_states"] += 1
                else:
                    topic[state + "_only" if state != "mixed" else "mixed_gaps"] += 1
            breadth[substantive] += 1
            edition_gaps.update(gaps)
            if present and present == len(self.definitions):
                complete += 1
        possible = licenses * len(self.definitions)
        return {
            "active_licenses": licenses, "attributes": len(self.definitions),
            "possible_cells": possible, "populated_cells": sum(states.values()),
            "missing_cells": possible - sum(states.values()), "findings": findings,
            "licenses_with_all_cells_present": complete,
            "licenses_by_substantive_topics": {str(n): breadth[n] for n in sorted(breadth)},
            "licenses_with_gaps": {key: edition_gaps[key] for key in (
                "unresolved", "not_addressed", "inapplicable", "missing")},
            "by_attribute": {
                key: {field: counts[field] for field in (
                    "substantive", "with_conditions", "with_other_states", "not_addressed_only",
                    "unresolved_only", "inapplicable_only", "mixed_gaps", "missing")}
                for key, counts in sorted(topics.items())},
            "cells_by_state": dict(sorted(states.items())),
            "scope": "Counts include unresolved findings and textual silence. Mixed means multiple states "
                     "within one cell. Presence alone does not establish legal effect or decision readiness.",
        }

    def _restrict_live_deadline(self, deadline):
        if self._selected_deadline is None or deadline < self._selected_deadline:
            object.__setattr__(self, "_selected_deadline", deadline)
        self.require_current_selection()

    def require_current_selection(self):
        """A pinned export can outlive the selected claims in an interactive session."""
        if self._selected_deadline is not None:
            require(datetime.now(timezone.utc) <= self._selected_deadline,
                    "Selected evidence has passed its revalidation deadline. "
                    "Reload a current, validated selection before continuing.")

    def __post_init__(self):
        object.__setattr__(self, "definitions", tuple(self.definitions))
        object.__setattr__(self, "candidates", tuple(self.candidates))
        require(self.qualification in {"selected-sces", "archive-observation", "synthetic"},
                "invalid knowledge qualification")
        if self.question_vocabulary_qualification is None:
            # Selected claims qualify their own contents, not the question catalog.
            label = "unverified" if self.qualification == "selected-sces" else self.qualification
            object.__setattr__(self, "question_vocabulary_qualification", label)
        require(self.question_vocabulary_qualification in {
            "selected-sces", "archive-observation", "synthetic", "unverified",
            "unqualified-working-tree", "frozen-source-unselected"
        }, "invalid question vocabulary qualification")
        _check_activation_graph(self.definitions)
        require(len({item.id for item in self.candidates}) == len(self.candidates),
                "duplicate candidate IDs")
        ids = {item.id for item in self.definitions}
        require(all(set(candidate.facts) <= ids for candidate in self.candidates),
                "candidate refers to undefined attribute")
        if self.qualification in {"selected-sces", "archive-observation"}:
            require(isinstance(self.source_commit, str)
                    and bool(re.fullmatch(r"[0-9a-f]{40}", self.source_commit)),
                    "selected knowledge requires a pinned source commit")
            require(all(bool(OPAQUE_ID.fullmatch(candidate.id))
                        and candidate.kind == "license" and candidate.state == "active"
                        and all(fact.qualification == self.qualification
                                for values in candidate.facts.values() for fact in values)
                        for candidate in self.candidates),
                    "invalid selected candidate or fact")

    @classmethod
    def from_dict(cls, data: Mapping, *, verified_manifest: bool = False,
                  allow_synthetic: bool = False):
        """Restore a serialized snapshot after checking its archive digest.

        A sibling manifest is not a trust anchor. Deserialized selected facts
        are always archive observations. Only the pinned-policy export path
        can produce a selected SCES snapshot.
        """
        base_fields = {"revision", "qualification", "source_commit", "definitions", "candidates"}
        require(isinstance(data, dict) and data.keys() in (
            base_fields, base_fields | {"question_vocabulary_qualification"}
        ), "invalid serialized knowledge snapshot")
        qualification = data["qualification"]
        require((qualification in {"selected-sces", "archive-observation"}
                 and verified_manifest)
                or (qualification == "synthetic" and allow_synthetic),
                "unverified or synthetic knowledge cannot be loaded as qualified")
        restored_qualification = ("synthetic" if qualification == "synthetic"
                                  else "archive-observation")
        require(isinstance(data["definitions"], list)
                and isinstance(data["candidates"], list),
                "invalid serialized knowledge collections")
        definitions = tuple(AttributeDefinition.from_dict(
            row, compile_patterns=(qualification == "synthetic"))
                            for row in data["definitions"])
        candidates = []
        for row in data["candidates"]:
            require(isinstance(row, dict) and row.keys() - {"choice_notice"} == {
                "id", "name", "edition", "identifiers", "state", "kind", "facts"
            } and isinstance(row["facts"], dict)
                    and ("choice_notice" not in row or isinstance(row["choice_notice"], dict))
                    and isinstance(row["identifiers"], list),
                    "invalid serialized candidate")
            facts = {}
            for attribute_id, values in row["facts"].items():
                require(isinstance(values, list), "invalid serialized attribute facts")
                facts[attribute_id] = tuple(
                    AttributeFact(
                        state=value["state"],
                        conditions=tuple(value["conditions"]),
                        applicability=value["applicability"], scope=value["scope"],
                        claim=value["claim"], statement=value["statement"],
                        limitations=tuple(value["limitations"]),
                        sources=tuple(value["sources"]),
                        qualification=restored_qualification,
                        projection=value.get("projection", {}),
                    ) for value in values
                )
            candidates.append(LicenseCandidate(
                id=row["id"], name=row["name"], edition=row["edition"],
                identifiers=tuple(row["identifiers"]), facts=facts,
                choice_notice=row.get("choice_notice"),
                state=row["state"], kind=row["kind"],
            ))
        vocabulary = data.get("question_vocabulary_qualification", "unverified")
        if vocabulary == "selected-sces":
            vocabulary = "archive-observation"
        elif vocabulary == "frozen-source-unselected":
            # A sibling manifest cannot verify the named source revision.
            vocabulary = "unverified"
        elif vocabulary == "synthetic" and not (qualification == "synthetic"
                                               and allow_synthetic):
            vocabulary = "unverified"
        return cls(data["revision"], definitions, tuple(candidates),
                   restored_qualification, data["source_commit"], vocabulary)

    @classmethod
    def from_fixture(cls, definitions: Sequence[AttributeDefinition], candidates: Sequence[Mapping],
                     *, revision: str = "synthetic-fixture"):
        """Explicitly synthetic knowledge for algorithm qualification only."""
        rows = []
        for row in candidates:
            facts = {}
            for attribute_id, values in row.get("facts", {}).items():
                if isinstance(values, (str, dict)):
                    values = [values]
                facts[attribute_id] = tuple(
                    AttributeFact(state=value) if isinstance(value, str)
                    else AttributeFact(
                        state=value["state"],
                        conditions=tuple(value.get("conditions", ())),
                        applicability=value.get("applicability", {}),
                        scope=value.get("scope", {}),
                        statement=value.get("statement", "Synthetic fixture"),
                        limitations=tuple(value.get("limitations", ())),
                        projection=value.get("projection", {}),
                    )
                    for value in values
                )
            rows.append(LicenseCandidate(
                id=row["id"], name=row["name"], edition=row.get("edition", ""),
                identifiers=tuple(row.get("identifiers", ())), facts=facts,
                state=row.get("state", "active"), kind=row.get("kind", "license"),
            ))
        return cls(revision, tuple(definitions), tuple(rows), "synthetic")

    @classmethod
    def from_qualified_export(cls, export: Mapping, definitions: Sequence[AttributeDefinition],
                              *, validated: bool = False, bindings: Sequence[Mapping] = (),
                              bindings_reviewed: bool = False):
        """Project caller-supplied rows only as unverified archive observations.

        The historical ``validated`` flag is not evidence of a pinned-policy
        execution and cannot confer selected SCES status.
        """
        return cls._project_export(export, definitions, bindings=bindings,
                                   bindings_reviewed=bindings_reviewed,
                                   qualification="archive-observation")

    @classmethod
    def from_fixture_export(cls, export: Mapping, definitions: Sequence[AttributeDefinition],
                            *, bindings: Sequence[Mapping] = (),
                            bindings_reviewed: bool = False):
        """Exercise projection semantics with explicitly synthetic rows."""
        return cls._project_export(export, definitions, bindings=bindings,
                                   bindings_reviewed=bindings_reviewed,
                                   qualification="synthetic")

    @classmethod
    def _from_pinned_export(cls, export: Mapping, definitions: Sequence[AttributeDefinition],
                            *, bindings: Sequence[Mapping] = (),
                            bindings_reviewed: bool = False,
                            catalog_revision: str | None = None,
                            question_vocabulary_qualification: str | None = None):
        """Internal projection after the caller has run pinned SCES validation."""
        snapshot = cls._project_export(
            export, definitions, bindings=bindings, bindings_reviewed=bindings_reviewed,
            qualification="selected-sces",
            question_vocabulary_qualification=question_vocabulary_qualification)
        object.__setattr__(snapshot, "_catalog_revision", catalog_revision)
        return snapshot

    @classmethod
    def _project_export(cls, export, definitions, *, bindings, bindings_reviewed,
                        qualification, question_vocabulary_qualification=None):
        require(not bindings or bindings_reviewed,
                "provisional claim-to-attribute bindings cannot enter qualified knowledge")
        report = export.get("release", {})
        require(report.get("repository") == "software-commons/license-index"
                and report.get("synthetic") is False
                and report.get("outcome") == "structure-and-recorded-review-qualified"
                and isinstance(export.get("entities"), list)
                and isinstance(export.get("claims"), list),
                "invalid qualified License Index export")
        by_id = {definition.id: definition for definition in definitions}
        entities = [entity for entity in export["entities"]
                    if entity.get("kind") == "license" and entity.get("state") == "active"]
        entity_by_id = {entity["id"]: entity for entity in entities}
        notices = choice_notices(entities, export["claims"])
        known_entity_ids = {entity["id"] for entity in export["entities"]}

        def check_subject_identity(subject, scope, label):
            entity = entity_by_id[subject[2:]]
            identity = entity.get("identity_scope", {})
            require(isinstance(identity, dict) and isinstance(scope, dict),
                    f"invalid canonical identity scope: {label}")
            # The selected subject ID is not, by itself, proof that an edition
            # claim describes the entity currently attached to that ID.
            if "index-lifecycle-decision" in scope:
                decision = scope["index-lifecycle-decision"]
                if not isinstance(decision, str) or not decision.strip():
                    return False
            for field in ("edition", "authority", "index-lifecycle-decision"):
                if field in scope and scope[field] != identity.get(field):
                    # Keep the canonical candidate, but do not project a
                    # selected term about another edition or authority.
                    return False
            # The selected finding must bind the canonical text revision.
            # A selected source may name a dated revision while its exact
            # provenance digest identifies the canonical representation.
            # Otherwise retain the license as unknown, without projecting
            # a conclusion from a potentially different document.
            canonical_revision = identity.get("revision")

            def digest_token(value):
                if not isinstance(value, str):
                    return None
                matched = re.fullmatch(r"(?:sha256:)?([0-9a-f]{64})", value)
                return matched.group(1) if matched else None

            canonical_digest = digest_token(canonical_revision)
            if canonical_digest is not None:
                # A canonical content digest may be named in either field.
                # Any second explicit digest must agree with it.
                supplied_digests = [digest_token(scope.get(field))
                                    for field in ("revision", "provenance")]
                revision_bound = canonical_digest in supplied_digests and all(
                    value in (None, canonical_digest) for value in supplied_digests)
            else:
                # A publisher edition token is a revision, not a content
                # digest. An unrelated provenance digest is supplementary;
                # a provenance string cannot rescue a wrong edition token.
                revision_bound = (canonical_revision is not None
                                  and scope.get("revision") == canonical_revision)
            if "expression" in scope:
                expression = scope["expression"]
                identifiers = {item.get("key") for item in entity.get("crosswalks", ())
                               if item.get("origin") == "spdx"}
                require(expression == identity.get("expression")
                        if "expression" in identity else expression in identifiers,
                        f"normalized claim expression differs from canonical entity: {label}")
            digest_provenance = digest_token(scope.get("provenance")) is not None
            return revision_bound if ("revision" in scope or "revision" in identity
                                      or digest_provenance) else True
        def source_edges(item, owner):
            dependencies = item.get("dependencies", ())
            require(isinstance(dependencies, (list, tuple)),
                    "selected claim dependencies must be a collection")
            result = []
            for dependency in dependencies:
                require(isinstance(dependency, dict)
                        and isinstance(dependency.get("relation"), str)
                        and dependency["relation"]
                        and isinstance(dependency.get("basis"), dict)
                        and dependency.get("claim") == owner,
                        "selected dependency lacks its exact owner, role or basis")
                result.append({**dependency, "owner_claim": owner})
            return tuple(result)

        facts: dict[str, dict[str, list[AttributeFact]]] = {entity["id"]: {} for entity in entities}
        elections = {}
        context_terms = {}
        selected_claims = {}
        for item in export["claims"]:
            claim = item.get("claim", item)
            selected_claims[(claim["id"], claim["revision"])] = item
            scope = claim.get("scope", {})
            if claim.get("predicate") == "attribute-mapping":
                # Mapping claims are consumed with their premise below. A
                # scoped target is a binding assertion, not a direct term.
                if "licensing-attribute" in scope:
                    require(scope["licensing-attribute"] in by_id,
                            f"unknown selected licensing attribute: {claim.get('id')}")
                continue
            if "licensing-attribute" not in scope:
                subject = claim.get("subject", "")
                value = claim.get("value")
                if not isinstance(value, str):
                    continue
                # The two publisher records use distinct value labels for
                # the same activity. Keep their separate claims and terms.
                if value in {"section-6a-physical-object-code-source-option", "physical-object-code-source-option"}:
                    if (scope.get("activity") != "convey-physical-object-code"
                            or scope.get("material") != "covered-object-code"):
                        continue
                    value = "physical-object-code-source-option"
                election = (claim.get("predicate") == "permission" and value in _VERSION_ELECTIONS
                            and claim.get("modality") in {"permitted", "conditional"})
                term = _CONTEXT_TERMS.get(value) == (claim.get("predicate"), claim.get("modality"))
                if value in {"organizational-scope", "copyright-duration", "patent-litigation-termination",
                             "patent-acts", "noncompliance-reinstatement", "contribution-terms",
                             "source-format", "installation-information", "peer-source-directions",
                             "technological-measures", "geographical-distribution-limit",
                             "brand-rights", "support-responsibility", "secondary-and-later-versions",
                             "legal-impediments", "litigation-forum", "license-document",
                             "notice-content", "derivative-boundary", "promotional-names",
                             "running-and-contractors", "patent-arrangement-scope", "supplementary-terms",
                             "combined-work-terms", "library-relinking", "library-header-material",
                             "library-input-dependency", "side-by-side-libraries"}:
                    term |= claim.get("predicate") == "explicit-absence" and claim.get("modality") == "conditional"
                if ((election or term)
                        and isinstance(subject, str) and subject.startswith("e-") and subject[2:] in facts
                        and claim.get("category") == "normative" and claim.get("polarity") == "affirmative"
                        and all(scope.get(k) for k in ("edition", "authority", "revision", "activity", "material"))
                        and entity_by_id[subject[2:]].get("identity_scope", {}).get("revision")
                        and check_subject_identity(subject, scope, claim["id"])):
                    require(claim.get("kind") == "claim", "invalid contextual claim")
                    owner = {k: claim[k] for k in ("kind", "id", "revision")}
                    edges = source_edges(item, owner)
                    require(edges and all(edge.get("relation") == "support"
                                          and edge["basis"].get("kind") == "source"
                                          and edge["basis"].get("id") and edge["basis"].get("revision")
                                          and isinstance(edge.get("citation"), dict)
                                          and edge["citation"].get("locator") for edge in edges)
                            and isinstance(claim.get("statement"), str) and claim["statement"].strip()
                            and all(isinstance(claim.get(k), list) and claim[k]
                                    and all(isinstance(t, str) and t.strip() for t in claim[k])
                                    for k in ("conditions", "limitations")),
                            "contextual claim lacks scoped source support")
                    target = elections if election else context_terms
                    target.setdefault(subject[2:], []).append({
                        "topic": value, "predicate": claim["predicate"], "modality": claim["modality"],
                        "claim": owner, "sources": edges, "scope": scope, "statement": claim["statement"],
                        "conditions": claim["conditions"], "limitations": claim["limitations"]})
                continue
            attribute_id = scope["licensing-attribute"]
            require(attribute_id in by_id,
                    f"unknown selected licensing attribute: {claim.get('id')}: {attribute_id}")
            require(claim.get("predicate") in _PREDICATE_STATES,
                    f"unsupported normalized predicate: {claim.get('id')}")
            require(claim.get("category") in {"normative", "derived"}
                    and claim.get("polarity") == "affirmative",
                    f"normalized claim is not an affirmative legal finding: {claim.get('id')}")
            subject = claim.get("subject", "")
            require(subject.startswith("e-") and subject[2:] in known_entity_ids,
                    f"normalized attribute targets an unknown entity: {claim.get('id')}")
            if subject[2:] not in facts:
                continue
            if not check_subject_identity(subject, scope, claim.get("id")):
                continue
            try:
                value = json.loads(claim["value"], object_pairs_hook=unique_fields)
            except (ValueError, KeyError, TypeError) as error:
                raise DataError(f"invalid normalized claim value: {claim.get('id')}: {error}") from error
            require(isinstance(value, dict) and value.get("schema") == ATTRIBUTE_SCHEMA
                    and value.get("state") in _PREDICATE_STATES[claim["predicate"]]
                    and _modality_supports_state(claim, value.get("state")),
                    f"invalid normalized claim state or modality: {claim.get('id')}")
            require(value.keys() <= {"schema", "state", "conditions", "applicability"},
                    f"unknown normalized claim field: {claim.get('id')}")
            conditions = tuple(dict.fromkeys([
                *claim.get("conditions", ()), *value.get("conditions", ())
            ]))
            applicability = value.get("applicability", {})
            require(isinstance(applicability, dict) and isinstance(value.get("conditions", []), list),
                    f"invalid normalized claim qualifiers: {claim.get('id')}")
            require(isinstance(scope, dict)
                    and all(field not in scope or scope[field] == expected
                            for field, expected in applicability.items()),
                    f"normalized applicability conflicts with selected claim scope: {claim.get('id')}")
            if not check_subject_identity(subject, {**scope, **applicability}, claim.get("id")):
                continue
            if value["state"] == "conditional":
                require(conditions, f"conditional attribute lacks conditions: {claim.get('id')}")
            claim_ref = {"kind": "claim", "id": claim["id"],
                         "revision": claim["revision"]}
            sources = source_edges(item, claim_ref)
            fact = AttributeFact(
                state=value["state"], conditions=conditions,
                applicability=applicability, scope=scope,
                claim=claim_ref,
                statement=claim["statement"],
                limitations=tuple(claim.get("limitations", ())),
                sources=sources, qualification=qualification,
                projection={"kind": "direct-tagged-claim", "schema": ATTRIBUTE_SCHEMA,
                            "source_predicate": claim["predicate"]},
            )
            facts[subject[2:]].setdefault(attribute_id, []).append(fact)
        bound_keys = set()
        # Keep decoded mapping values only for this projection. Even an
        # explicit manifest entry must match its selected structured claim.
        parsed = {}
        for binding in _selected_mapping_bindings(export["claims"], bindings, parsed=parsed):
            require(isinstance(binding, dict)
                    and {"claim", "mapping_claim", "attribute_id", "state"} <= binding.keys()
                    and binding.keys() <= {"claim", "attribute_id", "state", "conditions",
                                           "applicability", "mapping_claim"},
                    "invalid reviewed attribute binding")
            ref = binding["claim"]
            require(isinstance(ref, dict) and ref.keys() == {"kind", "id", "revision"}
                    and ref["kind"] == "claim" and type(ref["revision"]) is int,
                    "invalid binding claim reference")
            key = ref["id"], ref["revision"]
            require(key in selected_claims, f"binding refers to an unselected claim: {key}")
            attribute_id = binding["attribute_id"]
            require(attribute_id in by_id, f"binding refers to an undefined attribute: {attribute_id}")
            claim_item = selected_claims[key]
            claim = claim_item.get("claim", claim_item)
            state = binding["state"]
            require(claim.get("predicate") in _PREDICATE_STATES
                    and state in _PREDICATE_STATES[claim["predicate"]]
                    and claim.get("category") in {"normative", "derived"}
                    and claim.get("polarity") == "affirmative"
                    and _modality_supports_state(claim, state),
                    f"binding misstates selected claim semantics: {key}")
            subject = claim.get("subject", "")
            require(subject.startswith("e-") and subject[2:] in known_entity_ids,
                    f"binding targets an unknown entity: {key}")
            if subject[2:] not in facts:
                continue
            source_revision_bound = check_subject_identity(
                subject, claim.get("scope", {}), key)
            mapping_ref = binding["mapping_claim"]
            require(isinstance(mapping_ref, dict)
                    and mapping_ref.keys() == {"kind", "id", "revision"}
                    and mapping_ref.get("kind") == "claim"
                    and type(mapping_ref.get("revision")) is int,
                    f"invalid mapping claim reference: {key}")
            mapping_key = mapping_ref["id"], mapping_ref["revision"]
            require(mapping_key in selected_claims,
                    f"binding mapping claim is not selected: {mapping_key}")
            mapping_item = selected_claims[mapping_key]
            mapping_claim = mapping_item.get("claim", mapping_item)
            require(isinstance(binding.get("conditions", []), list)
                    and all(isinstance(condition, str) and condition.strip()
                            for condition in binding.get("conditions", []))
                    and isinstance(binding.get("applicability", {}), dict),
                    f"invalid binding conditions or applicability: {key}")
            require(mapping_claim.get("predicate") == "attribute-mapping"
                    and mapping_claim.get("category") == "derived"
                    and mapping_claim.get("polarity") == "affirmative"
                    and mapping_claim.get("modality") == "descriptive"
                    and mapping_claim.get("subject") == subject,
                    f"selected mapping claim has the wrong meaning or subject: {mapping_key}")
            expected_value = {
                "schema": ATTRIBUTE_BINDING_SCHEMA,
                "source_claim": ref,
                "attribute_id": attribute_id,
                "state": state,
                "conditions": binding.get("conditions", []),
                "applicability": binding.get("applicability", {}),
            }
            recorded_value = parsed[mapping_key]
            require(isinstance(recorded_value, dict)
                    and _exact_claim_ref(recorded_value.get("source_claim"))
                    # Compare JSON types exactly without pretty-printing
                    # both objects. Python equality conflates true and 1.
                    and json.dumps(recorded_value, sort_keys=True, ensure_ascii=False).encode("utf-8")
                    == json.dumps(expected_value, sort_keys=True, ensure_ascii=False).encode("utf-8")
                    and any(dependency.get("relation") == "premise"
                            and _exact_claim_ref(dependency.get("basis"))
                            and dependency["basis"] == ref
                            and dependency.get("claim") == mapping_ref
                            for dependency in mapping_item.get("dependencies", ())),
                    f"selected mapping claim does not bind its source and output: {mapping_key}")
            # A selected source claim can already carry normalized qualifiers.
            # Mapping it to another question must retain those qualifiers.
            try:
                premise_value = json.loads(claim["value"], object_pairs_hook=unique_fields)
            except (ValueError, KeyError, TypeError):
                premise_value = None
            source_conditions = ()
            source_applicability = {}
            if isinstance(premise_value, dict) and premise_value.get("schema") == ATTRIBUTE_SCHEMA:
                require(premise_value.keys() <= {"schema", "state", "conditions", "applicability"}
                        and premise_value.get("state") == state
                        and isinstance(premise_value.get("conditions", []), list)
                        and all(isinstance(item, str) and item.strip()
                                for item in premise_value.get("conditions", []))
                        and isinstance(premise_value.get("applicability", {}), dict)
                        and all(isinstance(field, str) and isinstance(value, str)
                                for field, value in premise_value.get("applicability", {}).items()),
                        f"invalid normalized premise qualifiers: {key}")
                source_conditions = premise_value.get("conditions", ())
                source_applicability = premise_value.get("applicability", {})
            conditions = tuple(dict.fromkeys([
                *claim.get("conditions", ()), *source_conditions,
                *mapping_claim.get("conditions", ()), *binding.get("conditions", ())
            ]))
            mapped_applicability = binding.get("applicability", {})
            require(isinstance(mapped_applicability, dict)
                    and all(field not in mapped_applicability
                            or mapped_applicability[field] == value
                            for field, value in source_applicability.items()),
                    f"binding applicability conflicts with normalized premise: {key}")
            applicability = {**source_applicability, **mapped_applicability}
            source_scope = claim.get("scope", {})
            mapping_scope = mapping_claim.get("scope", {})
            require("licensing-attribute" not in mapping_scope
                    or mapping_scope["licensing-attribute"] == attribute_id,
                    f"mapping scope conflicts with mapped attribute: {mapping_key}")
            mapping_revision_bound = check_subject_identity(
                subject, mapping_scope, mapping_key)
            # A mapping can fill a missing source revision, but cannot
            # override an explicit source revision that conflicts with
            # the canonical text. Such a term remains unknown.
            if (("revision" in source_scope and not source_revision_bound)
                    or ("revision" in mapping_scope and not mapping_revision_bound)
                    or ("provenance" in mapping_scope and not mapping_revision_bound)
                    or not (source_revision_bound or mapping_revision_bound)):
                continue
            require(isinstance(source_scope, dict) and isinstance(mapping_scope, dict)
                    and all(isinstance(field, str) and isinstance(value, str)
                            for scope_part in (source_scope, mapping_scope)
                            for field, value in scope_part.items()),
                    f"invalid reviewed binding scope: {mapping_key}")
            # A normalized premise can name its own question. A reviewed
            # mapping may project the same premise to a different question;
            # compare only shared applicability dimensions across their scopes.
            source_shared = {field: value for field, value in source_scope.items()
                             if field != "licensing-attribute"}
            mapping_shared = {field: value for field, value in mapping_scope.items()
                              if field != "licensing-attribute"}
            require(all(field not in source_shared or source_shared[field] == value
                        for field, value in mapping_shared.items()),
                    f"mapping scope conflicts with source claim: {mapping_key}")
            scope = {**source_shared, **mapping_shared}
            if "licensing-attribute" in source_scope or "licensing-attribute" in mapping_scope:
                scope["licensing-attribute"] = attribute_id
            require(all(field not in scope or scope[field] == value
                        for field, value in applicability.items()),
                    f"binding applicability conflicts with reviewed scope: {mapping_key}")
            if not check_subject_identity(subject, {**scope, **applicability}, mapping_key):
                continue
            if state == "conditional":
                require(conditions, f"conditional binding lacks conditions: {key}")
            binding_key = mapping_key
            require(binding_key not in bound_keys, f"duplicate reviewed attribute binding: {key}")
            bound_keys.add(binding_key)
            fact = AttributeFact(
                state=state, conditions=conditions, applicability=applicability,
                scope=scope, claim=ref,
                statement=claim["statement"],
                limitations=tuple(dict.fromkeys([
                    *claim.get("limitations", ()), *mapping_claim.get("limitations", ())
                ])),
                sources=(source_edges(claim_item, ref)
                         + source_edges(mapping_item, mapping_ref)),
                qualification=qualification,
                projection={"kind": "reviewed-binding", "mapping_claim": mapping_ref,
                            "mapping_statement": mapping_claim.get("statement", ""),
                            "source_predicate": claim["predicate"]},
            )
            facts[subject[2:]].setdefault(attribute_id, []).append(fact)
        rows = []
        for entity in entities:
            identifiers = sorted({item["key"] for item in entity.get("crosswalks", ())
                                  if item.get("origin") == "spdx"})
            rows.append(LicenseCandidate(
                id=entity["id"], name=entity["name"],
                edition=entity.get("identity_scope", {}).get("edition", ""),
                identifiers=tuple(identifiers),
                facts={key: tuple(values) for key, values in facts[entity["id"]].items()},
                choice_notice=notices.get(entity["id"]),
                version_elections=tuple(elections.get(entity["id"], ())),
                context_terms=tuple(context_terms.get(entity["id"], ())),
            ))
        rows.sort(key=lambda item: (item.name.casefold(), item.edition, item.id))
        snapshot = cls(report["release"], tuple(definitions), tuple(rows),
                       qualification, report.get("source_commit"),
                       question_vocabulary_qualification)
        if qualification == "selected-sces":
            # The pinned validator checks the full registry at load time.
            # Only the selected claims travel with this projection. Never
            # take a deadline from an archive manifest or saved answers.
            earliest = None
            for item in export["claims"]:
                claim = item.get("claim", item)
                if "revalidation" in claim:
                    review = claim["revalidation"]
                    due = review.get("due") if isinstance(review, Mapping) else None
                    require(isinstance(due, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", due),
                            "invalid selected evidence revalidation deadline")
                    try:
                        deadline = datetime.fromisoformat(due.replace("Z", "+00:00"))
                    except ValueError as exc:
                        raise DataError("invalid selected evidence revalidation deadline") from exc
                    if earliest is None or deadline < earliest:
                        earliest = deadline
            object.__setattr__(snapshot, "_selected_deadline", earliest)
            object.__setattr__(snapshot, "_validated_export", True)
            object.__setattr__(snapshot, "_validated_claims_digest",
                               selected_inventory_digest(export["claims"], claims=True))
            object.__setattr__(snapshot, "_validated_entities_digest",
                               selected_inventory_digest(export["entities"], claims=False))
        return snapshot

    def to_dict(self):
        return {
            "revision": self.revision, "qualification": self.qualification,
            "source_commit": self.source_commit,
            "question_vocabulary_qualification": self.question_vocabulary_qualification,
            "definitions": [item.to_dict() for item in self.definitions],
            "candidates": [item.to_dict() for item in self.candidates],
        }
