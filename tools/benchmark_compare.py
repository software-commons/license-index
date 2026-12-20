"""Check structural Compare invariants over an entire local license inventory."""

from collections import Counter
from functools import lru_cache
from itertools import chain, combinations, product
from pathlib import Path
import argparse
import json
from time import perf_counter

from .licensing_cli import load_knowledge
from .records import Catalog, DataError, ROOT, require
from .selection_engine import SelectionSession, _required_context


def _check_context(left, right, forward, reverse, *, field="context_terms", verified=False):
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
            if a["classification"] == "equivalent_findings":
                fields = ("statement", "predicate", "modality", "conditions", "limitations", "scope")
                terms = [next(t for t in profile[field] if t["topic"] == topic) for profile in (left, right)]
                require(verified and all(k in terms[0] and k in terms[1]
                                         and terms[0][k] == terms[1][k] for k in fields),
                        f"unsupported contextual equivalence for {topic}")


def _check_identity(session, identifier, cells, inspection):
    pair = session.compare_profiles(identifier, identifier)
    require(pair["knowledge_qualification"] == session.snapshot.qualification
            and pair["same_edition"] and pair["left"] == pair["right"]
            and pair["left"]["candidate_id"] == identifier
            and len(pair["rows"]) == len(cells), f"invalid self-comparison for {identifier}")
    for row, cell in zip(pair["rows"], cells, strict=True):
        require(row["left"] == row["right"] == cell and row["attribute_id"] == cell["attribute_id"],
                f"self-comparison evidence differs for {identifier}")
        gap = any(f["state"] in {"unresolved", "not_addressed", "inapplicable"} for f in cell["facts"])
        allowed = {"unresolved"} if gap else {"equivalent_findings", "unresolved"}
        if not cell["facts"]:
            allowed = {"insufficient_evidence"}
        require(row["classification"] in allowed,
                f"false difference or unsupported equivalence for {identifier}, {cell['attribute_id']}")
    for field, result in (("context_terms", "context_comparisons"), ("version_elections", "version_comparisons")):
        require(pair["left"].get(field) == inspection.get(field), f"comparison context differs from source for {identifier}")
        compared = pair.get(result, ())
        _check_context(pair["left"], pair["right"], compared, compared, field=field,
                       verified=session.snapshot.qualification == "selected-sces")
        for term in compared:
            require(term["left"] == term["right"]
                    and term["classification"] in {"equivalent_findings", "unresolved"},
                    f"false contextual difference for {identifier}, {term['topic']}")


_DIRECT_DIFFERENCES = frozenset({"permission_difference", "restriction_difference",
                                  "obligation_difference", "protection_difference"})


def _finding_bounds(facts):
    """Freeze source-side invariants once per profile cell, independent of pair results."""
    if not facts:
        return "missing", None, None
    if any(f.state in {"inapplicable", "unresolved"} for f in facts):
        return "open", None, None
    if any(f.state == "not_addressed" for f in facts):
        return "silence", None, None
    evidence = Counter(
        (f.state, f.projection.get("source_predicate"), tuple(sorted(_required_context(f).items())),
         tuple(f.conditions), f.statement, tuple(f.limitations)) for f in facts)
    single = None
    if len(facts) == 1:
        state, _, scope, conditions, _, _ = next(iter(evidence))
        single = (state, scope, bool(conditions) or state == "conditional")
    return "assessed", evidence, single


def check_population(snapshot, *, progress=None):
    """Always check the entire inventory for acceptance."""
    return _check_pairs(snapshot, None, progress)


def check_affected(snapshot, identifiers, *, progress=None):
    """Recheck every pair touching a changed profile, without claiming full coverage."""
    require(not isinstance(identifiers, str) and identifiers is not None, "provide changed license IDs")
    affected = frozenset(identifiers)
    require(affected, "provide changed license IDs")
    return _check_pairs(snapshot, affected, progress)


def _check_pairs(snapshot, affected, progress):
    session = SelectionSession(snapshot)
    ids = sorted(c.id for c in snapshot.candidates if c.state == "active" and c.kind == "license")
    require(len(ids) == len(set(ids)) and len(ids) >= 2, "need distinct active licenses")
    total = len(ids) * (len(ids) - 1) // 2
    if affected is None:
        pairs = combinations(ids, 2)
        expected = total
    else:
        require(affected.issubset(ids), "expected active canonical license IDs")
        changed = sorted(affected)
        others = [key for key in ids if key not in affected]
        pairs = chain(combinations(changed, 2), product(changed, others))
        expected = total - len(others) * (len(others) - 1) // 2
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
    for identifier in ids:
        _check_identity(session, identifier, cells[identifier], inspections[identifier])
    bounds = {identifier: [_finding_bounds(candidates[identifier].facts.get(key, ())) for key in keys]
              for identifier in ids}
    verified = snapshot.qualification in {"selected-sces", "synthetic"}
    totals = Counter()
    pair_counts = Counter()
    by_attribute = {key: Counter() for key in keys}
    for count, (left, right) in enumerate(pairs, 1):
        forward = session.compare_profiles(left, right)
        reverse = session.compare_profiles(right, left)
        require(forward["knowledge_qualification"] == reverse["knowledge_qualification"] == snapshot.qualification,
                "comparison qualification differs from source")
        for identifier, side in ((left, "left"), (right, "right")):
            require(all(forward[side].get(k) == inspections[identifier].get(k)
                        for k in ("context_terms", "version_elections")),
                    f"comparison context differs from source for {identifier}")
        _check_context(forward["left"], forward["right"], forward.get("context_comparisons", ()),
                       reverse.get("context_comparisons", ()), verified=snapshot.qualification == "selected-sces")
        if any(profile.get("version_elections") for profile in (forward["left"], forward["right"])) or (
                "version_comparisons" in forward or "version_comparisons" in reverse):
            _check_context(forward["left"], forward["right"], forward.get("version_comparisons", ()),
                           reverse.get("version_comparisons", ()), field="version_elections",
                           verified=snapshot.qualification == "selected-sces")
        require(forward["left"]["candidate_id"] == left and forward["right"]["candidate_id"] == right
                and forward["left"] == reverse["right"] and forward["right"] == reverse["left"]
                and not forward["same_edition"] and not reverse["same_edition"],
                f"comparison identity mismatch for {left}, {right}")
        require([r["attribute_id"] for r in forward["rows"]] == keys
                and len(reverse["rows"]) == len(keys), f"incomplete inventory for {left}, {right}")
        for row, other, a, b, (x, first, one), (y, second, two) in zip(
                forward["rows"], reverse["rows"], cells[left], cells[right], bounds[left], bounds[right],
                strict=True):
            require(row["left"] == a and row["right"] == b,
                    f"comparison evidence differs for {left}, {right}, {row['attribute_id']}")
            require(row["left"] == other["right"] and row["right"] == other["left"]
                    and row["attribute_id"] == other["attribute_id"]
                    and row["classification"] == other["classification"]
                    and row["comparison"] == other["comparison"],
                    f"asymmetric comparison for {left}, {right}, {row['attribute_id']}")
            label = row["classification"]
            by_attribute[row["attribute_id"]][label] += 1
            if x == "missing" or y == "missing":
                valid = label == "insufficient_evidence"
            elif x == "open" or y == "open":
                valid = label == "unresolved"
            elif x == "silence" or y == "silence" or not verified:
                valid = label in {"unresolved", "textual_treatment", "edition_label_only"}
            elif label == "equivalent_findings":
                valid = first == second
            elif label in _DIRECT_DIFFERENCES:
                # A categorical contrast requires two different unconditioned
                # states in the same scope. Multiple findings need separate review.
                valid = (one and two and one[1] == two[1] and one[0] != two[0]
                         and not one[2] and not two[2])
            elif label == "conditional_difference":
                valid = (one and two and one[1] == two[1] and (one[2] or two[2])
                         and first != second)
            elif label == "scope_difference":
                valid = (one is None or two is None or one[1] != two[1]) and first != second
            else:
                valid = label in {"unresolved", "textual_treatment", "edition_label_only"}
            if not valid:
                raise DataError(f"unsupported classification {label} for {left}, {right}, {row['attribute_id']}")
        observed = Counter(row["classification"] for row in forward["rows"])
        require(forward["classifications"] == reverse["classifications"] == observed,
                "miscounted comparison classifications")
        totals.update(observed)
        pair_counts.update(observed.keys())
        if progress and count % 10000 == 0:
            progress(count)
    for identifier in ids:
        check_profile(identifier)
    require(count == expected and sum(totals.values()) == count * len(keys),
            "incomplete comparison population")
    require(all(sum(counter.values()) == expected for counter in by_attribute.values()),
            "incomplete per-attribute comparison population")
    return {"revision": snapshot.revision, "qualification": snapshot.qualification,
            "pairs_by_classification": dict(sorted(pair_counts.items())),
            "classifications_by_attribute": {k: dict(sorted(v.items())) for k, v in by_attribute.items()},
            "profile_coverage": snapshot.profile_coverage(),
            "licenses": len(ids), "attributes": len(keys), "pairs": count, "self_comparisons": len(ids),
            "comparisons": sum(totals.values()), "classifications": dict(sorted(totals.items())),
            **({"affected_ids": changed, "unchecked_pairs": total - count} if affected is not None else {}),
            "scope": ("Pairs touching specified profiles only. " if affected is not None else "")
                     + "Structural checks only. No independent accuracy assessment."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--policy", type=Path, help="pinned SCES checkout for a source repository")
    parser.add_argument("--affected", action="append", metavar="CANONICAL_ID",
                        help="development check for pairs touching this profile, repeat for more IDs")
    args = parser.parse_args()
    snapshot, _ = load_knowledge(Catalog(args.root.resolve()), args.policy)
    start = perf_counter()
    report = check_affected(snapshot, args.affected) if args.affected else check_population(snapshot)
    report["seconds_after_loading"] = round(perf_counter() - start, 3)
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
