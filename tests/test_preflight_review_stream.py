"""Exercise the local transport without issuing reviews or fetching Git objects."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools import preflight_review_stream as stream
from tools.qualification import _blob_hash
from tools.records import DataError
from tools.review_snapshot import capture_candidate_patch


class ReviewStreamTests(TestCase):
    def test_chunks_require_exact_complete_ordered_bytes(self):
        data = b"abc123xyz!"
        spool = BytesIO()
        receipt = stream._capture(BytesIO(data), spool, 3, len(data))
        stream._verify(spool, receipt, 3)
        self.assertEqual(spool.read(), data)
        self.assertEqual(receipt["sha256"], sha256(data).hexdigest())
        for bad in (data[:-1], data + b"!", b"123abcxyz!", b"X" + data[1:]):
            with self.subTest(bad=bad), self.assertRaises(DataError):
                stream._verify(BytesIO(bad), receipt, 3)
        for chunks in (receipt["chunks"][:-1], list(reversed(receipt["chunks"]))):
            with self.assertRaises(DataError):
                stream._verify(BytesIO(data), {**receipt, "chunks": chunks}, 3)
        with self.assertRaises(DataError):
            stream._capture(BytesIO(data), BytesIO(), 3, len(data) - 1)

    def test_path_collisions_and_nonregular_blobs_fail(self):
        header = b"100644 blob " + b"a"*40 + b"\t"
        valid = header + b"sces/records/one.json\0"
        self.assertEqual(stream._inventory(BytesIO(valid), set()), 1)
        for bad in (valid[:-1], valid * 2, valid + valid.replace(b"one", b"ONE"),
                    valid.replace(b"100644", b"120000"), header + b"sces/../out\0"):
            with self.subTest(bad=bad), self.assertRaises(DataError):
                stream._inventory(BytesIO(bad), set())

    def test_blob_identity_order_and_binary_payload(self):
        def record(data):
            oid = _blob_hash(data, "sha1").encode()
            return oid, oid + b" blob %d\n" % len(data) + data + b"\n"
        first, a = record(b"x\0\n\xff")
        second, b = record(b"")
        with patch.object(stream, "_MAX_BLOB", 2):
            stream._check_objects(BytesIO(a+b), [first, second])
        for bad in (a, b+a, a+a, a+b+b, a[:-1]+b, a.replace(b"x", b"z")+b):
            with self.assertRaises(DataError):
                stream._check_objects(BytesIO(bad), [first, second])

    def test_exact_patch_and_shared_objects(self):
        from types import SimpleNamespace
        with TemporaryDirectory() as work:
            root = Path(work).resolve()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args])
            def commit(label):
                git("add", "--", "sces")
                git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", label)
                return git("rev-parse", "HEAD").decode().strip()
            git("init", "--quiet")
            git("config", "core.autocrlf", "false")
            files = root / "sces"
            files.mkdir()
            (files / "one").write_bytes(b"one\n")
            (files / "same").write_bytes(b"one\n")
            base = commit("base")
            (files / "one").write_bytes(b"two\0\xff")
            candidate = commit("candidate")
            snapshot = SimpleNamespace(base=base, merge=candidate)
            expected = capture_candidate_patch(snapshot, root)
            with (patch.object(stream, "_MAX_INVENTORY", 17),
                  patch.object(stream, "_MAX_EVIDENCE", 9),
                  patch.object(stream, "MAX_DIFF_BYTES", 11)):
                result = stream.inspect(root, base, candidate)
            self.assertFalse(result["authoritative"])
            self.assertEqual(result["distinct_blobs"], 2)
            self.assertEqual(result["streams"]["candidate"]["paths"], 2)
            self.assertEqual(result["streams"]["patch"]["sha256"], sha256(expected).hexdigest())
            for receipt in result["streams"].values():
                self.assertGreater(len(receipt["chunks"]), 1)
            with self.assertRaises(DataError):
                stream.inspect(root, base, git("rev-parse", "HEAD^{tree}").decode().strip())
