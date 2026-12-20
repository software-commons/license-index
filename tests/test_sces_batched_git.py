"""Exercise Git batch transport against ordinary immutable Git blob reads."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.sces_batched_git import BatchGit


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
