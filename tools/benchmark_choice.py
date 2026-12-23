"""Compare fixed and adaptive interviews using profile preferences or scripted requirements."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

from .licensing_cli import _choose_scope_shortcuts, load_knowledge
from .records import Catalog, decode, require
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


def _fixed_question(session):
    if not session.topics_first:
        scope = session._next_applicability_question()
        if scope is not None:
            return scope
    states = {key: answer.state for key, answer in session._active_answers().items()}
    topic = next(({"id": item.id} for item in session.snapshot.definitions
                  if item.id not in session.answers and item.applies(states, session.definitions)), None)
    return session._next_applicability_question() if session.topics_first and topic is None else topic


def _run(snapshot, target, *, fixed=False, desired=None, shared=False):
    session = SelectionSession(snapshot)
    session.topics_first = shared
    seen = set()
    trace = []
    progress = session.progress()
    while True:
        question = _fixed_question(session) if fixed else progress["next_question"]
        if question is None:
            break
        if session.topics_first and question.get("kind") == "applicability":
            # The checklist may resolve a later topic before the current one.
            # Only accept whole offers that match every individual answer.
            group = next((g for g in session.shared_scopes()
                          if all(desired.get(a["attribute_id"]) == g["context"] for a in g["answers"])), None)
            if group:
                before = progress["candidate_count"]
                progress = session.apply_shared_scope(group)
                trace.append({"question": "apply_shared_scope", "before": before,
                              "after": progress["candidate_count"], "combined_scope": True,
                              "attributes": [a["attribute_id"] for a in group["answers"]], "followups": []})
                continue
            # The checklist displays this question directly. Entering an
            # individual answer returns the interview to immediate scope.
            session.topics_first = False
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
            if context and any(context in commands.values()
                               for commands in _choose_scope_shortcuts(question).values()):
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
    summary["shared_groups"] = sum(t["question"] == "apply_shared_scope" for t in trace)
    return session, result, summary


def measure(snapshot, identifiers, *, topics_first=False):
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
            if topics_first:
                label = "fixed_shared" if fixed else "shared"
                grouped, outcome, run[label] = _run(snapshot, target, fixed=fixed, desired=desired, shared=True)
                require(outcome == baseline and grouped.checkpoint() == original.checkpoint()
                        and grouped.inspect_candidates() == original.inspect_candidates(),
                        f"{mode} shared scope changed the outcome for {identifier}")
        runs.append(run)

    def metrics(field):
        totals = {}
        modes = ("fixed", "fixed_combined", "adaptive", "combined")
        for mode in modes + (("fixed_shared", "shared") if topics_first else ()):
            counts = [run[mode][field] for run in runs]
            totals[mode] = {"total": sum(counts), "median": median(counts), "worst": max(counts)}
        return totals
    return {"revision": snapshot.revision, "qualification": snapshot.qualification,
            "profile_coverage": snapshot.profile_coverage(),
            "method": "Scripted preferences from target facts. No mandatory exclusions. "
                      "Combined replay accepts only identical complete contexts. "
                      "Answer prompts include conditions and strength, excluding navigation and edits. "
                      "The checklist accepts an individual answer directly. No final exit prompt. "
                      "An unchanged count can conceal ranking changes. No accuracy inference.",
            "population": len(targets), "metrics": metrics("questions"),
            "answer_prompts": metrics("answer_prompts"), "runs": runs,
            "shared_groups": metrics("shared_groups"),
            "seconds_after_loading": round(perf_counter() - started, 3)}


def _scenario_run(snapshot, script, *, fixed, group_unsure, group_topics=False, topics_first=False,
                  ask_mandatory=False):
    session = SelectionSession(snapshot)
    session.topics_first = topics_first
    progress = session.progress()
    trace = []
    seen = set()
    while True:
        question = _fixed_question(session) if fixed else progress["next_question"]
        manual = False
        if question is None and ask_mandatory and not fixed:
            # Only use the menu actually displayed at the stopping point.
            # An answer can change eligibility or unlock automatic questions.
            for item in progress["optional_requirements"]:
                wanted = script.get(item["id"])
                if wanted and wanted.get("strength") == "mandatory" and wanted["state"] != "no_preference":
                    question = session.question_for(item["id"])
                    manual = True
                    break
        if question is None:
            break
        key = question["id"]
        require(key not in seen, f"repeated question without a revision: {key}")
        seen.add(key)
        before = progress["candidate_count"]
        decisions = []
        if group_topics and key not in script and question.get("kind") != "applicability":
            menu = session.open_topics()
            keys = [item["id"] for item in menu if item["id"] not in script]
            if key in keys and len(keys) > 2:
                progress = session.skip_topics(keys)
                require(progress["candidate_count"] == before, "no preference changed eligibility")
                trace.append({"question": key, "state": "skip_topics", "attributes": keys,
                              "menu_size": len(menu), "before": before, "after": before})
                continue
        if (topics_first and group_unsure and question.get("kind") == "applicability"
                and (groups := session.scope_checklist())):
            progress = session.leave_scope_uncertain(groups)
            require(progress["candidate_count"] == before, "scope uncertainty changed eligibility")
            trace.append({"question": key, "state": "leave_scope_uncertain", "groups": groups,
                          "attributes": [g["attribute_id"] for g in groups],
                          "before": before, "after": progress["candidate_count"]})
            continue
        if group_unsure and question.get("skippable_dimensions"):
            progress = session.skip_scope(question["attribute_id"], question["skippable_dimensions"])
            state = "skip_scope"
        elif question.get("kind") == "applicability":
            progress = session.answer_applicability(question["attribute_id"], question["dimension"], None)
            state = "unsure"
        else:
            answer = script.get(key, {"state": "no_preference"})
            state = answer["state"]
            progress = session.answer(key, **answer)
            confirmation = session.answers[key].applicability_confirmation
            if confirmation:
                decisions = confirmation if isinstance(confirmation, list) else [confirmation]
        trace.append({"question": key, "state": state, "before": before,
                      **({"manual_request": True} if manual else {}),
                      **({"term_decisions": len(decisions),
                          "grant_rejections": sum(d.get("reject_grant") is True for d in decisions)}
                         if decisions else {}),
                      **({"dimensions": question["skippable_dimensions"]} if state == "skip_scope" else {}),
                      "after": progress["candidate_count"]})
    result = session.result()
    missing = sorted(key for key, answer in script.items()
                     if answer["state"] != "no_preference" and key not in session._active_answers())
    ranked = [(item["id"], item["tier"], item["mandatory_matches"],
               item["preference_matches"], item["preference_conflicts"],
               {k: v["outcome"] for k, v in item["evaluations"].items() if v["outcome"] != "skipped"})
              for item in session.inspect_candidates()]
    requests = sum(t.get("manual_request", False) for t in trace)
    prompts = len(trace) + sum(t["state"] == "skip_topics" for t in trace) + requests
    terms = sum(t.get("term_decisions", 0) for t in trace)
    return ranked, {"questions": sum(len(t.get("attributes", [t["question"]])) for t in trace),
                    "answer_prompts": prompts, "manual_requests": requests, "term_decisions": terms,
                    "grant_rejections": sum(t.get("grant_rejections", 0) for t in trace),
                    "prompts_plus_term_decisions": prompts + terms,
                    "remaining": result["candidate_count"],
                    "status": result["status"], "recommended": (result["recommended"] or {}).get("id"),
                    "top_tie": result["top_evidence_tie_count"], "unasked_requirements": missing,
                    "eliminated": result["population_count"] - result["candidate_count"], "trace": trace}


def _compare_editions(ranked, expected, recommended, top_count):
    leaders = {row[0] for row in ranked[:top_count]}
    by_id = {row[0]: row for row in ranked}
    require(isinstance(expected, dict) and expected and expected.keys() <= by_id.keys(),
            "each reference needs known active candidate IDs")
    comparisons = []
    for identifier, verdict in sorted(expected.items()):
        require(verdict in ("suitable", "conditional", "uncertain", "conflict"),
                "unknown reference verdict")
        _, tier, _, _, _, outcomes = by_id[identifier]
        comparisons.append({"id": identifier, "expected": verdict, "tier": tier,
                            "leading": identifier in leaders,
                            "recommended": identifier == recommended, "outcomes": outcomes})
    return comparisons


def measure_scenarios(snapshot, scenarios, *, group_unsure=False, group_topics=False, references=None,
                      topics_first=False, ask_mandatory=False):
    """Keep missing requirements visible even when a shortened interview gives the same ranking."""
    require(isinstance(scenarios, dict) and scenarios, "supply named answer lists")
    require(references is None or isinstance(references, dict) and references.keys() == scenarios.keys(),
            "reference cases must match the scenario names exactly")
    started = perf_counter()
    runs = []
    definitions = {item.id: item for item in snapshot.definitions}
    for name, answers in scenarios.items():
        require(isinstance(name, str) and name.strip() and isinstance(answers, list) and answers,
                "each scenario needs a name and answers")
        script = {}
        for row in answers:
            require(isinstance(row, dict) and {"attribute_id", "state"} <= row.keys()
                    <= {"attribute_id", "state", "strength", "conditions", "context",
                        "applicability_confirmation"}, "invalid scenario answer fields")
            key = row["attribute_id"]
            require(isinstance(key, str) and key in definitions and key not in script
                    and row["state"] in definitions[key].options, f"unknown, duplicate or invalid answer: {key}")
            script[key] = {k: v for k, v in row.items() if k != "attribute_id"}
        fixed, baseline = _scenario_run(snapshot, script, fixed=True, group_unsure=group_unsure,
                                        group_topics=group_topics, topics_first=topics_first)
        adaptive, observed = _scenario_run(snapshot, script, fixed=False, group_unsure=group_unsure,
                                           group_topics=group_topics, topics_first=topics_first)
        outcomes = {"fixed": (fixed, baseline), "adaptive": (adaptive, observed)}
        if ask_mandatory:
            if any(script[k].get("strength") == "mandatory" for k in observed["unasked_requirements"]):
                outcomes["assisted"] = _scenario_run(
                    snapshot, script, fixed=False, group_unsure=group_unsure,
                    group_topics=group_topics, topics_first=topics_first, ask_mandatory=True)
            else:
                outcomes["assisted"] = adaptive, dict(observed)
        if references is not None:
            for ranking, result in outcomes.values():
                result["comparisons"] = _compare_editions(
                    ranking, references[name], result["recommended"], result["top_tie"])
                result["unreviewed_leader_ids"] = sorted(
                    row[0] for row in ranking[:result["top_tie"]] if row[0] not in references[name])
        runs.append({"id": name, **{mode: result for mode, (_, result) in outcomes.items()},
                     "same_ranking_and_outcomes": fixed == adaptive and all(
                         baseline[k] == observed[k] for k in ("status", "recommended", "top_tie"))})
    metrics = {}
    for mode in (("fixed", "adaptive", "assisted") if ask_mandatory else ("fixed", "adaptive")):
        counts = [run[mode]["questions"] for run in runs]
        prompts = [run[mode]["answer_prompts"] for run in runs]
        narrowing = 0
        removed = sum(run[mode]["eliminated"] for run in runs)
        # Count each exclusion at the prompt that produced it. A topic
        # menu takes two inputs even though the trace has just one row.
        weighted = last = 0
        requirement_prompts = []
        for run in runs:
            position = last_requirement = 0
            for step in run[mode]["trace"]:
                position += 2 if step["state"] == "skip_topics" or step.get("manual_request") else 1
                if step["state"] not in {"no_preference", "skip_topics", "unsure", "skip_scope",
                                         "leave_scope_uncertain"}:
                    last_requirement = position
                excluded = step["before"] - step["after"]
                require(excluded >= 0, "scenario restored candidates without a revision")
                if excluded:
                    narrowing += 1
                    weighted += excluded * position
                    last = max(last, position)
            require(position == run[mode]["answer_prompts"], "scenario prompt accounting mismatch")
            if last_requirement and not run[mode]["unasked_requirements"]:
                requirement_prompts.append(last_requirement)
                run[mode]["last_requirement_prompt"] = last_requirement
            else:
                run[mode]["last_requirement_prompt"] = None
        metrics[mode] = {"total": sum(counts), "median": median(counts), "worst": max(counts),
                         "median_answer_prompts": median(prompts), "worst_answer_prompts": max(prompts),
                         "prompts_with_exclusions": narrowing,
                         "prompts_without_exclusions": sum(prompts) - narrowing,
                         "eliminated_per_answer_prompt": removed / sum(prompts) if sum(prompts) else None,
                         "cases_without_recommendation": sum(run[mode]["recommended"] is None for run in runs),
                         "cases_with_all_requirements": len(requirement_prompts),
                         "median_last_requirement_prompt": median(requirement_prompts) if requirement_prompts else None,
                         **{key: sum(run[mode][key] for run in runs) for key in
                            ("answer_prompts", "manual_requests", "term_decisions", "grant_rejections",
                             "prompts_plus_term_decisions")},
                         "eliminated": removed,
                         "mean_exclusion_prompt": weighted / removed if removed else None,
                         "last_exclusion_prompt": last or None,
                         "eliminated_per_question": removed / sum(counts) if sum(counts) else None}
        if references is not None:
            table = {}
            leading = {}
            recommended = Counter()
            outside = 0
            for run in runs:
                if run[mode]["recommended"] is not None and not any(
                        item["recommended"] for item in run[mode]["comparisons"]):
                    outside += 1
                for item in run[mode]["comparisons"]:
                    verdict = item["expected"]
                    if item["recommended"]:
                        recommended[verdict] += 1
                    leading[verdict] = leading.get(verdict, 0) + int(item["leading"])
                    counts_by_tier = table.setdefault(item["expected"], {})
                    tier = item["tier"]
                    counts_by_tier[tier] = counts_by_tier.get(tier, 0) + 1
            metrics[mode]["tiers_by_reference_verdict"] = table
            metrics[mode]["leading_by_reference_verdict"] = leading
            metrics[mode]["recommended_by_reference_verdict"] = dict(sorted(recommended.items()))
            metrics[mode]["recommendations_outside_reference"] = outside
            groups = [run[mode] for run in runs if run[mode]["top_tie"]]
            metrics[mode]["leader_coverage"] = {
                "leaders": sum(group["top_tie"] for group in groups),
                "outside_reference": sum(len(group["unreviewed_leader_ids"]) for group in groups),
                "cases_with_leaders": len(groups),
                "fully_reviewed_cases": sum(not group["unreviewed_leader_ids"] for group in groups),
            }
    return {"revision": snapshot.revision, "qualification": snapshot.qualification,
            "profile_coverage": snapshot.profile_coverage(),
            "group_unsure": group_unsure, "group_topics": group_topics, "topics_first": topics_first,
            "ask_mandatory": ask_mandatory,
            "method": "Unspecified choices use no preference. Unspecified scope prompts use unsure. "
                      "Counts include scope prompts. Topic menus cost two answer prompts and count every "
                      "selected question. A scope checklist costs one answer prompt and counts each listed topic. "
                      "Bundled term decisions count separately from prompts. Their sum estimates decisions, not keystrokes. "
                      "Assisted interviews count an extra prompt for each manual request. "
                      "Scripted answers bundle strength, context and conditions. A prompt without "
                      "an exclusion can still affect ranking or record uncertainty. "
                      "Equal rankings do not establish legal accuracy.",
            "metrics": metrics, "runs": runs, "seconds_after_loading": round(perf_counter() - started, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--scenarios", type=Path, help="JSON object mapping scenario names to answer lists")
    parser.add_argument("--ask-mandatory", action="store_true",
                        help="Also measure requesting displayed mandatory topics after automatic questions end")
    parser.add_argument("--group-unsure", action="store_true", help="Use skip scope in both scenario orders")
    parser.add_argument("--group-topics", action="store_true", help="Batch three or more unspecified topics")
    parser.add_argument("--topics-first", action="store_true", help="Resolve scope after topics in both orders")
    parser.add_argument("--references", type=Path, help="Verdicts by scenario name and canonical ID")
    parser.add_argument("--compare-population", action="store_true",
                        help="Also check every license pair on the same live selection")
    parser.add_argument("identifiers", nargs="*")
    args = parser.parse_args()
    if args.ask_mandatory and not args.scenarios:
        parser.error("--ask-mandatory requires --scenarios")
    if args.group_unsure and not args.scenarios:
        parser.error("--group-unsure requires --scenarios")
    if args.group_topics and not args.scenarios:
        parser.error("--group-topics requires --scenarios")
    if args.references and not args.scenarios:
        parser.error("--references requires --scenarios")
    references = decode(args.references.read_bytes()) if args.references else None
    require(not args.references or isinstance(references, dict), "supply a reference object")
    if bool(args.identifiers) == bool(args.scenarios):
        parser.error("supply either candidate IDs or --scenarios FILE")
    started = perf_counter()
    snapshot, _ = load_knowledge(Catalog(args.root.resolve()), args.policy.resolve())
    load_seconds = perf_counter() - started
    report = (measure_scenarios(snapshot, decode(args.scenarios.read_bytes()), group_unsure=args.group_unsure,
                                group_topics=args.group_topics, references=references, topics_first=args.topics_first,
                                ask_mandatory=args.ask_mandatory)
              if args.scenarios else measure(snapshot, args.identifiers, topics_first=args.topics_first))
    if args.compare_population:
        from .benchmark_compare import check_population
        snapshot.require_current_selection()
        started = perf_counter()
        comparison = check_population(snapshot)
        comparison["seconds_after_loading"] = round(perf_counter() - started, 3)
        require(all(report[k] == comparison[k] for k in ("revision", "qualification", "profile_coverage")),
                "Choose and Compare benchmark selections differ")
        report = {"choose": report, "compare": comparison, "shared_load_seconds": round(load_seconds, 3)}
    output = json.dumps(report, sort_keys=True, indent=2)
    snapshot.require_current_selection()
    print(output)


if __name__ == "__main__":
    main()
