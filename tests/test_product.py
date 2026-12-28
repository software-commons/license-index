"""Projection invariants, explicit uncertainty, and separation of data from authority."""

from copy import deepcopy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from commons_engine import Engine, digest, encode, package_bytes, parse
from tools import product, qualification
from tools.records import DataError
from tools.vocabulary import PROFILE, load_policy


def ref(key, revision=1):
    return {"kind": "claim", "id": key, "revision": revision}


def example():
    """Small structural stand-in for testing the projection. No review or authority."""
    report = {"outcome": "structure-and-recorded-review-qualified",
              "repository": "software-commons/license-index", "dataset": "license-index",
              "dataset_version": "0.0.1-test", "synthetic": False, "release": "test",
              "source_commit": "d" * 40,
              "claims": [ref("fixture-identity"), ref("fixture-open"), ref("fixture-explicit"), ref("mapping")]}
    claims = [{"claim": item, "dependencies": []} for item in report["claims"]]
    for position, target in ((3, ref("fixture-explicit")), (2, ref("outside", 7))):
        claims[position]["dependencies"].append(
            {"claim": claims[position]["claim"], "relation": "premise", "basis": target})
    claims.sort(key=lambda row: row["claim"]["id"])
    report["claims"] = [row["claim"] for row in claims]
    report["policy_sha256"] = qualification.POLICY_DIGEST
    report["artifacts"] = [{"path": "sces/releases/test/claims.json",
                            "sha256": digest(qualification._canonical(claims))}]
    from hashlib import sha256
    report.update({
        "policy": "SCES-1.0", "schema_version": "1.0.0", "scope": "Synthetic fixture",
        "review_kind": "separate-codex-executions", "limitations": ["Fixture only"], "exclusions": [],
        "research_cutoff": "2026-01-01T00:00:00Z", "evaluated_at": "2026-01-01T00:00:00Z",
        "selection_sha256": "a" * 64, "inputs_sha256": "b" * 64,
        "gates": {"A": "structural-pass", "B": "admissibility-pass", "C": "recorded-review-pass",
                  "D": "recorded-scientific-controls-pass", "E": "artifact-integrity-pass"},
        "verifications": [
            {"record": {"kind": "verification", "id": f"fixture-{i}-{phase}", "revision": 1},
             "phase": phase, "execution": "fixture-" + phase, "result": "supported",
             "record_sha256": sha256(f"{i}-{phase}".encode()).hexdigest()}
            for i in range(len(claims)) for phase in ("research", "independent-review")],
        "coverage": {"selected": len(claims), "registered": len(claims),
                     "dependencies": max(1, sum(len(row["dependencies"]) for row in claims))},
    })
    claims_bytes = encode(claims)
    identity = {"kind": "license", "name": "Test observation", "state": "active", "id": "example"}
    row = {**identity, "aliases": [], "crosswalks": [], "relations": [],
           "identity_claim": ref("fixture-identity"), "identity_scope": {"edition": "sample"}}
    entity_bytes = encode([row])
    profile = {**identity, "edition": "sample",
               "facts": {"open": [{"state": "unresolved", "claim": ref("fixture-open"),
                                   "projection": {"kind": "direct-tagged-claim"}}],
                         "absent": [{"state": "explicit_absence", "claim": ref("fixture-explicit"),
                                     "projection": {"kind": "reviewed-binding", "mapping_claim": ref("mapping")}}]}}
    snapshot = encode({"definitions": [{"id": key} for key in ("open", "absent", "missing")],
                       "revision": "test", "source_commit": report["source_commit"],
                       "qualification": "selected-sces", "candidates": [profile]})
    manifest = {"status": "checked-development-projection", "release": "test",
                "source_commit": report["source_commit"],
                "sha256": digest(snapshot), "qualified_entities_sha256": digest(entity_bytes),
                "selected_claims_sha256": digest(claims_bytes)}
    adapter = Path(product.__file__).parent
    return {product.ARCHIVED_MANIFEST: encode(manifest), product.ARCHIVED_SNAPSHOT: snapshot,
            product.ARCHIVED_CLAIMS: claims_bytes,
            product.ARCHIVED_ENTITIES: entity_bytes, product.REPORT: encode(report),
            product.PROFILE_NAME: (adapter / PROFILE).read_bytes(),
            product.RULES_NAME: (adapter / product.OPERATIONS).read_bytes()}


class ProjectionTests(unittest.TestCase):
    def test_workflow_runs_two_replicas_of_the_reviewed_projection(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/domain.yml").read_text(encoding="utf-8")
        active = parse((root / "sces/publication.json").read_bytes()) if (root / "sces/publication.json").exists() else None
        self.assertIn('cmp "$target/first/knowledge.zip" "$target/second/knowledge.zip"', workflow)
        self.assertIn('for replica in first second; do', workflow)
        self.assertIn('unzip -p "$target/$replica/$archive.zip" knowledge/cases.json | cmp - knowledge/cases.json', workflow)
        self.assertIn('../action-policy/tools/qualification/knowledge.py', workflow)
        self.assertIn('"$target/$replica/knowledge.zip" knowledge/cases.json --index .', workflow)
        if active:
            report = root / "sces/releases" / active["release"] / "qualification.json"
            self.assertIn("--report-sha256 " + digest(report.read_bytes()), workflow)

    def test_development_claims_are_bound_to_report_parts(self):
        from tools.knowledge import _archive_claims
        files = example()
        manifest = parse(files[product.ARCHIVED_MANIFEST])
        raw = files[product.ARCHIVED_CLAIMS]
        report = files[product.REPORT]
        claims = parse(raw)
        self.assertEqual(_archive_claims(manifest, report, raw), claims)
        claims[0]["claim"]["limitations"] = ["changed"]
        changed = encode(claims)
        manifest["selected_claims_sha256"] = digest(changed)
        with self.assertRaisesRegex(DataError, "artifact digest mismatch"):
            _archive_claims(manifest, report, changed)
        with self.assertRaisesRegex(DataError, "report differs"):
            _archive_claims(dict(manifest, release="another"), report, raw)

    def test_archive_requires_complete_verification_pairs_with_unchanged_claims(self):
        from tools.knowledge import _archive_claims
        files = example()
        manifest = parse(files[product.ARCHIVED_MANIFEST])
        original = files[product.REPORT]
        for case in ("absent", "short", "duplicate", "same-run", "digest", "gate", "date", "extra"):
            report = parse(original)
            rows = report["verifications"]
            if case == "absent":
                del report["verifications"]
            elif case == "short":
                del rows[-2:]
            elif case == "duplicate":
                rows[-1] = rows[1]
            elif case == "same-run":
                rows[1]["execution"] = rows[0]["execution"]
            elif case == "digest":
                rows[0]["record_sha256"] = "invalid"
            elif case == "gate":
                del report["gates"]["C"]
            elif case == "date":
                report["evaluated_at"] = "2026-02-30T00:00:00Z"
            else:
                report["approved"] = True
            files[product.REPORT] = encode(report)
            with self.subTest(case=case):
                with self.assertRaises(DataError):
                    _archive_claims(manifest, files[product.REPORT], files[product.ARCHIVED_CLAIMS])
                with self.assertRaises(DataError):
                    product.projection(files)

    def test_rc2_report_cannot_lose_a_complete_review_pair(self):
        from tools.knowledge import _archive_claims
        root = Path(__file__).resolve().parents[1]
        path = root / "sces/releases" / qualification._RC2_RELEASE / "qualification.json"
        raw = path.read_bytes()
        report = parse(raw)
        qualification._archive_report(report, raw)
        self.assertEqual(len(report["verifications"]), 76394)
        del report["verifications"][-2:]
        self.assertGreater(len(report["verifications"]) // 2, report["coverage"]["selected"])
        manifest = {key: report[key] for key in ("release", "source_commit")}
        for key in (None, "release", "dataset_version"):
            changed = report if key is None else {**report, key: "another"}
            with self.subTest(key=key), self.assertRaisesRegex(DataError, "pinned RC2 report"):
                _archive_claims(dict(manifest, release=changed["release"]),
                                qualification._canonical(changed), b"[]")

    def test_rc2_archived_coverage_includes_premises_and_preserves_historical_totals(self):
        from tools.distribution import _check_report_coverage
        root = Path(__file__).resolve().parents[1]
        folder = root / "sces/releases" / qualification._RC2_RELEASE
        report = parse((folder / "qualification.json").read_bytes())
        path = root / "registry/coverage/snapshots/2026-12-26-rc2-controlled-revalidation.json"
        saved = parse(path.read_bytes())
        _check_report_coverage(saved, report)
        counts = saved["assessment"]["qualification"]
        self.assertEqual(counts["recorded_independently_reviewed_claims"], 38548)
        for value in (0, 38183, 38196, 38197, 38549):
            counts["recorded_independently_reviewed_claims"] = value
            with self.subTest(value=value), self.assertRaisesRegex(DataError, "offline coverage"):
                _check_report_coverage(saved, report)

    def test_rc2_questionnaire_cannot_acquire_selected_status_from_an_archive(self):
        from tools.knowledge import _check_archived_vocabulary
        for status in ("selected-sces", "archive-observation", "unverified", None):
            snapshot = {"revision": qualification._RC2_RELEASE, "question_vocabulary_qualification": status}
            with self.subTest(status=status), self.assertRaisesRegex(DataError, "question vocabulary"):
                _check_archived_vocabulary(snapshot, encode({"sha256": digest(encode(snapshot))}))

    def test_rc2_cases_are_independent_of_package_checksums(self):
        from tools.distribution import _check_rc2_cases
        raw = (Path(__file__).resolve().parents[1] / "knowledge/cases.json").read_bytes()
        cases = parse(raw)
        self.assertEqual(len(cases), 28)
        _check_rc2_cases(raw)
        _check_rc2_cases(encode(cases))
        files = example()
        files[product.REPORT] = encode(dict(parse(files[product.REPORT]), release=qualification._RC2_RELEASE))
        cases[0]["expect"]["status"] = "supported"
        for changed in (None, b"[]", b"{", encode(cases)):
            if changed is not None:
                files["knowledge/cases.json"] = changed
            with self.subTest(changed=changed is None), self.assertRaisesRegex(DataError, "RC2 conformance cases"):
                product.projection(files)

    def test_rc2_requires_every_schema_in_the_trusted_edition(self):
        from tools.distribution import BUNDLE_SUPPORT, _check_rc2_support
        root = Path(__file__).resolve().parents[1]
        names = {name for name in BUNDLE_SUPPORT if name.startswith("schemas/")}
        self.assertEqual(len(names), 6)
        data = {name: (root / name).read_bytes() for name in names | {"knowledge/cases.json"}}
        _check_rc2_support(data)
        for name in sorted(names):
            changed = data.copy()
            del changed[name]
            with self.subTest(missing=name), self.assertRaisesRegex(DataError, "schema inventory"):
                _check_rc2_support(changed)
            changed[name] = b"{}"
            with self.subTest(replaced=name), self.assertRaisesRegex(DataError, "schema differs"):
                _check_rc2_support(changed)
        with self.assertRaisesRegex(DataError, "schema inventory"):
            _check_rc2_support({**data, "schemas/domain/extra.json": b"{}"})

    def test_extracted_rc2_checks_files_under_the_supplied_root(self):
        from tools.distribution import _check_rc2_directory, _RC2_SCHEMAS
        trusted = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for name in set(_RC2_SCHEMAS) | {"knowledge/cases.json"}:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((trusted / name).read_bytes())
            _check_rc2_directory(root)
            path = root / "schemas/domain/generated-license-review-v1.schema.json"
            path.write_bytes(b"{}")
            with self.assertRaisesRegex(DataError, "RC2 schema differs"):
                _check_rc2_directory(root)
            path.unlink()
            with self.assertRaisesRegex(DataError, "RC2 schema inventory"):
                _check_rc2_directory(root)

    def test_same_edition_cannot_redefine_classification(self):
        files = example()
        doc = product.projection(files)
        rules = parse(files[product.RULES_NAME])
        for definitions in (rules, doc["rules"]):
            expression = definitions["operations"]["classify"]["expression"]
            expression["any"] = expression.pop("all")
        files[product.RULES_NAME] = encode(rules)
        doc["attachments"] = {name: digest(data) for name, data in files.items()}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "changed.zip"
            path.write_bytes(package_bytes(doc, files))
            with self.assertRaisesRegex(DataError, "unexpected operation definitions"):
                product.open_product(path)

    def test_rehashed_claim_text_must_match_fixed_report(self):
        files = example()
        doc = product.projection(files)
        claims = parse(files[product.ARCHIVED_CLAIMS])
        claims[0]["claim"]["text"] = "substituted"
        files[product.ARCHIVED_CLAIMS] = encode(claims)
        manifest = parse(files[product.ARCHIVED_MANIFEST])
        manifest["selected_claims_sha256"] = digest(files[product.ARCHIVED_CLAIMS])
        files[product.ARCHIVED_MANIFEST] = encode(manifest)
        doc["attachments"] = {name: digest(data) for name, data in files.items()}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "changed.zip"
            path.write_bytes(package_bytes(doc, files))
            with self.assertRaisesRegex(DataError, "SCES claims artifact digest mismatch"):
                product.open_product(path)

    def test_pinned_parts_bind_order_names_and_contents(self):
        files = example()
        report = parse(files[product.REPORT])
        claims = parse(files[product.ARCHIVED_CLAIMS])
        parts = [qualification._canonical(group) for group in (claims[:2], claims[2:])]
        artifacts = [{"path": f"sces/releases/test/claims-{n:04d}.json", "sha256": digest(data)}
                     for n, data in enumerate(parts, 1)]
        with patch.object(qualification, "_CLAIM_PART_BYTES", max(map(len, parts))):
            files[product.REPORT] = encode(dict(report, artifacts=artifacts))
            product.projection(files)
            for changed in (artifacts[::-1], artifacts[:1], [artifacts[0], dict(artifacts[1], path="other")],
                            [artifacts[0], dict(artifacts[1], sha256="0" * 64)]):
                files[product.REPORT] = encode(dict(report, artifacts=changed))
                with self.assertRaises(DataError):
                    product.projection(files)

    def test_evidence_and_three_distinct_states(self):
        members = example()
        doc = product.projection(members)
        row = doc["records"][0]
        self.assertEqual(row["facts"]["state.absent"]["value"], ["explicit_absence"])
        self.assertEqual(row["facts"]["state.open"], {"value": None, "evidence": ["fixture-open"]})
        self.assertIsNone(row["facts"]["state.missing"]["value"])
        self.assertEqual(row["facts"]["assessed"]["value"], ["absent", "open"])
        self.assertEqual(row["facts"]["openQuestions"]["value"], ["missing", "open"])
        engine = Engine(doc)
        self.assertEqual(engine.run("lookup", id="example")["status"], "unresolved")
        for question, expected in (("open", True), ("missing", False)):
            result = engine.run("has-assessment", id="example", attribute=question)
            self.assertIs(result["value"], expected)
            self.assertEqual(result["status"], "unqualified")
            self.assertIsNone(result["identity"]["approval"])

    def test_projection_and_attachments_are_bound_even_after_rehash(self):
        files = example()
        doc = product.projection(files)
        archive = package_bytes(doc, files)
        other = dict(reversed(list(files.items())))
        self.assertEqual(archive, package_bytes(product.projection(other), other))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "observations.zip"
            path.write_bytes(archive)
            engine, payload = Engine.open_product(path, sha256=digest(encode(doc)))
            self.assertEqual(engine.describe()["records"], 1)
            self.assertEqual(files, payload)
            # The small structural fixture intentionally lacks the governed source
            # catalog. Even a matching digest cannot substitute for domain replay.
            for reader in (product.open_product, product.open_interpreter):
                with self.assertRaisesRegex(DataError, "missing rights or discovery records"):
                    reader(path, sha256=digest(encode(doc)))
            doc["records"][0]["facts"]["state.open"]["value"] = ["permit"]
            path.write_bytes(package_bytes(doc, files))
            for reader in (product.open_product, product.open_interpreter):
                with self.assertRaisesRegex(DataError, "common view"):
                    reader(path)

    def test_mapping_and_transitive_premises_can_veto_an_assessment(self):
        doc = product.projection(example())
        facts = doc["records"][0]["facts"]
        support = {"fixture-explicit", "mapping", "premise:outside@7"}
        self.assertEqual(set(facts["state.absent"]["evidence"]), support)
        for key in ("assessed", "openQuestions"):
            self.assertTrue(support.issubset(facts[key]["evidence"]))
        self.assertEqual(doc["evidence"]["premise:outside@7"]["status"], "provisional")
        for key in support:
            for reason in ("withdrawn", "conflicting"):
                altered = deepcopy(doc)
                altered["evidence"][key]["status"] = reason
                engine = Engine(altered)
                answer = engine.run("has-assessment", id="example", attribute="absent")
                self.assertIsNone(answer["value"])
                self.assertEqual(answer["status"], "unresolved" if reason == "withdrawn" else reason)
                self.assertIn(key, answer["trace"][0]["evidence"])
                compared = engine.run("compare", left="example", right="example")
                self.assertIsNone(compared["value"]["state.absent"]["equal"])

    def test_rehashed_license_view_cannot_skip_scoped_replay(self):
        files = {**example(), "catalog.json": b"{}", "LICENSE": b"sample"}
        document = product.projection(files)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "observations.zip"
            path.write_bytes(package_bytes(document, files))
            for reader in (product.open_product, product.open_interpreter):
                with self.subTest(reader=reader.__name__), patch.object(product, "Catalog") as catalog, \
                        patch.object(product, "validate_discovery"), \
                        patch.object(product, "load_knowledge", side_effect=DataError("invalid scoped findings")) as replay:
                    with self.assertRaisesRegex(DataError, "invalid scoped findings"):
                        reader(path)
                    replay.assert_called_once_with(catalog.return_value, None)

    def test_product_validator_keeps_exactly_one_complete_scoped_replay(self):
        from types import SimpleNamespace
        from tools import distribution, index, knowledge

        files = {**example(), "catalog.json": b"{}", "LICENSE": b"sample"}
        engine = Engine(product.projection(files))
        args = index.parser().parse_args(["validate", "--json"])
        # Retain the actual product binding, private directory and archived branch.
        # The fixture has no real discovery tree or legal findings.
        with (patch.object(product, "Catalog", side_effect=lambda root: SimpleNamespace(root=root)),
              patch.object(distribution, "qualified", return_value=(None, ())),
              patch.object(distribution, "_validate_discovery", return_value=({}, {})) as discovery,
              patch.object(distribution, "coverage_assessment", return_value={}),
              patch.object(knowledge, "load_knowledge") as replay):
            result, _ = index.validate_product(engine, files, args)
            self.assertTrue(result["valid"])
            self.assertIsNone(result["qualification"])
            discovery.assert_called_once()
            replay.assert_called_once_with(discovery.call_args.args[0], None)
            self.assertFalse(discovery.call_args.args[0].root.exists())
            replay.side_effect = DataError("invalid scoped findings")
            with self.assertRaisesRegex(DataError, "invalid scoped findings"):
                index.validate_product(engine, files, args)
            with self.assertRaisesRegex(DataError, "common view"):
                index.validate_product(engine, {**files, "LICENSE": b"changed"}, args)
            for request in (["show", "MIT"], ["validate", "--policy", "policy"]):
                with self.assertRaisesRegex(DataError, "expected offline validation"):
                    index.validate_product(engine, files, index.parser().parse_args(request))
            self.assertEqual(replay.call_count, 2)

    def test_missing_or_stale_mapping_cannot_be_replaced_by_the_source(self):
        for mapping in (None, ref("mapping", 2), ref("outside", 7), ref("fixture-open"), ref("fixture-explicit")):
            files = example()
            snapshot = parse(files[product.ARCHIVED_SNAPSHOT])
            fact = snapshot["candidates"][0]["facts"]["absent"][0]
            fact["projection"]["mapping_claim"] = mapping
            files[product.ARCHIVED_SNAPSHOT] = encode(snapshot)
            manifest = parse(files[product.ARCHIVED_MANIFEST])
            manifest["sha256"] = digest(files[product.ARCHIVED_SNAPSHOT])
            files[product.ARCHIVED_MANIFEST] = encode(manifest)
            with self.subTest(mapping=mapping), self.assertRaises(DataError):
                product.projection(files)

    def test_selection_must_pin_real_revisions(self):
        files = example()
        base = parse(files[product.REPORT])
        for change in ("synthetic", "revision", "boolean", "authority", "duplicate", "count", "reserved"):
            report = deepcopy(base)
            if change == "synthetic":
                report["synthetic"] = True
            elif change == "revision":
                report["claims"][0]["revision"] = 2
            elif change == "boolean":
                report["claims"][0]["revision"] = True
            elif change == "authority":
                report["outcome"] = "provisional"
            elif change == "duplicate":
                report["claims"][-1] = report["claims"][0]
            elif change == "count":
                report["coverage"]["selected"] = 5
            else:
                report["claims"][0]["id"] = "index:operations"
            with self.subTest(change=change), self.assertRaises(DataError):
                product.projection({**files, product.REPORT: encode(report)})

    def test_profile_operations_and_evidence_are_required(self):
        original = example()
        for name in original:
            files = dict(original)
            del files[name]
            with self.subTest(missing=name), self.assertRaises(DataError):
                product.projection(files)
        raw = original[product.PROFILE_NAME]
        self.assertEqual(load_policy(raw)["authority"], "implementation-policy")
        with self.assertRaisesRegex(DataError, "pinned"):
            load_policy(raw + b" ")
        with self.assertRaisesRegex(DataError, "manifest|selection|snapshot"):
            product.projection({**original, product.ARCHIVED_ENTITIES: b"[]"})
        with self.assertRaisesRegex(DataError, "interpretation profile"):
            product.projection({**original, product.PROFILE_NAME: raw + b" "})


class ExportTests(unittest.TestCase):
    def test_producer_version(self):
        import tomllib
        from tools import distribution, records
        project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text("utf-8"))
        version = project["project"]["version"]
        self.assertEqual(records.VERSION, version)
        with TemporaryDirectory() as tmp:
            receipt = distribution.write_bundle(Path(tmp).resolve() / "test.zip", {})
            self.assertEqual(receipt["software_version"], version)

    def test_pair_preflight_and_retry(self):
        from types import SimpleNamespace
        from tools import atomic_file
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            catalog = SimpleNamespace(root=root)
            first, second = root / "development.zip", root / "knowledge.zip"

            def build():
                product.build(catalog, second, development=first, policy=None)

            for occupied in (first, second):
                occupied.write_bytes(b"keep")
                with patch.object(product, "bundle_members") as prepare, self.assertRaises(atomic_file.InstallError):
                    build()
                prepare.assert_not_called()
                self.assertEqual(occupied.read_bytes(), b"keep")
                occupied.unlink()
            members = {product.ARCHIVED_SNAPSHOT: b"snapshot", product.REPORT: b"report"}
            with (patch.object(product, "bundle_members", return_value=(members, {"release": "test"})),
                  patch.object(product, "product_bytes", return_value=(b"knowledge", {})),
                  patch.object(product, "_exact_file", return_value=b"report")):
                def occupy_destination(*args):
                    second.write_bytes(b"occupied during build")
                    return b"knowledge", {}

                with (patch.object(product, "product_bytes", side_effect=occupy_destination),
                      self.assertRaises(atomic_file.InstallError)):
                    build()
                self.assertFalse(first.exists())
                self.assertEqual(second.read_bytes(), b"occupied during build")
                second.unlink()
                build()
                self.assertTrue(first.is_file())
                self.assertEqual(second.read_bytes(), b"knowledge")

    @unittest.skipUnless(os.name == "posix", "POSIX rollback")
    def test_pair_preserves_replacement_during_rollback(self):
        from tools import atomic_file
        rename = os.rename
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            first, second = root / "development.zip", root / "knowledge.zip"
            second.write_bytes(b"occupied")
            for collision in (False, True):
                def race(source, target, **kwargs):
                    self.assertEqual(source, first.name)
                    replacement = root / "concurrent"
                    replacement.write_bytes(b"other writer")
                    replacement.replace(first)
                    rename(source, target, **kwargs)
                    if collision:
                        first.write_bytes(b"newer writer")

                with patch.object(os, "rename", side_effect=race) as move:
                    with self.assertRaises(atomic_file.InstallError) as caught:
                        atomic_file.write_pair(first, b"ours", second, b"other")
                    move.assert_called_once()
                self.assertEqual(second.read_bytes(), b"occupied")
                if collision:
                    saved, = root.glob(".license-index-*.tmp/rollback")
                    self.assertIn(str(saved), str(caught.exception))
                    self.assertEqual(saved.read_bytes(), b"other writer")
                    self.assertEqual(first.read_bytes(), b"newer writer")
                else:
                    self.assertEqual(first.read_bytes(), b"other writer")
                first.unlink()

    def test_reviewed_development_programs(self):
        from tools import distribution as dist
        root = Path(__file__).resolve().parents[1]
        programs = {name: (root / name).read_bytes() for name in dist.BUNDLE_SUPPORT
                    if name.startswith("tools/") or name in dist._LAUNCHERS}
        dist._check_rc2_programs(programs)
        for name in programs:
            with self.subTest(name=name), self.assertRaises(DataError):
                dist._check_rc2_programs({**programs, name: programs[name] + b" "})
        with self.assertRaises(DataError):
            dist._check_rc2_programs({**programs, "tools/extra.py": b""})
        with self.assertRaises(DataError):
            dist._check_rc2_programs({k: v for k, v in programs.items() if k != "license-index"})
        pin = dist._RC2_PROGRAMS.encode()
        programs["tools/distribution.py"] = programs["tools/distribution.py"].replace(pin, b"1" * 64)
        with self.assertRaises(DataError):
            dist._check_rc2_programs(programs)

    @unittest.skipUnless(os.name == "posix", "POSIX rollback")
    def test_pair_preserves_in_place_writer_during_and_after_rollback(self):
        from tools import atomic_file
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            first, second = root / "development.zip", root / "knowledge.zip"

            def fail(*args):
                writer = self.enterContext(first.open("wb"))
                writer.write(b"concurrent")
                writer.flush()
                held.append(writer)
                raise OSError("second failed")

            held = []
            with patch.object(atomic_file, "write_license", side_effect=fail):
                with self.assertRaisesRegex(atomic_file.InstallError, "second failed") as caught:
                    atomic_file.write_pair(first, b"ours", second, b"other")
            saved, = root.glob(".license-index-*.tmp/rollback")
            self.assertIn(str(saved), str(caught.exception))
            self.assertFalse(first.exists())
            self.assertFalse(second.exists())
            self.assertEqual(saved.read_bytes(), b"concurrent")
            atomic_file.write_pair(first, b"retry", second, b"done")
            held[0].write(b" edit")
            held[0].close()
            self.assertEqual(saved.read_bytes(), b"concurrent edit")
            self.assertEqual(first.read_bytes(), b"retry")

    def test_extracted_inventory_rejects_extra_file_and_package(self):
        from tools import distribution as dist
        source = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "tools").mkdir()
            for name in dist.BUNDLE_SUPPORT:
                if name.startswith("tools/") or name in dist._LAUNCHERS:
                    (root / name).write_bytes((source / name).read_bytes())
            dist._check_extracted_programs(root)
            extra = root / "tools/extra.py"
            extra.write_bytes(b"")
            with self.assertRaisesRegex(DataError, "program inventory"):
                dist._check_extracted_programs(root)
            extra.unlink()
            package = root / "tools/index"
            package.mkdir()
            (package / "__init__.py").write_bytes(b"")
            with self.assertRaisesRegex(DataError, "program inventory"):
                dist._check_extracted_programs(root)
