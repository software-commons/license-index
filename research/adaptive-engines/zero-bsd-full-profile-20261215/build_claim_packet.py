"""Build one provisional 0BSD profile cohort from the pinned complete notice.

The output stays outside sces/records until policy preflight and independent review.
"""

import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = HERE / "toybox-LICENSE.txt"
ASSESSMENT = HERE / "assessment.json"
ARTIFACTS = ROOT / "sces/artifacts/zero-bsd-full-profile-20261215"
STAGED = HERE / "registry-candidate"
SOURCE_ID = "zero-bsd-applied-notice-reference"
SUBJECT = "e-c71876510257424daab2cc77a832ed6d"
EDITION = "zero-bsd-documentary-notice"
CONDITION = "The software at issue is covered by the exact pinned Toybox LICENSE notice."


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode()


def put(kind, row):
    path = STAGED / kind / f"{row['id']}--{row['revision']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode(row))


def main():
    source_bytes = SOURCE.read_bytes()
    assert len(source_bytes) == 666
    source_hash = sha(source_bytes)
    assert source_hash == "948039f91e7e23916019047a035c69214447323c5fc272aefc0fd21e505bf41d"
    assessment_bytes = ASSESSMENT.read_bytes()
    assessment = json.loads(assessment_bytes)
    rows = assessment["rows"]
    assert len(rows) == 33 and len({row["attribute_id"] for row in rows}) == 33

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    source_artifact = ARTIFACTS / "toybox-license.txt"
    source_artifact.write_bytes(source_bytes)
    method = {
        "schema": "software-commons/zero-bsd-full-profile-mapping-method-v1",
        "source_sha256": source_hash,
        "assessment_sha256": sha(assessment_bytes),
        "edition": EDITION,
        "question_framework": "licensing/attributes/v1.json version 1.2.0",
        "procedure": [
            "Inspect all 666 source bytes and assess every one of the 33 shared questions together.",
            "Confine positive permissions and risk terms to software actually covered by this exact notice.",
            "For not_addressed, assert only that the complete notice lacks the named express provision; do not infer a general legal permission or absence of outside duties.",
            "Project competing-product, modified-sharing, hosted-service and AI-training routes only for copyright-relevant acts involving this covered software; exclude separate materials, rights and legal effects.",
            "Map each scoped source term to its corresponding question without broadening activity, material, or conditions.",
        ],
        "status": "research-candidate-only",
    }
    method_bytes = (json.dumps(method, ensure_ascii=False, indent=2) + "\n").encode()
    method_artifact = ARTIFACTS / "method.json"
    method_artifact.write_bytes(method_bytes)
    method_ref = {
        "path": "sces/artifacts/zero-bsd-full-profile-20261215/method.json",
        "sha256": sha(method_bytes),
    }

    previous = json.loads((ROOT / f"sces/records/source/{SOURCE_ID}--1.json").read_bytes())
    source_record = dict(previous)
    source_record["revision"] = 2
    source_record["role"] = "governing"
    source_record.pop("preservation_limit")
    source_record["artifact"] = {
        "path": "sces/artifacts/zero-bsd-full-profile-20261215/toybox-license.txt",
        "sha256": source_hash,
    }
    # The prior documentary record remains independently retained at revision 1.
    # A normative source cannot inherit its non-governing role through lineage.
    source_record["upstream"] = []
    put("source", source_record)
    source_ref = {"kind": "source", "id": SOURCE_ID, "revision": 2}

    created = {"source": 1, "claim": 0, "dependency": 0}
    for row in rows:
        attribute = row["attribute_id"]
        state = row["provisional_state"]
        if state == "unresolved":
            continue
        assert state in {"conditional", "not_addressed"}
        span = row["evidence_span"]
        start, end = span["start"], span["end"]
        assert sha(source_bytes[start:end]) == span["sha256"]
        activity = f"license-terms-for-{attribute.replace('_', '-')}"
        material = "software-covered-by-pinned-toybox-notice"
        scope = {
            "authority": "toybox-project",
            "edition": EDITION,
            "material": material,
            "activity": activity,
            "provenance": "sha256:" + source_hash,
            "representation": "pinned-toybox-license-utf8",
            "revision": "sha256:" + source_hash,
        }
        limitations = [
            "This is scoped to the exact pinned applied notice and software actually covered by it; another work or 0BSD variant requires separate evidence.",
            "Patent, trademark, contract, jurisdiction, enforceability, and work-specific ownership questions are not decided by this notice.",
            "The finding remains provisional until separate SCES research and independent review are recorded and a release selects it.",
        ]
        if state == "not_addressed":
            limitations.append("A missing express provision does not imply a general legal permission or the absence of duties outside this notice.")
        revalidation = {
            "due": "2027-06-15T00:00:00Z",
            "triggers": [
                "The exact source, applied-work identity, question framework or mapping method changes.",
                "Contrary wording or work-specific additional terms emerge.",
            ],
        }
        term_id = f"zero-bsd-toybox-full-{attribute.replace('_', '-')}-term"
        mapping_id = f"zero-bsd-toybox-full-{attribute.replace('_', '-')}-attribute-mapping"
        term_ref = {"kind": "claim", "id": term_id, "revision": 1}
        term = {
            "kind": "claim", "id": term_id, "revision": 1, "subject": SUBJECT,
            "predicate": "explicit-absence" if state == "not_addressed" else ("condition" if span["part"] == "risk" else "permission"),
            "value": f"pinned-toybox-notice-{attribute}-{state}",
            "statement": (f"The complete exact Toybox notice has no express provision addressing {attribute}." if state == "not_addressed" else row["rationale"]),
            "category": "normative", "modality": "conditional", "polarity": "affirmative",
            "scope": scope, "conditions": [CONDITION], "limitations": limitations,
            "risks": ["normative-semantics"], "corroboration_required": False,
            "revalidation": revalidation,
        }
        put("claim", term)
        created["claim"] += 1
        citation = {
            "start": start, "end": end, "sha256": span["sha256"],
            "locator": "complete pinned Toybox notice" if span["part"] == "whole" else f"pinned Toybox notice {span['part']} paragraph",
            "modality": "conditional",
        }
        put("dependency", {
            "kind": "dependency", "id": term_id + "-pinned-source", "revision": 1,
            "claim": term_ref, "relation": "support", "basis": source_ref, "citation": citation,
        })
        created["dependency"] += 1
        applicability = {"edition": EDITION, "material": material, "activity": activity}
        binding = {
            "schema": "software-commons/attribute-binding-v1",
            "source_claim": term_ref,
            "attribute_id": attribute,
            "state": state,
            "conditions": [CONDITION],
            "applicability": applicability,
        }
        mapping = {
            "kind": "claim", "id": mapping_id, "revision": 1, "subject": SUBJECT,
            "predicate": "attribute-mapping", "value": json.dumps(binding, ensure_ascii=False, separators=(",", ":")),
            "statement": f"The bounded Toybox notice finding projects to {attribute}={state} for this exact applied notice only.",
            "category": "derived", "modality": "descriptive", "polarity": "affirmative",
            "scope": {**scope, "licensing-attribute": attribute},
            "conditions": [CONDITION], "limitations": limitations,
            "risks": ["normative-semantics"], "corroboration_required": False,
            "derivation": "Apply the frozen one-to-one full-profile mapping method to the scoped source term without broadening its route or legal effect.",
            "method": method_ref,
            "revalidation": revalidation,
        }
        put("claim", mapping)
        created["claim"] += 1
        put("dependency", {
            "kind": "dependency", "id": mapping_id + "-term-premise", "revision": 1,
            "claim": {"kind": "claim", "id": mapping_id, "revision": 1},
            "relation": "premise", "basis": term_ref,
        })
        created["dependency"] += 1
    assert created == {"source": 1, "claim": 66, "dependency": 66}
    print(created, "method_sha256", method_ref["sha256"])


if __name__ == "__main__":
    main()
