"""Classify selected SCES claim records for attribute triage, without changing authority."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
publication_path = ROOT / "sces/publication.json"
census_path = ROOT / "research/adaptive-engines/attribute-coverage-30.json"
out_path = ROOT / "research/adaptive-engines/selected-claim-attribute-triage-20261211.json"
doc_predicates = {
    "spdx-membership", "instrument-identity", "official-classification",
    "identifier-deprecation", "historical-relationship", "publication-authority",
    "text-redistribution", "text-revision",
}
term_predicates = {
    "permission", "notice-obligation", "condition", "attribution", "restriction",
    "source-disclosure", "reciprocity", "explicit-absence", "patent-grant",
    "application-procedure", "exception-relationship",
}
publication = json.loads(publication_path.read_text(encoding="utf-8"))
census = json.loads(census_path.read_text(encoding="utf-8"))
lead_by_claim = defaultdict(list)
for row in census["provisional_candidates"]:
    lead_by_claim[row["selected_claim"]["id"]].append(row["attribute"])
rejected_by_claim = defaultdict(list)
for row in census["rejected_old_question_projections"]:
    rejected_by_claim[row["claim"]["id"]].append(row["attribute"])
rows = []
for reference in publication["claims"]:
    ident, revision = reference["id"], reference["revision"]
    path = ROOT / "sces/records/claim" / f"{ident}--{revision}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    predicate = record.get("predicate")
    scope = record.get("scope", {})
    if scope.get("licensing-attribute"):
        group = "selected-normalized-fact"
    elif ident in lead_by_claim:
        group = "existing-provisional-pairing"
    elif predicate in term_predicates:
        group = "selected-term-unpaired-or-scope-deferred"
    elif predicate in doc_predicates:
        group = "documentary-or-identity-no-direct-attribute"
    else:
        group = "other-needs-manual-classification"
    rows.append({
        "claim": reference,
        "predicate": predicate,
        "subject": record.get("subject"),
        "scope": scope,
        "classification": group,
        "candidate_attributes": sorted(set(lead_by_claim[ident])),
        "rejected_old_attributes": sorted(set(rejected_by_claim[ident])),
        "source_record": str(path.relative_to(ROOT)).replace("\\", "/"),
        "claim_sha256": sha256(path.read_bytes()).hexdigest(),
    })
counts = dict(sorted(Counter(row["classification"] for row in rows).items()))
assert sum(counts.values()) == 2028 and counts["selected-normalized-fact"] == 9
output = {
    "status": "mechanical-triage-not-new-qualification",
    "publication_release": publication["release"],
    "publication_sha256": sha256(publication_path.read_bytes()).hexdigest(),
    "census_sha256": sha256(census_path.read_bytes()).hexdigest(),
    "claim_count": len(rows),
    "counts": counts,
    "claims": rows,
    "limits": [
        "Predicate and prior-lead classification is mechanical scheduling metadata, not substantive interpretation.",
        "The old census predates the current release; fresh review must reconcile each source, edition and question.",
        "Documentary or identity classifications do not imply an absence of license terms.",
        "Each current selected-normalized fact is already selected; this file does not duplicate it.",
    ],
}
out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(json.dumps(counts, indent=2))
