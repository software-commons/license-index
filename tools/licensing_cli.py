"""CLI presentation for the evidence-qualified licensing engines."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys

from .licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                  load_category_prompts, load_definitions)
from .records import DataError, decode, encode, require
from .selection_engine import SelectionSession


DEFINITIONS = "licensing/attributes/v1.json"
BINDINGS = "licensing/attribute-bindings/v1.json"
ARCHIVED_SNAPSHOT = "licensing/qualified-snapshot-v1.json"
ARCHIVED_CLAIMS = "licensing/selected-claims-v1.json"
ARCHIVED_ENTITIES = "licensing/qualified-entities-v1.json"
ARCHIVED_MANIFEST = "licensing/qualified-snapshot-manifest-v1.json"
_DEFAULT_OPTION_LABELS = {
    "permit": "Allow this",
    "prohibit": "Do not allow this",
    "restrict": "Restrict this",
    "require": "Make this required",
    "conditional": "Set conditions for this",
    "explicit_absence": "Leave this provision out",
    "no_preference": "No preference; skip",
}


def _checked_offline_clause_provenance(manifest, clauses_raw, entities_raw=None):
    clause_digest = manifest.get("clauses_sha256")
    if clause_digest is None:
        catalog = json.loads(clauses_raw)
        require(not catalog.get("clauses") and not catalog.get("rules")
                and not catalog.get("equivalences"),
                "offline clause catalog integrity check failed")
    else:
        require(sha256(clauses_raw).hexdigest() == clause_digest,
                "offline clause catalog integrity check failed")
    entities_digest = manifest.get("qualified_entities_sha256")
    if entities_digest is None:
        require(entities_raw is None, "offline qualified entity manifest is missing")
        return []
    require(entities_raw is not None and sha256(entities_raw).hexdigest() == entities_digest,
            "offline qualified entity integrity check failed")
    entities = json.loads(entities_raw)
    require(isinstance(entities, list), "invalid offline qualified entities")
    return entities


def _replay_archive(manifest, entities, claims, definitions, bindings, raw):
    """Replay every entity and claim binding without granting policy authority."""
    from .qualification import _bind_payload, _canonical

    report = manifest.get("qualification_report")
    require(isinstance(report, dict) and report.get("release") == manifest["release"]
            and report.get("source_commit") == manifest["source_commit"]
            and report.get("outcome") == "structure-and-recorded-review-qualified"
            and isinstance(claims, list) and claims and entities,
            "offline replay requires a complete qualification report, claims and entities")
    expected = {"path": f"sces/releases/{report['release']}/claims.json",
                "sha256": sha256(_canonical(claims)).hexdigest()}
    require(expected in report["artifacts"], "archived claim artifact differs from the release report")
    by_id = {row["id"]: row for row in entities}
    require(len(by_id) == len(entities), "duplicate archived qualified entity")
    bound = _bind_payload(by_id, claims)
    references = [{k: row["claim"][k] for k in ("kind", "id", "revision")} for row in bound]
    require(references == report["claims"], "archived claim selection differs from the release report")
    snapshot = KnowledgeSnapshot._project_records(
        {"release": report, "claims": bound, "entities": entities},
        definitions, bindings, "archive-observation")
    # Compare against the builder's serialized labels only. Never return them
    # as policy-verified facts just because adjacent archive files agree.
    expected_snapshot = snapshot.to_dict()
    expected_snapshot["qualification"] = "selected-sces"
    for candidate in expected_snapshot["candidates"]:
        for facts in candidate["facts"].values():
            for fact in facts:
                fact["qualification"] = "selected-sces"
    require(encode(expected_snapshot) == raw, "offline snapshot differs from its claim and entity projection")
    return snapshot


def load_knowledge(catalog, policy):
    """Load checked local SCES data or an integrity-checked offline projection."""
    if policy is not None:
        from .distribution import _projection_inputs, _registry_only, qualified_export, validate
        report, claims = validate(catalog, policy=policy)
        require(report, "no active SCES-qualified release")
        require(not _registry_only(catalog.root, report),
                "0.2.71 supports registry lookup only. Adaptive publication is on hold.")
        export = qualified_export(catalog, report, claims)
        inputs = _projection_inputs(catalog.root, report)
        definitions = load_definitions(inputs[DEFINITIONS])
        bindings = load_attribute_bindings(inputs[BINDINGS], report["release"])
        return KnowledgeSnapshot.from_qualified_export(
            export, definitions, validated=True, bindings=bindings,
            bindings_reviewed=True), {
            "questions": inputs[DEFINITIONS], "clauses": inputs["licensing/clauses/v1.json"],
            "release": report, "claims": claims, "entities": export["entities"],
        }
    snapshot_path = catalog.root / ARCHIVED_SNAPSHOT
    manifest_path = catalog.root / ARCHIVED_MANIFEST
    require(snapshot_path.is_file() and manifest_path.is_file(),
            "active publication requires --policy with the pinned SCES checkout; "
            "offline bundles need a checked qualified snapshot")
    questions = (catalog.root / DEFINITIONS).read_bytes()
    bindings_raw = (catalog.root / BINDINGS).read_bytes()
    raw = snapshot_path.read_bytes()
    claims_raw = (catalog.root / ARCHIVED_CLAIMS).read_bytes()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    clause_bytes = (catalog.root / "licensing/clauses/v1.json").read_bytes()
    entities_raw = ((catalog.root / ARCHIVED_ENTITIES).read_bytes()
                    if manifest.get("qualified_entities_sha256") is not None else None)
    entities = _checked_offline_clause_provenance(manifest, clause_bytes, entities_raw)
    require(manifest.get("schema_version") == "1.0.0"
            and manifest.get("status") == "checked-development-projection"
            and manifest.get("sha256") == sha256(raw).hexdigest()
            and manifest.get("selected_claims_sha256") == sha256(claims_raw).hexdigest()
            and manifest.get("definitions_sha256")
            == sha256(questions).hexdigest()
            and manifest.get("bindings_sha256")
            == sha256(bindings_raw).hexdigest(),
            "offline qualified snapshot integrity check failed")
    try:
        claims = decode(claims_raw)
        definitions = load_definitions(questions)
        bindings = load_attribute_bindings(bindings_raw, manifest["release"])
        snapshot = _replay_archive(manifest, entities, claims, definitions, bindings, raw)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as error:
        raise DataError(f"invalid offline projection: {error}") from error
    return snapshot, {"questions": questions, "clauses": clause_bytes,
                      "release": {"release": snapshot.revision},
                      "claims": claims, "entities": entities}


def _answer_actions(path):
    if path is None:
        return []
    raw = sys.stdin.buffer.read() if str(path) == "-" else Path(path).read_bytes()
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError) as error:
        raise DataError(f"invalid answers JSON: {error}") from error
    if isinstance(data, list):
        return data
    require(isinstance(data, dict) and isinstance(data.get("answers"), list),
            "answers must be a list or an object with an answers list")
    return data["answers"]


def _print_line(value=""):
    sys.stdout.buffer.write((value + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def _read_line(prompt):
    _print_line(prompt)
    value = sys.stdin.readline()
    if not value:
        raise EOFError("input ended")
    return value.strip()


def _option_choice(question, response):
    options = question["options"]
    if response.isdecimal() and 1 <= int(response) <= len(options):
        return options[int(response) - 1]
    require(response in options, f"choose one of: {', '.join(options)}")
    return response


def _present_question(question, count):
    _print_line(f"{count} candidates remain under consideration.")
    _print_line(question["question"])
    if question.get("scoped_candidates"):
        _print_line("Some selected evidence applies only in specific contexts; "
                    "your answer may leave those candidates conditional.")
    for number, option in enumerate(question["options"], 1):
        label = question.get("option_labels", {}).get(
            option, _DEFAULT_OPTION_LABELS.get(option, option.replace("_", " ")))
        consequence = question.get("consequences", {}).get(option)
        _print_line(f"  {number}. {label}" + (f" — {consequence}" if consequence else ""))


def _format_selection(result):
    lines = [f"Knowledge release: {result['knowledge_revision']}",
             f"Candidates remaining: {result['candidate_count']} of {result['population_count']}"]
    archived = result.get("knowledge_qualification") == "archive-observation"
    if archived:
        lines.append("Unverified archive observations. Use --policy with the pinned checkout for recommendations.")
    evidence_label = "Archived observation" if archived else "Selected SCES"
    tiers = result["tiers"]
    lines.append("Evidence: " + ", ".join(f"{count} {tier}" for tier, count in tiers.items()))
    if result["status"] == "no_substantive_answers":
        lines.append("No licensing requirement or preference has been recorded.")
    if result.get("next_question") is None and result["candidate_count"] > 1:
        lines.append("No further question can distinguish these candidates using selected evidence.")
    if result["status"] == "no_candidate":
        lines.append("No candidate satisfies every mandatory requirement on selected evidence.")
        if result["conflicting_requirements"]:
            lines.append("Reconsider: " + ", ".join(result["conflicting_requirements"]))
        lines.append("You can revise answers or use license-index generate.")
        return "\n".join(lines)
    recommended = result.get("recommended")
    if recommended:
        lines.append(("Recommended: " if result["unique"] else "Best supported candidate: ")
                     + recommended["name"] + (f" ({recommended['edition']})" if recommended["edition"] else ""))
        lines.append("Identity: " + recommended["id"])
        if recommended["identifiers"]:
            lines.append("Documented SPDX crosswalks: " + ", ".join(recommended["identifiers"]))
        for attribute_id, evaluation in recommended["evaluations"].items():
            if evaluation["outcome"] == "skipped":
                continue
            lines.append(f"{attribute_id}: {evaluation['outcome']} — {evaluation['reason']}")
            for evidence in evaluation["evidence"]:
                claim = evidence.get("claim") or {}
                lines.append(f"  {evidence_label} {claim.get('id', 'unknown')}@{claim.get('revision', '?')}: "
                             + evidence.get("statement", ""))
                mapping = evidence.get("projection", {}).get("mapping_claim")
                if mapping:
                    lines.append(f"  {evidence_label} attribute mapping {mapping['id']}@{mapping['revision']}")
                for limitation in evidence.get("limitations", ()):
                    lines.append("  Limit: " + limitation)
        remaining_terms = {key: value for key, value in recommended.get("known_terms", {}).items()
                           if key not in recommended["evaluations"]}
        for attribute_id, facts in remaining_terms.items():
            for fact in facts:
                claim = fact.get("claim") or {}
                lines.append(f"Other selected term, {attribute_id}: {fact['state']} — "
                             + fact.get("statement", ""))
                lines.append(f"  {evidence_label} {claim.get('id', 'unknown')}@{claim.get('revision', '?')}")
                for condition in fact.get("conditions", ()):
                    lines.append("  Condition: " + condition)
                for limitation in fact.get("limitations", ()):
                    lines.append("  Limit: " + limitation)
        lines.append("Other terms may lack selected evidence; inspect the full license text before use.")
        lines.append(f"Inspect: license-index show --qualified --policy PATH {recommended['id']}")
        if recommended["identifiers"]:
            lines.append("Read provisional explanation, if available: license-index explain "
                         + recommended["identifiers"][0])
        alternative = next((item for item in result.get("alternatives", ())
                            if item.get("identifiers")), None)
        if alternative and recommended["identifiers"]:
            lines.append("Compare provisional profiles: license-index compare "
                         + recommended["identifiers"][0] + " " + alternative["identifiers"][0])
        if recommended["identifiers"]:
            lines.append("Retrieve exact text: license-index text " + recommended["identifiers"][0])
            lines.append("Check installation recipe: license-index add " + recommended["identifiers"][0]
                         + " --dry-run")
    else:
        lines.append("No unique recommendation is justified by the selected evidence.")
        for item in result.get("best_supported", ())[:3]:
            assessed = [f"{key}: {value['outcome']}" for key, value in item["evaluations"].items()
                        if value["outcome"] != "skipped"]
            if assessed:
                lines.append(f"Candidate {item['name']} ({item['id']}) [{item['tier']}]: "
                             + ", ".join(assessed))
                for evaluation in item["evaluations"].values():
                    for evidence in evaluation["evidence"]:
                        claim = evidence.get("claim") or {}
                        if not claim:
                            continue
                        lines.append(f"  {evidence_label} {claim.get('id', 'unknown')}@"
                                     f"{claim.get('revision', '?')}: "
                                     + evidence.get("statement", ""))
                        for condition in evidence.get("conditions", ()):
                            lines.append("  Condition: " + condition)
                        for limitation in evidence.get("limitations", ()):
                            lines.append("  Limit: " + limitation)
    if result["uncertain_alternatives_count"]:
        lines.append(f"{result['uncertain_alternatives_count']} candidates still have material uncertainty.")
    if result["front_runners"] and len(result["front_runners"]) > 1:
        lines.append("Indistinguishable leaders: " + ", ".join(item["name"] for item in result["front_runners"][:10]))
    if result["alternatives"]:
        lines.append("Other candidates: " + ", ".join(
            f"{item['name']} [{item['tier']}]" for item in result["alternatives"][:10]))
        if recommended:
            for item in result["alternatives"][:3]:
                differences = [f"{key}: {value['outcome']}"
                               for key, value in item["evaluations"].items()
                               if value["outcome"] != recommended["evaluations"].get(key, {}).get("outcome")]
                if differences:
                    lines.append(f"Alternative {item['name']}: " + ", ".join(differences))
    return "\n".join(lines)


def choose_command(catalog, args):
    snapshot, _ = load_knowledge(catalog, args.policy)
    session = SelectionSession(snapshot)
    for action in _answer_actions(args.answers):
        require(isinstance(action, dict), "answer action must be an object")
        operation = action.get("action", "answer")
        attribute_id = action.get("attribute_id")
        if operation == "remove":
            session.remove(attribute_id)
        else:
            require(operation in {"answer", "revise"}, f"unknown answer action: {operation}")
            if operation == "revise":
                supplied = {key: action[key] for key in ("strength", "conditions", "context")
                            if key in action}
                session.revise(attribute_id, action.get("state"), **supplied)
            else:
                session.answer(attribute_id, action.get("state"),
                               strength=action.get("strength", "preference"),
                               conditions=action.get("conditions", ()), context=action.get("context"))
    if args.answers is None and not args.json:
        _print_line("Answer with a number or state. Type 'revise ATTRIBUTE STATE [mandatory|preference]', "
                    "'remove ATTRIBUTE', or 'done'.")
        while True:
            question = session.next_question()
            if question is not None:
                _present_question(question, session.progress()["candidate_count"])
                response = _read_line("Choice:")
            elif session.answers:
                _print_line(f"{session.progress()['candidate_count']} candidates remain. "
                            "No further selected question separates them.")
                response = _read_line("Revise an answer, remove it, or type done:")
            else:
                break
            if response == "done":
                break
            if response.startswith("revise "):
                pieces = response.split(maxsplit=3)
                require(len(pieces) in {3, 4},
                        "use: revise ATTRIBUTE STATE [mandatory|preference]")
                prior = session.answers.get(pieces[1])
                require(prior is not None, f"no earlier answer for {pieces[1]}")
                conditions = prior.conditions if pieces[2] == "conditional" else ()
                if pieces[2] == "conditional":
                    detail = _read_line("What exact condition should apply? "
                                        "Leave blank to keep the earlier condition:")
                    if detail:
                        conditions = (detail,)
                progress = session.revise(
                    pieces[1], pieces[2],
                    strength=pieces[3] if len(pieces) == 4 else prior.strength,
                    conditions=conditions,
                )
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            if response.startswith("remove "):
                progress = session.remove(response.split(maxsplit=1)[1])
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            require(question is not None, "type revise, remove, or done")
            state = _option_choice(question, response)
            conditions = ()
            if state == "conditional":
                detail = _read_line("What exact condition should apply? Leave blank if undecided:")
                if detail:
                    conditions = (detail,)
            strength = "preference"
            if state != "no_preference":
                reply = _read_line("Is this mandatory? [y/N]").casefold()
                require(reply in {"", "y", "yes", "n", "no"}, "answer yes or no")
                strength = "mandatory" if reply in {"y", "yes"} else "preference"
            progress = session.answer(question["id"], state, strength=strength,
                                      conditions=conditions)
            _print_line(f"{progress['candidate_count']} candidates remain.")
    result = session.result()
    return result, _format_selection(result)


def generate_command(catalog, args):
    from .generation_engine import GenerationSession
    from .clause_library import ClauseLibrary
    snapshot, provenance = load_knowledge(catalog, args.policy)
    library_data = json.loads(provenance["clauses"])
    library = ClauseLibrary(library_data, selected_claims=provenance["claims"],
                            eligible_entities=provenance.get("entities", ()))
    require(snapshot.qualification != "archive-observation" or not (
        library.clauses or library.rules or library.equivalences),
        "production composition requires a pinned policy checkout")
    session = GenerationSession(
        snapshot, library,
        category_prompts=load_category_prompts(provenance["questions"]),
    )
    for action in _answer_actions(args.answers):
        require(isinstance(action, dict), "answer action must be an object")
        question_id = action.get("question_id", action.get("attribute_id"))
        operation = action.get("action", "answer")
        if operation == "remove":
            session.remove(question_id)
            continue
        require(operation in {"answer", "revise"}, f"unknown generation action: {operation}")
        method = session.revise if operation == "revise" else session.answer
        method(question_id, action.get("decision", action.get("state", action.get("value"))),
               parameters=action.get("parameters"))
    if args.answers is None and not args.json:
        _print_line("Answer with a number or state. Type 'revise QUESTION STATE', "
                    "'remove QUESTION', or 'done' to preview.")

        def apply_revision_command(response):
            if response.startswith("remove "):
                update = session.remove(response.split(maxsplit=1)[1])
            elif response.startswith("revise "):
                pieces = response.split(maxsplit=2)
                require(len(pieces) == 3, "use: revise QUESTION STATE")
                update = session.revise(pieces[1], pieces[2])
            else:
                return False
            for notice in update["new_notifications"]:
                _print_line("Review: " + notice["message"])
            return True

        while True:
            question = session.next_question()
            if question is None:
                if not (session.answers or session.category_answers):
                    break
                response = _read_line("No further question. Revise, remove, or type done:")
                if response == "done":
                    break
                require(apply_revision_command(response),
                        "type revise QUESTION STATE, remove QUESTION, or done")
                continue
            _print_line(question.get("text", question.get("question", "")))
            if question.get("kind") in {"resolution", "unsupported"}:
                targets = question.get("question_ids", ())
                if targets:
                    _print_line("Revise one of: " + ", ".join(targets))
                response = _read_line("Enter 'revise QUESTION STATE', 'remove QUESTION', or 'done':")
                if response == "done":
                    break
                require(apply_revision_command(response),
                        "type revise QUESTION STATE, remove QUESTION, or done")
                continue
            for number, option in enumerate(question.get("options", ()), 1):
                label = question.get("option_labels", {}).get(
                    option, _DEFAULT_OPTION_LABELS.get(option, option.replace("_", " ")))
                _print_line(f"  {number}. {label}")
            response = _read_line("Choice or value (or done):")
            if response == "done":
                break
            if apply_revision_command(response):
                continue
            if question.get("options"):
                decision = _option_choice(question, response)
            elif question.get("type") in {"integer", "number"}:
                try:
                    decision = int(response) if question["type"] == "integer" else float(response)
                except ValueError as error:
                    raise DataError("enter a number for this detail") from error
            else:
                decision = response
            update = session.answer(question["id"], decision)
            for notice in update["new_notifications"]:
                _print_line("Review: " + notice["message"])
    package = session.package()
    result = {"package": package, "next_question": session.next_question(),
              "knowledge_revision": snapshot.revision}
    if args.write:
        if args.archive is not None:
            result["installation"] = session.install_archive(args.archive, force=args.force)
        else:
            result["installation"] = session.install_package(args.output, force=args.force)
    elif args.archive is not None:
        raise DataError("--archive requires --write")
    sections = [f"Generation status: {package['status']}",
                f"Knowledge release: {snapshot.revision}"]
    for name in ("LICENSE", "license.json", "summary.txt", "provenance.json", "review.json"):
        value = package[name]
        sections.append(f"--- {name} ---\n"
                        + (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)))
    if package.get("existing_alternatives"):
        sections.append("Existing qualified alternatives: "
                        + json.dumps(package["existing_alternatives"], ensure_ascii=False))
    if "installation" in result:
        sections.append("Installation: " + json.dumps(result["installation"], ensure_ascii=False))
    return result, "\n\n".join(sections)
