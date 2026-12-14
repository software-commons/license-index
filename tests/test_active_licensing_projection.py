"""Check that the active selected report can be consumed by both engines."""

from pathlib import Path
import json
import unittest

from tools.distribution import licensing_projection_artifacts
from tools.records import Catalog


ROOT = Path(__file__).resolve().parent.parent


class ActiveLicensingProjectionTests(unittest.TestCase):
    def test_selected_claims_form_a_consumable_projection(self):
        publication = json.loads((ROOT / "sces/publication.json").read_bytes())
        release = ROOT / "sces/releases" / publication["release"]
        report = json.loads((release / "qualification.json").read_bytes())
        claims = json.loads((release / "claims.json").read_bytes())
        self.assertEqual(report["release"], publication["release"])
        self.assertEqual(report["outcome"], "structure-and-recorded-review-qualified")
        self.assertEqual(len(claims), len(publication["claims"]))

        # This is a consumer compatibility test, not a replacement for pinned
        # SCES validation of the report and its source evidence.
        artifacts = licensing_projection_artifacts(Catalog(ROOT), report, claims)
        snapshot = json.loads(artifacts["licensing/qualified-snapshot-v1.json"])
        definitions = json.loads((ROOT / "licensing/attributes/v1.json").read_bytes())
        entities = json.loads(artifacts["licensing/qualified-entities-v1.json"])
        self.assertEqual(len(snapshot["definitions"]), len(definitions["attributes"]))
        self.assertEqual(len(snapshot["candidates"]), sum(
            item["kind"] == "license" and item["state"] == "active"
            for item in entities
        ))
        self.assertEqual(snapshot["revision"], publication["release"])


if __name__ == "__main__":
    unittest.main()
