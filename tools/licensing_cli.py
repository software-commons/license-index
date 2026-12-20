"""CLI presentation for the evidence-qualified licensing engines."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

from .licensing_framework import (KnowledgeSnapshot, load_attribute_bindings,
                                  load_category_prompts, load_definitions)
from .records import DataError, encode, require, unique_fields
from .selection_engine import SelectionSession, _required_context


DEFINITIONS = "licensing/attributes/v1.json"
BINDINGS = "licensing/attribute-bindings/v1.json"
ARCHIVED_SNAPSHOT = "licensing/qualified-snapshot-v1.json"
MAX_EXACT_NUMBER_DIGITS = 1024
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


def _checked_offline_clause_provenance(manifest, clauses_raw, entities_raw=None,
                                       records=None):
    from .clause_records import assemble_clause_catalog, clause_records_digest

    require(isinstance(manifest, dict)
            and isinstance(manifest.get("clauses_sha256"), str)
            and (clause_records_digest(clauses_raw, records) if records
                 else sha256(clauses_raw).hexdigest()) == manifest["clauses_sha256"],
            "offline clause catalog integrity check failed")
    require(entities_raw is not None
            and isinstance(manifest.get("qualified_entities_sha256"), str)
            and sha256(entities_raw).hexdigest() == manifest["qualified_entities_sha256"],
            "offline qualified entity integrity check failed")
    # A matching digest proves byte consistency, not that the catalog header
    # is parseable or has the supported structure.
    assemble_clause_catalog(clauses_raw, records or {})
    entities = json.loads(entities_raw, object_pairs_hook=unique_fields)
    require(isinstance(entities, list), "invalid offline qualified entities")
    return entities


def _replay_archive(manifest, entities, claims, definitions, bindings, raw):
    """Replay every entity and claim binding without granting policy authority."""
    from .qualification import _bind_payload, _canonical

    report = manifest.get("qualification_report")
    require(isinstance(report, dict) and report.get("release") == manifest["release"]
            and report.get("source_commit") == manifest["source_commit"]
            and report.get("outcome") == "structure-and-recorded-review-qualified"
            and isinstance(report.get("artifacts"), list)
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
    snapshot = KnowledgeSnapshot._project_export(
        {"release": report, "claims": bound, "entities": entities},
        definitions, bindings=bindings, bindings_reviewed=True,
        qualification="archive-observation", question_vocabulary_qualification="archive-observation")
    # Compare against the builder's serialized labels only. Never return them
    # as policy-verified facts just because adjacent archive files agree.
    expected_snapshot = snapshot.to_dict()
    expected_snapshot["qualification"] = "selected-sces"
    expected_snapshot["question_vocabulary_qualification"] = "frozen-source-unselected"
    for candidate in expected_snapshot["candidates"]:
        for facts in candidate["facts"].values():
            for fact in facts:
                fact["qualification"] = "selected-sces"
    require(encode(expected_snapshot) == raw, "offline snapshot differs from its claim and entity projection")
    return snapshot


def load_knowledge(catalog, policy):
    """Load checked SCES data or explicitly unverified archive observations."""
    if policy is not None:
        from .clause_records import assemble_clause_catalog
        from .distribution import (legacy_licensing_inputs, licensing_catalog_bytes,
                                   qualified_export, validate)
        report, claims = validate(catalog, policy=policy)
        require(report, "no active SCES-qualified release")
        source_bytes = licensing_catalog_bytes(catalog, report)
        legacy_catalogs = source_bytes is None
        if legacy_catalogs:
            source_bytes = legacy_licensing_inputs(catalog, report, claims)
        records = {name: payload for name, payload in source_bytes.items()
                   if name.startswith("licensing/clauses/")
                   and name != "licensing/clauses/v1.json"}
        clause_header = source_bytes["licensing/clauses/v1.json"]
        clause_bytes = (encode(assemble_clause_catalog(clause_header, records))
                        if records else clause_header)
        definitions = load_definitions(source_bytes[DEFINITIONS])
        export = qualified_export(catalog, report, claims)
        bindings = load_attribute_bindings(source_bytes[BINDINGS], report["release"],
                                           selected_claims=claims)
        return KnowledgeSnapshot._from_pinned_export(
            export, definitions, bindings=bindings,
            bindings_reviewed=True,
            question_vocabulary_qualification=(
                "unqualified-working-tree" if legacy_catalogs else "frozen-source-unselected")), {
            "release": report, "claims": claims, "entities": export["entities"],
            "definitions_bytes": source_bytes[DEFINITIONS],
            "clauses_bytes": clause_bytes,
            "legacy_question_vocabulary": legacy_catalogs,
        }
    from .clause_records import (assemble_clause_catalog, read_clause_record_bytes)
    from .qualification import _exact_file
    from .records import local_path
    snapshot_path = catalog.root / ARCHIVED_SNAPSHOT
    manifest_path = catalog.root / ARCHIVED_MANIFEST
    require(snapshot_path.is_file() and manifest_path.is_file(),
            "active publication requires --policy with the pinned SCES checkout; "
            "offline bundles need a checked qualified snapshot")
    archive_names = (ARCHIVED_SNAPSHOT, ARCHIVED_CLAIMS, ARCHIVED_ENTITIES,
                     ARCHIVED_MANIFEST, DEFINITIONS, BINDINGS,
                     "licensing/clauses/v1.json")
    archived_bytes = {name: _exact_file(local_path(catalog.root, name))
                      for name in archive_names}
    records = read_clause_record_bytes(catalog.root)
    archived_bytes.update(records)
    raw = archived_bytes[ARCHIVED_SNAPSHOT]
    claims_raw = archived_bytes[ARCHIVED_CLAIMS]
    definitions_raw = archived_bytes[DEFINITIONS]
    bindings_raw = archived_bytes[BINDINGS]
    manifest = json.loads(archived_bytes[ARCHIVED_MANIFEST], object_pairs_hook=unique_fields)
    clause_header = archived_bytes["licensing/clauses/v1.json"]
    entities_raw = archived_bytes[ARCHIVED_ENTITIES]
    entities = _checked_offline_clause_provenance(manifest, clause_header, entities_raw,
                                                 records)
    clause_bytes = (encode(assemble_clause_catalog(clause_header, records))
                    if records else clause_header)
    require(isinstance(manifest, dict) and manifest.keys() == {
                "schema_version", "status", "release", "source_commit", "sha256",
                "definitions_sha256", "bindings_sha256", "selected_claims_sha256",
                "qualified_entities_sha256", "clauses_sha256", "qualification_report"}
            and manifest.get("schema_version") == "1.0.0"
            and manifest.get("status") == "checked-development-projection"
            and manifest.get("sha256") == sha256(raw).hexdigest()
            and manifest.get("selected_claims_sha256") == sha256(claims_raw).hexdigest()
            and manifest.get("definitions_sha256")
            == sha256(definitions_raw).hexdigest()
            and manifest.get("bindings_sha256")
            == sha256(bindings_raw).hexdigest(),
            "offline qualified snapshot integrity check failed")
    snapshot = KnowledgeSnapshot.from_dict(json.loads(raw, object_pairs_hook=unique_fields), verified_manifest=True)
    definitions = load_definitions(definitions_raw)
    load_category_prompts(definitions_raw)
    claims = json.loads(claims_raw, object_pairs_hook=unique_fields)
    require(json.loads(clause_header).get("knowledge_revision") == snapshot.revision,
            "offline clause catalog release mismatch")
    require(snapshot.qualification == "archive-observation" and snapshot.revision == manifest.get("release")
            and snapshot.source_commit == manifest.get("source_commit")
            and snapshot.definitions == definitions
            and isinstance(claims, list),
            "offline qualified snapshot release mismatch")
    try:
        bindings = load_attribute_bindings(bindings_raw, snapshot.revision, selected_claims=claims)
        snapshot = _replay_archive(manifest, entities, claims, definitions, bindings, raw)
    except (KeyError, AttributeError, TypeError, IndexError) as error:
        raise DataError("invalid offline projection input") from error
    return snapshot, {"release": {"release": snapshot.revision},
                      "claims": [], "entities": [],
                      "definitions_bytes": definitions_raw,
                      "clauses_bytes": clause_bytes,
                      "archived_claims_count": len(claims),
                      "archived_bytes": archived_bytes}


def _answer_actions(path):
    if path is None:
        return []
    raw = sys.stdin.buffer.read() if str(path) == "-" else Path(path).read_bytes()
    try:
        data = json.loads(raw, parse_float=_exact_json_float,
                          object_pairs_hook=unique_fields)
    except (ValueError, UnicodeError, InvalidOperation) as error:
        raise DataError(f"invalid answers JSON: {error}") from error
    if isinstance(data, list):
        return data
    require(isinstance(data, dict) and isinstance(data.get("answers"), list),
            "answers must be a list or an object with an answers list")
    return data["answers"]


def _exact_json_float(raw):
    """Preserve a JSON decision number or reject a lossy conversion."""
    return _exact_number(raw)


def _exact_number(raw):
    exact = Decimal(raw)
    if not exact.is_finite():
        raise ValueError("non-finite answer number")
    if exact != 0 and exact.adjusted() >= MAX_EXACT_NUMBER_DIGITS:
        raise ValueError("answer number exceeds the supported decimal size")
    if exact == exact.to_integral_value():
        return int(exact)
    try:
        approximate = float(exact)
    except OverflowError as error:
        raise ValueError("answer number cannot be represented exactly") from error
    if not math.isfinite(approximate) or Decimal(str(approximate)) != exact:
        raise ValueError("answer number cannot be represented exactly")
    return approximate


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


def _read_condition_choice(session, attribute_id, *, prior=()):
    """Let a user select a complete documented tuple or state their own terms."""
    options = session.condition_sets(attribute_id)
    if options:
        _print_line("Documented condition sets for this question:")
        for number, conditions in enumerate(options, 1):
            _print_line(f"  {number}. " + "; ".join(conditions))
        _print_line("Matching a term does not prove your project meets its conditions.")
    response = _read_line(
        "Set number or semicolon-separated conditions; leave blank if unsure"
        + (" or to keep the earlier answer:" if prior else ":"))
    if not response:
        return tuple(prior)
    if response.isdecimal() and 1 <= int(response) <= len(options):
        return options[int(response) - 1]
    conditions = tuple(item.strip() for item in response.split(";"))
    require(all(conditions), "conditions must be nonempty; separate them with semicolons")
    return conditions


def _present_question(question, count, qualification):
    _print_line(f"{count} candidates remain under consideration.")
    if question.get("kind") == "applicability":
        _print_line("For your earlier answer: " + question["context_for"])
    _print_line(question["question"])
    if question.get("scoped_candidates") and question.get("kind") != "applicability":
        source = ("archived observations" if qualification == "archive-observation"
                  else "synthetic fixture facts" if qualification == "synthetic"
                  else "selected evidence")
        _print_line(f"Some {source} apply only in specific contexts; "
                    "your answer may leave those candidates conditional.")
    for number, option in enumerate(question["options"], 1):
        label = question.get("option_labels", {}).get(
            option, _DEFAULT_OPTION_LABELS.get(option, option.replace("_", " ")))
        consequence = question.get("consequences", {}).get(option)
        _print_line(f"  {number}. {label}" + (f" — {consequence}" if consequence else ""))


def _append_evaluated_evidence(lines, evidence, label):
    claim = evidence.get("claim") or {}
    lines.append(f"  {label} {claim.get('id', 'unknown')}@{claim.get('revision', '?')} "
                 f"[{evidence['evaluation_outcome']}]: {evidence.get('statement', '')}")
    mapping = evidence.get("projection", {}).get("mapping_claim")
    if mapping:
        lines.append(f"  {label} attribute mapping {mapping['id']}@{mapping['revision']}")
    for key in ("scope", "applicability"):
        if evidence.get(key):
            lines.append(f"  {key.title()}: " + json.dumps(evidence[key], sort_keys=True))
    for condition in evidence.get("conditions", ()):
        lines.append("  Condition: " + condition)
    for limitation in evidence.get("limitations", ()):
        lines.append("  Limit: " + limitation)


def _confirm_qualified_prohibition(snapshot, attribute_id):
    """Ask for an explicit assertion about one exact selected prohibition."""
    packages = []
    seen = set()
    for candidate in snapshot.candidates:
        if candidate.kind != "license" or candidate.state != "active":
            continue
        for fact in candidate.facts.get(attribute_id, ()):
            if (fact.qualification not in {"selected-sces", "synthetic"} or fact.state != "prohibit"
                    or not fact.conditions or fact.claim is None):
                continue
            context = _required_context(fact)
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
    qualification = result["knowledge_qualification"]
    labels = {"selected-sces": "Selected SCES", "archive-observation": "Archived observation",
              "synthetic": "Synthetic fixture"}
    require(qualification in labels, "unknown selection knowledge qualification")
    archived = qualification == "archive-observation"
    if archived:
        lines.append("Offline facts are unverified archive observations. Use --policy with the pinned SCES checkout for a qualified recommendation.")
    if qualification == "synthetic":
        lines.append("Synthetic fixture data only; this is not a qualified license recommendation.")
    evidence_label = labels[qualification]
    if result.get("question_vocabulary_qualification") == "frozen-source-unselected":
        lines.append("The question wording matches the release source, but has no selected SCES claim of its own.")
    tiers = result["tiers"]
    lines.append("Evidence: " + ", ".join(f"{count} {tier}" for tier, count in tiers.items()))
    if result["status"] == "no_substantive_answers":
        lines.append("No licensing requirement or preference has been recorded.")
    if result.get("next_question") is None and result["candidate_count"] > 1:
        lines.append("No further question can distinguish these candidates using available evidence.")
    if result["status"] == "no_candidate":
        lines.append("No candidate satisfies every mandatory requirement on available evidence.")
        if result["conflicting_requirements"]:
            lines.append("Evidenced conflicts: " + ", ".join(result["conflicting_requirements"]))
        if result["reconsideration"]:
            lines.append(result["reconsideration"])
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
                _append_evaluated_evidence(lines, evidence, evidence_label)
        remaining_terms = {key: value for key, value in recommended.get("known_terms", {}).items()
                           if (key not in recommended["evaluations"]
                               or recommended["evaluations"][key]["outcome"] == "skipped")}
        for attribute_id, facts in remaining_terms.items():
            for fact in facts:
                claim = fact.get("claim") or {}
                other_label = "Other selected term" if qualification == "selected-sces" else f"Other {evidence_label.lower()} term"
                lines.append(f"{other_label}, {attribute_id}: {fact['state']} — "
                             + fact.get("statement", ""))
                lines.append(f"  {evidence_label} {claim.get('id', 'unknown')}@{claim.get('revision', '?')}")
                for key in ("scope", "applicability"):
                    if fact.get(key):
                        lines.append(f"  {key.title()}: " + json.dumps(fact[key], sort_keys=True))
                for condition in fact.get("conditions", ()):
                    lines.append("  Condition: " + condition)
                for limitation in fact.get("limitations", ()):
                    lines.append("  Limit: " + limitation)
        lines.append("Other terms may lack evidence; inspect the full license text before use.")
        if qualification != "synthetic":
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
            lines.append("Retrieve SPDX-keyed text (verify the edition and notices): "
                         "license-index text " + recommended["identifiers"][0])
            lines.append("Check installation recipe: license-index add " + recommended["identifiers"][0]
                         + " --dry-run")
    else:
        lines.append("No unique qualified recommendation is justified by the available evidence.")
        for item in result.get("best_supported", ())[:3]:
            assessed = [f"{key}: {value['outcome']} — {value['reason']}"
                        for key, value in item["evaluations"].items()
                        if value["outcome"] != "skipped"]
            if assessed:
                lines.append(f"Candidate {item['name']} ({item['id']}) [{item['tier']}]: "
                             + ", ".join(assessed))
                for evaluation in item["evaluations"].values():
                    for evidence in evaluation["evidence"]:
                        _append_evaluated_evidence(lines, evidence, evidence_label)
    if result["uncertain_alternatives_count"]:
        lines.append(f"{result['uncertain_alternatives_count']} candidates still have material uncertainty.")
    if result["front_runners"] and len(result["front_runners"]) > 1:
        lines.append("Indistinguishable leaders: " + ", ".join(item["name"] for item in result["front_runners"][:10]))
    if result["alternatives"]:
        lines.append("Other candidates: " + ", ".join(
            f"{item['name']} [{item['tier']}]" for item in result["alternatives"][:10]))
        if recommended:
            for item in result["alternatives"][:3]:
                differences = [f"{key}: {value['outcome']} — {value['reason']}"
                               for key, value in item["evaluations"].items()
                               if value["outcome"] != recommended["evaluations"].get(key, {}).get("outcome")]
                if differences:
                    lines.append(f"Alternative {item['name']}: " + ", ".join(differences))
    if result.get("answers"):
        lines.append("A matched term does not verify which license governs a particular work "
                     "or compliance with all its conditions.")
    return "\n".join(lines)


def choose_command(catalog, args):
    snapshot, provenance = load_knowledge(catalog, args.policy)
    session = SelectionSession(snapshot)
    for action in _answer_actions(args.answers):
        require(isinstance(action, dict), "answer action must be an object")
        operation = action.get("action", "answer")
        attribute_id = action.get("attribute_id")
        if operation == "remove":
            session.remove(attribute_id)
        elif operation == "applicability":
            session.answer_applicability(attribute_id, action.get("dimension"),
                                         action.get("value"))
        else:
            require(operation in {"answer", "revise"}, f"unknown answer action: {operation}")
            if operation == "revise":
                supplied = {key: action[key] for key in ("strength", "conditions", "context",
                                                         "context_actions", "applicability_confirmation")
                            if key in action}
                session.revise(attribute_id, action.get("state"), **supplied)
            else:
                session.answer(attribute_id, action.get("state"),
                               strength=action.get("strength", "preference"),
                               conditions=action.get("conditions", ()),
                               context=action.get("context"),
                               context_actions=action.get("context_actions"),
                               applicability_confirmation=action.get("applicability_confirmation"))
    if args.answers is None and not args.json:
        _print_line("Answer with a number or state. Type 'revise ATTRIBUTE STATE [mandatory|preference]', "
                    "'context ATTRIBUTE DIMENSION VALUE', 'remove ATTRIBUTE', or 'done'.")
        while True:
            question = session.next_question()
            if question is not None:
                _present_question(question, session.progress()["candidate_count"],
                                  snapshot.qualification)
                response = _read_line("Choice:")
            elif session.answers:
                _print_line(f"{session.progress()['candidate_count']} candidates remain. "
                            "No further selected question separates them.")
                response = _read_line("Revise an answer, remove it, or type done:")
            else:
                break
            if response == "done":
                break
            if response.startswith("context "):
                pieces = response.split(maxsplit=3)
                require(len(pieces) == 4,
                        "use: context ATTRIBUTE DIMENSION VALUE")
                progress = session.answer_applicability(pieces[1], pieces[2], pieces[3])
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            if response.startswith("revise "):
                pieces = response.split(maxsplit=3)
                require(len(pieces) in {3, 4},
                        "use: revise ATTRIBUTE STATE [mandatory|preference]")
                prior = session.answers.get(pieces[1])
                require(prior is not None, f"no earlier answer for {pieces[1]}")
                conditions = (_read_condition_choice(session, pieces[1], prior=prior.conditions)
                              if pieces[2] == "conditional" else ())
                confirmation = (_confirm_qualified_prohibition(snapshot, pieces[1])
                                if pieces[2] == "permit" and
                                (len(pieces) == 4 and pieces[3] == "mandatory"
                                 or len(pieces) == 3 and prior.strength == "mandatory")
                                else None)
                progress = session.revise(
                    pieces[1], pieces[2],
                    strength=pieces[3] if len(pieces) == 4 else prior.strength,
                    conditions=conditions,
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
            if question.get("kind") == "applicability":
                progress = session.answer_applicability(
                    question["attribute_id"], question["dimension"], state)
                _print_line(f"{progress['candidate_count']} candidates remain.")
                continue
            conditions = (_read_condition_choice(session, question["id"])
                          if state == "conditional" else ())
            strength = "preference"
            if state != "no_preference":
                reply = _read_line("Is this mandatory? [y/N]").casefold()
                require(reply in {"", "y", "yes", "n", "no"}, "answer yes or no")
                strength = "mandatory" if reply in {"y", "yes"} else "preference"
            confirmation = (_confirm_qualified_prohibition(snapshot, question["id"])
                            if state == "permit" and strength == "mandatory" else None)
            progress = session.answer(question["id"], state, strength=strength,
                                      conditions=conditions,
                                      applicability_confirmation=confirmation)
            _print_line(f"{progress['candidate_count']} candidates remain.")
    result = session.result()
    if provenance.get("legacy_question_vocabulary"):
        result["catalog_status"] = "unqualified-question-vocabulary; no selected licensing facts"
        return result, (_format_selection(result) + "\nThis qualified release predates the question catalog; "
                        "no license attribute or reusable clause is selected.")
    return result, _format_selection(result)


def _offered_generation_scopes(library):
    return sorted({tuple(sorted({
        **row["applicability"],
        **{key: value for key, value in row["selected_scope"].items()
           if key == "representation"},
    }.items())) for row in library.clauses.values()})



def _complete_generation_scope(library, context):
    """Ask only for exact additional dimensions compatible with the chosen scope."""
    skipped = set()
    while True:
        options = {}
        for row in (*library.clauses.values(), *getattr(library, "rules", ())):
            scope = {**row["applicability"],
                     **{key: value for key, value in row["selected_scope"].items()
                        if key == "representation"}}
            if any(key in context and context[key] != value
                   for key, value in scope.items()):
                continue
            for key, value in scope.items():
                if key not in context and key not in skipped:
                    options.setdefault(key, set()).add(value)
        if not options:
            return context
        key = min(options)
        values = sorted(options[key])
        _print_line(f"Additional scope: {key.replace('_', ' ')}")
        _print_line("  0. Skip this detail")
        for number, value in enumerate(values, 1):
            _print_line(f"  {number}. {value.replace('-', ' ')}")
        response = _read_line("Scope detail number:")
        require(response.isdigit(),
                "choose an available qualified scope detail or 0 to skip")
        number = int(response)
        require(0 <= number <= len(values),
                "choose an available qualified scope detail or 0 to skip")
        if number == 0:
            skipped.add(key)
        else:
            context[key] = values[number - 1]


def generate_command(catalog, args):
    from .generation_engine import GenerationError, GenerationSession
    from .clause_library import ClauseLibrary
    snapshot, provenance = load_knowledge(catalog, args.policy)
    library_data = json.loads(provenance["clauses_bytes"])
    if args.policy is None:
        # The checked archive supplies the questionnaire vocabulary but
        # cannot authorize operative legal text without pinned SCES review.
        library_data = {**library_data, "clauses": [], "rules": [], "equivalences": []}
    library = ClauseLibrary(library_data, selected_claims=provenance["claims"],
                            eligible_entities=provenance.get("entities", ()))
    context_option = getattr(args, "context", None)
    if context_option is not None:
        try:
            context = json.loads(context_option, object_pairs_hook=unique_fields)
        except (TypeError, ValueError) as error:
            raise DataError("--context must be a JSON object of exact scope values") from error
        require(isinstance(context, dict), "--context must be a JSON object of exact scope values")
    elif args.answers is None and not args.json and library.clauses:
        scopes = _offered_generation_scopes(library)
        _print_line("Choose the scope these license terms should cover:")
        for number, scope in enumerate(scopes, 1):
            _print_line(f"  {number}. " + "; ".join(
                f"{key.replace('_', ' ')}: {value.replace('-', ' ')}"
                for key, value in scope))
        response = _read_line("Scope number:")
        require(response.isdigit() and 1 <= int(response) <= len(scopes),
                "choose one available qualified scope")
        context = _complete_generation_scope(library, dict(scopes[int(response) - 1]))
    else:
        context = None
    session = GenerationSession(
        snapshot, library,
        context=context,
        category_prompts=load_category_prompts(provenance["definitions_bytes"]),
    )
    for action in _answer_actions(args.answers):
        require(isinstance(action, dict), "answer action must be an object")
        question_id = action.get("question_id", action.get("attribute_id"))
        operation = action.get("action", "answer")
        require(isinstance(question_id, str) and bool(question_id),
                "answer action requires a nonempty question_id")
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

        def parse_value(question_id, raw):
            if not question_id.startswith("parameter:"):
                return raw
            parts = question_id.split(":", 2)
            require(len(parts) == 3 and bool(parts[1]) and bool(parts[2]),
                    "parameter question ID must name an attribute and detail")
            _, identifier, name = parts
            definition = session.by_id.get(identifier)
            rule = definition.parameters.get(name) if definition is not None else None
            if rule is None or rule.get("type") not in {"integer", "number"}:
                return raw
            try:
                if rule["type"] == "integer":
                    return int(raw)
                return _exact_number(raw)
            except (ValueError, InvalidOperation, OverflowError) as error:
                raise DataError("enter a number for this detail") from error

        def apply_revision_command(response):
            try:
                if response.startswith("remove "):
                    update = session.remove(response.split(maxsplit=1)[1])
                elif response.startswith("revise "):
                    pieces = response.split(maxsplit=2)
                    require(len(pieces) == 3, "use: revise QUESTION STATE")
                    update = session.revise(pieces[1], parse_value(pieces[1], pieces[2]))
                else:
                    return False
            except (DataError, GenerationError) as error:
                _print_line("Invalid change: " + str(error))
                return True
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
            else:
                decision = parse_value(question["id"], response)
            update = session.answer(question["id"], decision)
            for notice in update["new_notifications"]:
                _print_line("Review: " + notice["message"])
    package = session.package()
    result = {"package": package, "next_question": session.next_question(),
              "knowledge_revision": snapshot.revision,
              "knowledge_qualification": snapshot.qualification}
    if provenance.get("legacy_question_vocabulary"):
        result["catalog_status"] = "unqualified-question-vocabulary; no selected licensing facts"
    if args.write:
        target = args.archive if args.archive is not None else args.output
        result["installation"] = session.install_archive(
            target, force=args.force, source_root=catalog.root)
    elif args.archive is not None:
        raise DataError("--archive requires --write")
    sections = [f"Generation status: {package['status']}",
                f"Knowledge release: {snapshot.revision}"]
    if snapshot.qualification == "archive-observation":
        sections.append("Offline archive observations are unverified; production text requires --policy and pinned SCES validation.")
    if provenance.get("legacy_question_vocabulary"):
        sections.append("This qualified release predates the question catalog; no reusable clause is selected.")
    elif snapshot.question_vocabulary_qualification == "frozen-source-unselected":
        sections.append("The question wording matches the release source, but has no selected SCES claim of its own.")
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
