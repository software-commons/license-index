"""Produce a deterministic, code-free Common Interpretation Contract edition."""

from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from commons_engine import CONTRACT, Engine, digest, encode, package_bytes, parse
from commons_engine.algorithms import dependency_order

from .atomic_file import preflight_new, write_license, write_pair
from .distribution import (ARCHIVED_REPORT as REPORT, _check_rc2_support, bundle_members, validate_build_destination,
                           validate_discovery, bundle_bytes)
from .knowledge import (
    ARCHIVED_CLAIMS, ARCHIVED_ENTITIES, ARCHIVED_MANIFEST, ARCHIVED_SNAPSHOT, _check_archived_vocabulary,
    finding_claims, load_knowledge,
)
from .licensing_framework import ATTRIBUTE_STATES, _exact_claim_ref
from .qualification import _RC2_RELEASE, _exact_file, _verified_archived_claims
from .records import Catalog, DataError, SCHEMA_ROOT, decode, require
from .vocabulary import PROFILE, PROFILE_SHA256

PROFILE_NAME = "interpretation/" + PROFILE
OPERATIONS = "operations-v1.json"
OPERATIONS_SHA256 = "c430702f3b22694bd176dceba5447ed911795509cdad7090578b70f07bdfc6fc"
RULES_NAME = "interpretation/" + OPERATIONS
SCHEMA = "software-commons/license-observations"
METADATA = {"kind": "string", "lifecycle": "string", "edition": "string",
            "assessed": "strings", "openQuestions": "strings"}


def _selection(report):
    require(report["outcome"] == "structure-and-recorded-review-qualified"
            and report["repository"] == "software-commons/license-index"
            and report["dataset"] == "license-index" and report["synthetic"] is False,
            "a checked, non-synthetic License Index selection is required")
    require(type(report["claims"]) is list and type(report["coverage"]["selected"]) is int
            and report["coverage"]["selected"] > 0, "missing selected claims")
    ledger = {}
    for ref in report["claims"]:
        key = ref["id"]
        require(ref["kind"] == "claim" and type(ref["revision"]) is int and ref["revision"] > 0
                and isinstance(key, str) and key and key != "index:operations" and key not in ledger,
                f"invalid or repeated selected claim {key}")
        ledger[key] = {"revision": str(ref["revision"]), "status": "supported",
                       "locator": "sces:claim/" + key}
    require(len(ledger) == report["coverage"]["selected"], "wrong selected population")
    # An operation definition can organize a response. It never becomes evidence for a grant.
    ledger["index:operations"] = {"revision": "1", "status": "policy", "locator": RULES_NAME}
    return ledger


def _selected(ref, ledger):
    require(_exact_claim_ref(ref), "invalid selected claim reference")
    key = ref["id"]
    require(key in ledger and ledger[key]["status"] == "supported"
            and ledger[key]["revision"] == str(ref["revision"]), f"unselected projection {key}")
    return key


def _premises(rows, ledger):
    """Bind each term to its selected prerequisites and keep external cutoffs visible."""
    graph = {}
    expected = {key for key, item in ledger.items() if item["status"] == "supported"}
    for row in rows:
        claim = row["claim"]
        owner = {field: claim[field] for field in ("kind", "id", "revision")}
        key = _selected(owner, ledger)
        require(key not in graph, f"duplicate claim in observation archive: {key}")
        direct = graph[key] = set()
        for edge in row["dependencies"]:
            require(edge["claim"] == owner and _exact_claim_ref(edge["claim"]), "wrong dependency owner")
            if edge["relation"] != "premise":
                continue
            basis = edge["basis"]
            require(_exact_claim_ref(basis), "invalid claim premise")
            name, revision = basis["id"], str(basis["revision"])
            if name in expected and ledger[name]["revision"] == revision:
                direct.add(name)
            else:
                # A checked premise need not itself be in the publication selection.
                # An outside pointer cannot issue a supported assertion.
                pointer = f"premise:{name}@{revision}"
                require(pointer not in expected, "premise identifier collision")
                ledger[pointer] = {"revision": revision, "status": "provisional",
                                   "locator": "sces:claim/" + name}
                direct.add(pointer)
    require(graph.keys() == expected, "selected claim archive differs from the report")
    graph.update({key: set() for key in ledger.keys() - expected})
    total = 0
    for key in dependency_order(graph):
        direct = graph[key]
        closure = {key}
        for child in direct:
            closure.update(graph[child])
            require(len(closure) <= 4096, "claim premise closure exceeds the projection limit")
        graph[key] = closure
        total += len(closure)
        require(total <= 2_000_000, "combined premise inventory exceeds the projection limit")
    return graph


def _record(entity, profile, questions, ledger, premises):
    def evidence(*references):
        return {key for ref in references for key in premises[_selected(ref, ledger)]}

    def finding_evidence(fact):
        refs = finding_claims(fact)
        keys = [_selected(ref, ledger) for ref in refs]
        if len(keys) == 2:
            source, mapping = keys
            require(source != mapping and source in premises[mapping],
                    "attribute mapping must depend on its source claim")
        return {key for owner in keys for key in premises[owner]}

    identity = evidence(entity["identity_claim"])
    aliases = {item["key"] for item in entity["crosswalks"]}
    aliases.update(item["name"] for item in entity["aliases"])
    record_support = identity | evidence(*(item["claim"] for item in entity["crosswalks"] + entity["aliases"]))
    links = defaultdict(set)
    for relation in entity["relations"]:
        target = relation["target"]
        require("index" not in target, "a cross-index edge needs a pinned target edition and digest")
        links[relation["type"], target["id"]].update(evidence(relation["claim"]))
    edition = entity["identity_scope"].get("edition")
    if profile is not None:
        require(profile["edition"] == edition and profile["kind"] == entity["kind"]
                and profile["state"] == entity["state"] and profile["name"] == entity["name"],
                f"inconsistent identity for {entity['id']}")
    findings = profile["facts"] if profile else {}
    require(set(findings) <= set(questions), "unknown question in source selection")
    facts = {key: {"value": value, "evidence": sorted(identity)} for key, value in (
        ("kind", entity["kind"]), ("lifecycle", entity["state"]), ("edition", edition))}
    assessed, unresolved, basis = [], [], identity | {"index:operations"}
    for question in questions:
        rows = findings.get(question, [])
        keys = sorted({key for fact in rows for key in finding_evidence(fact)})
        basis.update(keys)
        # An explicit omission is a recorded textual finding. It is never a denial.
        # The source attachment also carries every condition, scope, limitation and premise.
        states = sorted(fact["state"] for fact in rows)
        require(all(state in ATTRIBUTE_STATES for state in states), f"invalid assessment state for {question}")
        if states:
            assessed.append(question)
        if not states or "unresolved" in states:
            unresolved.append(question)
            states = None
        facts["state." + question] = {"value": states,
                                      "evidence": keys or sorted(identity | {"index:operations"})}
    facts["assessed"] = {"value": assessed, "evidence": sorted(basis)}
    facts["openQuestions"] = {"value": unresolved if profile else None, "evidence": sorted(basis)}
    return {"id": entity["id"], "label": entity["name"], "aliases": sorted(aliases),
            "facts": facts, "evidence": sorted(record_support),
            "links": [{"relation": kind, "id": target, "evidence": sorted(keys)}
                      for (kind, target), keys in sorted(links.items())]}


def projection(members):
    """Derive the common view. The caller must independently validate its attachments."""
    try:
        return _projection(members)
    except (KeyError, IndexError, AttributeError, TypeError) as exc:
        raise DataError(f"incomplete or invalid License Index observations: {exc}") from exc


def _projection(members):
    report = parse(members[REPORT])
    if report["release"] == _RC2_RELEASE:
        _check_rc2_support(members)
    ledger = _selection(report)
    manifest = parse(members[ARCHIVED_MANIFEST])
    snapshot = decode(members[ARCHIVED_SNAPSHOT])
    require(manifest["status"] == "checked-development-projection"
            and manifest["sha256"] == digest(members[ARCHIVED_SNAPSHOT])
            and manifest["qualified_entities_sha256"] == digest(members[ARCHIVED_ENTITIES])
            and manifest["selected_claims_sha256"] == digest(members[ARCHIVED_CLAIMS])
            and snapshot["revision"] == manifest["release"] == report["release"]
            and snapshot["source_commit"] == manifest["source_commit"] == report["source_commit"]
            and snapshot["qualification"] == "selected-sces",
            "the snapshot, identities and selection do not match")
    _check_archived_vocabulary(snapshot, members[ARCHIVED_MANIFEST])
    rows = _verified_archived_claims(report, members[ARCHIVED_CLAIMS], report_raw=members[REPORT])
    premises = _premises(rows, ledger)
    del rows
    require(digest(members[PROFILE_NAME]) == PROFILE_SHA256, "unexpected domain interpretation profile")
    # The document and its attachments can be changed together. Bind the
    # reviewed definitions before expanding the schema-dependent comparison.
    require(digest(members[RULES_NAME]) == OPERATIONS_SHA256, "unexpected operation definitions")
    rules = parse(members[RULES_NAME])
    fields = sorted(definition["id"] for definition in snapshot["definitions"])
    require(fields and len(set(fields)) == len(fields), "ambiguous attribute vocabulary")
    rules["operations"]["compare"]["fields"].extend("state." + name for name in fields)
    profiles = {row["id"]: row for row in snapshot["candidates"]}
    entities = parse(members[ARCHIVED_ENTITIES])
    require(len(profiles) == len(snapshot["candidates"]) and
            set(profiles) == {item["id"] for item in entities
                              if item["state"] == "active" and item["kind"] == "license"},
            "the assessed population differs from the selected active editions")
    records = [_record(item, profiles.get(item["id"]), fields, ledger, premises)
               for item in sorted(entities, key=lambda item: item["id"])]
    return {
        "contract": CONTRACT, "dataset": report["dataset"], "edition": report["dataset_version"],
        "source": report["source_commit"], "rules": rules, "evidence": ledger, "records": records,
        "schema": {"id": SCHEMA, "edition": "1.0.0",
                   "fields": {**METADATA, **{"state." + name: "strings" for name in fields}}},
        "requires": sorted({op["kind"] for op in rules["operations"].values()}),
        "coverage": {
            "scope": f"{len(entities)} selected entities, {len(profiles)} active license profiles, "
                     f"{len(fields)} question definitions and {len(report['claims'])} selected claims.",
            "limitations": [
                "Use each claim only in its stated edition, material, activity, scope and source revision.",
                "State labels describe the record. Missing and unresolved findings leave an open question.",
                "Open licensing/qualified-snapshot-v1.json for the complete scoped observations and conditions.",
                "Premises outside the selection are revision-pinned pointers only. Review the frozen SCES records.",
                "The question vocabulary is frozen source policy. Check recorded choice notices in the scoped snapshot.",
                "The detailed selection and composition profiles require the License Index adapter.",
                "This is a reproducible development projection. The embedded SCES report grants no release authority.",
            ],
            "exclusions": {
                "legal-compatibility": "No general permission to combine works follows from a state comparison.",
                "legal-advice": "Work adoption, enforceability and legal advice are outside this dataset.",
                "unqualified-discovery": "Discovery leads remain separate, in catalog.json and registry/.",
            },
        },
        "attachments": {name: digest(raw) for name, raw in members.items()},
    }


def product_bytes(members, report_raw):
    """Share one exact attachment set across publication and reproducibility tests."""
    payload = {**members, REPORT: report_raw,
               PROFILE_NAME: Path(__file__).with_name(PROFILE).read_bytes(),
               RULES_NAME: Path(__file__).with_name(OPERATIONS).read_bytes()}
    document = projection(payload)
    identity = Engine(document).identity
    return package_bytes(document, payload), identity


def _replay(engine, payload):
    with observation_catalog(engine, payload) as (_, _, document):
        return engine, payload, document


def open_product(path, *, sha256=None):
    """Replay claim bindings and return the same checked bytes, without elevation."""
    return _replay(*Engine.open_product(path, sha256=sha256))


def open_interpreter(path, *, sha256=None):
    """Use the scoped reader for this Index, preserving the generic contract for other domains."""
    engine, payload = Engine.open_product(path, sha256=sha256)
    if engine.identity["dataset"] == "license-index" or engine.identity["schema"] == SCHEMA:
        _replay(engine, payload)
    return engine


def _checked_document(engine, payload):
    identity = engine.identity
    require(identity["dataset"] == "license-index" and identity["schema"] == SCHEMA
            and identity["schema_edition"] == "1.0.0", "incompatible License Index observation schema")
    for name, raw in payload.items():
        member = Path(name)
        require(name in {"LICENSE", "README.md", "catalog.json", "knowledge/cases.json", REPORT, PROFILE_NAME, RULES_NAME}
                or (member.parts[0] in {"registry", "licensing", "research", "legal-texts", "docs", "schemas"}
                    and member.suffix in {".json", ".md", ".txt"}), f"unexpected index input: {name}")
        if member.parts[0] == "schemas":
            require(raw == _exact_file(SCHEMA_ROOT / member), f"adapter schema differs: {name}")
    document = encode(projection(payload))
    require(identity["sha256"] == digest(document), "common view does not match the scoped observations")
    require("LICENSE" in payload and "catalog.json" in payload, "missing rights or discovery records")
    return document


@contextmanager
def _materialize(engine, payload):
    """Bind a private catalog to the exact common document before domain validation."""
    document = _checked_document(engine, payload)
    with TemporaryDirectory(prefix="license-observations-") as folder:
        root = Path(folder).resolve()
        for name, data in payload.items():
            # Paths have passed the common reader. Keep local checks at the write boundary too.
            target = root / name
            require(not Path(name).is_absolute() and ".." not in Path(name).parts
                    and target.resolve().is_relative_to(root), f"unsafe attachment: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
        yield Catalog(root), document


@contextmanager
def observation_catalog(engine, payload):
    """Verify one frozen package and share its scoped observations for a single operation."""
    with _materialize(engine, payload) as (catalog, document):
        validate_discovery(catalog)
        # A projector can recompute both the common view and sibling checksums.
        # Replay the recorded claims and bindings before returning any result.
        yield catalog, load_knowledge(catalog, None), document


def build(catalog, output, *, policy, development=None):
    validate_build_destination(catalog.root, output)
    require(Path(output).suffix.casefold() == ".zip", "use a .zip output for the knowledge package")
    if development is not None:
        validate_build_destination(catalog.root, development)
        require(Path(output).resolve() != Path(development).resolve(), "output paths must be distinct")
        preflight_new(development)
    preflight_new(output)
    members, report = bundle_members(catalog, policy=policy, data_only=development is None)
    require(report is not None and ARCHIVED_SNAPSHOT in members, "no selected observation set to export")
    report_path = catalog.root / "sces/releases" / report["release"] / "qualification.json"
    report_raw = members[REPORT]
    data = {key: raw for key, raw in members.items() if not key.startswith("tools/")
            and key not in {"license-index", "license-index.cmd"}}
    archive, identity = product_bytes(data, report_raw)
    require(report_raw == _exact_file(report_path), "selected report changed during export")
    if development is not None:
        write_pair(development, bundle_bytes(members), output, archive)
    else:
        write_license(Path(output), archive)
    return {"output": str(output), "status": "development", "identity": identity,
            "sha256": digest(archive), "report_sha256": digest(report_raw)}
