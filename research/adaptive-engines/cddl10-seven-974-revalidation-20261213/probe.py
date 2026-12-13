"""Bounded exact-974 selector reproduction for unchanged CDDL 1.0 claim@4."""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.licensing_framework import KnowledgeSnapshot, load_definitions
from tools.selection_engine import SelectionAnswer, _evaluate_one, _conditional_supports, _question_direction

def load(path):
    return json.loads((ROOT / path).read_bytes())

input_data = load("research/adaptive-engines/cddl10-seven-974-revalidation-20261213/input.json")
definition_rows = load_definitions(ROOT / "licensing/attributes/v1.json")
definitions = {row.id: row for row in definition_rows}
entity_id = "ce4194c058924a3cb40deb3481e9ab3d"
entity = load(f"registry/entities/{entity_id[:2]}/{entity_id}.json")
rows = [{"claim": load(item["claim"]["path"]), "dependencies": []} for item in input_data["targets"]]
assert len(rows) == 7
for item, row in zip(input_data["targets"], rows):
    assert sha256((ROOT / item["claim"]["path"]).read_bytes()).hexdigest() == item["claim"]["sha256"]
    assert row["claim"]["scope"]["edition"] == entity["identity_scope"]["edition"]
export = {"release": {"repository": "software-commons/license-index", "synthetic": False,
                      "outcome": "structure-and-recorded-review-qualified", "release": "synthetic-cddl10-seven",
                      "source_commit": input_data["consumer_commit"]},
          "entities": [entity], "claims": rows}
snapshot = KnowledgeSnapshot.from_fixture_export(export, definition_rows)
candidate = snapshot.candidates[0]
assert sum(map(len, candidate.facts.values())) == 7
results = []
for attribute, facts in candidate.facts.items():
    assert len(facts) == 1
    fact = facts[0]
    exact = dict(fact.applicability)
    direction = _question_direction(definitions[attribute])
    exact_expected = "supported" if _conditional_supports(fact, direction) else "conditional"
    scenarios = (
        ("no_context", SelectionAnswer(attribute, "conditional", direction=direction, conditions=fact.conditions), "conditional"),
        ("exact_context_and_conditions", SelectionAnswer(attribute, "conditional", direction=direction,
                                                          conditions=fact.conditions, context=exact), exact_expected),
        ("wrong_edition", SelectionAnswer(attribute, "conditional", direction=direction,
                                          conditions=fact.conditions, context={**exact, "edition": "cddl-1.1"}), "inapplicable"),
        ("wrong_material", SelectionAnswer(attribute, "conditional", direction=direction,
                                           conditions=fact.conditions, context={**exact, "material": "outside-covered-software"}), "inapplicable"),
        ("extra_expression", SelectionAnswer(attribute, "conditional", direction=direction,
                                              conditions=fact.conditions, context={**exact, "expression": "other-text"}), "unknown"),
        ("unsure_context", SelectionAnswer(attribute, "conditional", direction=direction,
                                           conditions=fact.conditions, context={}), "conditional"),
        ("no_preference", SelectionAnswer(attribute, "no_preference"), "skipped"),
    )
    for name, answer, expected in scenarios:
        actual = _evaluate_one(candidate, answer)["outcome"]
        assert actual == expected, (attribute, name, actual, expected)
        results.append({"claim": dict(fact.claim), "attribute": attribute, "case": name, "outcome": actual})
print(json.dumps({"consumer_commit": input_data["consumer_commit"], "candidate": entity_id,
                  "facts": 7, "cases": results}, sort_keys=True, separators=(",", ":")))
