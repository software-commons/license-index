"""Exercise remote-write failure boundaries without network access."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from tools import review_gate as gate
from tools.records import DataError


@unittest.skipUnless(os.name == "posix", "issuer requires POSIX directory sync")
class WriteRecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name).resolve(strict=True)
        self.audit = self.state / "review"
        self.audit.mkdir()
        self.publisher = Mock(return_value={"id": 17, "status": "in_progress"})
        self.suspended = self.state / "issuance-suspended"

    def operation(self, phase="admission", rollback=False):
        return gate._CheckWrite(self.audit, "a" * 40, phase, "b" * 64, self.publisher,
                                rollback=rollback)

    def blocked(self):
        with self.assertRaisesRegex(DataError, "operator reconciliation"):
            gate._require_reconciled(self.state)

    def test_successful_creation_and_completion(self):
        op = self.operation()
        intent = json.loads(op.marker.read_bytes())
        self.assertEqual(intent["target"], "a" * 40)
        self.assertEqual(intent["decision_sha256"], "b" * 64)
        op("synthetic-secret", {"status": "in_progress"})
        self.blocked()
        self.publisher.return_value = {"id": 17, "status": "completed", "conclusion": "success"}
        row = op("synthetic-secret", {"status": "completed"}, check_id=17)
        self.assertEqual(json.loads((self.audit / "admission-1-response.json").read_bytes())["id"], 17)
        self.assertEqual(json.loads((self.audit / "admission-2-response.json").read_bytes())["conclusion"],
                         "success")
        receipt = self.audit / "issued-check.json"
        gate.save(receipt, gate.encode(row))
        op.finish(receipt)
        gate._require_reconciled(self.state)
        for item in self.audit.iterdir():
            self.assertNotIn(b"synthetic-secret", item.read_bytes())

    def test_lost_creation_response_and_second_writer(self):
        op = self.operation()
        self.publisher.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            op("fixture", {})
        self.blocked()
        with self.assertRaises(FileExistsError):
            self.operation("queue")
        self.publisher.assert_called_once()

    def test_partial_retirement_and_lost_update(self):
        op = self.operation("retire-queue-merge")
        op("fixture", {}, check_id=17)
        self.publisher.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            op("fixture", {}, check_id=18)
        self.blocked()
        self.assertEqual(json.loads((self.audit / "retire-queue-merge-2-request.json").read_bytes())["check_id"], 18)

    def test_lost_ref_does_not_hide_writes_or_auto_clear_an_empty_listing(self):
        self.operation("queue")
        github = Mock()
        for rows in ([], [{"id": 15}, {"id": 16}]):
            with patch.object(gate, "passing_checks", return_value=rows) as history:
                with self.assertRaisesRegex(DataError, "operator reconciliation") as error:
                    gate._require_reconciled(self.state, github)
                self.assertIn(str([r["id"] for r in rows]), str(error.exception))
                self.assertEqual(history.call_args.args[2:], ("a" * 40, 5893334))
                self.assertTrue(history.call_args.kwargs["include_pending"])
        self.assertFalse(github.mock_calls)
        self.blocked()

    def test_suspension_after_remote_success_blocks_local_completion(self):
        op = self.operation()
        op("fixture", {}, check_id=17)
        receipt = self.audit / "issued-check.json"
        gate.save(receipt, b"{}")
        self.suspended.touch()
        with self.assertRaisesRegex(DataError, "suspension"):
            op.finish(receipt)
        self.blocked()

    def test_suspension_before_completion_and_separate_rollback(self):
        op = self.operation()
        op("fixture", {})
        self.suspended.touch()
        with self.assertRaisesRegex(DataError, "suspension"):
            op("fixture", {}, check_id=17)
        self.publisher.assert_called_once()
        rollback = self.operation("retire-queue-admission", rollback=True)
        rollback("fixture", {}, check_id=17)
        receipt = self.audit / "revocation-result.json"
        gate.save(receipt, b"{}")
        rollback.finish(receipt)
        self.blocked()

    def test_missing_local_receipt_after_completion(self):
        op = self.operation("queue")
        op("fixture", {})
        op("fixture", {}, check_id=17)
        with self.assertRaises(FileNotFoundError):
            op.finish(self.audit / "issued-check.json")
        self.blocked()

    def test_failed_flush_before_remote_write(self):
        op = self.operation()
        with patch.object(os, "fsync", side_effect=OSError(28, "no space")):
            with self.assertRaises(OSError):
                op("fixture", {})
        self.publisher.assert_not_called()
        self.blocked()

    def test_failed_response_persistence_after_remote_write(self):
        op = self.operation()
        with patch.object(gate, "_durable_record", side_effect=[None, OSError(28, "no space")]):
            with self.assertRaises(OSError):
                op("fixture", {})
        self.publisher.assert_called_once()
        self.blocked()

    def test_process_exit_before_admission_index(self):
        pid = os.fork()
        if pid == 0:
            try:
                self.operation()("fixture", {})
            except BaseException:
                os._exit(2)
            os._exit(0)
        self.assertEqual(os.waitpid(pid, 0)[1], 0)
        self.blocked()

    def test_marker_lookup_fails_closed(self):
        self.assertFalse(gate._marker_present(self.suspended))
        self.suspended.symlink_to(self.state / "absent")
        self.assertTrue(gate._marker_present(self.suspended))
        self.suspended.unlink()
        for name in ("issuance-suspended", "write-unresolved.json", "rollback-unresolved.json"):
            path = self.state / name
            for error in (PermissionError, OSError):
                with patch.object(Path, "lstat", side_effect=error):
                    with self.assertRaises(error):
                        gate._marker_present(path)
        op = self.operation()
        receipt = self.audit / "issued-check.json"
        gate.save(receipt, b"{}")
        with patch.object(Path, "lstat", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                op("fixture", {})
            self.publisher.assert_not_called()
            with self.assertRaises(PermissionError):
                op.finish(receipt)
            with self.assertRaises(PermissionError):
                gate._require_reconciled(self.state, Mock())
        self.blocked()

    def test_killed_writer_leaves_both_competitors_locked_out(self):
        import signal
        import select
        from types import SimpleNamespace
        args = SimpleNamespace(state_dir=self.state, revoke_only=False)
        reader, writer = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(reader)

            def pause_after_post(*a, **kw):
                os.write(writer, b"1")
                signal.pause()

            def dispatch(*a, **kw):
                self.publisher.side_effect = pause_after_post
                self.operation()("fixture", {})

            try:
                with patch.object(gate, "run", dispatch):
                    gate.run_serialized(args, Mock(), Mock())
            finally:
                os._exit(1)
        os.close(writer)
        try:
            self.assertTrue(select.select([reader], [], [], 10)[0])
            self.assertEqual(os.read(reader, 1), b"1")
            for args.revoke_only in (False, True):
                with self.assertRaisesRegex(DataError, "another protected review"):
                    gate.run_serialized(args, Mock(), Mock())
        finally:
            os.close(reader)
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
        self.blocked()
        # The lock was released by process exit. The durable marker alone
        # must block two fresh writers before either looks up the live PR.
        for rows in ([], [{"id": 17, "conclusion": "success"}]):
            pid = os.fork()
            if pid == 0:
                args = SimpleNamespace(state_dir=self.state, mode="review", app_id=5893334,
                                       queue_admission=True, reviewer=Mock(), pull=1)
                client = Mock()
                try:
                    with patch.object(gate, "passing_checks", return_value=rows):
                        gate.run_serialized(args, client, Mock())
                except DataError as exc:
                    if "operator reconciliation" in str(exc) and not client.mock_calls:
                        os._exit(0)
                except BaseException:
                    pass
                os._exit(1)
            self.assertEqual(os.waitpid(pid, 0)[1], 0)
            self.blocked()
