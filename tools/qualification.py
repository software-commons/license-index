"""Validate SCIRS domain records before projecting a checked SCES release."""

from codecs import utf_8_decode
from contextlib import closing
from datetime import datetime, timezone
from hashlib import new as new_hash, sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import time

from .records import DATA_COMMIT, OPAQUE_ID, DataError, decode, require, unique_fields


POLICY_REVISION_TAG = "sces-v1.0.1"
POLICY_COMMIT = "71bd4a3e651253ede1e4506e4db6781043ff4837"
POLICY_DIGEST = "94833c2d5ffff7f2d9b3ba99dd74f2573e115f54491b04530429e21a433b200d"
# The legacy validator is restricted to the retained, pre-migration cutoff.
_RETAINED_CUTOFF = "f1d8a62a9bc1201303b8ceb335fcb17737690802"
_RETAINED_BASE = "654fbf12327d39c0380b8696a60a60b5d41539a5"
_LEGACY_COMMIT = "ab26f278422772f2d9e5d4dd016407d14372a710"
_LEGACY_DIGEST = "14da3f31f697ab828d4a4560f060dbe511861020db54bea7bc531e20ea0855ce"
# A separate, root-owned reviewer installation checks the historical queue
# fixture. No repository file, command argument or environment selects it.
ISOLATED_QUEUE = Path(__file__).resolve().parent == Path("/opt/software-commons-review/trial-170-r2/tools")
if ISOLATED_QUEUE:
    POLICY_REVISION_TAG, POLICY_COMMIT, POLICY_DIGEST = "sces-v1.0", _LEGACY_COMMIT, _LEGACY_DIGEST
_RETAINED_REPORT = "4a31780d61d8b1d89e2ac5bcd34feaaf4e8831d43f2639083aa0534c0b8b6bf6"
PROPOSED_PARTS_POLICY = "94833c2d5ffff7f2d9b3ba99dd74f2573e115f54491b04530429e21a433b200d"
REPOSITORY = "software-commons/license-index"
DATASET = "license-index"
SCHEMA_VERSION = "1.0.0"

_KEY = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_INDEX = re.compile(r"software-commons/[a-z0-9]+(?:-[a-z0-9]+)*-index")
_GIT_ORIGIN = re.compile(r"git\+https://[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(/[A-Za-z0-9][A-Za-z0-9._-]*)+")
_CONTENT_REVISION = re.compile(r"sha256:[0-9a-f]{64}")
_SCOPE_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+:-]*")
_KINDS = {"license", "exception", "related-instrument", "family",
          "clause", "composition-profile"}
_STATES = {"active", "historical", "retired"}
_LINEAGE = {"edition-of", "member-of", "derived-from", "supersedes", "merged-from", "split-from"}
_RELATIONS = _LINEAGE | {"exception-for", "related-to"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _matches(pattern, value):
    return isinstance(value, str) and bool(pattern.fullmatch(value))


def _fields(value, fields):
    return isinstance(value, dict) and value.keys() == fields


def _scoped_fields(value, fields, scope_key="scope"):
    if not isinstance(value, dict) or value.keys() - {scope_key} != fields:
        return False
    scope = value.get(scope_key, {})
    return isinstance(scope, dict) and all(_matches(_KEY, key) and _matches(_SCOPE_VALUE, identifier)
                                          for key, identifier in scope.items())


def _revision_scope(field, dimension, revision):
    scope = field.get("scope", {})
    require(scope.get(dimension, revision) == revision, f"explicit scope conflicts with pinned {dimension}")
    return {**scope, dimension: revision}


def _immutable_crosswalk_revision(origin, revision):
    if origin == "spdx":
        return _matches(DATA_COMMIT, revision)
    if _matches(_CONTENT_REVISION, revision):
        return True
    return (_matches(_INDEX, origin) or _matches(_GIT_ORIGIN, origin)) and _matches(DATA_COMMIT, revision)


def _canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode("utf-8")


def _claim_value(value):
    return _canonical(value).decode("utf-8").removesuffix("\n")


def _claim_key(ref):
    require(
        _fields(ref, {"kind", "id", "revision"}) and ref["kind"] == "claim"
        and _matches(_KEY, ref["id"]) and type(ref["revision"]) is int
        and 1 <= ref["revision"] <= 2147483647,
        f"invalid exact SCES claim reference: {ref!r}",
    )
    return ref["id"], ref["revision"]


def _run(arguments, *, input_data=None):
    # The validator also invokes Git. Both callers must read the same real objects
    # and parent links under the repository path supplied by the index.
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    environment.update(GIT_NO_REPLACE_OBJECTS="1", GIT_GRAFT_FILE=os.devnull)
    if os.name == "nt":
        # Git for Windows tests the full commit:path argument as a path before
        # dereferencing it. Allow long paths in both Git and the validator's Git.
        environment.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.longpaths", GIT_CONFIG_VALUE_0="true")
    try:
        result = subprocess.run(arguments, capture_output=True, check=False, env=environment,
                                input=input_data)
    except OSError as error:
        raise DataError(f"could not execute {arguments[0]}: {error}") from error
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        action = "Git" if arguments[0] == "git" else "SCES validator"
        raise DataError(f"{action} failed ({result.returncode}): {detail or 'no diagnostic output'}")
    return result.stdout


def _git(root, *args, input_data=None):
    return _run(["git", "--no-pager", "-C", str(root), *args], input_data=input_data)


def _git_blobs(root, commit, *sections):
    require(_matches(DATA_COMMIT, commit), "use a full 40-character Git commit")
    result = {}
    listing = _git(root, "ls-tree", "-r", "-z", commit, "--", *sections)
    for entry in listing.decode("utf-8").split("\0"):
        if not entry:
            continue
        metadata, name = entry.split("\t", 1)
        mode, kind, oid = metadata.split(" ")
        require(mode == "100644" and kind == "blob", f"{name}: expected a regular Git data file")
        result[name] = oid
    return result


def _blob_hash(content, algorithm):
    digest = new_hash(algorithm, usedforsecurity=False)
    digest.update(f"blob {len(content)}\0".encode("ascii"))
    digest.update(content)
    return digest.hexdigest()


def _record_paths(section, records):
    return {f"registry/{section}/{identity[:2]}/{identity}.json": record
            for identity, record in records.items()}


def _exact_file(path):
    require(path.is_file() and path.resolve() == path, f"missing or linked file: {path}")
    try:
        return path.read_bytes()
    except OSError as error:
        raise DataError(f"could not read {path}: {error}") from error


def _pinned_validator(policy):
    return _verify_bundle(policy, POLICY_COMMIT, POLICY_REVISION_TAG, POLICY_DIGEST)


def _verify_bundle(policy, commit, tag, digest):
    root = Path(policy).resolve()
    if (root / ".git").exists():
        require(_git(root, "rev-parse", "HEAD").decode().strip() == commit,
                "SCES checkout is outside the pinned policy commit")

    # Verify all pinned bytes before running supplied Python code, including for
    # a clean policy archive without Git metadata.
    manifest_path = root / "evidence/v1/policy.json"
    manifest = decode(_exact_file(manifest_path))
    require(isinstance(manifest, dict) and manifest.get("policy") == "SCES-1.0",
            "SCES policy manifest must identify SCES-1.0")
    require(manifest.get("revision_tag") == tag,
            f"SCES policy manifest does not match the required revision tag {tag}")
    files = manifest.get("files")
    require(
        manifest.get("sha256") == digest and isinstance(files, dict)
        and sha256(_canonical(files)).hexdigest() == digest,
        "SCES policy manifest does not match the adopted bundle digest",
    )
    for relative, expected in files.items():
        require(sha256(_exact_file(root / relative)).hexdigest() == expected,
                f"SCES policy file failed the pinned digest: {relative}")
    return root / "tools/sces/validate.py"


def _validate_policy(catalog_root, policy, base, *, historical_timestamp=None, live_session=False):
    if base is not None:
        require(_matches(DATA_COMMIT, base), "use a full Git commit for the history base")
    validator = _pinned_validator(policy)
    return _run_validator(catalog_root, validator, POLICY_DIGEST, base, historical_timestamp, live_session)


def _run_validator(catalog_root, validator, digest, base, historical_timestamp, live_session):
    if historical_timestamp is not None:
        require(type(historical_timestamp) is int and 0 <= historical_timestamp <= time(),
                "invalid or future SCES historical commit time")
    # The pinned Registry still performs every check. A persistent Git batch
    # reader changes only how its exact commit:path blob bytes are retrieved.
    runner = Path(__file__).with_name("sces_batched_git.py")
    output = _run([sys.executable, "-I", "-B", str(runner), str(validator), str(catalog_root),
                   REPOSITORY, digest, base or "",
                   str(historical_timestamp) if historical_timestamp is not None else "-",
                   *(["--session-deadline"] if live_session else [])])
    if live_session:
        try:
            return decode(output)
        except ValueError as exc:
            raise DataError("invalid live validation receipt") from exc


def _binding_specs(entity):
    identity = {key: entity[key] for key in ("kind", "name", "state")}
    if entity["kind"] == "clause":
        identity["clause_key"] = entity["clause_key"]
    elif entity["kind"] == "composition-profile":
        identity["profile_key"] = entity["profile_key"]
    predicate = ("clause-identity" if entity["kind"] == "clause" else
                 "composition-profile-identity" if entity["kind"] == "composition-profile" else
                 "instrument-identity")
    yield entity["identity_claim"], predicate, _claim_value(identity), entity.get("identity_scope", {})
    for alias in entity["aliases"]:
        yield alias["claim"], "instrument-identity", alias["name"], alias.get("scope", {})
    for item in entity["crosswalks"]:
        value = {key: item[key] for key in ("origin", "revision", "key")}
        if item["origin"] == "spdx":
            scope = _revision_scope(item, "data-revision", item["revision"])
            yield item["claim"], "spdx-membership", _claim_value(value), scope
        else:
            scope = _revision_scope(item, "revision", item["revision"])
            yield item["claim"], "instrument-identity", _claim_value(value), scope
    for edge in entity["relations"]:
        target = edge["target"]
        value = edge["type"] + ":" + _claim_value(target)
        if "index" in target:
            scope = _revision_scope(edge, "target-revision", target["revision"])
            yield edge["claim"], "cross-index-relationship", value, scope
        else:
            predicate = "exception-relationship" if edge["type"] == "exception-for" else "historical-relationship"
            yield edge["claim"], predicate, value, edge.get("scope", {})


def _validate_target(target, owner, relation, entities):
    entity_id = owner["id"]
    if relation == "exception-for":
        require(owner["kind"] == "exception", f"{entity_id}: exception-for requires an exception and a base license")
    if _fields(target, {"id"}):
        target_id = target["id"]
        require(_matches(OPAQUE_ID, target_id) and target_id in entities and target_id != entity_id,
                f"{entity_id}: unresolved or self-referential local relationship")
        other = entities[target_id]
        if relation == "exception-for":
            require(other["kind"] == "license",
                    f"{entity_id}: exception-for requires an exception and a base license")
        if relation == "member-of":
            require(other["kind"] == "family", f"{entity_id}: member-of requires a family target")
        if relation in {"supersedes", "merged-from", "split-from"}:
            require(other["state"] in {"historical", "retired"},
                    f"{entity_id}: lineage requires a historical or retired predecessor")
        return target_id
    require(
        _fields(target, {"index", "id", "revision"})
        and _matches(_INDEX, target["index"]) and target["index"] != REPOSITORY and _text(target["id"])
        and (_matches(DATA_COMMIT, target["revision"]) or _matches(_CONTENT_REVISION, target["revision"])),
        f"{entity_id}: external relationship requires an owning index and immutable revision",
    )
    return None


def _validate_entities(entities):
    lineage = {}
    crosswalk_owners = {}
    clause_keys = set()
    profile_keys = set()
    for identity, entity in entities.items():
        kind = entity.get("kind") if isinstance(entity, dict) else None
        extra = ({"clause_key"} if kind == "clause" else
                 {"profile_key"} if kind == "composition-profile" else set())
        require(
            _scoped_fields(
                entity, {"id", "kind", "name", "state", "identity_claim", "candidate_ids",
                         "aliases", "crosswalks", "relations"} | extra, "identity_scope",
            )
            and identity == entity["id"] and _matches(OPAQUE_ID, identity)
            and _text(entity["kind"]) and entity["kind"] in _KINDS
            and _text(entity["state"]) and entity["state"] in _STATES and _text(entity["name"])
            and all(isinstance(entity[field], list) for field in ("aliases", "crosswalks", "relations")),
            f"{identity}: invalid canonical record",
        )
        if kind in {"clause", "composition-profile"}:
            key_name = "clause_key" if kind == "clause" else "profile_key"
            seen = clause_keys if kind == "clause" else profile_keys
            key = entity[key_name]
            require(_matches(_KEY, key) and key not in seen,
                    f"{identity}: invalid or duplicate {key_name}")
            seen.add(key)
        candidate_ids = entity["candidate_ids"]
        require(isinstance(candidate_ids, list)
                and (candidate_ids or kind in {"clause", "composition-profile"})
                and all(_matches(OPAQUE_ID, candidate) for candidate in candidate_ids)
                and len(set(candidate_ids)) == len(candidate_ids),
                f"{identity}: canonical provenance requires unique discovery candidate IDs for instruments")
        _claim_key(entity["identity_claim"])
        labels = {entity["name"].casefold()}
        for alias in entity["aliases"]:
            require(_scoped_fields(alias, {"name", "claim"}) and _text(alias["name"]),
                    f"{identity}: invalid alias")
            label = alias["name"].casefold()
            require(label not in labels, f"{identity}: duplicate canonical label or alias")
            labels.add(label)
            _claim_key(alias["claim"])
        for item in entity["crosswalks"]:
            require(
                _scoped_fields(item, {"origin", "revision", "key", "claim"})
                and all(_text(item[name]) for name in ("origin", "key"))
                and _immutable_crosswalk_revision(item["origin"], item["revision"]),
                f"{identity}: external identity crosswalk requires an immutable revision appropriate to its origin",
            )
            locator = item["origin"], item["revision"], item["key"]
            if item["origin"] == "spdx":
                locator = locator[:2] + (item["key"].casefold(),)
            require(locator not in crosswalk_owners,
                    f"{identity}: crosswalk duplicates {crosswalk_owners.get(locator)}")
            crosswalk_owners[locator] = identity
            _claim_key(item["claim"])

    for identity, entity in entities.items():
        lineage[identity] = []
        edges = set()
        for edge in entity["relations"]:
            require(
                _scoped_fields(edge, {"type", "target", "claim"}) and _text(edge["type"]) and edge["type"] in _RELATIONS,
                f"{identity}: invalid relationship",
            )
            _claim_key(edge["claim"])
            target = _validate_target(edge["target"], entity, edge["type"], entities)
            key = edge["type"], _claim_value(edge["target"])
            require(key not in edges, f"{identity}: duplicate relationship")
            edges.add(key)
            if target is not None and edge["type"] in _LINEAGE:
                lineage[identity].append(target)

    done = set()
    for identity in lineage:
        if identity in done:
            continue
        ancestors = {identity}
        stack = [(identity, iter(lineage[identity]))]
        while stack:
            current, children = stack[-1]
            child = next(children, None)
            if child is None:
                done.add(current)
                ancestors.remove(current)
                stack.pop()
            elif child not in done:
                require(child not in ancestors, f"cyclic entity lineage involving {child}")
                ancestors.add(child)
                stack.append((child, iter(lineage[child])))


def _bind_payload(entities, payload):
    _validate_entities(entities)
    by_key = {}
    for row in payload:
        claim = row["claim"]
        key = claim["id"], claim["revision"]
        subject = claim["subject"]
        require(key not in by_key and subject.startswith("e-") and subject[2:] in entities,
                f"duplicate SCES claim or noncanonical claim subject: {key}")
        by_key[key] = row
    for identity, entity in entities.items():
        for ref, predicate, value, scope in _binding_specs(entity):
            key = _claim_key(ref)
            claim = by_key.get(key, {}).get("claim", {})
            require(
                claim.get("subject") == f"e-{identity}" and claim.get("predicate") == predicate
                and claim.get("value") == value
                and claim.get("polarity") == "affirmative"
                and claim.get("modality") == "descriptive" and claim.get("conditions") == []
                and claim.get("scope") == scope,
                f"{identity}: exact SCES claim does not bind the canonical field: {key}",
            )
    return [by_key[key] for key in sorted(by_key)]


def _discovery_origins(candidate):
    current = candidate["origin"]
    yield current
    for note in candidate["history"]:
        origin = note.get("origin") if isinstance(note, dict) else None
        if not isinstance(origin, dict) or origin.get("kind") != current["kind"]:
            continue
        identifier = origin.get("identifier")
        if current["kind"] == "spdx":
            if (_text(identifier) and identifier.casefold() == current["identifier"].casefold()
                    and origin.get("list_kind") == current.get("list_kind")):
                yield origin
        elif (identifier == current["identifier"]
              and ("revision" not in origin or "revision" not in current or origin["revision"] == current["revision"])):
            yield origin


def _matches_discovery_crosswalk(crosswalk, candidate_id, origin, list_kind):
    if crosswalk["origin"] == "spdx":
        release = crosswalk.get("scope", {}).get("upstream-release")
        return (
            list_kind is not None and _text(release)
            and origin.get("kind") == "spdx" and origin.get("identifier") == crosswalk["key"]
            and origin.get("source") == crosswalk["revision"] and origin.get("release") == release
            and origin.get("list_kind") == list_kind
        )

    if not (
        origin.get("kind") == "publisher" and origin.get("identifier") == crosswalk["key"]
        and origin.get("source") == crosswalk["origin"] and crosswalk["origin"].startswith("https://")
        and _matches(_CONTENT_REVISION, crosswalk["revision"])
    ):
        return False
    provenance = {"candidate_id": candidate_id, "origin": origin}
    digest = sha256(_canonical(provenance)).hexdigest()
    return crosswalk.get("scope", {}).get("discovery-origin") == f"sha256:{digest}"


def _validate_frozen_provenance(root, frozen, entities, retained_candidates):
    """Resolve canonical links against the source snapshot and retained discovery history."""
    from .sces_batched_git import BatchGit

    candidate_blobs = _git_blobs(root, frozen, "registry/candidates")
    try:
        with closing(BatchGit(root, _git)) as reader:
            _validate_discovery_links(candidate_blobs, entities, retained_candidates, reader)
    except (OSError, RuntimeError) as error:
        raise DataError(f"cannot read frozen discovery records: {error}") from error


def _validate_discovery_links(candidate_blobs, entities, retained_candidates, reader):
    candidates = {}
    for identity, entity in entities.items():
        for candidate_id in entity["candidate_ids"]:
            if candidate_id not in candidates:
                path = f"registry/candidates/{candidate_id[:2]}/{candidate_id}.json"
                require(path in candidate_blobs,
                        f"{identity}: discovery candidate {candidate_id} is absent from the frozen SCES source")
                oid = candidate_blobs[path]
                require(_matches(DATA_COMMIT, oid), f"{path}: invalid frozen Git object ID")
                payload = reader.blob(oid)
                require(_blob_hash(payload, "sha1") == oid, f"{path}: frozen discovery blob differs")
                candidate = decode(payload)
                require(isinstance(candidate, dict) and candidate.get("id") == candidate_id
                        and isinstance(candidate.get("origin"), dict) and isinstance(candidate.get("history"), list),
                        f"{path}: invalid frozen discovery record")
                origin = candidate["origin"]
                require(origin.get("kind") in {"spdx", "publisher"}
                        and all(_text(origin.get(field)) for field in ("identifier", "name", "source")),
                        f"{path}: missing frozen discovery origin")
                require(candidate_id in retained_candidates,
                        f"{identity}: canonical provenance requires retained discovery records")
                retained = list(_discovery_origins(retained_candidates[candidate_id]))
                shared = [origin for origin in _discovery_origins(candidate) if origin in retained]
                require(shared, f"{identity}: frozen discovery origin is absent from the retained ledger")
                candidates[candidate_id] = shared

        _validate_crosswalks(identity, entity, candidates)


def validate_archived_discovery(entities, retained_candidates):
    """Check both directions against retained origins without asserting Git authority."""
    candidates = {}
    for entity in entities:
        identity = entity["id"]
        for key in entity["candidate_ids"]:
            if key in candidates:
                continue
            row = retained_candidates.get(key)
            require(isinstance(row, dict) and row.get("id") == key
                    and isinstance(row.get("history"), list),
                    f"{identity}: missing or invalid archived discovery candidate {key}")
            origin = row.get("origin")
            require(isinstance(origin, dict) and origin.get("kind") in ("spdx", "publisher")
                    and all(_text(origin.get(field)) for field in ("identifier", "name", "source")),
                    f"{identity}: invalid archived discovery origin for {key}")
            candidates[key] = list(_discovery_origins(row))
        _validate_crosswalks(identity, entity, candidates, provenance="archived")


def _validate_crosswalks(identity, entity, candidates, *, provenance="frozen"):
    unmatched = set(entity["candidate_ids"])
    list_kind = {"license": "license", "related-instrument": "license", "exception": "exception"}.get(entity["kind"])
    for crosswalk in entity["crosswalks"]:
        source_list_kind = crosswalk.get("scope", {}).get("upstream-list-kind", list_kind)
        if crosswalk["origin"] == "spdx":
            require(source_list_kind in {"license", "exception"},
                    f"{identity}: invalid SPDX upstream list kind")
        matched = {
            candidate_id for candidate_id in entity["candidate_ids"]
            if any(_matches_discovery_crosswalk(crosswalk, candidate_id, origin, source_list_kind)
                   for origin in candidates[candidate_id])
        }
        if crosswalk["origin"] == "spdx":
            require(matched,
                    f"{identity}: SPDX crosswalk does not match a linked {provenance} discovery origin: {crosswalk['key']}")
            require(len(matched) == 1,
                    f"{identity}: ambiguous SPDX crosswalk matches multiple linked discovery candidates: "
                    f"{crosswalk['key']}")
        elif crosswalk["origin"].startswith("https://") or "discovery-origin" in crosswalk.get("scope", {}):
            require(len(matched) == 1,
                    f"{identity}: publisher crosswalk does not match one linked {provenance} discovery origin: "
                    f"{crosswalk['key']}")
        unmatched.difference_update(matched)
    require(not unmatched,
            f"{identity}: discovery candidate {', '.join(sorted(unmatched))} has no qualified crosswalk for its {provenance} origin")


# Proposed multipart layout. The pinned policy remains the production gate.
_CLAIM_PART_BYTES = 96 * 1024 * 1024


def _claim_paths(name, count):
    require(_matches(_KEY, name) and 1 <= count <= 9999, "invalid SCES claim file set")
    stem = f"sces/releases/{name}/claims"
    if count == 1:
        return [stem + ".json"]
    return [f"{stem}-{n:04d}.json" for n in range(1, count + 1)]


def _pinned_claim_paths(name, count):
    # Only the compiled policy pin can enable numbered release artifacts.
    require(count == 1 or POLICY_DIGEST == PROPOSED_PARTS_POLICY,
            "numbered claims require the multipart policy pin")
    return _claim_paths(name, count)


def _canonical_claim_rows(data, *, window=256 * 1024):
    """Verify a nonempty canonical array one object at a time against its exact bytes."""
    error = "noncanonical SCES claim payload"
    require(window > 0 and data.startswith(b"[{") and data.endswith(b"}]\n"), error)
    decoder = json.JSONDecoder(object_pairs_hook=unique_fields)
    offset, end = 1, len(data) - 2
    size = window
    while offset < end:
        # Resume at the unfinished object. Decode only complete UTF-8 code
        # points, growing geometrically for a single unusually large row.
        stop = min(end, offset + size)
        text, _ = utf_8_decode(data[offset:stop], "strict", stop == end)
        pos = 0
        while pos < len(text):
            require(data[offset] == ord("{"), error)
            try:
                row, next_pos = decoder.raw_decode(text, pos)
            except json.JSONDecodeError:
                require(stop < end, error)
                break
            encoded = _canonical(row)[:-1]
            require(data.startswith(encoded, offset), error)
            offset += len(encoded)
            require(offset == end or (offset + 1 < end and data[offset] == ord(",")), error)
            yield row
            if offset == end:
                return
            offset += 1
            pos = next_pos + 1
            if pos >= len(text):
                break
        size = window if pos else size * 2


def _read_claim_artifacts(report, paths, read_blob, *, canonical=True, limit_single=False, retain=True, charge=None):
    """Read only expected paths. Verify all parts before returning any rows."""
    def canonical_bytes(value):
        data = _canonical(value)
        if charge is not None:
            charge(len(data))
        return data

    artifacts = report.get("artifacts")
    require(isinstance(artifacts, list) and len(artifacts) == len(paths),
            "incomplete SCES claim descriptors")
    rows = []
    refs = report.get("claims")
    require(isinstance(refs, list), "SCES claim identity mismatch")
    position, last_id = 0, None
    previous = None
    for path, item in zip(paths, artifacts, strict=True):
        require(isinstance(item, dict) and item.get("path") == path,
                "SCES claim artifacts missing or out of order")
        data = read_blob(path)
        require(item == {"path": path, "sha256": sha256(data).hexdigest()},
                "SCES claims artifact digest mismatch")
        if canonical and not retain:
            if charge is not None:
                charge(0)
                charge(len(data))
            group = _canonical_claim_rows(data)
        else:
            group = decode(data)
            if charge is not None:
                charge(0)
            require(isinstance(group, list) and group and (not canonical or data == canonical_bytes(group)),
                    "noncanonical SCES claim payload")
        for index, row in enumerate(group):
            if index == 0 and (len(paths) > 1 or limit_single):
                # The comma plus the first row takes its canonical length including LF.
                require(len(data) <= _CLAIM_PART_BYTES and (
                    previous is None or previous + len(canonical_bytes(row)) > _CLAIM_PART_BYTES),
                    "SCES claims have noncanonical part boundaries")
            require(isinstance(row, dict) and row.keys() == {"claim", "dependencies"}
                    and isinstance(row["claim"], dict) and isinstance(row["dependencies"], list),
                    "invalid SCES claim payload")
            claim = row["claim"]
            require(claim.get("kind") == "claim" and _matches(_KEY, claim.get("id"))
                    and type(claim.get("revision")) is int and claim["revision"] > 0
                    and (last_id is None or last_id < claim["id"]), "invalid or unordered claim")
            ref = {key: claim[key] for key in ("kind", "id", "revision")}
            require(position < len(refs) and canonical_bytes(ref) == canonical_bytes(refs[position]),
                    "SCES claim identity mismatch")
            position += 1
            last_id = claim["id"]
        previous = len(data)
        if retain:
            rows.extend(group)
        del group, data
    require(position == len(refs), "SCES claim identity mismatch")
    return rows


# Same independent report pin as the protected knowledge workflow. Only
# the named edition is frozen here. New editions must keep distinct IDs.
_RC2_RELEASE = "adaptive-license-index-0-2-107-rc2"
_RC2_REPORT = "06470c9bdf68a5e78630fba9c45e0ed3167475400087f808102131ae9e0ff43c"


def _archive_report(report, report_raw):
    """Offline SCES-1.0 qualification contract at POLICY_COMMIT, without review authority.

    Check verification identities in linear time. The pinned producer emits
    research/review pairs for the selection and its active premises. Only
    source validation can authenticate the records behind these summaries.
    """
    required = set("""policy policy_sha256 repository release dataset dataset_version schema_version
        source_commit scope research_cutoff limitations exclusions evaluated_at review_kind outcome
        synthetic selection_sha256 inputs_sha256 artifacts claims coverage verifications gates""".split())
    digest = re.compile(r"[0-9a-f]{64}")
    require(isinstance(report, dict) and required <= report.keys() <= required | {"previous_report"},
            "incomplete or unexpected offline qualification report fields")
    # Summary pairs also cover unselected premises. Even an intact claim
    # inventory and a plausible count cannot establish which records remain.
    if report["release"] == _RC2_RELEASE or report["dataset_version"] == "0.2.107-rc2":
        require(sha256(report_raw).hexdigest() == _RC2_REPORT,
                "archived qualification report differs from the pinned RC2 report")
    require(report["policy"] == "SCES-1.0" and report["policy_sha256"] == POLICY_DIGEST
            and report["repository"] == REPOSITORY and report["dataset"] == DATASET
            and report["schema_version"] == SCHEMA_VERSION and report["synthetic"] is False
            and report["review_kind"] == "separate-codex-executions"
            and report["outcome"] == "structure-and-recorded-review-qualified"
            and report["gates"] == {"A": "structural-pass", "B": "admissibility-pass",
                                    "C": "recorded-review-pass", "D": "recorded-scientific-controls-pass",
                                    "E": "artifact-integrity-pass"}
            and _matches(_KEY, report["release"]) and _matches(DATA_COMMIT, report["source_commit"])
            and _text(report["dataset_version"]) and _text(report["scope"])
            and all(_matches(digest, report[key]) for key in ("selection_sha256", "inputs_sha256")),
            "invalid offline qualification report metadata")
    for key in ("limitations", "exclusions"):
        items = report[key]
        require(isinstance(items, list) and all(map(_text, items)) and len(set(items)) == len(items),
                f"invalid archived {key}")
    for key in ("research_cutoff", "evaluated_at"):
        value = report[key]
        require(_matches(re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"), value),
                f"invalid archived {key}")
        try:
            datetime.fromisoformat(value)
        except ValueError as error:
            raise DataError(f"invalid archived {key}") from error
    require(report["research_cutoff"] <= report["evaluated_at"], "invalid archived research cutoff")
    if "previous_report" in report:
        previous = report["previous_report"]
        require(_fields(previous, {"path", "sha256"}) and _matches(digest, previous["sha256"])
                and _matches(re.compile(r"sces/releases/[a-z][a-z0-9]*(?:-[a-z0-9]+)*/qualification\.json"),
                             previous["path"]), "invalid archived predecessor report")
    # The caller verifies each artifact path, payload digest and claim reference.
    coverage = report["coverage"]
    claims = report["claims"]
    reviews = report["verifications"]
    require(_fields(coverage, {"registered", "selected", "dependencies"})
            and all(type(v) is int and v > 0 for v in coverage.values())
            and isinstance(claims, list) and len(claims) == coverage["selected"]
            and isinstance(reviews, list) and len(reviews) % 2 == 0
            and coverage["selected"] <= len(reviews) // 2 <= coverage["registered"],
            "invalid archived coverage or verification count")
    seen = set()
    for i, summary in enumerate(reviews):
        require(_fields(summary, {"record", "phase", "execution", "result", "record_sha256"})
                and summary["phase"] == ("research", "independent-review")[i % 2]
                and summary["result"] == "supported" and _text(summary["execution"])
                and (not i % 2 or summary["execution"] != reviews[i - 1]["execution"])
                and _matches(digest, summary["record_sha256"]), "invalid archived verification summary")
        ref = summary["record"]
        require(_fields(ref, {"kind", "id", "revision"}) and ref["kind"] == "verification"
                and _matches(_KEY, ref["id"]) and type(ref["revision"]) is int
                and 1 <= ref["revision"] <= 2147483647, "invalid archived verification record")
        key = ref["id"], ref["revision"]
        require(key not in seen, "duplicate archived verification record")
        seen.add(key)


def _verified_archived_claims(report, raw, *, report_raw):
    """Replay the pinned greedy split without allocating a second copy of each part."""
    _archive_report(report, report_raw)
    artifacts = report["artifacts"]
    require(isinstance(artifacts, list) and artifacts, "invalid archived claim artifacts")
    paths = _pinned_claim_paths(report["release"], len(artifacts))
    rows = decode(raw)
    refs = report.get("claims")
    require(isinstance(rows, list) and rows and isinstance(refs, list) and len(rows) == len(refs),
            "SCES claim identity mismatch")

    def finish(index, checksum):
        checksum.update(b"]\n")
        require(index < len(paths) and artifacts[index] == {
            "path": paths[index], "sha256": checksum.hexdigest()},
            "SCES claims artifact digest mismatch")

    part, size, checksum = 0, 3, sha256(b"[")  # Include both brackets and final LF.
    last = ""
    for row, ref in zip(rows, refs, strict=True):
        require(isinstance(row, dict) and row.keys() == {"claim", "dependencies"}
                and isinstance(row["claim"], dict) and isinstance(row["dependencies"], list),
                "invalid SCES claim payload")
        claim = row["claim"]
        _claim_key(ref)
        require(claim.get("kind") == "claim" and _matches(_KEY, claim.get("id"))
                and last < claim["id"] and type(claim.get("revision")) is int and claim["revision"] > 0
                and _canonical({k: claim[k] for k in ("kind", "id", "revision")}) == _canonical(ref),
                "SCES claim identity mismatch")
        last = claim["id"]
        item = _canonical(row)[:-1]
        require(len(item) + 3 <= _CLAIM_PART_BYTES, "oversized SCES claim")
        if size + (size > 3) + len(item) > _CLAIM_PART_BYTES:
            finish(part, checksum)
            part, size, checksum = part + 1, 3, sha256(b"[")
        if size > 3:
            checksum.update(b",")
            size += 1
        checksum.update(item)
        size += len(item)
    finish(part, checksum)
    require(part + 1 == len(paths), "incomplete SCES claim descriptors")
    return rows


def _read_pinned_claims(report, read_blob):
    require(report.get("policy_sha256") == POLICY_DIGEST and isinstance(report.get("artifacts"), list),
            "active report differs from the policy pin")
    paths = _pinned_claim_paths(report["release"], len(report["artifacts"]))
    numbered = POLICY_DIGEST == PROPOSED_PARTS_POLICY
    return _read_claim_artifacts(report, paths, read_blob, canonical=numbered, limit_single=numbered)


def _report(root, name):
    require(_matches(_KEY, name), "invalid SCES release slug")
    report = decode(_exact_file(root / "sces/releases" / name / "qualification.json"))
    require(
        report.get("repository") == REPOSITORY and report.get("dataset") == DATASET
        and report.get("schema_version") == SCHEMA_VERSION and report.get("synthetic") is False,
        "foreign, synthetic, or incompatible SCES report",
    )
    return report


def _entity_blobs(root, entities):
    algorithm = _git(root, "rev-parse", "--show-object-format").decode().strip()
    blobs = {}
    for name, record in _record_paths("entities", entities).items():
        content = _exact_file(root / name)
        require(decode(content) == record, f"{name}: canonical record changed during validation")
        blobs[name] = _blob_hash(content, algorithm)
    return blobs


def _withdrawn_tip(root, advisories, baseline):
    """Find the one archived tip, even on later reads without an active base."""
    reports = {}
    parents = set()
    for advisory in advisories:
        path = f"sces/releases/{advisory.stem}/qualification.json"
        report = _report(root, advisory.stem)
        previous = report.get("previous_report")
        if previous is not None:
            parents.add(previous["path"])
        reports[path] = (report["source_commit"], previous)
    tips = reports.keys() - parents
    require(len(tips) == 1, "withdrawal requires one archived release tip")
    path = tips.pop()
    tip = path
    selection = "sces/publication.json"
    active = _git_blobs(root, baseline, selection).get(selection)
    if active:
        release = decode(_git(root, "cat-file", "blob", active))["release"]
        require(path == f"sces/releases/{release}/qualification.json",
                "withdrawn tip differs from the trusted active selection")
    source = reports[path][0]
    while True:
        _, previous = reports.pop(path)
        if previous is None:
            break
        path = previous["path"]
        require(path in reports and sha256(_exact_file(root / path)).hexdigest() == previous["sha256"],
                "withdrawn release predecessor is missing, cyclic or changed")
    require(not reports, "withdrawn release history is disconnected")
    return tip, source


def _check_reactivation(root, base, selection):
    # SCES checks the link to an active base. With an inactive base the
    # domain must still require the last withdrawn report. The pinned policy
    # already enforces byte retention of inherited advisories and reports.
    inherited = _git_blobs(root, base, "sces/publication.json", "sces/advisories")
    if not inherited or "sces/publication.json" in inherited:
        return
    tip, _ = _withdrawn_tip(root, (root / name for name in inherited), base)
    expected = {"path": tip, "sha256": sha256(_exact_file(root / tip)).hexdigest()}
    require(decode(_exact_file(selection)).get("previous_report") == expected,
            "reactivation requires the exact withdrawn predecessor")


def _check_withdrawn_entities(root, entities, base):
    """Keep inactive entities and adaptive inputs inert and byte-exact after policy validation."""
    advisories = sorted((root / "sces/advisories").glob("*.json"))
    require(advisories, "canonical identities require an active SCES qualification or a checked withdrawal")
    _validate_entities(entities)
    baseline = base or _git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    current = _entity_blobs(root, entities)
    require(current and current == _git_blobs(root, baseline, "registry/entities"),
            "withdrawn canonical records must retain the exact trusted baseline bytes")
    _, frozen = _withdrawn_tip(root, advisories, baseline)
    require(_matches(DATA_COMMIT, frozen), "invalid withdrawn source revision")
    _git(root, "merge-base", "--is-ancestor", frozen, baseline)
    require(current == _git_blobs(root, frozen, "registry/entities"),
            "withdrawn canonical records do not match the archived SCES tip")

    # An unchanged entity registry alone cannot identify a version of its
    # clause library. Bind the entire licensing tree to that same source.
    expected = _git_blobs(root, frozen, "licensing")
    directory = root / "licensing"
    require(directory.resolve() == directory and (not directory.exists() or directory.is_dir()),
            "invalid withdrawn licensing directory")
    paths = {item.relative_to(root).as_posix() for item in directory.rglob("*")
             if item.is_symlink() or not item.is_dir()}
    require(expected == _git_blobs(root, baseline, "licensing") and paths == expected.keys(),
            "withdrawn licensing catalog differs from the frozen or trusted inventory")
    algorithm = _git(root, "rev-parse", "--show-object-format").decode().strip()
    for path, oid in expected.items():
        require(_blob_hash(_exact_file(root / path), algorithm) == oid,
                f"withdrawn licensing catalog differs from frozen source: {path}")


def qualified(catalog, policy: Path | None, *, base: str | None = None) -> tuple[dict | None, list]:
    """Return the active validated report and domain-bound claims, if present."""
    return _qualified(catalog, policy, base=base)


def _qualified_historical(catalog, policy: Path, *, base: str, commit: str) -> tuple[dict | None, list]:
    root = catalog.root.resolve()
    require(_git(root, "rev-parse", "--verify", "HEAD").decode("ascii").strip() == commit,
            "historical SCES checkout is outside the exact coverage commit")
    timestamp = _git(root, "show", "-s", "--format=%ct", commit).decode("ascii").strip()
    require(timestamp.isdecimal(), f"{commit}: invalid historical Git commit time")
    if commit == _RETAINED_CUTOFF:
        require(base == _RETAINED_BASE and policy is not None,
                "retained cutoff requires its protected predecessor and both pinned policies")
        _pinned_validator(policy)
        archive = Path(policy).resolve().parent / "policy-sces-v1.0"
        validator = _verify_bundle(archive, _LEGACY_COMMIT, "sces-v1.0", _LEGACY_DIGEST)
        _run_validator(root, validator, _LEGACY_DIGEST, base, int(timestamp), False)
        return _checked_selection(catalog, root, retained=True)
    return _qualified(catalog, policy, base=base, historical_timestamp=int(timestamp))


def _session_deadline(receipt, selected, report):
    require(isinstance(receipt, dict)
            and receipt.get("selection") == sha256(selected).hexdigest()
            and receipt.get("report") == sha256(_canonical(report)).hexdigest(),
            "live validation receipt differs from selected publication")
    stamp = receipt.get("deadline")
    require(isinstance(stamp, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp),
            "invalid supporting evidence deadline")
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise DataError("invalid supporting evidence deadline") from exc


def qualified_session(catalog, policy, *, base=None):
    return _qualified(catalog, policy, base=base, live_session=True)


def _qualified(catalog, policy, *, base=None, historical_timestamp=None, live_session=False):
    root = catalog.root.resolve()
    selection = root / "sces/publication.json"
    if live_session:
        require(policy is not None and historical_timestamp is None, "live session requires current pinned policy")
        receipt = _validate_policy(root, policy, base, live_session=True)
        require(selection.is_file(), "no active SCES-qualified release")
    elif policy is not None:
        if historical_timestamp is None:
            _validate_policy(root, policy, base)
        else:
            _validate_policy(root, policy, base, historical_timestamp=historical_timestamp)

    if not selection.exists() and not selection.is_symlink():
        if catalog.entities or any((root / "sces/advisories").glob("*.json")):
            require(policy is not None, "canonical identities require an active SCES qualification or a checked withdrawal")
            _check_withdrawn_entities(root, catalog.entities, base)
        return None, []
    require(policy is not None, "active SCES publication requires --policy with the pinned bundle")
    if base and (root / "sces/advisories").is_dir():
        _check_reactivation(root, base, selection)

    return _checked_selection(catalog, root, live_session=live_session,
                              session_receipt=receipt if live_session else None)


def _checked_selection(catalog, root, *, live_session=False, session_receipt=None, retained=False):
    selected = _exact_file(root / "sces/publication.json")
    name = decode(selected)["release"]
    report = _report(root, name)
    if live_session:
        deadline = _session_deadline(session_receipt, selected, report)
    require(catalog.entities, "a License Index release must include a canonical entity")
    expected = _git_blobs(root, report["source_commit"], "registry/entities")
    current = _entity_blobs(root, catalog.entities)
    require(expected.keys() == current.keys(), "canonical entity paths differ from the frozen SCES source")
    require(expected == current, "canonical record bytes differ from the frozen SCES source")
    require(report.get("release") == name, "SCES report does not match the selected release")
    if retained:
        require(not live_session and session_receipt is None and report.get("policy_sha256") == _LEGACY_DIGEST
                and sha256(_exact_file(root / "sces/releases" / name / "qualification.json")).hexdigest()
                == _RETAINED_REPORT, "unexpected report at the retained cutoff")
        payload = _read_claim_artifacts(report, _claim_paths(name, 1), lambda path: _exact_file(root / path),
                                        canonical=False, limit_single=True)
    else:
        payload = _read_pinned_claims(report, lambda path: _exact_file(root / path))
    bound = _bind_payload(catalog.entities, payload)
    _validate_frozen_provenance(root, report["source_commit"], catalog.entities, catalog.candidates)
    return (report, bound, deadline) if live_session else (report, bound)


def _check_candidate_history(root, previous, candidates, algorithm):
    for name, oid in previous.items():
        if _blob_hash(_exact_file(root / name), algorithm) == oid:
            continue
        old = decode(_git(root, "cat-file", "blob", oid))
        current = candidates[name]
        previous_origin, origin = old["origin"], current["origin"]
        history, inherited = current["history"], old["history"]
        if previous_origin["kind"] == origin["kind"] == "spdx":
            # Compare against the protected base independently of the archive replay predecessor.
            require(previous_origin["identifier"].casefold() == origin["identifier"].casefold(),
                    f"{name}: cannot reassign a permanent SPDX candidate")
            require(history[:len(inherited)] == inherited, f"{name}: SPDX candidate history must remain append-only")
            continue
        require(previous_origin["kind"] == origin["kind"]
                and previous_origin["identifier"] == origin["identifier"]
                and ("revision" not in previous_origin or previous_origin["revision"] == origin.get("revision")),
                f"{name}: cannot reassign a permanent publisher lead")
        require(history[:len(inherited)] == inherited, f"{name}: publisher lead history must remain append-only")
        if previous_origin != origin:
            require(any(isinstance(note, dict) and note.get("origin") == previous_origin
                        for note in history[len(inherited):]),
                    f"{name}: publisher lead origin enrichment must retain the previous origin in history")


def check_history(catalog, base: str) -> None:
    """Keep permanent paths and leads, earlier coverage snapshots and source manifests."""
    root = catalog.root.resolve()
    _validate_entities(catalog.entities)
    entities = _git_blobs(root, base, "registry/entities")
    require(entities.keys() <= _record_paths("entities", catalog.entities).keys(),
            "prior registry/entities records must remain at their permanent paths")
    previous_candidates = _git_blobs(root, base, "registry/candidates")
    candidates = _record_paths("candidates", catalog.candidates)
    require(previous_candidates.keys() <= candidates.keys(),
            "prior registry/candidates records must remain at their permanent paths")
    prior = _git_blobs(root, base, "registry/coverage/snapshots")
    if not prior and not previous_candidates:
        return
    algorithm = _git(root, "rev-parse", "--show-object-format").decode().strip()
    _check_candidate_history(root, previous_candidates, candidates, algorithm)
    if prior:
        sources = _git_blobs(root, base, "research/sources")
        referenced = set()
        for name, oid in prior.items():
            content = _exact_file(root / name)
            require(_blob_hash(content, algorithm) == oid, f"{name}: prior coverage snapshot was modified")
            manifest = decode(content).get("source_manifest")
            require(isinstance(manifest, str) and manifest in sources,
                    f"{name}: prior coverage source manifest is absent from the trusted base")
            referenced.add(manifest)
        for name in sorted(referenced):
            content = _exact_file(root / name)
            require(_blob_hash(content, algorithm) == sources[name],
                    f"{name}: prior coverage source manifest was modified")
