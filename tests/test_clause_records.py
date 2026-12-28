"""Exact-byte and path-bound tests for the per-record clause catalog assembler."""

from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from tools.clause_records import (assemble_clause_catalog,
                                  clause_records_digest, read_clause_record_bytes)
from tools.records import DataError, encode


ENTITY = "123456789abc4def8abc123456789abc"
SPEC = "a" * 64


def header():
    return encode({"schema_version": "1.0.0", "knowledge_revision": "reviewed-v1",
                   "clauses": [], "rules": [], "equivalences": []})


def clause(identifier):
    text = f"{identifier} text."
    return {"id": identifier, "version": "1.0.0", "order": 10,
            "text": text, "text_sha256": sha256(text.encode()).hexdigest(),
            "expresses": [], "requires": [], "excludes": [], "variables": [],
            "qualifications": {}, "reuse_scope": "compose", "source": {"kind": "test"},
            "entity_id": ENTITY, "applicability": {}}


def rule(identifier):
    return {"id": identifier, "version": "1.0.0", "kind": "risk",
            "when": [{"attribute": "usage", "decision": "permit"}],
            "message": "Review use.", "question_ids": [], "qualification": {},
            "profile_entity_id": ENTITY, "profile_key": "basic-profile",
            "profile_version": "1.0.0"}


def equivalence():
    return {"spec_sha256": SPEC, "entity_id": ENTITY, "identifier": "Example-1.0",
            "text_route": {"identifier": "Example-1.0", "sha256": "b" * 64},
            "qualification": {}}


class ClauseRecordTests(unittest.TestCase):
    def test_empty_header_preserves_historical_digest(self):
        raw = header()
        self.assertEqual(assemble_clause_catalog(raw, {}), {
            "schema_version": "1.0.0", "knowledge_revision": "reviewed-v1",
            "clauses": [], "rules": [], "equivalences": []})
        self.assertEqual(clause_records_digest(raw, {}), sha256(raw).hexdigest())

    def test_records_assemble_in_path_order_and_bind_exact_bytes(self):
        first = "licensing/clauses/records/alpha.json"
        second = "licensing/clauses/records/zeta.json"
        rule_path = "licensing/clauses/rules/usage-risk.json"
        equivalence_path = f"licensing/clauses/equivalences/{ENTITY}--{SPEC}.json"
        records = {second: encode(clause("zeta")), rule_path: encode(rule("usage-risk")),
                   equivalence_path: encode(equivalence()), first: encode(clause("alpha"))}
        assembled = assemble_clause_catalog(header(), records)
        self.assertEqual([row["id"] for row in assembled["clauses"]], ["alpha", "zeta"])
        self.assertEqual(assembled["rules"][0]["id"], "usage-risk")
        self.assertEqual(assembled["equivalences"][0]["entity_id"], ENTITY)
        digest = clause_records_digest(header(), records)
        self.assertEqual(digest, clause_records_digest(header(), dict(reversed(list(records.items())))))
        changed = {**records, second: encode({**clause("zeta"), "order": 11})}
        self.assertNotEqual(digest, clause_records_digest(header(), changed))
        self.assertNotEqual(digest, clause_records_digest(
            encode({**assemble_clause_catalog(header(), {}), "knowledge_revision": "reviewed-v2"}),
            records))

    def test_unenforced_output_and_profile_fields_are_rejected(self):
        coverage = {**clause("coverage"), "output_name": "COVERAGE.txt"}
        profile = {**rule("profile"), "clauses": ["coverage"]}
        with self.assertRaisesRegex(DataError, "supported fields"):
            assemble_clause_catalog(header(), {
                "licensing/clauses/records/coverage.json": encode(coverage)})
        with self.assertRaisesRegex(DataError, "supported fields"):
            assemble_clause_catalog(header(), {
                "licensing/clauses/rules/profile.json": encode(profile)})

    def test_rejects_nonempty_header_unknown_fields_and_unbound_paths(self):
        raw = header()
        with self.assertRaisesRegex(DataError, "empty arrays"):
            assemble_clause_catalog(encode({**assemble_clause_catalog(raw, {}),
                                             "clauses": [clause("alpha")]}), {})
        with self.assertRaisesRegex(DataError, "only version"):
            assemble_clause_catalog(encode({**assemble_clause_catalog(raw, {}),
                                             "approved": True}), {})
        row = clause("alpha")
        path = "licensing/clauses/records/alpha.json"
        for records in (
            {"licensing/clauses/records/wrong.json": encode(row)},
            {path: encode({**row, "approval": "OSI-approved"})},
            {path: b'{"id":"alpha"}'},
            {"licensing/clauses/records/nested/alpha.json": encode(row)},
        ):
            with self.subTest(records=records), self.assertRaises(DataError):
                assemble_clause_catalog(raw, records)
        with self.assertRaisesRegex(DataError, "duplicate clause catalog ID"):
            assemble_clause_catalog(raw, {path: encode(row),
                                          "licensing/clauses/rules/alpha.json": encode(rule("alpha"))})
        with self.assertRaisesRegex(DataError, "equivalence filename"):
            assemble_clause_catalog(raw, {
                f"licensing/clauses/equivalences/{ENTITY}--{'b' * 64}.json":
                    encode(equivalence())})

    def test_windows_device_names_rejected_for_clauses_and_rules(self):
        for section, make in (("records", clause), ("rules", rule)):
            for identifier in ("con", "prn", "aux", "nul", "com1", "com9", "lpt1", "lpt9"):
                with self.subTest(section=section, identifier=identifier):
                    with self.assertRaisesRegex(DataError, "Windows reserved"):
                        assemble_clause_catalog(header(), {
                            f"licensing/clauses/{section}/{identifier}.json":
                                encode(make(identifier))})
        self.assertEqual(assemble_clause_catalog(header(), {
            "licensing/clauses/records/consulting.json": encode(clause("consulting"))
        })["clauses"][0]["id"], "consulting")

    def test_reader_accepts_absent_directories_and_rejects_extra_entries(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(read_clause_record_bytes(root), {})
            records_dir = root / "licensing/clauses/records"
            records_dir.mkdir(parents=True)
            path = records_dir / "alpha.json"
            raw = encode(clause("alpha"))
            path.write_bytes(raw)
            self.assertEqual(read_clause_record_bytes(root), {
                "licensing/clauses/records/alpha.json": raw})
            (records_dir / "notes.txt").write_text("draft", encoding="utf-8")
            with self.assertRaisesRegex(DataError, "unexpected clause record entry"):
                read_clause_record_bytes(root)
            (records_dir / "notes.txt").unlink()
            (records_dir / "nested").mkdir()
            with self.assertRaisesRegex(DataError, "unexpected clause record entry"):
                read_clause_record_bytes(root)

    def test_reader_rejects_windows_reparse_directory_without_is_junction(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "licensing/clauses/records"
            folder.mkdir(parents=True)
            (folder / "alpha.json").write_bytes(encode(clause("alpha")))
            original = Path.lstat

            def reparse_lstat(path):
                result = original(path)
                if path == folder:
                    return SimpleNamespace(st_mode=result.st_mode,
                                           st_file_attributes=0x400)
                return result

            with patch.object(Path, "lstat", reparse_lstat):
                with self.assertRaisesRegex(DataError, "linked clause record directory"):
                    read_clause_record_bytes(root)

    def test_reader_rejects_record_replacement_between_check_and_open(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "licensing/clauses/records"
            folder.mkdir(parents=True)
            item = folder / "alpha.json"
            item.write_bytes(encode(clause("alpha")))
            outside = root / "outside.json"
            outside.write_bytes(b"outside")
            original_open = os.open
            replaced = False

            def racing_open(path, flags, *args, **kwargs):
                nonlocal replaced
                if not replaced and str(path).endswith("alpha.json"):
                    replaced = True
                    item.unlink()
                    try:
                        item.symlink_to(outside)
                    except (OSError, NotImplementedError):
                        self.skipTest("this host cannot create a symbolic link")
                return original_open(path, flags, *args, **kwargs)

            with patch("tools.clause_records.os.open", side_effect=racing_open):
                with self.assertRaises(DataError):
                    read_clause_record_bytes(root)
            self.assertTrue(replaced)

    @unittest.skipUnless(os.name == "nt", "Windows final-handle path check")
    def test_windows_reader_rejects_transient_parent_redirection(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "licensing/clauses/records"
            folder.mkdir(parents=True)
            (folder / "alpha.json").write_bytes(encode(clause("alpha")))
            with patch("tools.clause_records._windows_final_path",
                       return_value=os.path.normcase(str(root / "outside.json"))):
                with self.assertRaisesRegex(DataError, "escaped catalog directory"):
                    read_clause_record_bytes(root)

    def test_reader_rejects_linked_record(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            records_dir = root / "licensing/clauses/records"
            records_dir.mkdir(parents=True)
            target = root / "target.json"
            target.write_bytes(encode(clause("alpha")))
            try:
                (records_dir / "alpha.json").symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("this host cannot create a symbolic link")
            with self.assertRaisesRegex(DataError, "unexpected clause record entry"):
                read_clause_record_bytes(root)


if __name__ == "__main__":
    unittest.main()
