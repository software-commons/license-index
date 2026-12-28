"""Exercise the applicability boundaries of the edition-specific reading aids."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

from commons_engine import parse
from tools import guidance
from tools.records import DataError
from tools.vocabulary import POLICY, _check_guidance, guidance_bindings


RULES = POLICY["comparisonGuidance"]


def term(rule):
    return {"claim": {"id": rule["id"], "revision": rule["revision"]},
            "scope": {k: rule[k] for k in ("edition", "activity") if k in rule},
            "topic": rule.get("topic"), "sources": ["test"]}


def mismatches(item):
    return (dict(item, claim=dict(item["claim"], revision=True)),
            dict(item, claim=dict(item["claim"], revision=9)),
            dict(item, claim=dict(item["claim"], id="unknown")),
            dict(item, scope=dict(item["scope"], edition="other")),
            dict(item, sources=[]))


class GuidanceTests(unittest.TestCase):
    def test_frozen_references_and_actual_scope(self):
        # A historical integrity check, independent of the currently active selection.
        sces = Path(__file__).resolve().parents[1] / "sces"
        report = sces / "releases/adaptive-license-index-0-2-107-rc2/qualification.json"
        raw = report.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), "06470c9bdf68a5e78630fba9c45e0ed3167475400087f808102131ae9e0ff43c")
        selected = {r["id"]: r["revision"] for r in parse(raw)["claims"]}
        for rule in guidance_bindings(RULES):
            key = rule["id"]
            with self.subTest(key=key):
                self.assertEqual(selected[key], rule["revision"])
                file = sces / "records/claim" / f"{key}--{rule['revision']}.json"
                claim = parse(file.read_bytes())
                self.assertEqual(claim["scope"]["edition"], rule["edition"])
                if "activity" in rule:
                    self.assertEqual(claim["scope"]["activity"], rule["activity"])
                if "condition" in rule:
                    self.assertTrue(any(rule["condition"] in c for c in claim["conditions"]))

    def test_version_pairs_need_two_complete_exact_findings_in_either_order(self):
        for topic, rule in RULES["versionPairs"].items():
            pair = list(map(term, rule["bindings"]))
            expected = rule["text"] + " [" + ", ".join(
                f"{r['id']}@{r['revision']}" for r in rule["bindings"]) + "]"
            for a, b in (pair, pair[::-1]):
                with self.subTest(topic=topic, side=a["scope"]["edition"]):
                    self.assertEqual(guidance.version_contrast(topic, [a, b]), expected)
                    self.assertEqual(guidance.version_contrast(topic, iter([a, b])), expected)
                    for extra in (a, b, dict(a, sources=[])):
                        self.assertFalse(guidance.version_contrast(topic, iter([extra, a, b])))
                    for other in (*mismatches(a), b, dict(a, scope=dict(a["scope"], activity="other"))):
                        self.assertFalse(guidance.version_contrast(topic, [other, b]))

    def test_library_summaries_and_conditions(self):
        for rule in RULES["libraryTopics"]:
            key = rule["topic"]

            def notes(item, kind="insufficient_evidence"):
                return list(guidance.library_context({"left": {key: item}, "right": {}}, {key: kind}))

            self.assertEqual(notes(term(rule)), [(key, rule["text"] + f" [{rule['id']}@{rule['revision']}]")])
            self.assertFalse(notes(term(rule), "unresolved"))
            for altered in mismatches(term(rule)):
                self.assertFalse(notes(altered))
        for key, rule in RULES["libraryFacts"].items():
            item = dict(term(rule), conditions=[rule["condition"]])
            self.assertIn(rule["text"], guidance.library_finding(key, item))
            for other in (*mismatches(item), dict(item, conditions=[])):
                self.assertFalse(guidance.library_finding(key, other))

    def test_risk_note_needs_all_four_distinct_claims_and_their_topics(self):
        terms = list(map(term, RULES["sharedRisk"]["bindings"]))
        self.assertTrue(guidance.shared_risk(terms))
        for item in terms:
            others = [t for t in terms if t is not item]
            for other in (*mismatches(item), dict(item, topic="unrelated"), others[0]):
                self.assertIsNone(guidance.shared_risk([*others, other]))

    def test_reject_malformed_explanation_policy(self):
        for bad in ("revision", "same", "open", "risk", "topic"):
            candidate = deepcopy(RULES)
            if bad == "revision":
                candidate["grants"][0]["revision"] = True
            elif bad == "same":
                bindings = candidate["sourceDelivery"]["bindings"]
                bindings[0]["edition"] = bindings[1]["edition"]
            elif bad == "open":
                candidate["contrasts"].append("unresolved")
            elif bad == "risk":
                candidate["sharedRisk"]["bindings"].pop()
            else:
                candidate["libraryTopics"].append(candidate["libraryTopics"][0])
            with self.subTest(bad=bad), self.assertRaises(DataError):
                _check_guidance(candidate)
