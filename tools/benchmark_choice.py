"""Compare scripted profile preferences. Results measure effort, never legal accuracy."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from .licensing_cli import load_knowledge
from .records import Catalog, require
from .selection_engine import SelectionSession


def _preference(target, definition):
    facts = [row for row in target.facts.get(definition.id, ())
             if row.state not in {"unresolved", "not_addressed", "inapplicable"}]
    if facts:
        fact = min(facts, key=lambda row: (row.claim or {}).get("id", ""))
        if (fact.conditions and "conditional" in definition.options
                and fact.state in {"permit", "require", "conditional"}):
            return "conditional", tuple(fact.conditions)
        if fact.state in definition.options:
            return fact.state, ()
    return "no_preference", ()


def _run(snapshot, target, *, fixed=False, desired=None):
    session = SelectionSession(snapshot)
    seen = set()
    trace = []
    progress = session.progress()
    while True:
        question = progress["next_question"]
        if fixed:
            question = session._next_applicability_question()
            if question is None:
                states = {k: answer.state for k, answer in session._active_answers().items()}
                definition = next((item for item in snapshot.definitions
                                   if item.id not in seen and item.applies(states, session.definitions)), None)
                if definition is None:
                    break
                question = {"id": definition.id}
        if question is None:
            break
        key = question["id"]
        require(key not in seen, f"repeated question without a revision: {key}")
        seen.add(key)
        before = progress["candidate_count"]
        combined = False
        followups = []
        if question.get("kind") == "applicability":
            attribute = question["attribute_id"]
            dimension = question["dimension"]
            context = desired.get(attribute) if desired else None
            if context and context in question.get("scope_choices", {}).values():
                progress = session.revise(attribute, session.answers[attribute].state, context=context)
                combined = True
            else:
                values = {fact.applicability.get(dimension, fact.scope.get(dimension))
                          for fact in target.facts.get(attribute, ())}
                # The two trailing menu items are actions, never exact values.
                value = next((v for v in question["options"][:-2] if v in values), None)
                progress = session.answer_applicability(attribute, dimension, value)
        else:
            state, conditions = _preference(target, session.definitions[key])
            context = {}
            if state == "conditional":
                followups.append("conditions")
                wanted = desired.get(key) if desired else None
                if wanted and any(item["conditions"] == conditions and wanted in item["scopes"]
                                  for item in session.condition_set_details(key)):
                    context = wanted
                    combined = True
            if state != "no_preference":
                followups.append("mandatory")
            progress = session.answer(key, state, conditions=conditions, context=context)
        trace.append({"question": key, "before": before, "after": progress["candidate_count"],
                      "combined_scope": combined, "followups": followups})
    result = session.result()
    summary = {"questions": len(trace), "answer_prompts": sum(1 + len(t["followups"]) for t in trace),
               "status": result["status"],
               "complete": result["complete"], "remaining": result["candidate_count"],
               "top_tie": result["top_evidence_tie_count"],
               "no_reduction": sum(row["before"] == row["after"] for row in trace),
               "trace": trace}
    return session, result, summary


def measure(snapshot, identifiers):
    targets = {row.id: row for row in snapshot.candidates if row.kind == "license" and row.state == "active"}
    require(identifiers and len(set(identifiers)) == len(identifiers) and set(identifiers) <= targets.keys(),
            "supply distinct active license candidate IDs")
    started = perf_counter()
    runs = []
    for identifier in identifiers:
        target = targets[identifier]
        run = {"id": identifier, "name": target.name}
        for mode, paired in (("fixed", "fixed_combined"), ("adaptive", "combined")):
            fixed = mode == "fixed"
            original, baseline, run[mode] = _run(snapshot, target, fixed=fixed)
            desired = {row["attribute_id"]: row["context"] for row in baseline["answers"]}
            replay, result, run[paired] = _run(snapshot, target, fixed=fixed, desired=desired)
            require(result == baseline and replay.inspect_candidates() == original.inspect_candidates(),
                    f"{mode} scope shortcut changed the outcome for {identifier}")
        runs.append(run)

    def metrics(field):
        totals = {}
        for mode in ("fixed", "fixed_combined", "adaptive", "combined"):
            counts = [run[mode][field] for run in runs]
            totals[mode] = {"total": sum(counts), "median": median(counts), "worst": max(counts)}
        return totals
    return {"revision": snapshot.revision, "qualification": snapshot.qualification,
            "method": "Scripted preferences from target facts. No mandatory exclusions. "
                      "Combined replay accepts only identical complete contexts. "
                      "Answer prompts include conditions and strength, excluding navigation and edits. "
                      "An unchanged count can conceal ranking changes. No accuracy inference.",
            "population": len(targets), "metrics": metrics("questions"),
            "answer_prompts": metrics("answer_prompts"), "runs": runs,
            "seconds_after_loading": round(perf_counter() - started, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("identifiers", nargs="+")
    args = parser.parse_args()
    snapshot, _ = load_knowledge(Catalog(args.root.resolve()), args.policy.resolve())
    print(json.dumps(measure(snapshot, args.identifiers), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
