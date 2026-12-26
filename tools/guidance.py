"""Scope the Index's explanatory notes to particular records and editions.

These are reading aids. They have no role in deciding eligibility, ranking a
license or approving a draft. Return no note when a required binding is absent.
"""

from collections import Counter
from hashlib import sha256

from .records import require
from .vocabulary import POLICY

_RULES = POLICY["comparisonGuidance"]
_SIDES = ("left", "right")


def _bound(item, rule, *, sources=True):
    ref = item.get("claim") or {}
    scope = item.get("scope") or {}
    return (ref.get("id") == rule["id"] and type(ref.get("revision")) is int
            and ref["revision"] == rule["revision"] and scope.get("edition") == rule["edition"]
            and (not sources or bool(item.get("sources")))
            and ("activity" not in rule or scope.get("activity") == rule["activity"])
            and ("scopeAttribute" not in rule or scope.get("licensing-attribute") == rule["scopeAttribute"])
            and ("condition" not in rule or any(rule["condition"] in c for c in item.get("conditions", ()))))


def _cite(rule):
    return f"{rule['id']}@{rule['revision']}"


def _note(rule):
    return f"{rule['text']} [{_cite(rule)}]"


def risk_subject(fact):
    """A selected risk provision is not itself an instruction to the recipient."""
    if fact.get("qualification") != "selected-sces" or fact.get("state") not in {"require", "conditional"}:
        return ""
    key = (fact.get("scope") or {}).get("licensing-attribute")
    predicate = (fact.get("projection") or {}).get("source_predicate")
    rule = _RULES["riskProvisions"].get(key)
    return rule["text"] if rule and predicate in rule["predicates"] else ""


def automatic_termination(fact):
    rule = _RULES["automaticTermination"]
    return (fact.get("qualification") == "selected-sces" and fact.get("state") == rule["state"]
            and _bound(fact, rule, sources=False)
            and (fact.get("projection") or {}).get("source_predicate") == rule["predicate"])


def recorded_state(fact):
    if automatic_termination(fact):
        return "automatic consequence of noncompliance"
    return "risk provision in the text" if risk_subject(fact) else fact["state"]


def reinstatement(fact, term):
    rule = _RULES["reinstatement"]
    if (automatic_termination(fact) and term["topic"] == rule["topic"] and term.get("conditions")
            and _bound(term, rule, sources=False)):
        return f"{rule['text']} {term['statement']} {' '.join(term['conditions'])} [{_cite(rule)}]"
    return ""


def notice_limit(evidence, limitation):
    notices = _RULES["notices"]
    if (limitation == notices["text"] and evidence.get("qualification") == "selected-sces"
            and (evidence.get("scope") or {}).get("authority") == notices["authority"]):
        for rule in notices["bindings"]:
            if _bound(evidence, rule, sources=False):
                return rule["text"]
    return limitation


def version_contrast(topic, findings):
    """Require both editions, exact activities and source-backed revisions."""
    rule = _RULES["versionPairs"][topic]
    findings = tuple(findings)
    if len(findings) != 2:
        return ""
    items = {(item.get("scope") or {}).get("edition"): item for item in findings}
    if all(_bound(items.get(r["edition"], {}), r) for r in rule["bindings"]):
        return rule["text"] + " [" + ", ".join(map(_cite, rule["bindings"])) + "]"
    return ""


def library_context(terms, classifications):
    for rule in _RULES["libraryTopics"]:
        key = rule["topic"]
        if classifications.get(key) == "insufficient_evidence":
            for side in _SIDES:
                if _bound(terms[side].get(key, {}), rule):
                    yield key, _note(rule)


def library_finding(topic, fact):
    rule = _RULES["libraryFacts"][topic]
    return _note(rule) if _bound(fact, rule) else ""


def companion_edition(fact):
    return fact.get("scope", {}).get("edition") == _RULES["companionEdition"]


def related_offers(pair):
    rule = _RULES["relatedNetwork"]
    for related in pair.get("related_evidence", ()):
        if (related.get("source_identifier") == rule["identifier"]
                and related.get("attribute_id") == rule["attribute"]):
            for fact in related["facts"]:
                yield rule["label"], fact


def shared_risk(terms):
    rule = _RULES["sharedRisk"]
    bindings = {r["id"]: r for r in rule["bindings"]}
    citations = []
    for term in terms:
        binding = bindings.pop((term.get("claim") or {}).get("id"), None)
        if not binding or term.get("topic") != binding["topic"] or not _bound(term, binding):
            return None
        citations.append(_cite(binding))
    if not bindings:
        return rule["text"], citations
    return None


def common_grant_reading(pair, row):
    """Compare the same acts before presenting differently scoped assessment records."""
    key = row.get("attribute_id")
    conclusion = _RULES["grantConclusions"].get(key)
    if not conclusion or not permission_scope_note(row):
        return ""
    readings = []
    for side in _SIDES:
        profile = pair[side]
        records = [t for t in profile.get("context_terms", ()) if t["topic"] == "reuse-and-sale"]
        if len(records) != 1 or len(row[side]["facts"]) != 1:
            return ""
        grant = next((r for r in _RULES["grants"] if _bound(records[0], r)), None)
        fact = row[side]["facts"][0]
        scope = fact.get("scope", {})
        if (not grant or scope.get("licensing-attribute") != key
                or grant["edition"] != profile.get("edition") or scope.get("edition") != grant["edition"]
                or fact.get("qualification") != "selected-sces"
                or (fact.get("projection") or {}).get("source_predicate") not in {"permission", "partial-coverage"}):
            return ""
        readings.append(f"{profile.get('compared_as') or profile['name']} — {_note(grant)}.")
        charge = _RULES["chargeNote"]
        if grant["edition"] == charge["edition"] and key == charge["attribute"]:
            for term in profile["context_terms"]:
                if term["topic"] == charge["topic"] and _bound(term, charge, sources=True):
                    readings.append(_note(charge))
    return " ".join([conclusion, *readings])


def binary_source_absence(row):
    rule = _RULES["sourceDelivery"]
    if row.get("attribute_id") != rule["attribute"]:
        return ""
    expected = {r["edition"]: r for r in rule["bindings"]}
    refs = []
    for side in _SIDES:
        if len(row[side]["facts"]) != 1:
            return ""
        fact, = row[side]["facts"]
        binding = expected.pop(fact.get("scope", {}).get("edition"), None)
        if (not binding or not _bound(fact, binding) or fact.get("qualification") != "selected-sces"
                or (fact.get("projection") or {}).get("source_predicate") != "explicit-absence"):
            return ""
        refs.append(_cite(binding))
    return rule["text"] + " [" + ", ".join(refs) + "]"


def marking_boundary(pair):
    rule = _RULES["noticeBoundary"]
    for side in _SIDES:
        for term in pair[side].get("context_terms", ()):
            if term["topic"] == rule["topic"] and _bound(term, rule):
                return _note(rule)
    return ""


def private_delivery():
    return _RULES["privateDelivery"]


def attribute_differences(pair):
    """Return recorded attribute contrasts and account for every omitted assessment."""
    require(not pair.get("focused_context"), "select a licensing attribute for a differences-only comparison")
    kept = []
    omitted = Counter()
    for row in pair["rows"]:
        kind = row["classification"]
        if kind in _RULES["contrasts"]:
            kept.append(row)
        else:
            omitted[kind] += 1
    identity = ("name", "candidate_id", "identifiers", "compared_as", "edition", "choice_notice", "registry_name")
    return {
        "format": "license-attribute-differences-v1",
        **{key: pair[key] for key in ("knowledge_qualification", "knowledge_revision", "same_edition",
                                      "identifier_notice", "question_vocabulary_qualification", "focused_attribute")
           if key in pair},
        **{side: {k: pair[side][k] for k in identity if k in pair[side]} for side in _SIDES},
        "classifications": dict(sorted(Counter(row["classification"] for row in kept).items())),
        "omitted_classifications": dict(sorted(omitted.items())),
        "rows": kept,
        "coverage_note": ("This view compares recorded attributes. Wording and scope can differ without a "
                          "difference in legal effect. Unresolved and missing evidence remains open. "
                          "Omitted rows do not establish equivalence. Check activity and version terms separately."),
    }


def permission_scope_note(row):
    """An assessment gap is not an opposing term or evidence of a narrower grant."""
    if any(len(row[s]["facts"]) != 1 for s in ("left", "right")):
        return ""
    facts = [row[s]["facts"][0] for s in ("left", "right")]
    if (not all(f.get("qualification") == "selected-sces" for f in facts)
            or {(f.get("projection") or {}).get("source_predicate") for f in facts}
            != {"permission", "partial-coverage"}):
        return ""
    key = row.get("attribute_id")
    advice = {
        "ai_training": "Separate running or modifying covered software from rights in training data, "
                       "models and outputs.",
        "provide_competing_product": "Separate sale or distribution of the covered software from "
                                     "rights in the other parts of a competing product.",
        "commercial_use": "Compare the covered acts in the copyright grants before assessing "
                          "a particular business model.",
        "hosted_service_use": "Separate running the software from providing services, content or copies.",
    }.get(key, "Compare the same activity and materials.")
    return (advice + " Applying a general grant to a particular use requires interpretation. "
            "These different assessment scopes establish no permission advantage for either edition.")


def private_draft_notes(view, rows, terms, paragraphs, activity, units):
    """Reading aids for the retained OSI response and the two checked draft forms."""
    digest = "sha256:b67e5882b04bbc343a9a2ec2fd9b8d04731086d9f63243ce130e238b1a1d03c2"
    if (view.get("edition") != "osi-mit-reference-form"
            or units[1]["rendered_sha256"] != "36e731e7562ef90ee32b27eb42f5448a295c5c88158f986a07aa9e64624e3403"
            or any(u.get("qualifications", {}).get("composition") !=
                   {"id": u["id"] + "-composition", "revision": 1, "kind": "claim"} for u in units)):
        return {}
    # Bind the complete grant with only its two variable positions restored.
    # A party name can itself occur in other paragraphs.
    fields = view.get("rendered_fields") or {}
    template = paragraphs.copy()
    for index, prefix, key in (
            (0, "The offeror identifies the recipient organization as ", "RECIPIENT_ID"),
            (4, "The organization may use these permissions only to decide whether to acquire "
                "the software for workflow ", "WORKFLOW_ID")):
        if index == 4 and activity == "private-internal":
            continue
        value = fields.get(key)
        if not value or not template[index].startswith(prefix + value):
            return {}
        template[index] = prefix + "{{" + key + "}}" + template[index][len(prefix + value):]
    expected = {"private-evaluation": "3e8373805d92e58a56268f530f1676db16e1953549f1f70bed7d4fd910ec3770",
                "private-internal": "5f25ccfd327f248f23dfa5867b33118665e81f604d49bff9ff593f9839466aaa"}
    if sha256("\n\n".join(template).encode()).hexdigest() != expected[activity]:
        return {}

    def bound(record, identifier):
        return (record.get("claim", {}).get("id") == identifier
                and record["claim"].get("revision") == 1 and type(record["claim"]["revision"]) is int
                and record.get("scope", {}).get("provenance") == digest
                and record["scope"].get("edition") == view["edition"]
                and any(s.get("basis") == {"id": "mit-osi-reference-record-395-terms", "kind": "source", "revision": 3}
                        and s.get("claim") == record["claim"] and digest in s.get("citation", {}).get("locator", "")
                        for s in record.get("sources", ())))

    for topic in ("copyright-duration", "notice-content", "reuse-and-sale", "default-warranty", "damages-coverage"):
        if not bound(terms[topic], "osi-mit-context-" + topic):
            return {}
    for key in ("provide_coverage_statement", "termination_for_breach", "hosted_service_use"):
        fact = rows[key]["facts"][0]
        if (not bound(fact, "mit-osi-complete-20261216-" + key.replace("_", "-") + "-source-term")
                or (key != "hosted_service_use"
                    and (fact.get("projection") or {}).get("source_predicate") != "explicit-absence")):
            return {}
    if activity == "private-evaluation":
        workflow = fields["WORKFLOW_ID"]
        purpose = (f"Evaluate only to decide whether to acquire the software for {workflow}. "
                   "Business procurement is allowed, production is forbidden. Day 31 is the last permitted "
                   "day unless permissions end earlier. A recipient violation ends them immediately.")
        workflow_note = "Verify the workflow identifier against the written record."
    else:
        if fields.get("WORKFLOW_ID"):
            return {}
        purpose = "The draft allows the recipient's own internal operations, including ordinary commercial use."
        workflow_note = ("This internal draft specifies no evaluation workflow. The generic delivery reference "
                         "does not establish an evaluation restriction.")
    return {
        "use": purpose + " Only employees acting for the recipient on systems it exclusively controls may "
               "exercise these permissions. Commercial operation under MIT is an interpretation of its broad "
               "grant, subject to notices. [osi-mit-context-reuse-and-sale@1]",
        "hosting": "MIT does not separately address hosting or network access. Applying its use grant to hosting "
                   "is an interpretation. The draft bars service for others even without copy transfer. Internal "
                   "hosting may fit only within the purpose, personnel, system and time limits.",
        "delivery": "MIT supplies YEAR and COPYRIGHT HOLDER placeholders. Its copy notice condition specifies "
                    "no equivalent file inventory, workflow or written delivery record. " + workflow_note +
                    " Delivery and adequacy remain unverified. Offeror failure does not trigger recipient "
                    "termination under this draft. Other consequences remain open. [osi-mit-context-notice-content@1]",
        "end": "MIT specifies no breach termination, breach notice, cure, reinstatement or scheduled expiry "
               "procedure. Neither automatic termination nor continued permission follows from that silence. "
               "[osi-mit-context-copyright-duration@1]",
        "risk": "The draft expressly continues both the warranty and liability exclusions after permissions end, "
                "to the extent allowed by law. MIT has no express survival term. Actual continuation under MIT, "
                "comparative scope and enforceability remain open. [osi-mit-context-default-warranty@1, "
                "osi-mit-context-damages-coverage@1]",
        "source": "OSI record 395, terms revision 3, " + digest +
                  ". Raw response byte ranges, end excluded. Copyright [391,580), grant [617,1070), "
                  "notice [1072,1206), warranty and liability [1208,1688). Textual omissions refer to the "
                  "complete rendered form in that response. These ranges do not establish correspondence "
                  "with earlier captures. Different response hashes alone do not prove changed terms.",
    }
