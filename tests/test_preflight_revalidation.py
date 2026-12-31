"""Track evidence deadlines independently of the release authorization gate."""

from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.preflight_revalidation import impact, preflight
from tools.qualification import POLICY_DIGEST, REPOSITORY
from tools.records import DataError, encode


FIRST = "2027-01-02T23:59:59Z"
NEXT = "2027-01-03T00:00:00Z"


def ref(kind, name, revision=1):
    return {"kind": kind, "id": name, "revision": revision}


def record(identity, due, *parents):
    return {**identity, "revalidation": {"due": due}, "upstream": parents}


def edge(owner, basis, relation="support"):
    return {**ref("dependency", owner["id"] + "-" + basis["id"]), "claim": owner,
            "basis": basis, "relation": relation}


class RevalidationTests(unittest.TestCase):
    def setUp(self):
        left, right, self.other = [ref("claim", name) for name in ("left", "right", "other")]
        premise = ref("claim", "unselected")
        self.source = ref("source", "versioned", 2)
        child = ref("source", "copy")
        unrelated = ref("source", "separate")
        self.selected = [left, right, self.other]
        self.rows = [
            record(self.source, FIRST), record(child, NEXT, self.source),
            record(ref("source", "versioned"), "2000-01-01T00:00:00Z"),
            record(unrelated, NEXT), record(premise, FIRST),
            *(record(claim, NEXT) for claim in self.selected),
            edge(premise, child), edge(left, premise, "premise"), edge(right, child, "corroboration"),
            edge(self.other, unrelated), edge(self.other, self.source, "context"),
            edge(self.other, premise, "counterevidence"),
        ]

    def test_transitive_impact_excludes_other_revisions_and_non_support(self):
        plan = impact(self.selected, self.rows)
        self.assertEqual(plan["first_due"], FIRST)
        self.assertEqual(plan["timeline"], {FIRST: 2, NEXT: 5})
        self.assertEqual([row["role"] for row in plan["due"]], ["premise", "source"])
        self.assertEqual(plan["affected_selected"],
                         ["sces/records/claim/left--1.json", "sces/records/claim/right--1.json"])
        self.assertEqual(impact(self.selected[::-1], reversed(self.rows)), plan)

    def test_inclusive_cutoff_and_real_dates(self):
        early = impact(self.selected, self.rows, "2027-01-02T23:59:58Z")
        self.assertEqual(early["affected_selected"], [])
        self.assertEqual(len(impact(self.selected, self.rows, FIRST)["due"]), 2)
        self.assertEqual(len(impact(self.selected, self.rows, NEXT)["affected_selected"]), 3)
        for date in ("2027-02-29T00:00:00Z", "2027-01-02", "2027-01-02T24:00:00Z"):
            with self.subTest(date=date), self.assertRaises(DataError):
                impact(self.selected, self.rows, date)
        with self.assertRaises(DataError):
            impact(self.selected, [record(self.source, "2027-02-30T00:00:00Z"), *self.rows[1:]])

    def test_incomplete_or_cyclic_support_stops_the_plan(self):
        for rows in (self.rows[1:], [*self.rows, self.rows[0]],
                     [record(self.source, FIRST, self.source), *self.rows[1:]],
                     [*self.rows, edge(self.other, self.source, "unknown")],
                     [r for r in self.rows if r.get("relation") != "premise"]):
            with self.assertRaises(DataError):
                impact(self.selected, rows)
        with self.assertRaises(DataError):
            impact(self.selected * 2, self.rows)
        with self.assertRaises(DataError):
            preflight(".", "main")

    def test_exact_report_identity(self):
        selection = {"release": "fixture", "dataset": "license-index", "schema_version": "1.0.0",
                     "source_commit": "1" * 40, "claims": self.selected[:1]}
        raw = encode(selection)
        report = {**selection, "selection_sha256": sha256(raw).hexdigest(),
                  "coverage": {"selected": 1}, "repository": REPOSITORY,
                  "policy": "SCES-1.0", "policy_sha256": POLICY_DIGEST, "synthetic": False}

        def plan(payload, manifest=raw):
            with patch("tools.preflight_revalidation._git", side_effect=[b"commit", manifest, encode(payload), b""]), \
                    patch("tools.preflight_revalidation._rows", return_value=self.rows):
                return preflight(".", "2" * 40)

        self.assertEqual(plan(report)["selected"], 1)
        for value in (True, 1.0):
            with self.subTest(revision=value), self.assertRaises(DataError):
                plan({**report, "claims": [{**self.selected[0], "revision": value}]})
            with self.subTest(count=value), self.assertRaises(DataError):
                plan({**report, "coverage": {"selected": value}})

        for field in ("dataset", "schema_version"):
            for left, right in [(1, True), (1.0, 1), ("other", "other"),
                                (selection[field], False), (False, selection[field])]:
                with self.subTest(field=field, left=left, right=right), self.assertRaises(DataError):
                    changed = encode({**selection, field: left})
                    plan({**report, field: right, "selection_sha256": sha256(changed).hexdigest()}, changed)

    def test_only_frozen_records_count_and_a_changed_manifest_fails(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)

            def git(*args):
                return subprocess.check_output(["git", "-C", folder, "-c", "core.autocrlf=false",
                                                "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                                                "-c", "commit.gpgsign=false", *args]).decode().strip()

            def commit():
                git("add", "--", "sces")
                git("commit", "--quiet", "-m", "Fixture")
                return git("rev-parse", "HEAD")

            git("init", "--quiet")
            for row in self.rows:
                path = root / "sces/records" / row["kind"] / f"{row['id']}--{row['revision']}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(encode(row))
            selection = {"release": "fixture", "dataset": "license-index", "schema_version": "1.0.0",
                         "source_commit": commit(), "claims": self.selected}
            raw = encode(selection)
            manifest = root / "sces/publication.json"
            manifest.write_bytes(raw)
            report = root / "sces/releases/fixture/qualification.json"
            report.parent.mkdir(parents=True)
            report.write_bytes(encode({**selection, "selection_sha256": sha256(raw).hexdigest(),
                                       "coverage": {"selected": len(self.selected)}, "repository": REPOSITORY,
                                       "policy": "SCES-1.0", "policy_sha256": POLICY_DIGEST, "synthetic": False}))
            release = commit()
            manifest.write_bytes(encode({**selection, "claims": self.selected[:1]}))
            self.assertEqual(preflight(root, release)["first_due"], FIRST)
            with self.assertRaisesRegex(DataError, "selection"):
                preflight(root, commit())
