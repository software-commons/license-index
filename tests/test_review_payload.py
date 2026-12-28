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
    def test_history_inspection_freezes_exact_bytes_and_preserves_issuer_limit(self):
        from contextlib import ExitStack
        from tools import review_gate as gate
        from tools.records import encode

        base, head = "a" * 40, "b" * 40
        content = b"exact archive" * 100
        with (TemporaryDirectory() as folder, patch.object(gate, "PROTECTED_HISTORY_ROOT", Path(folder)),
              patch.object(gate, "protected_path") as checked, patch.object(gate, "MAX_HISTORY_BYTES", 8),
              patch.object(gate, "_MAX_INSPECTION_HISTORY_BYTES", len(content)),
              patch("tools.review_payload._BLOCK", 27)):
            root = Path(folder)
            archive = root / (head + ".zip")
            receipt = dict(repository=gate.REPOSITORY, base=base, head=head, bytes=len(content),
                           sha256=sha256(content).hexdigest())
            record = root / (head + ".json")
            record.write_bytes(encode(receipt))
            archive.write_bytes(content)
            with self.assertRaisesRegex(DataError, "archive size"):
                gate.load_review_history(base, head)
            with ExitStack() as stack:
                options = dict(inspection=(stack, root))
                with self.assertRaisesRegex(DataError, "ancestry"):
                    gate.load_review_history("f" * 40, head, **options)
                raw, found, files = gate.load_review_history(base, head, **options)
                checked.assert_called_with(archive, directory=False)
                self.assertEqual((raw, found), (encode(receipt), receipt))
                frozen = files[gate.REVIEW_HISTORY_NAME]
                archive.write_bytes(b"changed")
                save(root / "staged", frozen)
                self.assertEqual((root / "staged").read_bytes(), content)
                self.assertEqual(list(evidence_proofs("test", files, label="history-proof")),
                                 list(evidence_proofs("test", {gate.REVIEW_HISTORY_NAME: content},
                                                      label="history-proof")))
                for bad in (content[:-1], content + b"!", b"!" + content[1:]):
                    archive.write_bytes(bad)
                    with self.assertRaisesRegex(DataError, "history archive"):
                        gate.load_review_history(base, head, **options)
                record.write_bytes(encode(dict(receipt, bytes=len(content) + 1)))
                with self.assertRaisesRegex(DataError, "archive size"):
                    gate.load_review_history(base, head, **options)
            self.assertTrue(frozen._source.closed)

    def test_history_ceiling_is_checked_before_opening_content(self):
        from contextlib import ExitStack
        from tools import review_gate as gate
        from tools.records import encode

        base, head = "a" * 40, "b" * 40
        with (TemporaryDirectory() as folder, ExitStack() as stack,
              patch("tools.review_payload.shutil.disk_usage", return_value=SimpleNamespace(free=1024**3)),
              patch.object(gate, "PROTECTED_HISTORY_ROOT", Path(folder)),
              patch.object(gate, "protected_path") as checked):
            root = Path(folder)
            record = root / (head + ".json")
            archive = root / (head + ".zip")
            receipt = dict(repository=gate.REPOSITORY, base=base, head=head, sha256="c" * 64)
            for inspection, mib in ((None, 16), ((stack, root), 512)):
                for extra in (0, 1):
                    record.write_bytes(encode(dict(receipt, bytes=mib * 1024**2 + extra)))
                    checked.reset_mock()
                    if extra:
                        with self.assertRaisesRegex(DataError, "archive size"):
                            gate.load_review_history(base, head, inspection=inspection)
                        checked.assert_called_once_with(record, directory=False)
                    else:
                        # A missing file proves the exact limit reached the open without a large fixture.
                        with self.assertRaises(FileNotFoundError):
                            gate.load_review_history(base, head, inspection=inspection)
                        checked.assert_called_with(archive, directory=False)

    def test_staging_counts_empty_files_and_rounds_each_extent_separately(self):
        from tools.review_payload import check_staging_capacity
        disk = SimpleNamespace(f_frsize=4096, f_bavail=3, f_files=100, f_favail=3)
        with patch("tools.review_payload.os.statvfs", create=True, return_value=disk):
            data = [b"", b"a", CapturedFile(bytes(8192), 3, 4097, "unused")]
            check_staging_capacity(Path("."), iter(data))
            disk.f_favail = 2
            with self.assertRaisesRegex(DataError, "3 files but only 2"):
                check_staging_capacity(Path("."), data)
            disk.f_files = 0  # No inode statistics
            disk.f_bavail = 2
            with self.assertRaisesRegex(DataError, "12288 bytes but only 8192"):
                check_staging_capacity(Path("."), data)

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

    def test_large_reviewer_map_round_trip_uses_lexical_proof_order(self):
        from tools.records import encode, decode

        # Above 99,999 paths a new digit changes lexical order. Keep the
        # original path association while checking the reviewer's sort order.
        raw = {f"sces/records/{i:06}.json": str(i).encode("ascii") for i in range(100001, 0, -1)}
        names, files = reviewer_files(raw)
        restored = decode(encode({"sces_review_files": names}))["sces_review_files"]
        self.assertEqual(restored, names)
        ordered = sorted(restored)
        self.assertEqual(ordered[9999:10003], ["sces-10000.data", "sces-100000.data",
                                             "sces-100001.data", "sces-10001.data"])
        self.assertEqual(restored["sces-100000.data"], "sces/records/100000.json")
        proofs = list(evidence_proofs("fixture", files))
        for number, start in enumerate(range(0, len(ordered), EVIDENCE_PROOF_BATCH)):
            expected = sha256()
            for name in ordered[start:start + EVIDENCE_PROOF_BATCH]:
                digest = sha256(b"fixture" + raw[restored[name]]).hexdigest()
                expected.update(f"{name} {digest}\n".encode("ascii"))
            self.assertEqual(proofs[number], f"sces-proof {number} {expected.hexdigest()}")
        self.assertEqual(len(proofs), (len(raw) + EVIDENCE_PROOF_BATCH - 1) // EVIDENCE_PROOF_BATCH)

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
