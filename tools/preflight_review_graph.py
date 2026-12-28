"""Read publication transitions and active graphs from the verified spool. No approval path."""

from datetime import datetime, timezone
from hashlib import sha256
from time import monotonic

from . import review_evidence as review
from .qualification import (
    POLICY_DIGEST, PROPOSED_PARTS_POLICY, REPOSITORY, _CLAIM_PART_BYTES,
    _canonical, _claim_paths, _read_claim_artifacts,
)
from .records import DATA_COMMIT, decode, require
from .review_payload import CapturedFile


_MAX_HANDOFF_BYTES = 1024 ** 3
_MAX_HANDOFF_FILES = 300_000
_MAX_SINGLE_BYTES = 128 * 1024**2
_MAX_GRAPH_BYTES = 4 * 1024**3
_MAX_GRAPH_SECONDS = 900


class _GraphBudget:
    """Share one deadline and cumulative allowance across every tree and pass."""
    def __init__(self):
        self.deadline = monotonic() + _MAX_GRAPH_SECONDS
        self.used = 0

    def charge(self, size):
        require(monotonic() < self.deadline, "selection graph deadline exceeded")
        self.used += size
        require(self.used <= _MAX_GRAPH_BYTES, "selection graph processing budget exceeded")


def frozen_source_id(root, candidate):
    if not review._selection_tree(root, candidate):
        return None
    raw = review._git(root, "cat-file", "blob", candidate + ":sces/publication.json",
                      limit=review._MAX_EVIDENCE)
    commit = decode(raw)["source_commit"]
    require(isinstance(commit, str) and DATA_COMMIT.fullmatch(commit), "invalid frozen source")
    return commit


def frozen_source(root, candidate):
    commit = frozen_source_id(root, candidate)
    if commit is None:
        return None
    review._git(root, "merge-base", "--is-ancestor", commit, candidate)
    # A clean Git merge can drop a predicate even when the policy digest
    # survives. Reject that before spooling the registry. The full graph
    # still checks both inventories and the bytes of the adoption record.
    entry = review._git(root, "ls-tree", "-z", commit, "--", review._ADOPTION)
    require(entry.startswith(b"100644 blob ") and entry ==
            review._git(root, "ls-tree", "-z", candidate, "--", review._ADOPTION),
            "SCES adoption manifest differs from frozen source")
    return commit


class _Files:
    def __init__(self, spool, index, paths, processing):
        self.spool, self.index, self.paths = spool, index, paths
        self.processing = processing

    def read(self, path, limit):
        offset, size, digest = self.index[self.paths[path]]
        require(size <= limit, "oversized preflight input")
        self.processing.charge(size)
        self.spool.seek(offset)
        data = self.spool.read(size)
        require(len(data) == size and review._digest(data) == digest, "spooled evidence changed")
        return data

    def __getitem__(self, path):
        return self.read(path, review._MAX_BLOB)

    def digest(self, path):
        return self.index[self.paths[path]][2]


class _Rows:
    def __init__(self, raw):
        self.raw = raw
        self.review_fields = None

    def __getitem__(self, key):
        row = decode(self.raw[review._record_path(key)])
        require(review._key(row) == key, "evidence record identity mismatch")
        if self.review_fields is not None and key[0] == "verification":
            execution = row["run"]["execution"]
            # Only retain bounded fields from the active pair pass. Long
            # execution IDs and surplus entries use the ordinary spool read.
            if (len(self.review_fields) < 100_000 and isinstance(execution, str)
                    and len(execution) <= 256 and row["phase"] in review._PHASES
                    and row["conclusion"] == "supported"):
                self.review_fields[key] = row["phase"], execution, row["conclusion"]
        return row


def _same_registry(current, frozen):
    """Check both directions, including unselected records that can add reverse links."""
    count = 0
    for path, oid in current.items():
        if path.startswith("sces/records/"):
            if frozen.get(path) != oid:
                return False
            count += 1
    return count == sum(path.startswith("sces/records/") for path in frozen)


class _Graph:
    def __init__(self, files, reverse, selected, now, *, summaries=None):
        self.raw = files
        self.rows = _Rows(files)
        registry = sorted(path for path in files.paths if path.startswith("sces/records/"))
        for path in registry:
            oid = files.paths[path]
            if oid not in reverse:
                reverse[oid] = review._reverse_record(files[path])
        edges, reviews, dispositions, conflicts = review._registry_links(registry, files.paths, reverse)
        if summaries is not None:
            self.rows.review_fields = {}
        self.active = review._active_reviews(selected, self, edges, reviews, dispositions, now)
        if summaries is not None:
            fields, self.rows.review_fields = self.rows.review_fields, None
            _check_reviews(self, summaries, fields)
            del fields
        self.used, self.artifacts = review._closure(selected, self, edges, self.active, dispositions, conflicts)
        self.edges = edges

    def load(self, keys):
        # Rows are decoded on demand from the verified spool.
        require(all(review._record_path(key) in self.raw.paths for key in keys),
                "missing record in selection graph")


def _claim_chunks(graph, identity):
    # Same key order and separators as _canonical, retaining one record at a time.
    yield b'{"claim":'
    yield _canonical(graph.rows[identity])[:-1]
    yield b',"dependencies":['
    for position, edge in enumerate(sorted(graph.edges[identity])):
        if position:
            yield b","
        yield _canonical(graph.rows[edge])[:-1]
    yield b"]}"


def _payload_digests(graph, selected, limit, *, budget=_MAX_HANDOFF_BYTES, processing=None):
    # Try appending to a copy. Only a row crossing a boundary needs a second pass.
    digest = sha256(b"[")
    size = 3
    parts = []
    for identity in sorted(selected):
        while True:
            trial = digest.copy()
            length = size
            if size > 3:
                trial.update(b",")
                length += 1
            for chunk in _claim_chunks(graph, identity):
                if processing is not None:
                    processing.charge(len(chunk))
                length += len(chunk)
                require(length <= budget, "rebuilt claims exceed payload budget")
                if limit is not None and length > limit:
                    break
                trial.update(chunk)
            else:
                digest, size = trial, length
                break
            require(size > 3, "oversized individual claim")
            digest.update(b"]\n")
            parts.append(digest.hexdigest())
            budget -= size
            digest = sha256(b"[")
            size = 3
    digest.update(b"]\n")
    return [*parts, digest.hexdigest()]


def _check_payload(current, slug, artifacts, digests):
    paths = _claim_paths(slug, len(digests))
    stem = f"sces/releases/{slug}/"
    require({path for path in current.paths if path.startswith(stem)}
            == {stem + "qualification.json", *paths}, "incomplete or mixed active release")
    require(artifacts == [{"path": path, "sha256": digest}
                          for path, digest in zip(paths, digests, strict=True)]
            and all(current.digest(path) == digest for path, digest in zip(paths, digests, strict=True)),
            "inconsistent selected payload")


def _check_reviews(graph, summaries, fields):
    count = 0
    for identity in sorted(graph.active):
        for key in graph.active[identity]:
            if key in fields:
                phase, execution, result = fields[key]
            else:
                row = graph.rows[key]
                phase, execution, result = row["phase"], row["run"]["execution"], row["conclusion"]
            expected = {"record": dict(zip(("kind", "id", "revision"), key, strict=True)),
                        "phase": phase, "execution": execution,
                        "result": result, "record_sha256": graph.raw.digest(review._record_path(key))}
            require(count < len(summaries) and _canonical(summaries[count]) == _canonical(expected),
                    "review summary differs from the evidence")
            count += 1
    require(count == len(summaries), "extra verification summary")


def _withdrawals(base, current, inherited, new, *, inactive):
    """Check every bundle on either side of inactivity, or just new advice while active."""
    groups = review._archive_members(inherited)
    paths = {review._archived_report_path(advice)[1] for advice in new}
    require(paths <= groups.keys(), "new withdrawal must identify an inherited release")
    chains, staged = {}, set()
    for path in sorted(groups if inactive else paths):
        members = groups[path]
        require(path in members, "incomplete archived release bundle")
        slug = path.split("/")[2]
        require(review._SLUG.fullmatch(slug) and path == f"sces/releases/{slug}/qualification.json",
                "invalid archived report path")
        advice = f"sces/advisories/{slug}.json"
        require(advice in current.paths, "inactive publication retains a qualification without a withdrawal advisory")
        parts = review._claim_files(path, members)
        report = decode(base.read(path, 64 * 1024**2))
        review._qualification_identity(report, slug, inherited=True)
        require(isinstance(report["dataset"], str) and review._SLUG.fullmatch(report["dataset"]),
                "invalid archived dataset")
        _archived_payload(base, report, parts)
        advisory = decode(current.read(advice, review._MAX_EVIDENCE))
        require(isinstance(advisory, dict) and advisory.keys() == {"report", "affected", "reason", "recorded"}
                and isinstance(advisory["affected"], list), "invalid withdrawal advisory")
        review._check_withdrawal(advisory, path, base.digest(path), report)
        for ref in advisory["affected"]:
            identity = review._key(ref, "claim")
            record = review._record_path(identity)
            require(ref.keys() == {"kind", "id", "revision"} and record in current.paths and
                    review._key(decode(current[record]), "claim") == identity,
                    "withdrawal names a missing or invalid claim")
            if advice in new:
                staged.add(record)
        if advice in new:
            staged.update({advice, *members})
        if inactive:
            digests, predecessors = chains.setdefault(report["dataset"], ({}, {}))
            digests[path] = base.digest(path)
            if "previous_report" in report:
                prior = report["previous_report"]
                require(isinstance(prior, dict) and prior.keys() == {"path", "sha256"}
                        and isinstance(prior["path"], str) and prior["path"] in groups,
                        "invalid archived predecessor")
                predecessors[path] = prior["path"], prior["sha256"]
    tips = {dataset: review._withdrawn_tip(*chain) for dataset, chain in chains.items()}
    return staged, tips


def _withdrawn_tip_files(current, groups, tip):
    # Re-read just the verified advisory from the spool, avoiding retention of
    # every historic affected list while discovering the actual tip.
    advice = f"sces/advisories/{tip.split('/')[2]}.json"
    advisory = decode(current.read(advice, review._MAX_EVIDENCE))
    records = {review._record_path(review._key(ref, "claim")) for ref in advisory["affected"]}
    return {advice, *groups[tip], *records}


def _selected_claims(selection, report):
    selected = [review._key(row, "claim") for row in selection["claims"]]
    require(selected and len({item[:2] for item in selected}) == len(selected)
            and sorted(selected) == [review._key(row, "claim") for row in report["claims"]],
            "inconsistent selected claims")
    return selected


def _check_history(base, current, selection):
    # Retain the exact historical bytes even if replacement descriptors are
    # internally consistent. Only a new active bundle may add release files.
    inherited = {k: v for k, v in base.paths.items() if k != review._SELECTION}
    require(all(current.paths.get(k) == oid for k, oid in inherited.items()),
            "inherited SCES release or advisory changed")
    require(all(review._archived_report_path(k)[1] in inherited for k in inherited
                if k.startswith("sces/advisories/")), "advisory lacks an archived report")
    new = {k for k in current.paths if k.startswith("sces/advisories/") and k not in inherited}
    additions = {k for k in current.paths if k.startswith("sces/releases/") and k not in inherited}
    if selection is None:
        require(not additions, "inactive candidate introduces release files")
    else:
        stem = f"sces/releases/{selection['release']}/"
        require(all(k.startswith(stem) for k in additions)
                and not (additions and any(k.startswith(stem) for k in inherited)),
                "unexpected SCES release additions")
    staged = set()
    if review._SELECTION in base.paths:
        raw = base.read(review._SELECTION, review._MAX_EVIDENCE)
        previous = decode(raw)
        slug = previous["release"]
        require(isinstance(slug, str) and review._SLUG.fullmatch(slug), "invalid base selection")
        path = f"sces/releases/{slug}/qualification.json"
        require(path in inherited, "missing base qualification")
        report = decode(base.read(path, 64 * 1024**2))
        review._bind_base_qualification(report, previous, raw)
        require(("previous_report" in report) == ("previous_report" in previous)
                and report.get("previous_report") == previous.get("previous_report"),
                "inconsistent base predecessor")
        active_advice = f"sces/advisories/{slug}.json"
        require(active_advice not in inherited, "base selection is already withdrawn")
        if selection is not None:
            require(selection["dataset"] == previous["dataset"], "different base dataset")
            if slug == selection["release"]:
                require(base.paths[review._SELECTION] == current.paths[review._SELECTION],
                        "changed existing release selection")
            else:
                require(additions and selection.get("previous_report") ==
                        {"path": path, "sha256": base.digest(path)}, "wrong active predecessor")
        if new or selection is None:
            if active_advice in new:
                _selected_claims(previous, report)
            staged, tips = _withdrawals(base, current, inherited, new, inactive=selection is None)
            if selection is None:
                require(active_advice in new and tips.get(previous["dataset"]) == path,
                        "withdrawal must advise the active dataset tip")
            if active_advice in new:
                # This review-only alias cannot collide with a Git path under sces/.
                current.paths[review._BASE_SELECTION_REVIEW_PATH] = base.paths[review._SELECTION]
                staged.add(review._BASE_SELECTION_REVIEW_PATH)
    else:
        require(not new, "inactive base must have previously advised history")
        _, tips = _withdrawals(base, current, inherited, new, inactive=True)
        groups = review._archive_members(inherited)
        if selection is None:
            require(tips, "inactive review requires verified withdrawal history")
            for tip in tips.values():
                staged.update(_withdrawn_tip_files(current, groups, tip))
        elif selection["dataset"] not in tips:
            require("previous_report" not in selection, "no matching archived predecessor")
        else:
            tip = tips[selection["dataset"]]
            require(selection.get("previous_report") == {"path": tip, "sha256": base.digest(tip)},
                    "reactivation must identify the verified dataset's latest withdrawn qualification report")
            staged.update(_withdrawn_tip_files(current, groups, tip))
    return len(inherited), staged, sorted(new)


def _archived_payload(base, report, paths):
    numbered = report["policy_sha256"] == PROPOSED_PARTS_POLICY
    require(numbered or len(paths) == 1, "legacy predecessor must have one payload")
    ceiling = _CLAIM_PART_BYTES if numbered else _MAX_SINGLE_BYTES
    _read_claim_artifacts(report, paths, lambda name: base.read(name, ceiling),
                          limit_single=numbered, retain=False, charge=base.processing.charge)


def _predecessor(base, selection, policy):
    link = selection["previous_report"]
    require(isinstance(link, dict) and set(link) == {"path", "sha256"}, "invalid predecessor link")
    path = link["path"]
    require(path in base.paths and path.endswith("/qualification.json")
            and base.digest(path) == link["sha256"], "wrong predecessor digest")
    prior = decode(base.read(path, 64 * 1024**2))
    slug = prior["release"]
    require(review._SLUG.fullmatch(slug) and slug != selection["release"]
            and path == f"sces/releases/{slug}/qualification.json"
            and prior["dataset"] == selection["dataset"], "invalid predecessor release")
    if prior["policy_sha256"] == PROPOSED_PARTS_POLICY:
        require(policy == PROPOSED_PARTS_POLICY and prior["repository"] == REPOSITORY
                and prior["policy"] == "SCES-1.0" and prior["synthetic"] is False,
                "invalid proposal predecessor")
    else:
        review._qualification_identity(prior, slug, inherited=True)
        require(len(prior["artifacts"]) == 1, "legacy predecessor must have one payload")
    digests = [item["sha256"] for item in prior["artifacts"]]
    _check_payload(base, slug, prior["artifacts"], digests)
    paths = _claim_paths(slug, len(digests))
    # The first multipart successor inherits a single-file report. Check that
    # payload against the ordered claim references too, before staging it.
    _handoff(base, {path, *paths})
    _archived_payload(base, prior, paths)
    return {path, *paths}


def _handoff(current, paths):
    require(len(paths) <= _MAX_HANDOFF_FILES, "review file count exceeds local limit")
    require(all(path in current.paths for path in paths), "missing selected review file")
    total = sum(current.index[current.paths[path]][1] for path in paths)
    require(total <= _MAX_HANDOFF_BYTES, "review bytes exceed local limit")
    return {path: CapturedFile(current.spool, *current.index[current.paths[path]]) for path in sorted(paths)}


def _capacity(processing):
    processing.charge(0)
    return {"graph_bytes": processing.used, "graph_limit": _MAX_GRAPH_BYTES,
            "handoff_files_limit": _MAX_HANDOFF_FILES, "handoff_bytes_limit": _MAX_HANDOFF_BYTES,
            "single_limit": _MAX_SINGLE_BYTES, "numbered_limit": _CLAIM_PART_BYTES}


def inspect_selection(spool, index, trees, source, *, proposed_parts=False):
    processing = _GraphBudget()
    base = _Files(spool, index, trees["base"], processing)
    current = _Files(spool, index, trees["candidate"], processing)
    require(review._ADOPTION in current.paths, "missing SCES adoption manifest")
    adoption = decode(current[review._ADOPTION])
    policy = PROPOSED_PARTS_POLICY if proposed_parts else POLICY_DIGEST
    require(adoption["repository"] == REPOSITORY and adoption["mode"] == "index"
            and adoption["policy"] == "SCES-1.0" and adoption["policy_sha256"] == policy,
            "foreign or unpinned evidence")
    if review._SELECTION not in current.paths:
        require(source is None and not proposed_parts, "withdrawal requires the installed policy")
        retained, withdrawn, new = _check_history(base, current, None)
        evidence = _handoff(current, withdrawn | {review._ADOPTION})
        return {"release": None, "source": None, "selected": 0, "reviewed": 0,
                "policy_sha256": policy, "proposed_parts": False, "claim_files": 0,
                "records": 0, "artifacts": 0, "retained_files": retained, "withdrawals": new,
                "capacity_v1": _capacity(processing), "input_bytes": 0, "inputs_sha256": None}, evidence
    frozen = _Files(spool, index, trees["frozen"], processing)
    raw = current.read(review._SELECTION, review._MAX_EVIDENCE)
    selection = decode(raw)
    slug = selection["release"]
    require(review._SLUG.fullmatch(slug) and selection["source_commit"] == source,
            "selection or frozen source changed")
    require(f"sces/advisories/{slug}.json" not in current.paths, "active release withdrawn")
    retained, withdrawn, new = _check_history(base, current, selection)
    require(current.paths[review._ADOPTION] == frozen.paths.get(review._ADOPTION),
            "SCES adoption manifest differs from frozen source")
    stem = f"sces/releases/{slug}/"
    report_path = stem + "qualification.json"
    report_bytes = current.read(report_path, 64 * 1024**2)
    report = decode(report_bytes)
    if proposed_parts:
        require(report["release"] == slug and report["repository"] == REPOSITORY
                and report["policy"] == "SCES-1.0" and report["policy_sha256"] == policy
                and report["synthetic"] is False, "invalid proposal report")
    else:
        review._qualification_identity(report, slug)
    review._bind_base_qualification(report, selection, raw)
    require(("previous_report" in report) == ("previous_report" in selection)
            and report.get("previous_report") == selection.get("previous_report"),
            "inconsistent predecessor")
    history = _predecessor(base, selection, policy) if "previous_report" in selection else set()
    selected = _selected_claims(selection, report)
    claims = _claim_paths(slug, len(report["artifacts"]))
    metadata = {review._SELECTION, report_path, *claims}
    fixed = metadata | history | withdrawn | {review._ADOPTION}
    _handoff(current, fixed)
    reverse = {}
    now = datetime.now(timezone.utc)
    require(isinstance(report["verifications"], list), "invalid review summary list")
    graph = _Graph(current, reverse, selected, now, summaries=report["verifications"])
    inputs = {review._record_path(key) for key in graph.used} | set(graph.artifacts) | {review._ADOPTION}
    evidence = _handoff(current, inputs | fixed)
    budget = sum(evidence[path].size for path in claims)
    # Rebuild with the verified policy's layout even when the compiled pin
    # already selects multipart and no diagnostic override was requested.
    limit = _CLAIM_PART_BYTES if policy == PROPOSED_PARTS_POLICY else None
    require(limit is not None or budget <= _MAX_SINGLE_BYTES, "oversized single-file SCES payload")
    digests = _payload_digests(graph, selected, limit, budget=budget, processing=processing)
    _check_payload(current, slug, report["artifacts"], digests)
    require(all(current.digest(path) == digest for path, digest in graph.artifacts.items()),
            "wrong selected artifact digest")
    require(review._digest(_canonical({path: current.digest(path) for path in inputs})) == report["inputs_sha256"],
            "selected input digest mismatch")
    require(all(current.paths[path] == frozen.paths.get(path) for path in inputs),
            "selected input differs from frozen tree")
    # Both trees refer to the same verified spool. Identical record maps,
    # roots and evaluation time imply identical reverse links and closure.
    # Any registry difference requires a fresh traversal even if every
    # selected input above matched (e.g. a conflict only in the frozen tree).
    if not _same_registry(current.paths, frozen.paths):
        original = _Graph(frozen, reverse, selected, now)
        require(graph.used == original.used and graph.artifacts == original.artifacts,
                "selected graph differs from frozen source")
    input_bytes = sum(index[current.paths[path]][1] for path in inputs)
    due = review._selection_deadline({review._SELECTION: raw, report_path: report_bytes},
                                     graph.rows, graph.edges, graph.active, graph.used)
    return {"release": slug, "source": source, "selected": len(selected), "reviewed": len(graph.active),
            "revalidation_due": due,
            "policy_sha256": policy, "proposed_parts": proposed_parts, "claim_files": len(digests),
            "records": len(graph.used), "artifacts": len(graph.artifacts), "retained_files": retained,
            **({"withdrawals": new} if new else {}), "capacity_v1": _capacity(processing),
            "input_bytes": input_bytes,
            "inputs_sha256": report["inputs_sha256"]}, evidence
