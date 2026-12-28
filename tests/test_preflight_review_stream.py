"""Exercise the local transport without issuing reviews or fetching Git objects."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tools import preflight_review_graph as graph
from tools import preflight_review_stream as stream
from tools.preflight_review_graph import _check_payload, _payload_digests
from tools.qualification import _blob_hash, _canonical
from tools.records import DataError
from tools.review_snapshot import capture_candidate_patch


class ReviewStreamTests(TestCase):
    def test_handoff_matches_issuer_encoding_and_rechecks_every_file(self):
        from tools.records import encode
        from tools.review_payload import CapturedFile
        data = bytearray(b"prefixpayload")
        file = CapturedFile(data, 6, 7, sha256(b"payload").hexdigest())
        for files in ({}, {"one": file}, {"z": b"", "a": file, 'é"\n𐐀': b"payload", "copy": file}):
            hashes = {k: stream.payload_digest(v) for k, v in files.items()}
            self.assertEqual(stream._handoff_digest(files), sha256(encode(hashes)).hexdigest())
        data[-1] ^= 1
        with self.assertRaisesRegex(DataError, "digest mismatch"):
            stream._handoff_digest({"first": b"valid", "last": file})

    def test_discarded_claims_validate_exact_rows_at_every_window_boundary(self):
        from tools.qualification import _canonical_claim_rows
        rows = [{"a": "é𐐀},[{\"x\":1}]", "b": [{"nested": "\n\\"}]}, {}, {"z": ["א"]}]
        data = _canonical(rows)
        for window in range(1, len(data) + 2):
            self.assertEqual(list(_canonical_claim_rows(data, window=window)), rows)
        for invalid in (b"[]\n", b"[{},]\n", b"[{}, {}]\n", b"[{}{}]\n", b"[{},null,{}]\n",
                        b'[{"a":1,"a":1}]\n', b'[{"a":1,}]\n', b'[{"b":1,"a":2}]\n',
                        b'[{"a":"\\u00e9"}]\n', b'[{"a":"\xff"}]\n', data[:-1], data + b"\n"):
            for window in (1, 9, len(data)):
                with self.assertRaises(ValueError):
                    list(_canonical_claim_rows(invalid, window=window))

    def test_discarded_multipart_claims_enforce_greedy_boundaries_and_identity(self):
        from tools.qualification import _read_claim_artifacts
        refs = [dict(kind="claim", id=k, revision=1) for k in ("aa", "bb")]
        rows = [dict(claim=ref, dependencies=[]) for ref in refs]
        data = {k: _canonical([v]) for k, v in zip(("part1", "part2"), rows)}
        report = dict(claims=refs, artifacts=[dict(path=k, sha256=sha256(v).hexdigest()) for k, v in data.items()])
        combined = len(_canonical(rows))
        for retain in (True, False):
            with patch("tools.qualification._CLAIM_PART_BYTES", combined):
                with self.assertRaisesRegex(DataError, "part boundaries"):
                    _read_claim_artifacts(report, list(data), data.__getitem__, retain=retain)
            with patch("tools.qualification._CLAIM_PART_BYTES", combined - 1):
                self.assertEqual(_read_claim_artifacts(report, list(data), data.__getitem__, retain=retain),
                                 rows if retain else [])
                with self.assertRaisesRegex(DataError, "identity mismatch"):
                    _read_claim_artifacts(dict(report, claims=refs[::-1]), list(data), data.__getitem__, retain=retain)

    def test_rebuild_parts_by_canonical_byte_size_including_commas_and_newlines(self):
        rows = {"a": {"text": "é"}, "b": {"text": "A"}, "c": {"text": "Z"}, "e": {"link": 1}}
        graph = SimpleNamespace(rows=rows, edges={"a": ["e"], "b": [], "c": []})
        claims = [{"claim": rows[key], "dependencies": [rows[e] for e in graph.edges[key]]}
                  for key in "abc"]
        def checksum(group):
            return sha256(_canonical(group)).hexdigest()
        size = len(_canonical(claims[:2]))
        self.assertEqual(_payload_digests(graph, "cba", None), [checksum(claims)])
        self.assertEqual(_payload_digests(graph, "cba", size),
                         [checksum(claims[:2]), checksum(claims[2:])])
        self.assertEqual(_payload_digests(graph, "cba", size - 1),
                         [checksum(claims[:1]), checksum(claims[1:])])
        with self.assertRaisesRegex(DataError, "oversized"):
            _payload_digests(graph, "abc", len(_canonical(claims[:1])) - 1)

    def test_review_summary_cache_and_long_execution_fallback_check_the_same_fields(self):
        from tools.preflight_review_graph import _Rows, _check_reviews
        from tools.review_evidence import _record_path

        class Files(dict):
            def digest(self, path):
                return sha256(self[path]).hexdigest()

        files = Files()
        rows = _Rows(files)
        rows.review_fields = {}
        keys, summaries = [], []
        for phase, execution in (("research", "short"), ("independent-review", "y" * 257)):
            key = ("verification", phase, 1)
            record = dict(kind="verification", id=phase, revision=1)
            path = _record_path(key)
            files[path] = _canonical(dict(record, phase=phase, conclusion="supported",
                                          run={"execution": execution}))
            keys.append(key)
            summaries.append(dict(record=record, phase=phase, execution=execution,
                                  result="supported", record_sha256=files.digest(path)))
            self.assertEqual(rows[key]["phase"], phase)
        fields, rows.review_fields = rows.review_fields, None
        self.assertEqual(list(fields), keys[:1])
        graph = SimpleNamespace(raw=files, active={"claim": keys}, rows=rows)
        with patch.object(_Rows, "__getitem__", autospec=True, side_effect=_Rows.__getitem__) as read:
            _check_reviews(graph, summaries, fields)
            read.assert_called_once_with(rows, keys[1])
        for cached in (fields, {}):
            for invalid in (summaries[::-1], summaries[:1], summaries * 2,
                            [dict(summaries[0], execution="other"), summaries[1]],
                            [summaries[0], dict(summaries[1], record_sha256="0" * 64)]):
                with self.assertRaises(DataError):
                    _check_reviews(graph, invalid, cached)

    def test_stop_before_decoding_surplus_dependencies(self):
        rows = {"a": {}, "b": {"text": "x" * 100}}
        # Accessing missing c would raise KeyError if reconstruction ran ahead.
        graph = SimpleNamespace(rows=rows, edges={"a": ["b", "c"]})
        with self.assertRaisesRegex(DataError, "payload budget"):
            _payload_digests(graph, ["a"], None, budget=64)
        with self.assertRaisesRegex(DataError, "oversized"):
            _payload_digests(graph, ["a"], 64)

    def test_predecessor_rejects_hash_consistent_malformed_claims(self):
        from tools.preflight_review_graph import _predecessor, PROPOSED_PARTS_POLICY, REPOSITORY
        stem = "sces/releases/earlier/"
        path = stem + "qualification.json"
        name = stem + "claims.json"
        data = {name: b"[{}]\n"}
        def checksum(key):
            return sha256(data[key]).hexdigest()
        data[path] = _canonical(dict(release="earlier", dataset="fixture", policy="SCES-1.0",
                                     repository=REPOSITORY, policy_sha256=PROPOSED_PARTS_POLICY,
                                     synthetic=False, claims=[], artifacts=[dict(path=name, sha256=checksum(name))]))
        base = SimpleNamespace(processing=graph._GraphBudget(), paths={k: k for k in data}, digest=checksum, read=lambda key, limit: data[key],
                               spool=b"".join(data.values()), index={k: (0, len(v), checksum(k)) for k, v in data.items()})
        selection = dict(dataset="fixture", release="next", previous_report=dict(path=path, sha256=checksum(path)))
        from unittest.mock import patch
        with patch("tools.preflight_review_graph._MAX_HANDOFF_BYTES", len(data[path])):
            with self.assertRaisesRegex(DataError, "bytes exceed"):
                _predecessor(base, selection, PROPOSED_PARTS_POLICY)
        with self.assertRaisesRegex(DataError, "invalid SCES claim payload"):
            _predecessor(base, selection, PROPOSED_PARTS_POLICY)

    def test_first_multipart_successor_checks_legacy_payload_against_prior_references(self):
        from tools.preflight_review_graph import _predecessor, PROPOSED_PARTS_POLICY, REPOSITORY
        from tools.review_evidence import _SINGLE_FILE_POLICY
        stem = "sces/releases/earlier/"
        path, name = stem + "qualification.json", stem + "claims.json"
        ref = dict(kind="claim", id="expected", revision=1)
        for actual in (ref, dict(ref, id="unrelated"), dict(ref, revision=2)):
            payload = _canonical([dict(claim=actual, dependencies=[])])
            report = _canonical(dict(release="earlier", dataset="fixture", policy="SCES-1.0",
                                     repository=REPOSITORY, policy_sha256=_SINGLE_FILE_POLICY,
                                     synthetic=False, claims=[ref],
                                     artifacts=[dict(path=name, sha256=sha256(payload).hexdigest())]))
            data = {path: report, name: payload}
            digests = {key: sha256(raw).hexdigest() for key, raw in data.items()}
            base = SimpleNamespace(processing=graph._GraphBudget(), paths={k: k for k in data}, digest=digests.__getitem__,
                                   read=lambda key, limit: data[key], spool=report + payload,
                                   index={path: (0, len(report), digests[path]),
                                          name: (len(report), len(payload), digests[name])})
            selection = dict(dataset="fixture", release="next",
                             previous_report=dict(path=path, sha256=digests[path]))
            with self.subTest(actual=actual):
                if actual == ref:
                    self.assertEqual(_predecessor(base, selection, PROPOSED_PARTS_POLICY), set(data))
                else:
                    with self.assertRaisesRegex(DataError, "claim identity mismatch"):
                        _predecessor(base, selection, PROPOSED_PARTS_POLICY)

    def test_verify_both_descriptor_order_and_actual_part_bytes(self):
        stem = "sces/releases/sample/"
        digests = ["a" * 64, "b" * 64]
        parts = {stem + f"claims-{i:04d}.json": h for i, h in enumerate(digests, 1)}
        artifacts = [{"path": path, "sha256": h} for path, h in parts.items()]
        paths = {stem + "qualification.json", *parts}
        current = SimpleNamespace(paths=paths, digest=parts.__getitem__)
        _check_payload(current, "sample", artifacts, digests)
        for bad in (artifacts[::-1], artifacts[:1], artifacts * 2, [artifacts[0]] * 2):
            with self.assertRaisesRegex(DataError, "inconsistent"):
                _check_payload(current, "sample", bad, digests)
        for bad in (paths | {stem + "claims.json"}, paths - {artifacts[1]["path"]}):
            with self.assertRaisesRegex(DataError, "incomplete or mixed"):
                _check_payload(SimpleNamespace(paths=bad), "sample", artifacts, digests)
        parts[artifacts[1]["path"]] = digests[0]
        with self.assertRaisesRegex(DataError, "inconsistent"):
            _check_payload(current, "sample", artifacts, digests)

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

    def test_graph_processing_shared_across_trees_and_reconstruction(self):
        processing = graph._GraphBudget()
        with patch.object(graph, "_MAX_GRAPH_BYTES", 5):
            for name in ("base", "current"):
                files = graph._Files(BytesIO(b"ab"), {"oid": (0, 2, sha256(b"ab").hexdigest())},
                                     {name: "oid"}, processing)
                self.assertEqual(files.read(name, 2), b"ab")
            with self.assertRaisesRegex(DataError, "processing budget"):
                files.read(name, 2)
            with patch.object(graph, "_claim_chunks", return_value=[b"123", b"456"]):
                with self.assertRaisesRegex(DataError, "processing budget"):
                    _payload_digests(None, ["a"], None, processing=graph._GraphBudget())
        with patch.object(graph, "monotonic", side_effect=[0, graph._MAX_GRAPH_SECONDS]):
            with self.assertRaisesRegex(DataError, "deadline"):
                graph._GraphBudget().charge(0)

    def test_reserved_directories_cannot_be_blobs(self):
        for name in (b"releases", b"ADVISORIES", b"records", b"artifacts"):
            row = b"100644 blob " + b"a"*40 + b"\tsces/" + name + b"\0"
            with self.assertRaisesRegex(DataError, "reserved SCES"):
                stream._inventory(BytesIO(row), set())

    def test_path_collisions_and_nonregular_blobs_fail(self):
        header = b"100644 blob " + b"a"*40 + b"\t"
        valid = header + b"sces/records/one.json\0"
        self.assertEqual(stream._inventory(BytesIO(valid), set()), 1)
        for bad in (valid[:-1], valid * 2, valid + valid.replace(b"one", b"ONE"),
                    header + b"sces/Publication.json\0", header + b"sces/Advisories/one.json\0",
                    header + b"sces/Releases/one/qualification.json\0",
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

    def test_size_checks_count_each_handoff_path_and_preserve_limit_boundaries(self):
        streams = {"candidate": {"bytes": stream._MAX_INVENTORY + 1},
                   "patch": {"bytes": stream.MAX_DIFF_BYTES}}
        blob = SimpleNamespace(size=stream._MAX_BLOB)
        evidence = {str(i): blob for i in range(stream._MAX_EVIDENCE // stream._MAX_BLOB)}
        checks = stream._issuer_size_checks(streams, evidence)
        self.assertEqual(checks["candidate_inventory"]["excess"], 1)
        self.assertEqual(checks["patch"]["excess"], 0)
        self.assertEqual(checks["largest_selected_blob"]["excess"], 0)
        self.assertEqual(checks["selected_evidence"]["bytes"], stream._MAX_EVIDENCE)
        self.assertEqual(checks["selected_evidence"]["excess"], 0)
        evidence["new"] = SimpleNamespace(size=stream._MAX_BLOB + 10)
        checks = stream._issuer_size_checks(streams, evidence)
        self.assertEqual(checks["largest_selected_blob"]["excess"], 10)
        self.assertEqual(checks["selected_evidence"]["excess"], stream._MAX_BLOB + 10)

    def test_full_registry_identity_includes_paths_and_unselected_object_ids(self):
        from tools.preflight_review_graph import _same_registry
        records = {"sces/records/a": b"a", "sces/records/b": b"b"}
        self.assertTrue(_same_registry(records, {**records, "sces/publication.json": b"c"}))
        for changed in ({"sces/records/a": b"a"}, {**records, "sces/records/b": b"c"},
                        {"sces/records/b": b"a", "sces/records/a": b"b"}):
            self.assertFalse(_same_registry(records, changed))
            self.assertFalse(_same_registry(changed, records))

    def test_registry_budget_counts_cached_closures_and_only_new_frozen_scan_paths(self):
        trees = {"candidate": {"sces/records/a": b"a", "sces/records/b": b"b",
                               "sces/records/c": b"b", "sces/artifacts/file": b"d"},
                 "frozen": {"sces/records/a": b"a", "sces/records/b": b"c",
                            "sces/records/c": b"c", "sces/records/d": b"d"}}
        index = {oid: (0, n, "") for n, oid in enumerate((b"a", b"b", b"c", b"d"), 1)}
        evidence = {"sces/records/a": SimpleNamespace(size=1), "sces/artifacts/file": SimpleNamespace(size=4)}
        charges = stream._registry_charges(trees, index, evidence)
        self.assertEqual(charges, {"candidate_scan": 5, "frozen_scan": 10,
                                   "candidate_closure": 1, "frozen_closure": 1})
        streams = {"candidate": {"bytes": 0}, "patch": {"bytes": 0}}
        self.assertNotIn("registry_processing", stream._issuer_size_checks(streams, evidence))
        charges["candidate_scan"] += stream._MAX_REGISTRY_BYTES - 16
        check = stream._issuer_size_checks(streams, evidence, charges)["registry_processing"]
        self.assertEqual(check["excess"], 1)

    def test_changed_adoption_stops_before_registry_capture(self):
        from tools.preflight_review_graph import frozen_source
        with TemporaryDirectory() as work:
            root = Path(work).resolve()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args]).decode().strip()
            def commit():
                git("add", "--", "sces")
                git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Fixture")
                return git("rev-parse", "HEAD")
            git("init", "--quiet")
            git("config", "core.autocrlf", "false")
            files = root / "sces"
            files.mkdir()
            manifest = files / "adoption.json"
            manifest.write_bytes(_canonical({"policy_sha256": "a" * 64, "predicates": {"textual-omission": {}}}))
            source = commit()
            (files / "publication.json").write_bytes(_canonical({"source_commit": source}))
            self.assertEqual(frozen_source(root, commit()), source)
            manifest.write_bytes(_canonical({"policy_sha256": "a" * 64, "predicates": {}}))
            changed = commit()
            manifest.unlink()
            missing = commit()
            with patch.object(stream, "_git_stream") as capture:
                for candidate in (changed, missing):
                    with self.assertRaisesRegex(DataError, "adoption manifest differs"):
                        stream.inspect(root, source, candidate, check_selection=True)
                capture.assert_not_called()

    def test_exact_patch_and_shared_objects(self):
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
            self.assertEqual(stream._MAX_PATCH_BYTES, 640 * 1024**2)
            with patch.object(stream, "_MAX_PATCH_BYTES", len(expected)):
                boundary = stream.inspect(root, base, candidate)["streams"]["patch"]
                self.assertEqual(boundary["bytes"], len(expected))
                self.assertEqual(boundary["sha256"], sha256(expected).hexdigest())
            with patch.object(stream, "_MAX_PATCH_BYTES", len(expected) - 1):
                with self.assertRaisesRegex(DataError, "offline capture budget exceeded"):
                    stream.inspect(root, base, candidate)
            with (patch.object(stream, "_MAX_INVENTORY", 17),
                  patch.object(stream, "_MAX_EVIDENCE", 9),
                  patch.object(stream, "MAX_DIFF_BYTES", 11)):
                result = stream.inspect(root, base, candidate)
            self.assertFalse(result["authoritative"])
            self.assertEqual(result["distinct_blobs"], 2)
            self.assertEqual(result["streams"]["candidate"]["paths"], 2)
            self.assertEqual(result["streams"]["patch"]["sha256"], sha256(expected).hexdigest())
            self.assertEqual(result["issuer_size_check_basis"],
                             "local review_evidence and review_snapshot constants only")
            self.assertEqual(set(result["issuer_size_checks"]), {"candidate_inventory", "patch"})
            self.assertEqual(result["issuer_size_checks"]["patch"]["excess"], len(expected) - 11)
            for receipt in result["streams"].values():
                self.assertGreater(len(receipt["chunks"]), 1)
            with self.assertRaises(DataError):
                stream.inspect(root, base, git("rev-parse", "HEAD^{tree}").decode().strip())
            with self.assertRaisesRegex(DataError, "active selection"):
                stream.inventory_capacity(root, candidate)
            (files / "publication.json").write_bytes(b"{}")
            for directory in ("records", "releases", "advisories", "artifacts"):
                (files / directory).mkdir()
                (files / directory / "a").write_bytes(b"same")
            active = commit("listing")
            records = git("ls-tree", "-r", "-z", active, "--", "sces/records")
            for limit in (len(records), len(records) - 1):
                with patch.object(stream, "_MAX_INVENTORY", limit):
                    quick = stream.inventory_capacity(root, active)
                    full = stream.inspect(root, candidate, active)
                self.assertFalse(quick["authoritative"])
                self.assertEqual(quick["inventory"], full["streams"]["candidate"])
                self.assertEqual(quick["listing_bytes"]["records"], len(records))
                self.assertEqual(quick["records_alone_excess"], len(records) - limit)
                self.assertEqual(sum(quick["listing_bytes"].values()), quick["inventory"]["bytes"])
                self.assertEqual(quick["excess"], full["issuer_size_checks"]["candidate_inventory"]["excess"])
