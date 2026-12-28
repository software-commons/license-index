"""Stage exact SCES release bytes for separate owner authorization."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import re
import stat
import sys
from zipfile import ZipFile

from .distribution import COVERAGE, DATA_DIRECTORIES, archive_entry, validate, validate_build_destination
from .atomic_file import InstallError, write_license
from .qualification import (
    POLICY_COMMIT, POLICY_DIGEST, _blob_hash, _canonical, _exact_file, _git, _git_blobs,
    _pinned_validator, _read_pinned_claims,
)
from .records import Catalog, DATA_COMMIT, DataError, ROOT, decode, encode, local_path, require

CONTRACTS_PATH = "evidence/v1/contracts.schema.json"
CONTRACTS_SHA256 = "574956395247de677332da8e2cec19453bd34cf0497b40c31280b202cfd8630c"
CONTRACTS_ASSET = "sces-contracts.schema.json"
SELECTION_PATH = "sces/publication.json"
REPORT_FIELDS = ("repository", "release", "dataset", "dataset_version", "schema_version", "source_commit",
                 "policy_sha256", "selection_sha256")
REQUEST_STATUS = "awaiting-separate-release-authorization"
CHECKSUMS = "SHA256SUMS"
FIXED_ASSETS = {"qualification.json", CONTRACTS_ASSET, CHECKSUMS}
ARCHIVE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.zip", re.ASCII | re.IGNORECASE)
GITHUB_ASSET_LIMIT = 2 * 1024 ** 3


def valid_archive_name(name):
    return isinstance(name, str) and ARCHIVE_NAME.fullmatch(name) is not None


def valid_archive_size(size):
    return type(size) is int and 0 < size < GITHUB_ASSET_LIMIT


def checksum_listing(assets):
    return "".join(f"{sha256(content).hexdigest()}  {name}\n" for name, content in sorted(assets.items())
                   if name != CHECKSUMS).encode("ascii")


def committed_file(root, commit, path):
    require(path in _git_blobs(root, commit, path), f"release input is not a regular committed file: {path}")
    committed = _git(root, "show", f"{commit}:{path}")
    require(_exact_file(root / path) == committed, f"release input differs from the candidate commit: {path}")
    return committed


def verify_candidate_data(root, commit):
    """Reject local-only inputs, including ignored files consumed by a validator."""
    algorithm = _git(root, "rev-parse", "--show-object-format").decode().strip()
    for section in DATA_DIRECTORIES:
        expected = _git_blobs(root, commit, section)
        directory = root / section
        require(directory.resolve() == directory, f"linked release input directory: {section}")
        paths = {item.relative_to(root).as_posix() for item in directory.rglob("*")
                 if item.is_symlink() or not item.is_dir()}
        require(paths == expected.keys(), f"{section} paths differ from the candidate commit")
        for path, digest in expected.items():
            require(_blob_hash(_exact_file(root / path), algorithm) == digest,
                    f"release input differs from the candidate commit: {path}")

    # Discovery descriptors may point to committed files outside the normal data directories.
    coverage = root / COVERAGE
    manifest = root / "legal-texts/manifest.json"
    references = []
    if coverage.is_file():
        index = decode(_exact_file(coverage))
        references.extend((index["source_manifest"], index["snapshot"]))
    if manifest.is_file():
        references.extend(descriptor["path"] for descriptor in decode(_exact_file(manifest)).values())
    for reference in references:
        path = local_path(root, reference).relative_to(root)
        if path.parts[0] not in DATA_DIRECTORIES:
            committed_file(root, commit, path.as_posix())


def policy_schema(policy):
    """Bind the staged schema to the same pinned manifest as the validator."""
    root = Path(policy).resolve()
    manifest = decode(_exact_file(root / "evidence/v1/policy.json"))
    files = manifest["files"]
    require(sha256(_canonical(files)).hexdigest() == POLICY_DIGEST, "SCES schema manifest is outside the policy pin")
    schema = _exact_file(root / CONTRACTS_PATH)
    require(sha256(schema).hexdigest() == files[CONTRACTS_PATH] == CONTRACTS_SHA256,
            "SCES schema bytes differ from the policy pin")
    return schema


def _require_current(deadline):
    require(datetime.now(timezone.utc) <= deadline,
            "release evidence has passed its revalidation deadline. Qualify again.")


def _check_request(policy, deadline):
    _pinned_validator(policy)
    _require_current(deadline)


def collect(catalog, policy, base, *, checked=None):
    root = catalog.root.resolve()
    publication_commit = _git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    require(DATA_COMMIT.fullmatch(publication_commit), "expected a full publication candidate commit")
    require(isinstance(base, str) and DATA_COMMIT.fullmatch(base) and base != publication_commit,
            "use a full trusted predecessor SHA distinct from the candidate commit")
    _git(root, "merge-base", "--is-ancestor", base, publication_commit)
    verify_candidate_data(root, publication_commit)
    if SELECTION_PATH not in _git_blobs(root, publication_commit, SELECTION_PATH):
        # Only a fully validated inactive registry may produce the exact refusal
        # accepted by CI. A live session always requires supporting deadlines.
        require(checked is None, "active selection disappeared between replicas")
        report, claims = validate(catalog, base=base, policy=policy)
        require(report is None and not claims, "unexpected active qualification without a selection")
        require(_git(root, "rev-parse", "--verify", "HEAD").decode().strip() == publication_commit,
                "the candidate commit changed during withdrawal validation")
        verify_candidate_data(root, publication_commit)
        raise DataError("no active SCES-qualified release to stage")
    report, claims, deadline = (checked if checked is not None else
                                validate(catalog, base=base, policy=policy, live_session=True))
    require(report, "no active SCES-qualified release in live staging session")
    _require_current(deadline)

    selection_bytes = committed_file(root, publication_commit, SELECTION_PATH)
    selection = decode(selection_bytes)
    stem = f"sces/releases/{report['release']}"
    report_bytes = committed_file(root, publication_commit, f"{stem}/qualification.json")
    assets = {}

    def collect_claims(path):
        raw = committed_file(root, publication_commit, path)
        assets[path.rsplit("/", 1)[1]] = raw
        return raw

    require(decode(report_bytes) == report and _read_pinned_claims(report, collect_claims) == claims,
            "committed release artifacts differ from the checked release")
    require(set(_git_blobs(root, publication_commit, stem)) ==
            {f"{stem}/qualification.json", *(f"{stem}/{name}" for name in assets)},
            "unexpected committed release files")
    require(selection["release"] == report["release"]
            and selection["source_commit"] == report["source_commit"]
            and sha256(selection_bytes).hexdigest() == report["selection_sha256"]
            and report["policy_sha256"] == POLICY_DIGEST,
            "release selection, payload, and qualification report do not match")
    require(_git(root, "rev-parse", "--verify", "HEAD").decode().strip() == publication_commit,
            "the candidate commit changed during release validation")
    verify_candidate_data(root, publication_commit)

    assets["qualification.json"] = report_bytes
    assets[CONTRACTS_ASSET] = policy_schema(policy)
    assets[CHECKSUMS] = checksum_listing(assets)
    metadata = {key: report[key] for key in REPORT_FIELDS}
    metadata.update({
        "status": REQUEST_STATUS,
        "evidence_deadline": deadline.astimezone(timezone.utc).isoformat(),
        "publication_candidate_commit": publication_commit,
        "history_base_commit": base,
        "policy_commit": POLICY_COMMIT,
        "assets": [{"path": name, "bytes": len(content), "sha256": sha256(content).hexdigest()}
                   for name, content in sorted(assets.items())],
    })
    return assets, metadata, (report, claims, deadline)


def _package(target, assets, metadata, deadline):
    _require_current(deadline)
    archive = BytesIO()
    with ZipFile(archive, "w") as bundle:
        for name, content in sorted(assets.items()):
            archive_entry(bundle, name, content)
    content = archive.getvalue()
    require(valid_archive_size(len(content)), "release ZIP exceeds the GitHub attachment size limit")
    write_license(target, content, before_publish=lambda _: _require_current(deadline))
    request = {**metadata, "archive": {
        "name": target.name, "bytes": len(content), "sha256": sha256(content).hexdigest(),
    }}
    return request, content


def _file_state(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _recheck_staged_files(states):
    # A previous replica may have changed while a later one was being read.
    for path, (state, opened) in states.items():
        try:
            require(_file_state(path.lstat()) == state, f"staged ZIP changed: {path}")
            with path.open("rb") as stream:
                require(_file_state(os.fstat(stream.fileno())) == opened,
                        f"staged ZIP changed: {path}")
        except OSError as exc:
            raise DataError(f"cannot recheck staged ZIP: {path}") from exc


def _verify_staged_files(paths, request):
    """Check the actual output files, including edits during replica collection."""
    expected = request["archive"]
    states = {}
    identities = set()
    for path in paths:
        try:
            before = path.lstat()
            require(stat.S_ISREG(before.st_mode) and before.st_size == expected["bytes"],
                    f"invalid staged ZIP: {path}")
            identity = (before.st_dev, before.st_ino)
            require(identity not in identities, "replicas share a staged ZIP file")
            identities.add(identity)
            digest = sha256()
            with path.open("rb") as stream:
                state = _file_state(before)
                # On Windows lstat and fstat can expose different ctime values.
                # Compare each clock against its own snapshot.
                opened = _file_state(os.fstat(stream.fileno()))
                require(opened[:-1] == state[:-1], f"staged ZIP replaced: {path}")
                remaining = before.st_size
                while remaining:
                    block = stream.read(min(1024 * 1024, remaining))
                    require(block, f"truncated staged ZIP: {path}")
                    digest.update(block)
                    remaining -= len(block)
                require(not stream.read(1), f"extended staged ZIP: {path}")
                require(opened == _file_state(os.fstat(stream.fileno())),
                        f"staged ZIP changed during hashing: {path}")
            states[path] = state, opened
            require(digest.hexdigest() == expected["sha256"] and state == _file_state(path.lstat()),
                    f"staged ZIP differs from the request: {path}")
        except OSError as exc:
            raise DataError(f"cannot verify staged ZIP: {path}") from exc
    _recheck_staged_files(states)
    return states


def stage(catalog, policy, output, base):
    request, deadline, states = _stage(catalog, policy, output, base)
    _check_request(policy, deadline)
    _recheck_staged_files(states)
    return request


def _preflight_output(root, target):
    """Reject unusable destinations before SCES work, without reserving a file."""
    validate_build_destination(root, target)
    # A dry run can inspect a regular file that a new release must never
    # replace. Check both constraints and repeat the real checks at publish.
    write_license(target, b"", dry_run=True)
    if target.exists() or target.is_symlink():
        raise InstallError(f"Release output already exists: {target}")


def _stage(catalog, policy, output, base):
    target = Path(output)
    require(valid_archive_name(target.name), "release staging requires a GitHub-safe ZIP filename")
    _preflight_output(catalog.root, target)
    assets, metadata, checked = collect(catalog, policy, base)
    request, _ = _package(target, assets, metadata, checked[2])
    states = _verify_staged_files((target,), request)
    return request, checked[2], states


def _schema_gate(policy, base, checked, catalog):
    from .schema_check import main as schema_check
    schema_check(["--policy", str(policy), "--base", base], checked=checked, catalog=catalog)


def stage_pair(catalog, policy, first, second, base, *, schema=False):
    """Qualify once, then independently collect and package the same committed inputs."""
    return _stage_pair(catalog, policy, first, second, base, schema=schema)[:2]


def _stage_pair(catalog, policy, first, second, base, *, schema):
    first, second = Path(first), Path(second)
    require(first != second and first.name == second.name and valid_archive_name(first.name),
            "release replicas require distinct paths with one GitHub-safe ZIP filename")
    for target in (first, second):
        _preflight_output(catalog.root, target)
    assets, metadata, checked = collect(catalog, policy, base)
    if schema:
        _schema_gate(policy, base, checked[:2], catalog)
    deadline = checked[2]
    request, first_bytes = _package(first, assets, metadata, deadline)
    # A fresh catalog and a second committed-byte collection must agree with
    # the already qualified result before the independent archive build.
    _check_request(policy, deadline)
    repeated_assets, repeated_metadata, _ = collect(
        Catalog(catalog.root), policy, base, checked=checked,
    )
    require(metadata == repeated_metadata, "release inputs changed between replicas")
    repeated, second_bytes = _package(second, repeated_assets, repeated_metadata, deadline)
    require(first_bytes == second_bytes and encode(request) == encode(repeated),
            "release replicas differ despite identical qualified inputs")
    states = _verify_staged_files((first, second), request)
    _check_request(policy, deadline)
    _recheck_staged_files(states)
    return request, repeated, deadline, states


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new candidate ZIP path")
    parser.add_argument("--policy", required=True, type=Path, help="checkout or archive of the pinned SCES policy")
    parser.add_argument("--base", required=True, help="full SHA of a trusted prior commit")
    parser.add_argument("--root", default=ROOT, type=Path, help="License Index Git checkout")
    args = parser.parse_args(argv)
    try:
        result, deadline, states = _stage(Catalog(args.root), args.policy, args.output, args.base)
        payload = encode(result)
        _check_request(args.policy, deadline)
        _recheck_staged_files(states)
    except (DataError, InstallError, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"stage release: {error}\n")
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
