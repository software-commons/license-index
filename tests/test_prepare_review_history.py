"""Offline archive validation against disposable, local Git objects."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import prepare_review_history as history


class CoverageHistoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "source"
        self.root.mkdir()
        self.out = Path(temp.name) / "out"
        self.out.mkdir()
        self.git("init", "-q", "--template=")
        self.git("config", "core.autocrlf", "false")
        (self.root / "ordinary").write_bytes(b"old\n")
        self.base = self.commit()
        self.snapshot = self.root / "registry/coverage/snapshots/checkpoint.json"
        self.snapshot.parent.mkdir(parents=True)
        self.snapshot.write_bytes(b"{}\n")
        self.origin = self.commit()
        (self.root / "ordinary").write_bytes(b"new\n")
        self.head = self.commit()
        self.tree = self.git("rev-parse", "HEAD^{tree}")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.root, *args]).decode().strip()

    def commit(self):
        self.git("add", "--all")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def build(self):
        return history.prepare(self.root, self.out, self.base, self.head, self.tree)

    def test_closure_and_digest_preserve_intermediate_origin_and_old_objects(self):
        with patch.object(history, "_BLOCK", 3):
            receipt = self.build()
        archive = self.out / (self.head + ".zip")
        self.assertEqual(receipt, json.loads(archive.with_suffix(".json").read_bytes()))
        self.assertEqual(receipt["sha256"], sha256(archive.read_bytes()).hexdigest())
        with ZipFile(archive) as z:
            self.assertTrue(all(info.create_system == 3 for info in z.infolist()))
            manifest = json.loads(z.read("manifest.json"))
            snapshot, = manifest["snapshots"].values()
            self.assertEqual(snapshot["commit"], self.origin)
            self.assertEqual(z.read("objects/" + self.git("rev-parse", self.base + ":ordinary")), b"old\n")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.build()
        with TemporaryDirectory() as folder:
            second = history.prepare(self.root, Path(folder), self.base, self.head, self.tree)
            self.assertEqual(second, receipt)
        with self.assertRaisesRegex(ValueError, "ancestry"):
            history._verify(archive, manifest, "0" * 40)
        tampered = self.out / "wrong.zip"
        with ZipFile(archive) as z, ZipFile(tampered, "x") as other:
            for name in z.namelist():
                other.writestr(name, b"[]\n" if name == "objects/" + snapshot["blob"] else z.read(name))
        with self.assertRaisesRegex(ValueError, "identity"):
            history._verify(tampered, manifest, self.tree)

    def test_failed_validation_or_bounds_leave_no_receipt_or_partial_zip(self):
        for key in ("_MAX_OBJECT", "_MAX_ARCHIVE", "_MAX_EXPANDED", "_MAX_OBJECTS",
                    "_MAX_METADATA", "_MAX_TOTAL_METADATA", "_MAX_COMMITS_BYTES"):
            with self.subTest(key=key), patch.object(history, key, 1), self.assertRaises(ValueError):
                self.build()
            self.assertEqual(list(self.out.iterdir()), [])
        with patch.object(history, "_verify", side_effect=ValueError("failed")), self.assertRaises(ValueError):
            self.build()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_receipt_collision_preserves_other_file_and_leaves_verified_zip(self):
        record = self.out / (self.head + ".json")
        verify = history._verify

        def race(*args):
            verify(*args)
            record.write_bytes(b"previous receipt")

        with patch.object(history, "_verify", side_effect=race), self.assertRaises(FileExistsError):
            self.build()
        with ZipFile(record.with_suffix(".zip")) as bundle:
            self.assertIsNone(bundle.testzip())
        self.assertEqual(record.read_bytes(), b"previous receipt")

    def test_refuses_wrong_tree_and_changed_intermediate_snapshot(self):
        self.tree = "0" * 40
        with self.assertRaisesRegex(ValueError, "wrong history tree"):
            self.build()
        self.snapshot.write_bytes(b'{"edited":true}\n')
        self.head = self.commit()
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        with self.assertRaisesRegex(ValueError, "changed coverage snapshot"):
            self.build()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_refuses_restored_snapshot(self):
        original = self.snapshot.read_bytes()
        self.snapshot.write_bytes(b"edited")
        self.commit()
        self.snapshot.write_bytes(original)
        self.head = self.commit()
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        with self.assertRaisesRegex(ValueError, "changed coverage snapshot"):
            self.build()

    def test_refuses_mode_change(self):
        self.git("update-index", "--chmod=+x", "--", self.snapshot.relative_to(self.root).as_posix())
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "mode")
        self.head = self.git("rev-parse", "HEAD")
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        with self.assertRaisesRegex(ValueError, "changed coverage snapshot"):
            self.build()

    def test_limits_escaped_path_bytes_across_siblings(self):
        folder = self.snapshot.parent / ("\U0001f331" * 10)
        folder.mkdir()
        for name in ("one", "two"):
            (folder / name).write_bytes(b"{}")
        self.head = self.commit()
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        encode = history._encode

        def paths_only(value):
            self.assertIsInstance(value, str)
            return encode(value)

        with patch.object(history, "_encode", side_effect=paths_only), patch.object(history, "_MAX_PATH_BYTES", 410):
            with self.assertRaisesRegex(ValueError, "manifest budget"):
                self.build()
        with patch.object(history, "_MAX_SNAPSHOT_ROWS", 3), self.assertRaisesRegex(ValueError, "manifest budget"):
            self.build()

    def test_rejects_gitlink_even_if_removed_at_head(self):
        self.git("update-index", "--add", "--cacheinfo", "160000," + self.base + ",submodule")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "link")
        self.base = self.commit()
        (self.snapshot.parent / "later.json").write_bytes(b"{}")
        self.head = self.commit()
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        with patch.object(history, "_verify", wraps=history._verify) as verify:
            with self.assertRaisesRegex(ValueError, "invalid Git tree entry"):
                self.build()
            verify.assert_called_once()
        self.assertEqual(list(self.out.iterdir()), [])
