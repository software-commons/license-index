"""Projection invariants, explicit uncertainty, and separation of data from authority."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from commons_engine import Engine, digest, encode, package_bytes, parse
from tools import product
from tools.records import DataError
from tools.vocabulary import PROFILE, load_policy


def ref(key, revision=1):
    return {"kind": "claim", "id": key, "revision": revision}


def example():
    """Small structural stand-in for testing the projection. No review or authority."""
    report = {"outcome": "structure-and-recorded-review-qualified",
              "repository": "software-commons/license-index", "dataset": "license-index",
              "dataset_version": "0.0.1-test", "synthetic": False, "release": "test",
              "source_commit": "d" * 40, "coverage": {"selected": 3},
              "claims": [ref("fixture-identity"), ref("fixture-open"), ref("fixture-explicit")]}
    identity = {"kind": "license", "name": "Test observation", "state": "active", "id": "example"}
    row = {**identity, "aliases": [], "crosswalks": [], "relations": [],
           "identity_claim": ref("fixture-identity"), "identity_scope": {"edition": "sample"}}
    entity_bytes = encode([row])
    profile = {**identity, "edition": "sample",
               "facts": {"open": [{"state": "unresolved", "claim": ref("fixture-open")}],
                         "absent": [{"state": "explicit_absence", "claim": ref("fixture-explicit")}]}}
    snapshot = encode({"definitions": [{"id": key} for key in ("open", "absent", "missing")],
                       "revision": "test", "source_commit": report["source_commit"],
                       "qualification": "selected-sces", "candidates": [profile]})
    manifest = {"status": "checked-development-projection", "release": "test",
                "source_commit": report["source_commit"],
                "sha256": digest(snapshot), "qualified_entities_sha256": digest(entity_bytes)}
    adapter = Path(product.__file__).parent
    return {product.ARCHIVED_MANIFEST: encode(manifest), product.ARCHIVED_SNAPSHOT: snapshot,
            product.ARCHIVED_ENTITIES: entity_bytes, product.REPORT: encode(report),
            product.PROFILE_NAME: (adapter / PROFILE).read_bytes(),
            product.RULES_NAME: (adapter / product.OPERATIONS).read_bytes()}


class ProjectionTests(unittest.TestCase):
    def test_workflow_runs_two_replicas_of_the_reviewed_projection(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/domain.yml").read_text(encoding="utf-8")
        active = parse((root / "sces/publication.json").read_bytes()) if (root / "sces/publication.json").exists() else None
        self.assertIn('cmp "$target/first/knowledge.zip" "$target/second/knowledge.zip"', workflow)
        self.assertIn('for replica in first second; do', workflow)
        self.assertIn('../action-policy/tools/qualification/knowledge.py', workflow)
        self.assertIn('"$target/$replica/knowledge.zip" knowledge/cases.json --index .', workflow)
        if active:
            report = root / "sces/releases" / active["release"] / "qualification.json"
            self.assertIn("--report-sha256 " + digest(report.read_bytes()), workflow)

    def test_evidence_and_three_distinct_states(self):
        members = example()
        doc = product.projection(members)
        row = doc["records"][0]
        self.assertEqual(row["facts"]["state.absent"]["value"], ["explicit_absence"])
        self.assertEqual(row["facts"]["state.open"], {"value": None, "evidence": ["fixture-open"]})
        self.assertIsNone(row["facts"]["state.missing"]["value"])
        self.assertEqual(row["facts"]["assessed"]["value"], ["absent", "open"])
        self.assertEqual(row["facts"]["openQuestions"]["value"], ["missing", "open"])
        engine = Engine(doc)
        self.assertEqual(engine.run("lookup", id="example")["status"], "unresolved")
        for question, expected in (("open", True), ("missing", False)):
            result = engine.run("has-assessment", id="example", attribute=question)
            self.assertIs(result["value"], expected)
            self.assertEqual(result["status"], "unqualified")
            self.assertIsNone(result["identity"]["approval"])

    def test_projection_and_attachments_are_bound_even_after_rehash(self):
        files = example()
        doc = product.projection(files)
        archive = package_bytes(doc, files)
        other = dict(reversed(list(files.items())))
        self.assertEqual(archive, package_bytes(product.projection(other), other))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "observations.zip"
            path.write_bytes(archive)
            engine, payload, canonical = product.open_product(path, sha256=digest(encode(doc)))
            self.assertEqual(engine.describe()["records"], 1)
            self.assertEqual(files, payload)
            self.assertEqual(canonical, encode(doc))
            doc["records"][0]["facts"]["state.open"]["value"] = ["permit"]
            path.write_bytes(package_bytes(doc, files))
            with self.assertRaisesRegex(DataError, "common view"):
                product.open_product(path)

    def test_selection_must_pin_real_revisions(self):
        files = example()
        base = parse(files[product.REPORT])
        for change in ("synthetic", "revision", "boolean", "authority", "duplicate", "count", "reserved"):
            report = deepcopy(base)
            if change == "synthetic":
                report["synthetic"] = True
            elif change == "revision":
                report["claims"][0]["revision"] = 2
            elif change == "boolean":
                report["claims"][0]["revision"] = True
            elif change == "authority":
                report["outcome"] = "provisional"
            elif change == "duplicate":
                report["claims"][-1] = report["claims"][0]
            elif change == "count":
                report["coverage"]["selected"] = 4
            else:
                report["claims"][0]["id"] = "index:operations"
            with self.subTest(change=change), self.assertRaises(DataError):
                product.projection({**files, product.REPORT: encode(report)})

    def test_profile_operations_and_evidence_are_required(self):
        original = example()
        for name in original:
            files = dict(original)
            del files[name]
            with self.subTest(missing=name), self.assertRaises(DataError):
                product.projection(files)
        raw = original[product.PROFILE_NAME]
        self.assertEqual(load_policy(raw)["authority"], "implementation-policy")
        with self.assertRaisesRegex(DataError, "pinned"):
            load_policy(raw + b" ")
        with self.assertRaisesRegex(DataError, "manifest|selection|snapshot"):
            product.projection({**original, product.ARCHIVED_ENTITIES: b"[]"})
        with self.assertRaisesRegex(DataError, "interpretation profile"):
            product.projection({**original, product.PROFILE_NAME: raw + b" "})
