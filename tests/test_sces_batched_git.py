"""Exercise Git batch transport against ordinary immutable Git blob reads."""

from pathlib import Path
from types import SimpleNamespace
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.qualification import _canonical, _session_deadline
from tools.records import DataError
from tools.sces_batched_git import BatchGit, session_receipt


class SessionDeadlineTests(unittest.TestCase):
    def test_support_closure_and_publication_binding(self):
        selected = _canonical({"release": "r", "claims": [["claim", "selected"]]})
        report = {"release": "r"}
        claim, premise = ("claim", "selected"), ("claim", "premise")
        direct, parent, other = (("source", name) for name in ("direct", "parent", "other"))
        def record(year, *upstream):
            return {"revalidation": {"due": f"{year}-01-01T00:00:00Z"}, "upstream": upstream}
        policy = {"key": tuple, "SUPPORT": {"premise", "support"}}
        registry = SimpleNamespace(
            files={"sces/publication.json": selected, "sces/releases/r/qualification.json": _canonical(report)},
            records={claim: record(2035), premise: record(2034), direct: record(2033, parent),
                     parent: record(2032), other: record(2000)},
            edges={claim: [{"relation": "premise", "basis": premise},
                           {"relation": "context", "basis": other}],
                   premise: [{"relation": "support", "basis": direct}]},
            active_reviews={claim, premise})
        receipt = session_receipt(registry, policy)
        self.assertEqual(_session_deadline(receipt, selected, report).year, 2032)
        registry.records[premise] = record(2031)
        self.assertEqual(session_receipt(registry, policy)["deadline"], "2031-01-01T00:00:00Z")
        for change in ({"selection": "0"*64}, {"report": "0"*64}, {"deadline": None},
                       {"deadline": "2031-02-29T00:00:00Z"}, {"deadline": "2031-01-01"}):
            with self.subTest(change=change), self.assertRaises(DataError):
                _session_deadline({**receipt, **change}, selected, report)
        registry.active_reviews.remove(premise)
        with self.assertRaisesRegex(ValueError, "unreviewed"):
            session_receipt(registry, policy)


class BatchGitTests(unittest.TestCase):
    def test_exact_blob_bytes_and_missing_object_rejection(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            def git(*args):
                return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout
            git("init", "--quiet")
            git("config", "core.autocrlf", "false")
            data = root / "sces" / "records"
            data.mkdir(parents=True)
            (data / "one.json").write_bytes(b'{"one":"first"}\n')
            (data / "two.json").write_bytes(b'{"two":"second"}\n')
            archive = root / "sces/releases/sample"
            archive.mkdir(parents=True)
            (archive / "claims.json").write_bytes(b"[]\n")
            git("add", "sces")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "records")
            commit = git("rev-parse", "HEAD").decode().strip()
            calls = []
            def original(repo, *args):
                calls.append(args)
                return git(*args)
            batch = BatchGit(root, original)
            try:
                for name in ("one.json", "two.json", "one.json"):
                    expression = f"{commit}:sces/records/{name}"
                    self.assertEqual(batch(root, "show", expression), original(root, "show", expression))
                listing = ("ls-tree", "-r", "-z", "--name-only", commit, "--",
                           "sces/adoption.json", "sces/records", "sces/artifacts")
                history = (*listing[:6], "sces/records", "sces/artifacts", "sces/releases", "sces/advisories")
                archived = f"{commit}:sces/releases/sample/claims.json"
                self.assertEqual(batch(root, *history), git(*history))
                with patch.object(batch, "blob", wraps=batch.blob) as read:
                    self.assertEqual(batch(root, "show", archived), git("show", archived))
                    read.assert_called_once_with(git("rev-parse", archived).decode().strip())
                with patch.object(batch, "blob", return_value=b"wrong"):
                    with self.assertRaisesRegex(RuntimeError, "identity mismatch"):
                        batch(root, "show", archived)
                batch(root, *listing)
                with patch.object(batch, "blob", wraps=batch.blob) as read:
                    self.assertEqual(batch(root, "show", archived), git("show", archived))
                    read.assert_called_once_with(archived)
                expression = f"{commit}:sces/records/one.json"
                oid = git("rev-parse", expression).decode().strip()
                for _ in range(2):
                    self.assertEqual(batch(root, *listing), git(*listing))
                    with patch.object(batch, "blob", wraps=batch.blob) as read:
                        self.assertEqual(batch(root, "show", expression), git("show", expression))
                        read.assert_called_once_with(oid)
                with patch.object(batch, "blob", return_value=b"wrong"):
                    with self.assertRaisesRegex(RuntimeError, "identity mismatch"):
                        batch(root, "show", expression)
                with patch.object(batch, "original", side_effect=[git(*listing), b""]):
                    with self.assertRaisesRegex(RuntimeError, "inconsistent"):
                        batch(root, *listing)
                self.assertIsNone(batch.index_commit)
                batch(root, *listing)
                before = len(calls)
                with self.assertRaises(subprocess.CalledProcessError):
                    batch(root, "show", f"{commit}:sces/records/missing.json")
                self.assertEqual(len(calls), before + 1)
                with self.assertRaises(subprocess.CalledProcessError):
                    batch(root, "show", f"{commit}:sces/records/one.json\nHEAD")
                self.assertEqual(len(calls), before + 2)
            finally:
                batch.close()


if __name__ == "__main__":
    unittest.main()
