"""Live PR inspection boundaries without network access."""
from contextlib import nullcontext
from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock, patch

from tools import preflight_review_pull as pull
from tools.records import DataError
from tools.review_snapshot import PullSnapshot, REPOSITORY_ID


class PullPreflightTests(TestCase):
    def setUp(self):
        self.snapshot = PullSnapshot(REPOSITORY_ID, 144, "1" * 40, "2" * 40, "3" * 40)
        self.github = Mock()
        self.github.get_pull.return_value = self.snapshot
        self.tree = self.enterContext(patch.object(pull, "capture_candidate_tree", return_value="4" * 40))
        self.enterContext(patch.object(pull, "capture_control_paths", return_value=["tools/file"]))
        self.git = self.enterContext(patch.object(pull, "_git", return_value=self.snapshot.merge.encode()))
        self.capture = self.enterContext(patch.object(pull, "open_capture"))
        self.diff = Mock()
        self.diff.transfer.return_value = "hash"
        receipt = {"authoritative": False, "streams": {"patch": {"sha256": "hash"}}}
        self.capture.return_value = nullcontext((receipt, {}, self.diff))

    def inspect(self):
        return pull.inspect_pull(self.github, 144, self.snapshot.merge)

    def test_receipt_binds_tree_controls_and_current_policy(self):
        result = self.inspect()
        self.assertFalse(result["authoritative"])
        self.assertEqual(result["tree"], "4" * 40)
        self.assertEqual(result["protected_paths"], ["tools/file"])
        self.assertEqual(result["snapshot"]["head"], self.snapshot.head)
        root = self.tree.call_args.args[1]
        self.assertFalse(root.exists())
        self.capture.assert_called_once_with(root, self.snapshot.base, self.snapshot.merge, check_selection=True)
        self.assertIn("refs/pull/144/merge", self.git.call_args_list[0].args)
        self.assertEqual(self.github.get_pull.call_count, 2)

    def test_wrong_pin_never_fetches(self):
        with self.assertRaisesRegex(DataError, "unexpected GitHub"):
            pull.inspect_pull(self.github, 144, self.snapshot.head)
        self.tree.assert_not_called()

    def test_history_fetch_may_not_switch_target(self):
        self.git.return_value = self.snapshot.head.encode()
        with self.assertRaisesRegex(DataError, "merge moved"):
            self.inspect()
        self.capture.assert_not_called()

    def test_inconsistent_patch_fails(self):
        self.diff.transfer.return_value = "changed"
        with self.assertRaisesRegex(DataError, "patch changed"):
            self.inspect()

    def test_changed_live_head_invalidates_receipt(self):
        self.github.get_pull.side_effect = [self.snapshot, replace(self.snapshot, head="5" * 40)]
        with self.assertRaisesRegex(DataError, "pull request changed"):
            self.inspect()
