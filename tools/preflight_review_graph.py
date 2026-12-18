"""Read the active evidence graph from the local preflight spool. No approval path."""

from datetime import datetime, timezone
from hashlib import sha256

from . import review_evidence as review
from .qualification import POLICY_DIGEST, REPOSITORY, _canonical
from .records import DATA_COMMIT, decode, require


def frozen_source(root, candidate):
    raw = review._git(root, "cat-file", "blob", candidate + ":sces/publication.json",
                      limit=review._MAX_EVIDENCE)
    commit = decode(raw)["source_commit"]
    require(isinstance(commit, str) and DATA_COMMIT.fullmatch(commit), "invalid frozen source")
    review._git(root, "merge-base", "--is-ancestor", commit, candidate)
    return commit


class _Files:
    def __init__(self, spool, index, paths):
        self.spool, self.index, self.paths = spool, index, paths

    def read(self, path, limit):
        offset, size, digest = self.index[self.paths[path]]
        require(size <= limit, "oversized preflight input")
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

    def __getitem__(self, key):
        row = decode(self.raw[review._record_path(key)])
        require(review._key(row) == key, "evidence record identity mismatch")
        return row


class _Graph:
    def __init__(self, files, reverse, selected, now):
        self.raw = files
        self.rows = _Rows(files)
        registry = sorted(path for path in files.paths if path.startswith("sces/records/"))
        for path in registry:
            oid = files.paths[path]
            if oid not in reverse:
                reverse[oid] = review._reverse_record(files[path])
        edges, reviews, dispositions, conflicts = review._registry_links(registry, files.paths, reverse)
        self.active = review._active_reviews(selected, self, edges, reviews, dispositions, now)
        self.used, self.artifacts = review._closure(selected, self, edges, self.active, dispositions, conflicts)
        self.edges = edges

    def load(self, keys):
        # Rows are decoded on demand from the verified spool.
        require(all(review._record_path(key) in self.raw.paths for key in keys),
                "missing record in selection graph")


def _payload_digest(graph, selected):
    digest = sha256(b"[")
    for number, identity in enumerate(sorted(selected)):
        if number:
            digest.update(b",")
        row = {"claim": graph.rows[identity],
               "dependencies": [graph.rows[edge] for edge in sorted(graph.edges[identity])]}
        digest.update(_canonical(row)[:-1])
    digest.update(b"]\n")
    return digest.hexdigest()


def _check_reviews(graph, summaries):
    count = 0
    for identity in sorted(graph.active):
        for key in graph.active[identity]:
            row = graph.rows[key]
            expected = {"record": dict(zip(("kind", "id", "revision"), key, strict=True)),
                        "phase": row["phase"], "execution": row["run"]["execution"],
                        "result": row["conclusion"], "record_sha256": graph.raw.digest(review._record_path(key))}
            require(count < len(summaries) and _canonical(summaries[count]) == _canonical(expected),
                    "review summary differs from the evidence")
            count += 1
    require(count == len(summaries), "extra verification summary")


def inspect_selection(spool, index, trees, source):
    current = _Files(spool, index, trees["candidate"])
    frozen = _Files(spool, index, trees["frozen"])
    raw = current.read(review._SELECTION, review._MAX_EVIDENCE)
    selection = decode(raw)
    slug = selection["release"]
    require(review._SLUG.fullmatch(slug) and selection["source_commit"] == source,
            "selection or frozen source changed")
    require(f"sces/advisories/{slug}.json" not in current.paths, "active release withdrawn")
    require(review._ADOPTION in current.paths
            and current.paths[review._ADOPTION] == frozen.paths.get(review._ADOPTION),
            "SCES adoption manifest differs from frozen source")
    adoption = decode(current[review._ADOPTION])
    require(adoption["repository"] == REPOSITORY and adoption["mode"] == "index"
            and adoption["policy"] == "SCES-1.0" and adoption["policy_sha256"] == POLICY_DIGEST,
            "foreign or unpinned evidence")
    stem = f"sces/releases/{slug}/"
    report = decode(current.read(stem + "qualification.json", 64 * 1024**2))
    review._qualification_identity(report, slug)
    review._bind_base_qualification(report, selection, raw)
    require(report.get("previous_report") == selection.get("previous_report"),
            "inconsistent predecessor")
    if "previous_report" in selection:
        predecessor = selection["previous_report"]
        require(current.digest(predecessor["path"]) == predecessor["sha256"], "wrong predecessor digest")
    selected = [review._key(row, "claim") for row in selection["claims"]]
    require(selected and len({item[:2] for item in selected}) == len(selected)
            and sorted(selected) == [review._key(row, "claim") for row in report["claims"]],
            "inconsistent selected claims")
    reverse = {}
    now = datetime.now(timezone.utc)
    graph = _Graph(current, reverse, selected, now)
    _check_reviews(graph, report["verifications"])
    path = stem + "claims.json"
    checksum = current.digest(path)
    require(report["artifacts"] == [{"path": path, "sha256": checksum}]
            and _payload_digest(graph, selected) == checksum, "inconsistent selected payload")
    inputs = {review._record_path(key) for key in graph.used} | set(graph.artifacts) | {review._ADOPTION}
    require(all(current.digest(path) == digest for path, digest in graph.artifacts.items()),
            "wrong selected artifact digest")
    require(review._digest(_canonical({path: current.digest(path) for path in inputs})) == report["inputs_sha256"],
            "selected input digest mismatch")
    require(all(current.paths[path] == frozen.paths.get(path) for path in inputs),
            "selected input differs from frozen tree")
    original = _Graph(frozen, reverse, selected, now)
    require(graph.used == original.used and graph.artifacts == original.artifacts,
            "selected graph differs from frozen source")
    return {"release": slug, "source": source, "selected": len(selected), "reviewed": len(graph.active),
            "records": len(graph.used), "artifacts": len(graph.artifacts),
            "input_bytes": sum(index[current.paths[path]][1] for path in inputs),
            "inputs_sha256": report["inputs_sha256"]}
