"""Parity and failure cases for temporary reviewer inputs."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools import preflight_review_graph as graph
from tools.records import DataError
from tools.review_gate import EVIDENCE_PROOF_BATCH, evidence_proofs, patch_body_inspected, save
from tools.review_payload import CapturedFile, check_patch_capacity, payload_digest, reviewer_files


class ReviewPayloadTests(unittest.TestCase):
    def test_ranges_and_proofs_match_bytes_across_batches(self):
        raw = {str(i): bytes(i % 3) for i in range(EVIDENCE_PROOF_BATCH + 1)}
        mapped = {k: CapturedFile(b"x" + v + b"y", 1, len(v), sha256(v).hexdigest())
                  for k, v in raw.items()}
        names, files = reviewer_files(mapped)
        self.assertEqual(list(names.values()), sorted(raw))
        expected = {name: raw[key] for name, key in names.items()}
        proofs = list(evidence_proofs("fixture", files))
        self.assertEqual(len(proofs), 2)
        self.assertEqual(proofs, list(evidence_proofs("fixture", expected)))

    def test_chunked_copy_and_exclusive_creation(self):
        data = b"\x00\r\n" * 400000
        item = CapturedFile(b"x" + data, 1, len(data), sha256(data).hexdigest())
        self.assertEqual(payload_digest(item, b"test"), sha256(b"test" + data).hexdigest())
        with TemporaryDirectory() as directory:
            path = Path(directory) / "input"
            save(path, item)
            self.assertEqual(path.read_bytes(), data)
            with self.assertRaises(FileExistsError):
                save(path, item)

    def test_short_io_and_changed_bytes_fail_even_with_nonce(self):
        source = bytearray(b"ab")
        item = CapturedFile(source, 0, 2, sha256(source).hexdigest())
        with patch.object(BytesIO(), "write", return_value=1) as write:
            target = SimpleNamespace(write=write)
            with self.assertRaisesRegex(DataError, "short review file write"):
                item.transfer(destination=target)
        source[0] = 0
        with self.assertRaisesRegex(DataError, "digest mismatch"):
            payload_digest(item, b"nonce")
        source.clear()
        with self.assertRaisesRegex(DataError, "short review file read"):
            item.transfer()
        with self.assertRaisesRegex(DataError, "extent"):
            CapturedFile(source, -1, 1, "")

    def test_handoff_counts_reused_blobs_for_each_filename(self):
        current = SimpleNamespace(paths={"a": 1, "b": 1}, index={1: (0, 3, "")})
        with self.assertRaisesRegex(DataError, "missing selected"):
            graph._handoff(current, {"missing"})
        with patch.object(graph, "_MAX_HANDOFF_FILES", 1):
            with self.assertRaisesRegex(DataError, "file count"):
                graph._handoff(current, current.paths)
        with patch.object(graph, "_MAX_HANDOFF_BYTES", 5):
            with self.assertRaisesRegex(DataError, "bytes exceed"):
                graph._handoff(current, current.paths)

    def test_oversized_lines_cannot_be_matched_by_prefix_or_lower_priority(self):
        data = b"new file mode 100644\n@@ example\n+  \n+" + b"x" * 2000000
        item = CapturedFile(b"outside" + data + b"\n+hidden", 7, len(data), sha256(data).hexdigest())
        with patch("tools.review_payload.MAX_TRACE_BYTES", 1024):
            for payload in (b"@@ h\n+" + b"a" * 1022, b"@@ h\n+" + b'"' * 510):
                with self.assertRaisesRegex(DataError, "trace limit"):
                    check_patch_capacity(CapturedFile(payload, 0, len(payload), sha256(payload).hexdigest()))
            with self.assertRaisesRegex(DataError, "trace limit"):
                check_patch_capacity(item)
            check_patch_capacity(CapturedFile(data + b"\n-z", 0, len(data) + 3, sha256(data + b"\n-z").hexdigest()))
        self.assertFalse(patch_body_inspected(item, ["new file mode 100644\n+  \n+xxx\n+hidden"]))
        self.assertTrue(patch_body_inspected(data + b"\n-y\r", ["-y\r"]))
        self.assertFalse(patch_body_inspected(data + b"\n-y\r", ["-y"]))
