"""Check structural Compare invariants over an entire local license inventory."""

from collections import Counter
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import argparse
import json
from time import perf_counter

from .licensing_cli import load_knowledge
from .records import Catalog, ROOT, require
from .selection_engine import SelectionSession


def _check_context(left, right, forward, reverse, *, field="context_terms"):
    """Verify topic membership, claim ownership and symmetry outside scored rows."""
    from collections import defaultdict
    sources = []
    for profile in (left, right):
        terms = defaultdict(list)
        for term in profile.get(field, ()):
            terms[term["topic"]].append(term["claim"])
        sources.append(terms)
    topics = sorted(sources[0].keys() | sources[1].keys())
    require(len(forward) == len(reverse) == len(topics), "incomplete contextual comparison")
    for topic, a, b in zip(topics, forward, reverse):
        require(a["topic"] == b["topic"] == topic
                and a["classification"] == b["classification"]
                and a["left"] == b["right"] == sources[0][topic]
                and a["right"] == b["left"] == sources[1][topic],
                "context topic or evidence differs by direction")
        require(bool(a["left"] and a["right"]) == (a["classification"] != "insufficient_evidence"),
                "one-sided contextual evidence misclassified")
        if a["left"] and a["right"]:
            ambiguous = len(a["left"]) != 1 or len(a["right"]) != 1
            omissions = all(term["predicate"] == "explicit-absence"
                            for profile in (left, right) for term in profile[field]
                            if term["topic"] == topic)
            require(not (ambiguous or omissions) or a["classification"] == "unresolved",
                    "unresolved contextual evidence treated as conclusive")


def check_population(snapshot, *, progress=None):
    session = SelectionSession(snapshot)
    ids = sorted(c.id for c in snapshot.candidates if c.state == "active" and c.kind == "license")
    require(len(ids) == len(set(ids)) and len(ids) >= 2, "need distinct active licenses")
    keys = [d.id for d in snapshot.definitions]
    require(keys and len(set(keys)) == len(keys), "expected distinct attributes")
    # Only this private session shares cell objects. Reports never mutate a cached profile.
    session.inspect_profile = lru_cache(maxsize=len(ids))(session.inspect_profile)
    # Reversal alone cannot detect a consistent swap, omission or substitution.
    # Bind cached cells to the source once, then check each pair against those
    # cells. Repeat the source check at the end to detect cache mutation.
    candidates = {c.id: c for c in snapshot.candidates if c.kind == "license" and c.state == "active"}
    inspections = {key: candidate.inspection_fields() for key, candidate in candidates.items()}

    def check_profile(identifier):
        profile = session.inspect_profile(identifier)
        source = candidates[identifier]
        require(profile["candidate_id"] == identifier and profile["name"] == source.name
                and profile["identifiers"] == list(source.identifiers)
                and [cell["attribute_id"] for cell in profile["cells"]] == keys,
                f"profile identity or inventory differs for {identifier}")
        for cell, definition in zip(profile["cells"], snapshot.definitions, strict=True):
            facts = source.facts.get(definition.id, ())
            require(cell["question"] == definition.question and cell["facts"] == [f.to_dict() for f in facts],
                    f"profile evidence differs for {identifier}, {definition.id}")
        return profile["cells"]

    cells = {identifier: check_profile(identifier) for identifier in ids}
    totals = Counter()
    for count, (left, right) in enumerate(combinations(ids, 2), 1):
        forward = session.compare_profiles(left, right)
        reverse = session.compare_profiles(right, left)
        for identifier, side in ((left, "left"), (right, "right")):
            require(all(forward[side].get(k) == inspections[identifier].get(k)
                        for k in ("context_terms", "version_elections")),
                    f"comparison context differs from source for {identifier}")
        _check_context(forward["left"], forward["right"], forward.get("context_comparisons", ()),
                       reverse.get("context_comparisons", ()))
        if any(profile.get("version_elections") for profile in (forward["left"], forward["right"])) or (
                "version_comparisons" in forward or "version_comparisons" in reverse):
            _check_context(forward["left"], forward["right"], forward.get("version_comparisons", ()),
                           reverse.get("version_comparisons", ()), field="version_elections")
        require(forward["left"]["candidate_id"] == left and forward["right"]["candidate_id"] == right
                and forward["left"] == reverse["right"] and forward["right"] == reverse["left"]
                and not forward["same_edition"] and not reverse["same_edition"],
                f"comparison identity mismatch for {left}, {right}")
        require([r["attribute_id"] for r in forward["rows"]] == keys
                and len(reverse["rows"]) == len(keys), f"incomplete inventory for {left}, {right}")
        for row, other, a, b in zip(forward["rows"], reverse["rows"], cells[left], cells[right], strict=True):
            require(row["left"] == a and row["right"] == b,
                    f"comparison evidence differs for {left}, {right}, {row['attribute_id']}")
            require(row["left"] == other["right"] and row["right"] == other["left"]
                    and row["attribute_id"] == other["attribute_id"]
                    and row["classification"] == other["classification"]
                    and row["comparison"] == other["comparison"],
                    f"asymmetric comparison for {left}, {right}, {row['attribute_id']}")
            if row["classification"] == "equivalent_findings":
                for side in ("left", "right"):
                    facts = row[side]["facts"]
                    require(facts and all(f["state"] not in {"unresolved", "not_addressed", "inapplicable"}
                                          for f in facts), "unresolved comparison called equivalent")
        observed = Counter(row["classification"] for row in forward["rows"])
        require(forward["classifications"] == reverse["classifications"] == observed,
                "miscounted comparison classifications")
        totals.update(observed)
        if progress and count % 10000 == 0:
            progress(count)
    for identifier in ids:
        check_profile(identifier)
    require(count == len(ids) * (len(ids) - 1) // 2 and sum(totals.values()) == count * len(keys),
            "incomplete comparison population")
    return {"revision": snapshot.revision, "qualification": snapshot.qualification,
            "licenses": len(ids), "attributes": len(keys), "pairs": count,
            "comparisons": sum(totals.values()), "classifications": dict(sorted(totals.items())),
            "scope": "Structural checks only. No independent accuracy assessment."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--policy", type=Path, help="pinned SCES checkout for a source repository")
    args = parser.parse_args()
    snapshot, _ = load_knowledge(Catalog(args.root.resolve()), args.policy)
    start = perf_counter()
    report = check_population(snapshot)
    report["seconds_after_loading"] = round(perf_counter() - start, 3)
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
