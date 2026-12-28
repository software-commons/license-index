"""Freeze exact, unselected OpenLDAP 2.8 normalized claim candidates.

No verification, disposition, selection, or receipt is generated here.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_REF = {"kind": "source", "id": "oldap-2-8-verbatim-document-copy-publisher-mirror", "revision": 1}
SOURCE_BYTES = (ROOT / "legal-texts/oldap-2.8.txt").read_bytes()
SOURCE_SHA = hashlib.sha256(SOURCE_BYTES).hexdigest()
assert SOURCE_SHA == "310fe25c858a9515fc8c8d7d1f24a67c9496f84a91e0a0e41ea9975b1371e569"
VOCAB_SHA = hashlib.sha256((ROOT / "licensing/attributes/v1.json").read_bytes()).hexdigest()
assert VOCAB_SHA == "974f95937be13e95249e06466c84da976aa9f65fb550cc75cc7576f1b043b9bc"
SUBJECT = "e-b28666f096444aae84a9c2e5a200ce17"
SCOPE = {
    "authority": "openldap-foundation",
    "edition": "oldap-2-8-publisher-reference",
    "material": "covered-software-and-associated-documentation",
    "revision": "sha256:" + SOURCE_SHA,
}
GRANT = "oldap-2-8-covered-software-reuse"
BINARY = "oldap-2-8-binary-redistribution-notices"
PREMISES = {
    GRANT: {"kind": "claim", "id": GRANT, "revision": 2},
    BINARY: {"kind": "claim", "id": BINARY, "revision": 2},
}
entries = [
    ("use_software", "ordinary-use", "permission", "permitted", "permit", GRANT, (59, 235),
     ["An actual software work is governed by OpenLDAP Public License version 2.8."],
     "The opening grant permits ordinary use of covered Software. The numbered conditions are triggered by redistribution, not private use."),
    ("modify_software", "modify-covered-software", "permission", "permitted", "permit", GRANT, (59, 235),
     ["An actual software work is governed by OpenLDAP Public License version 2.8."],
     "The opening grant permits use and redistribution with or without modification; making a modified covered copy is within that bounded permission."),
    ("redistribute_source", "redistribute-source", "permission", "permitted", "conditional", GRANT, (59, 622),
     ["An actual software work is governed by OpenLDAP Public License version 2.8.",
      "When redistributing source, retain copyright statements and notices and include a verbatim copy of this license document."],
     "The opening grant permits redistribution; conditions 1 and 3 qualify source-form redistribution."),
    ("share_modifications", "redistribute-modified-covered-software", "permission", "permitted", "conditional", GRANT, (59, 622),
     ["An actual software work is governed by OpenLDAP Public License version 2.8.",
      "For any modified copy redistributed, satisfy the applicable source or binary notice condition and include a verbatim copy of this license document."],
     "The opening grant permits redistribution with modification; the notice path depends on the form distributed."),
    ("preserve_copyright_notice", "redistribute-binaries", "notice-obligation", "required", "conditional", BINARY, (319, 622),
     ["An actual software work is governed by OpenLDAP Public License version 2.8.",
      "When redistributing binary form, reproduce applicable copyright statements and notices, conditions, and disclaimer in accompanying documentation or other provided materials; include a verbatim license copy."],
     "Conditions 2 and 3 impose this duty when binary form is redistributed; they do not themselves grant permission to redistribute."),
]
method_path = ROOT / "sces/artifacts/attribute-mapping-v1/oldap28-vertical-slice-rule.json"
method = {
    "version": 1,
    "status": "candidate-method-not-qualified",
    "source": SOURCE_REF,
    "source_sha256": SOURCE_SHA,
    "vocabulary_version": "1.1.0",
    "vocabulary_sha256": VOCAB_SHA,
    "rules": [],
    "limits": [
        "Every output is limited to the exact publisher edition, covered material, and recorded activity.",
        "A governing work notice and actual licensing authority require work-specific evidence.",
        "A notice obligation does not establish a redistribution permission.",
        "A source-form notice route does not prove the binary route or conversely.",
    ],
}
for attr, activity, predicate, modality, state, premise, span, conditions, rationale in entries:
    ppath = ROOT / "sces/records/claim" / f"{premise}--2.json"
    method["rules"].append({
        "attribute": attr, "activity": activity, "predicate": predicate,
        "output_state": state, "premise": PREMISES[premise],
        "premise_sha256": hashlib.sha256(ppath.read_bytes()).hexdigest(),
        "source_range": {"start": span[0], "end": span[1], "sha256": hashlib.sha256(SOURCE_BYTES[span[0]:span[1]]).hexdigest()},
        "conditions": conditions, "rationale": rationale,
    })
method_path.write_text(json.dumps(method, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
method_sha = hashlib.sha256(method_path.read_bytes()).hexdigest()
written = []
for entry in entries:
    attr, activity, predicate, modality, state, premise, span, conditions, rationale = entry
    ident = f"oldap-2-8-{attr.replace('_','-')}-normalized-attribute"
    value = {"schema": "software-commons/license-attribute-v1", "state": state,
             "applicability": {"activity": activity, "material": SCOPE["material"]},
             "conditions": conditions}
    claim = {
        "kind": "claim", "id": ident, "revision": 1, "subject": SUBJECT,
        "category": "normative", "modality": modality, "polarity": "affirmative",
        "predicate": predicate, "scope": {**SCOPE, "activity": activity, "licensing-attribute": attr},
        "statement": rationale, "value": json.dumps(value, separators=(",", ":"), sort_keys=True),
        "conditions": conditions,
        "limitations": [
            "This finding does not establish whether a particular software work is governed by this edition or whether an offeror can license all its components.",
            "Other activity forms and other OpenLDAP editions require their own assessment.",
        ],
        "risks": ["normative-semantics"], "corroboration_required": False,
        "method": {"path": str(method_path.relative_to(ROOT)).replace("\\", "/"), "sha256": method_sha},
        "revalidation": {"due": "2027-12-10T00:00:00Z", "triggers": [
            "The exact publisher source, selected contextual premise, or source authority changes.",
            "The vocabulary, mapping rule, consumer semantics, or material counterevidence changes.",
        ]},
    }
    cpath = ROOT / "sces/records/claim" / f"{ident}--1.json"
    cpath.write_text(json.dumps(claim, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    dep = {
        "kind": "dependency", "id": f"{ident}-publisher", "revision": 1,
        "claim": {"kind": "claim", "id": ident, "revision": 1}, "basis": SOURCE_REF,
        "relation": "support", "citation": {
            "locator": f"Exact OpenLDAP 2.8 publisher LICENSE bytes [{span[0]},{span[1]}), SHA-256 {hashlib.sha256(SOURCE_BYTES[span[0]:span[1]]).hexdigest()}",
            "modality": modality,
        },
    }
    dpath = ROOT / "sces/records/dependency" / f"{ident}-publisher--1.json"
    dpath.write_text(json.dumps(dep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    written.append({"claim": ident, "claim_sha256": hashlib.sha256(cpath.read_bytes()).hexdigest(),
                    "dependency": dep["id"], "dependency_sha256": hashlib.sha256(dpath.read_bytes()).hexdigest()})
print(json.dumps({"method_sha256": method_sha, "claims": written}, indent=2))
