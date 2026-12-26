"""Exercise the actual hosted history guards with disposable Git commits."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import textwrap
import unittest


DOMAIN = Path(__file__).resolve().parents[1] / ".github/workflows/domain.yml"


@unittest.skipUnless(os.name == "posix", "The registry jobs use Ubuntu Bash")
class DomainWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workflow = DOMAIN.read_text(encoding="utf-8")
        self.env = dict(PATH=os.environ["PATH"], GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = directory.name

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args],
            cwd=self.root, env=self.env, text=True).strip()

    def shell(self, script, **variables):
        return subprocess.run(["bash", "-c", textwrap.dedent(script)], cwd=self.root,
                              env={**self.env, **variables}, capture_output=True, text=True)

    def test_history_jobs_require_exact_head_and_distinct_ancestor(self):
        self.git("init", "-q")
        self.git("commit", "-qm", "base", "--allow-empty")
        base = self.git("rev-parse", "HEAD")
        self.git("commit", "-qm", "candidate", "--allow-empty")
        head = self.git("rev-parse", "HEAD")
        other = self.git("commit-tree", "HEAD^{tree}", "-m", "unrelated")
        for job in ("platform", "staging"):
            section = self.workflow.split(f"\n  {job}:\n", 1)[1]
            script = section.split("BASE_SHA: ", 1)[1].split("run: |\n", 1)[1]
            script = script.split('          args=(--base "$BASE_SHA")\n', 1)[0]
            self.assertIn("registry_head=", script)
            self.assertIn("merge-base --is-ancestor", script)
            for predecessor, expected in ((base, head), ("", head), ("0" * 40, head),
                                          ("HEAD~1", head), (head, head), (other, head), (base, other)):
                with self.subTest(job=job, predecessor=predecessor, expected=expected):
                    result = self.shell(script, BASE_SHA=predecessor, GITHUB_SHA=expected)
                    self.assertEqual(result.returncode == 0, (predecessor, expected) == (base, head),
                                     result.stderr)

    def test_inactive_staging_accepts_only_the_expected_rejection(self):
        section = self.workflow.split('mkdir -- "$staging/first"\n', 1)[1]
        branch = textwrap.dedent(section.split("\n          fi\n          require_registry_checkout", 1)[0])
        script = """set -euo pipefail
staging=$PWD
mkdir first
stage_candidate() {
    printf '%s' "$DIAGNOSTIC" >&2
    return "$STATUS"
}
""" + branch
        expected = "stage release: no active SCES-qualified release to stage\n"
        for status, message in ((1, expected), (2, expected), (1, expected + "additional failure\n"),
                                (1, ""), (0, expected)):
            with self.subTest(status=status, message=message), TemporaryDirectory(dir=self.root) as work:
                result = self.shell('cd "$WORK"\n' + script, WORK=work, STATUS=str(status), DIAGNOSTIC=message)
                self.assertEqual(result.returncode == 0, status == 1 and message == expected, result.stderr)

    def test_registry_requires_both_upstream_jobs(self):
        job = self.workflow.split("\n  registry:\n", 1)[1]
        self.assertIn("needs: [platform, staging]", job)
        script = job.split("run: |\n", 1)[1]
        for platform in ("success", "failure", "cancelled", "skipped"):
            for staging in ("success", "failure", "cancelled", "skipped"):
                result = self.shell(script, PLATFORM_RESULT=platform, STAGING_RESULT=staging)
                self.assertEqual(result.returncode == 0, platform == staging == "success")
