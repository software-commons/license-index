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
        self.source = self.enterContext(patch.object(pull, "frozen_source_id", return_value="5" * 40))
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
        self.tree.assert_called_once_with(self.snapshot, root, linear_head=True)
        self.assertFalse(root.exists())
        self.capture.assert_called_once_with(root, self.snapshot.base, self.snapshot.merge, check_selection=True)
        self.assertIn("refs/pull/144/merge", self.git.call_args_list[0].args)
        self.assertEqual(self.github.get_pull.call_count, 2)

    def test_non_linear_head_stops_before_history_and_evidence_reads(self):
        self.tree.side_effect = pull.SnapshotError("single-parent head required")
        with self.assertRaisesRegex(pull.SnapshotError, "single-parent"):
            self.inspect()
        self.assertTrue(self.tree.call_args.kwargs["linear_head"])
        self.git.assert_not_called()
        self.capture.assert_not_called()

    def test_withdrawal_checks_exact_base_and_live_pull_without_a_frozen_fetch(self):
        self.source.return_value = None
        self.inspect()
        self.git.assert_not_called()
        self.capture.assert_called_once_with(self.tree.call_args.args[1], self.snapshot.base,
                                             self.snapshot.merge, check_selection=True)
        self.github.get_pull.side_effect = [self.snapshot, replace(self.snapshot, base="6" * 40)]
        with self.assertRaisesRegex(DataError, "pull request changed"):
            self.inspect()

    def test_withdrawal_still_captures_exact_group_and_rechecks_queue_ci(self):
        self.source.return_value = None
        group = {"merge": "6" * 40, "queue_ref": "refs/heads/queue", "observed_run_id": 101}
        changed = dict(group, observed_run_id=102)
        with patch.object(pull, "_queue_observation", side_effect=[group, group, group, changed]):
            result = pull.inspect_queue(self.github, 144, group["merge"], 101)
            self.assertEqual(result["queue"], group)
            self.capture.assert_called_once_with(self.tree.call_args.args[1], self.snapshot.base,
                                                 group["merge"], check_selection=True)
            with self.assertRaisesRegex(DataError, "queue identity or CI changed"):
                pull.inspect_queue(self.github, 144, group["merge"], 101)
        self.git.assert_not_called()

    def test_wrong_pin_never_fetches(self):
        with self.assertRaisesRegex(DataError, "unexpected GitHub"):
            pull.inspect_pull(self.github, 144, self.snapshot.head)
        self.tree.assert_not_called()

    def test_proposed_parts_requires_explicit_diagnostic_and_exact_receipt(self):
        receipt = {"authoritative": False, "streams": {"patch": {"sha256": "hash"}},
                   "selection": {"proposed_parts": True, "policy_sha256": pull.PROPOSED_PARTS_POLICY}}
        self.capture.return_value = nullcontext((receipt, {}, self.diff))
        result = pull.inspect_pull(self.github, 144, self.snapshot.merge, proposed_parts=True)
        self.assertIn("unadopted multipart proposal", result["scope"])
        self.assertFalse(result["authoritative"])
        self.assertEqual(self.capture.call_args.kwargs, {"check_selection": True, "proposed_parts": True})
        for invalid in ({"authoritative": True},
                        {"selection": dict(receipt["selection"], policy_sha256="0" * 64)},
                        {"selection": dict(receipt["selection"], proposed_parts=False)}):
            self.capture.return_value = nullcontext(({**receipt, **invalid}, {}, self.diff))
            with self.assertRaisesRegex(DataError, "multipart proposal"):
                pull.inspect_pull(self.github, 144, self.snapshot.merge, proposed_parts=True)
        with self.assertRaisesRegex(DataError, "unexpected GitHub"):
            pull.inspect_pull(self.github, 144, self.snapshot.head, proposed_parts=True)

    def test_review_capture_does_not_expose_a_policy_switch(self):
        with self.assertRaises(TypeError):
            with pull.open_pull_capture(self.github, self.snapshot, None, self.snapshot.merge,
                                        proposed_parts=True):
                self.fail("review capture must use the installed policy")
        self.capture.assert_not_called()

    def test_history_fetch_may_not_switch_target(self):
        self.git.return_value = self.snapshot.head.encode()
        with self.assertRaisesRegex(DataError, "merge moved"):
            self.inspect()
        self.capture.assert_not_called()

    def test_deepen_only_same_merge_ref_until_source_is_reachable(self):
        missing = pull.SnapshotError("source outside shallow tree")
        merge = self.snapshot.merge.encode()
        self.git.side_effect = [b"", merge, missing, b"true", b"", merge, b""]
        self.inspect()
        calls = [c.args for c in self.git.call_args_list if c.args[1] == "fetch"]
        self.assertEqual([c[3] for c in calls], ["--depth=16", "--depth=128"])
        self.assertEqual({c[-1] for c in calls}, {"refs/pull/144/merge"})
        self.assertEqual(self.git.call_args.args[1:],
                         ("merge-base", "--is-ancestor", self.source.return_value, self.snapshot.merge))

    def test_deeper_history_rejects_changed_merge_and_unproven_ancestry(self):
        missing = pull.SnapshotError("unproven ancestry")
        merge = self.snapshot.merge.encode()
        self.git.side_effect = [b"", merge, missing, b"true", b"", self.snapshot.head.encode()]
        with self.assertRaisesRegex(DataError, "merge moved"):
            self.inspect()
        self.git.side_effect = [b"", merge, missing, b"false"]
        with self.assertRaisesRegex(pull.SnapshotError, "unproven ancestry"):
            self.inspect()
        self.git.side_effect = [b"", merge, missing, b"true"] * 2 + [b"", merge, missing]
        with self.assertRaisesRegex(pull.SnapshotError, "unproven ancestry"):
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
