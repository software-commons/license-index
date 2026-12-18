"""Locate missing clause expressions using the same inventory as Choose and Generate."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .clause_library import ClauseLibrary
from .generation_engine import GenerationSession
from .licensing_cli import _offered_generation_scopes, load_knowledge
from .records import Catalog, require, unique_fields


def measure(snapshot, library, context):
    """Count each edition and attribute once. Never infer a user's desired terms."""
    require(snapshot.qualification == ("synthetic" if library.synthetic else "selected-sces"),
            "generation coverage requires matched selected knowledge or synthetic fixtures")
    session = GenerationSession(snapshot, library, context=context, allow_synthetic=library.synthetic)
    session._require_selected_library()
    available = library.available_expressions(session.context)
    totals = Counter()
    gaps = Counter()
    profiles = []
    for entry in sorted(snapshot.candidates, key=lambda item: item.id):
        if entry.kind != "license" or entry.state != "active":
            continue
        cells = {}
        for definition in snapshot.definitions:
            key = definition.id
            facts = entry.facts.get(key, ())
            if not facts:
                status = "missing"
            elif len(facts) > 1:
                status = "multiple_findings"
            elif facts[0].state in {"unresolved", "not_addressed", "inapplicable"}:
                status = facts[0].state
            else:
                state = facts[0].state
                if state not in definition.options:
                    status = "no_direct_option"
                elif (key, state) not in available:
                    status = "no_expression"
                else:
                    status = "label_only"
                if status != "label_only":
                    gaps[status, key, state] += 1
            totals[status] += 1
            cells[key] = {"status": status, "findings": [
                {"state": fact.state, "conditional": bool(fact.conditions) or fact.state == "conditional",
                 "source_predicate": fact.projection.get("source_predicate"),
                 "claim": dict(fact.claim) if fact.claim else None}
                for fact in facts]}
        profiles.append({"id": entry.id, "name": entry.name, "edition": entry.edition,
                         "cells": cells})
    return {
        "knowledge_revision": snapshot.revision, "qualification": session.knowledge_qualification,
        "catalog_revision": library.knowledge_revision, "context": dict(session.context),
        "offered_scopes": [dict(scope) for scope in _offered_generation_scopes(library)],
        "question_vocabulary_qualification": session.question_vocabulary_qualification,
        "population": len(profiles), "attribute_count": len(snapshot.definitions),
        "available_expressions": sorted(available), "cell_counts": dict(totals),
        "gaps": [{"status": status, "attribute": key, "state": state, "editions": count}
                 for (status, key, state), count in sorted(gaps.items(), key=lambda x: (-x[1], x[0]))],
        "profiles": profiles,
        "limits": "Label matches are research leads only. The context filters reusable wording. "
                  "Profile findings retain their own scopes. No condition, joint composition, "
                  "legal equivalence or draft readiness is established.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--context", required=True, help="Generate scope as a JSON object")
    args = parser.parse_args()
    context = json.loads(args.context, object_pairs_hook=unique_fields)
    require(isinstance(context, dict) and context, "supply a nonempty generation scope")
    snapshot, provenance = load_knowledge(Catalog(args.root.resolve()), args.policy.resolve())
    library = ClauseLibrary(json.loads(provenance["clauses_bytes"]),
                            selected_claims=provenance["claims"], eligible_entities=provenance["entities"])
    print(json.dumps(measure(snapshot, library, context), sort_keys=True))


if __name__ == "__main__":
    main()
