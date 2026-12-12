"""CLI presentation for the evidence-qualified licensing engines."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys

from .licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                  load_category_prompts, load_definitions)
from .records import DataError, encode, require
from .selection_engine import SelectionSession, _scope_fields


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


def load_knowledge(catalog, policy):
    """Load checked local SCES data or an integrity-checked offline projection."""
    definitions = load_definitions(catalog.root / DEFINITIONS)
    if policy is not None:
        from .distribution import qualified_export, validate
        report, claims = validate(catalog, policy=policy)
        require(report, "no active SCES-qualified release")
        export = qualified_export(catalog, report, claims)
        bindings = load_attribute_bindings(catalog.root / BINDINGS, report["release"])
        return KnowledgeSnapshot.from_qualified_export(
            export, definitions, validated=True, bindings=bindings,
            bindings_reviewed=True), {
            "release": report, "claims": claims, "entities": export["entities"],
        }
    snapshot_path = catalog.root / ARCHIVED_SNAPSHOT
    manifest_path = catalog.root / ARCHIVED_MANIFEST
    require(snapshot_path.is_file() and manifest_path.is_file(),
            "active publication requires --policy with the pinned SCES checkout; "
            "offline bundles need a checked qualified snapshot")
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
            == sha256((catalog.root / DEFINITIONS).read_bytes()).hexdigest()
            and manifest.get("bindings_sha256")
            == sha256((catalog.root / BINDINGS).read_bytes()).hexdigest(),
            "offline qualified snapshot integrity check failed")
    snapshot = KnowledgeSnapshot.from_dict(json.loads(raw), verified_manifest=True)
    load_attribute_bindings(catalog.root / BINDINGS, snapshot.revision)
    require(snapshot.qualification == "selected-sces" and snapshot.revision == manifest.get("release")
            and snapshot.source_commit == manifest.get("source_commit")
            and snapshot.definitions == definitions
            and isinstance(json.loads(claims_raw), list),
            "offline qualified snapshot release mismatch")
    return snapshot, {"release": {"release": snapshot.revision},
                      "claims": json.loads(claims_raw), "entities": entities}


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


def _condition_packages(snapshot, attribute_id):
    """Offer exact selected condition sets; never infer free-text equivalence."""
    packages = {}
    for candidate in snapshot.candidates:
        if candidate.kind != "license" or candidate.state != "active":
            continue
        for fact in candidate.facts.get(attribute_id, ()):
            if not fact.conditions or fact.state not in {"conditional", "permit", "require"}:
                continue
            context = {**fact.applicability,
                       **{key: fact.scope[key] for key in _scope_fields(fact)}}
            key = (fact.conditions, tuple(sorted(context.items())))
            item = packages.setdefault(key, {"conditions": fact.conditions,
                                              "context": context, "examples": []})
            item["examples"].append(candidate.name)
    return [packages[key] for key in sorted(packages, key=lambda row: (len(row[0]), row))]


def _choose_qualified_conditions(snapshot, attribute_id):
    packages = _condition_packages(snapshot, attribute_id)
    if not packages:
        return None
    _print_line("Selected evidence describes these exact sets of conditions. "
                "Choose one only if every condition and its scope matches what you want.")
    for number, package in enumerate(packages, 1):
        _print_line(f"  {number}. Terms found for " + ", ".join(package["examples"][:3]))
        for condition in package["conditions"]:
            _print_line("     • " + condition)
        if package["context"]:
            _print_line("     Applies to: " + "; ".join(
                f"{key.replace('_', ' ')} = {value.replace('-', ' ')}"
                for key, value in sorted(package["context"].items())))
    _print_line("  0. Describe my own condition (it will remain unverified)")
    reply = _read_line("Exact condition set number:")
    require(reply.isdecimal() and 0 <= int(reply) <= len(packages),
            "choose a listed condition set or 0")
    return None if reply == "0" else packages[int(reply) - 1]


def _confirm_qualified_prohibition(snapshot, attribute_id):
    """Ask for an explicit assertion about one exact selected prohibition."""
    packages = []
    seen = set()
    for candidate in snapshot.candidates:
        if candidate.kind != "license" or candidate.state != "active":
            continue
        for fact in candidate.facts.get(attribute_id, ()):
            if (fact.qualification != "selected-sces" or fact.state != "prohibit"
                    or not fact.conditions or fact.claim is None):
                continue
            context = {**fact.applicability,
                       **{key: fact.scope[key] for key in _scope_fields(fact)
                          if key not in fact.applicability}}
            key = (fact.claim["id"], fact.claim["revision"])
            if key in seen:
                continue
            seen.add(key)
            packages.append({"claim": dict(fact.claim), "conditions": list(fact.conditions),
                             "context": context, "example": candidate.name,
                             "provenance": fact.scope.get("provenance")})
    if not packages:
        return None
    _print_line("A selected license term may prohibit this sharing. Confirm applicability only "
                "if you know every listed fact holds for the software and planned activity.")
    for number, package in enumerate(packages, 1):
        _print_line(f"  {number}. {package['example']} — {package['claim']['id']}@"
                    f"{package['claim']['revision']}")
        for key, value in sorted(package["context"].items()):
            _print_line(f"     {key.replace('_', ' ')}: {value.replace('-', ' ')}")
        for condition in package["conditions"]:
            _print_line("     • " + condition)
        if package["provenance"]:
            _print_line("     Source: " + package["provenance"])
    reply = _read_line("Exact term number, or 0 if unconfirmed:")
    require(reply.isdecimal() and 0 <= int(reply) <= len(packages),
            "choose a listed term or 0")
    if reply == "0":
        return None
    package = packages[int(reply) - 1]
    answer = _read_line("Do the exact scope and every condition above apply here? [y/N]").casefold()
    require(answer in {"", "y", "yes", "n", "no"}, "answer yes or no")
    if answer not in {"y", "yes"}:
        return None
    return {key: package[key] for key in ("claim", "conditions", "context")} | {"confirmed": True}


def _format_selection(result):
    lines = [f"Knowledge release: {result['knowledge_revision']}",
             f"Candidates remaining: {result['candidate_count']} of {result['population_count']}"]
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
                lines.append(f"  Selected SCES {claim.get('id', 'unknown')}@{claim.get('revision', '?')}: "
                             + evidence.get("statement", ""))
                mapping = evidence.get("projection", {}).get("mapping_claim")
                if mapping:
                    lines.append(f"  Selected SCES attribute mapping {mapping['id']}@{mapping['revision']}")
                for limitation in evidence.get("limitations", ()):
                    lines.append("  Limit: " + limitation)
        remaining_terms = {key: value for key, value in recommended.get("known_terms", {}).items()
                           if key not in recommended["evaluations"]}
        for attribute_id, facts in remaining_terms.items():
            for fact in facts:
                claim = fact.get("claim") or {}
                lines.append(f"Other selected term, {attribute_id}: {fact['state']} — "
                             + fact.get("statement", ""))
                lines.append(f"  Selected SCES {claim.get('id', 'unknown')}@{claim.get('revision', '?')}")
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
        if result["status"] == "supported_with_uncertainty" and len(result["front_runners"]) == 1:
            leader = result["front_runners"][0]
            lines.append("Evidence-supported leader among assessed candidates: "
                         + leader["name"]
                         + (f" ({leader['edition']})" if leader["edition"] else "")
                         + ". Unresolved candidates may also satisfy your requirements.")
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
                        lines.append(f"  Selected SCES {claim.get('id', 'unknown')}@"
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
                supplied = {key: action[key] for key in ("strength", "conditions", "context",
                                                     "applicability_confirmation")
                            if key in action}
                session.revise(attribute_id, action.get("state"), **supplied)
            else:
                session.answer(attribute_id, action.get("state"),
                               strength=action.get("strength", "preference"),
                               conditions=action.get("conditions", ()), context=action.get("context"),
                               applicability_confirmation=action.get("applicability_confirmation"))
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
                context = dict(prior.context)
                if pieces[2] == "conditional":
                    package = _choose_qualified_conditions(snapshot, pieces[1])
                    if package is not None:
                        conditions = package["conditions"]
                        context = package["context"]
                    else:
                        detail = _read_line("What condition do you want? "
                                            "Leave blank to keep the earlier condition:")
                        if detail:
                            conditions = (detail,)
                        context = {"material": "software"}
                strength = pieces[3] if len(pieces) == 4 else prior.strength
                confirmation = (_confirm_qualified_prohibition(snapshot, pieces[1])
                                if pieces[2] == "permit" and strength == "mandatory" else None)
                progress = session.revise(
                    pieces[1], pieces[2], strength=strength,
                    conditions=conditions, context=context,
                    applicability_confirmation=confirmation,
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
            context = None
            if state == "conditional":
                package = _choose_qualified_conditions(snapshot, question["id"])
                if package is not None:
                    conditions = package["conditions"]
                    context = package["context"]
                else:
                    detail = _read_line("What condition do you want? Leave blank if undecided:")
                    if detail:
                        conditions = (detail,)
            strength = "preference"
            if state != "no_preference":
                reply = _read_line("Is this mandatory? [y/N]").casefold()
                require(reply in {"", "y", "yes", "n", "no"}, "answer yes or no")
                strength = "mandatory" if reply in {"y", "yes"} else "preference"
            confirmation = (_confirm_qualified_prohibition(snapshot, question["id"])
                            if state == "permit" and strength == "mandatory" else None)
            progress = session.answer(question["id"], state, strength=strength,
                                      conditions=conditions, context=context,
                                      applicability_confirmation=confirmation)
            _print_line(f"{progress['candidate_count']} candidates remain.")
    result = session.result()
    return result, _format_selection(result)


def generate_command(catalog, args):
    from .generation_engine import GenerationSession
    from .clause_library import ClauseLibrary
    snapshot, provenance = load_knowledge(catalog, args.policy)
    library_data = json.loads((catalog.root / "licensing/clauses/v1.json").read_text(encoding="utf-8"))
    library = ClauseLibrary(library_data, selected_claims=provenance["claims"],
                            eligible_entities=provenance.get("entities", ()))
    session = GenerationSession(
        snapshot, library,
        category_prompts=load_category_prompts(catalog.root / DEFINITIONS),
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
