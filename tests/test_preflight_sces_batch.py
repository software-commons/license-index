import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.preflight_sces_batch import inspect


class BatchPreflightTests(unittest.TestCase):
    def record(self, root, kind, identifier, revision, **fields):
        path = root / "sces/records" / kind / f"{identifier}--{revision}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"kind": kind, "id": identifier, "revision": revision,
                                    **fields}), encoding="utf-8")

    def test_revision_gap_is_reported_even_for_unselected_record(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.record(root, "dependency", "gap", 2)
            result = inspect(root, [])
            self.assertEqual(result["revision_gaps"],
                             [{"kind": "dependency", "id": "gap", "revisions": [2]}])

    def test_method_claim_requires_recorded_reproduction(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            target = {"kind": "claim", "id": "mapped", "revision": 1}
            review = {"kind": "verification", "id": "mapped-review", "revision": 1}
            self.record(root, "claim", "mapped", 1, method={"algorithm": "mapping"})
            self.record(root, "verification", "mapped-review", 1, claim=target)
            self.record(root, "disposition", "mapped-disposition", 1, target=target,
                        review=review, evidence="supported",
                        verification="independently-reviewed")
            self.assertEqual(inspect(root, ["mapped@1"])["missing_reproduction"],
                             ["mapped@1"])
            self.record(root, "verification", "mapped-review", 1, claim=target,
                        reproduction={"result": "reproduced"})
            self.assertEqual(inspect(root, ["mapped@1"])["missing_reproduction"], [])

    def test_prefix_collision_does_not_match_another_claim(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.record(root, "claim", "mapped", 1)
            self.record(root, "claim", "mapped-extra", 1)
            target = {"kind": "claim", "id": "mapped-extra", "revision": 1}
            review = {"kind": "verification", "id": "mapped-extra-review", "revision": 1}
            self.record(root, "verification", "mapped-extra-review", 1, claim=target)
            self.record(root, "disposition", "mapped-extra-disposition", 1,
                        target=target, review=review, evidence="supported",
                        verification="independently-reviewed")
            self.assertEqual(inspect(root, ["mapped@1"])["missing_supported_review"],
                             ["mapped@1"])


    def test_shared_execution_must_have_one_run_identity(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.record(root, "verification", "first", 1,
                        run={"execution": "native-1", "trace": {"path": "source-a"}})
            self.record(root, "verification", "second", 1,
                        run={"execution": "native-1", "trace": {"path": "source-b"}})
            conflicts = inspect(root, [])["run_identity_conflicts"]
            self.assertEqual(len(conflicts), 1)
            self.assertEqual(conflicts[0]["execution"], "native-1")

if __name__ == "__main__":
    unittest.main()
