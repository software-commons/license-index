"""Exercise an extracted CLI against recorded observations without issuing a selection."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from publication_fixture import withdrawn_report
from tools.distribution import BUNDLE_SUPPORT, licensing_catalog_bytes, licensing_projection_artifacts
from tools.qualification import _exact_file, _read_pinned_claims, _report
from tools.records import Catalog


class OfflineLauncherTests(unittest.TestCase):
    def test_extracted_adaptive_commands(self):
        source = Path(__file__).resolve().parents[1]
        report = withdrawn_report(source)
        withdrawn = report is not None
        if not withdrawn:
            release = json.loads(_exact_file(source / "sces/publication.json"))["release"]
            report = _report(source, release)
        catalog = Catalog(source)
        inputs = licensing_catalog_bytes(catalog, report)
        if inputs is None:
            if not withdrawn:
                self.skipTest("Pre-engine release without adaptive catalogs")
            files = {}
        else:
            # A previously extracted bundle retains historical observations.
            # Build only a temporary reader fixture from the immutable bytes.
            rows = _read_pinned_claims(report, lambda path: _exact_file(source / path))
            files = licensing_projection_artifacts(catalog, report, rows, catalog_bytes=inputs)
            files.update(inputs)
        with TemporaryDirectory() as folder:
            work = Path(folder).resolve()
            extracted = work / "offline copy"
            # Only the runtime, schema files and observation inputs are needed.
            # No policy, Git history, source checkout or signed status travels.
            with ZipFile(work / "fixture.zip", "x") as z:
                for name in sorted(BUNDLE_SUPPORT):
                    if name.startswith(("tools/", "schemas/")) or name in ("license-index", "license-index.cmd"):
                        z.write(source / name, name)
                for name, data in files.items():
                    z.writestr(name, data)
            with ZipFile(work / "fixture.zip") as z:
                z.extractall(extracted)
            entry = extracted / ("license-index.cmd" if os.name == "nt" else "license-index")
            entry.chmod(0o700)
            env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
            (work / "tools.py").write_text("raise RuntimeError('unexpected import')\n", encoding="ascii")

            def run(*arguments, stdin=b"", status=0):
                result = subprocess.run([str(entry), *arguments], input=stdin, capture_output=True,
                                        cwd=work, env=env, timeout=90)
                self.assertEqual(result.returncode, status, (arguments, result.stderr[-800:]))
                if status:
                    self.assertEqual(result.stdout, b"")
                    return json.loads(result.stderr)["error"]
                self.assertTrue(result.stdout)
                return json.loads(result.stdout) if "--json" in arguments else result.stdout.decode("utf-8")

            answers = b'[{"attribute_id":"use_software","state":"permit","strength":"mandatory"}]'
            if withdrawn:
                # Point the installed launcher at the actual withdrawn checkout.
                # It must not reuse its own bundled observations there.
                flags = ("--root", str(source))
                target = work / "draft.zip"
                for args in (("choose", "--answers", "-"),
                             ("generate", "--write", "--output", str(target))):
                    with self.subTest(args=args):
                        error = run(*flags, *args, "--json", stdin=answers, status=1)
                        self.assertIn("offline bundles need a checked qualified snapshot", error)
                        self.assertFalse(target.exists())
                archive = work / "withdrawn.zip"
                error = run(*flags, "bundle", str(archive), "--json", status=1)
                self.assertEqual(error, "cannot bundle a withdrawn licensing catalog")
                self.assertFalse(archive.exists())
                if inputs is None:
                    return
            chosen = run("choose", "--answers", "-", "--json", stdin=answers)
            self.assertEqual(chosen["status"], "unverified_archive")
            self.assertIsNone(chosen["recommended"])
            self.assertGreater(chosen["population_count"], 0)
            self.assertIn("check grant", run("choose", stdin=b"done\n"))
            draft = run("generate", "--json")
            self.assertFalse(draft["package"].get("LICENSE"))
            self.assertIn("preview", run("generate", stdin=b"done\n"))
            pair = ("compare", "MIT", "Apache-2.0")
            parsed = run(*pair, "--json")
            self.assertTrue(parsed["rows"])
            for record in (chosen, draft, parsed):
                self.assertEqual(record["knowledge_qualification"], "archive-observation")
            for flags in ((), ("--legal",), ("--detailed",)):
                display = run(*pair, *flags)
                self.assertIn("MIT", display)
                self.assertIn("Apache", display)
            self.assertIn("unknown", run("compare", "MIT", "unknown-invalid-license-id", "--json", status=1))
            claims = extracted / "licensing/selected-claims-v1.json"
            claims.write_bytes(claims.read_bytes() + b" ")
            self.assertIn("integrity", run(*pair, "--json", status=1))
