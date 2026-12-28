"""Negative controls for the protected, two-phase production handoff."""
from base64 import b64encode
from hashlib import sha256
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from tools import review_gate as gate
from tools.records import DataError, encode


class ProductionHandoffTests(TestCase):
    def test_signed_merge_reconstructs_exact_commit_and_rejects_drift(self):
        from hashlib import sha1
        tree, base, head = "a" * 40, "b" * 40, "c" * 40
        header = f"tree {tree}\nparent {base}\nparent {head}\ncommitter test <test@example.org> 1 +0000"
        sig = "-----BEGIN PGP SIGNATURE-----\n\nfixture\n-----END PGP SIGNATURE-----\n"
        raw = (header + "\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n fixture\n"
               " -----END PGP SIGNATURE-----\n \n\nmerge\n").encode()
        digest = sha1(f"commit {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        v = dict(payload=header + "\n\nmerge\n", signature=sig, verified=True, reason="valid")
        commit = dict(verification=v, sha=digest, tree=dict(sha=tree), parents=[dict(sha=base), dict(sha=head)])
        result = gate._signed_target(commit)
        self.assertEqual(result["commit_utf8"].encode(), raw)
        self.assertEqual(result["sha256"], sha256(raw).hexdigest())
        for change in (dict(verified=False), dict(reason="unsigned"), dict(payload="invalid"),
                       dict(signature=sig.rstrip()), dict(payload=v["payload"] + "x")):
            with self.subTest(field=list(change)), self.assertRaises(DataError):
                gate._signed_target(dict(commit, verification={**v, **change}))
        with self.assertRaises(DataError):
            gate._signed_target(dict(commit, parents=commit["parents"][::-1]))
        with self.assertRaises(DataError):
            gate._signed_target(dict(commit, tree=dict(sha=head)))

    def test_production_admission_requires_history_even_without_coverage_edits(self):
        for digest in (None, "", "1" * 63, "x" * 64):
            with self.subTest(digest=digest), self.assertRaisesRegex(DataError, "frozen history"):
                gate._admission_scope(None, {"production_capture": gate._PRODUCTION_CAPTURE,
                                             "commissioning": {"phase": "final"},
                                             "review_history_sha256": digest})

    def test_proof_classes_are_disjoint_and_complete(self):
        names = {"admission-ci.json": "admission_ci_sha256", "capture.json": "inspection_capture_sha256",
                 "trial-controls.json": "trial_controls_sha256", "qualification.json": "production_qualification_sha256",
                 "operation.json": "operation_sha256"}
        files = {name: encode([name]) for name in names}
        binding = {field: sha256(files[k]).hexdigest() for k, field in names.items()}
        binding["production_capture"] = gate._PRODUCTION_CAPTURE
        proofs = set()
        for label, keys in (("live-proof", list(names)[:3]), ("qualification-proof", ["qualification.json"]),
                            ("operation-proof", ["operation.json"])):
            proofs.update(gate.evidence_proofs("challenge", {k: files[k] for k in keys}, label=label))

        def verify(documents, lines):
            gate._require_reviewed_observations("challenge", documents, binding, lines)

        verify(files, proofs)
        for key in names:
            with self.subTest(missing=key), self.assertRaises(DataError):
                verify({k: v for k, v in files.items() if k != key}, proofs)
            with self.subTest(altered=key), self.assertRaises(DataError):
                verify({**files, key: b"changed"}, proofs)
        for proof in proofs:
            with self.subTest(removed=proof), self.assertRaises(DataError):
                verify(files, proofs - {proof})
        with self.assertRaises(DataError):
            gate._require_reviewed_observations("replay", files, binding, proofs)

    @patch("tools.review_gate._operation_target", return_value={"head": "a" * 40})
    def test_private_operator_challenge(self, target):
        args = SimpleNamespace()
        with self.assertRaises(DataError):
            gate._operation_record(args, None, {})
        def confirm(request):
            return {"request": request, "app": 5893334, "installation": 185134053, "private": True,
                    "active": True, "repositories": [1468265981, 1468281504], "observed": request["issued"],
                    "permissions": {"checks": "write", "metadata": "read", "statuses": "write"}}
        args.confirm_operation = confirm
        raw = gate._operation_record(args, None, {})
        binding = {"operation_sha256": sha256(raw).hexdigest()}
        gate._verify_operation(args, None, binding, raw)
        target.return_value = {"head": "b" * 40}
        with self.assertRaises(DataError):
            gate._verify_operation(args, None, binding, raw)
        for change in ({"request": {}}, {"active": False}, {"private": False}, {"observed": 0},
                       {"repositories": [1468281504]}, {"permissions": {"contents": "write"}}):
            args.confirm_operation = lambda q: {**confirm(q), **change}
            with self.subTest(change=change), self.assertRaises(DataError):
                gate._operation_record(args, None, {})

    def test_grants_require_verified_signatures_and_stable_refs(self):
        raw = b'{"scope":"fixture"}'
        pin = sha256(raw).hexdigest()
        commit = "1" * 40
        ref = {"object": {"sha": commit}}
        signed = {"sha": commit, "author": {"id": 93614894}, "committer": {"id": 19864447},
                  "commit": {"verification": {"verified": True, "reason": "valid", "signature": "fixture"}}}
        body = {"encoding": "base64", "content": b64encode(raw).decode()}
        github = Mock()
        with patch.object(gate, "_PRODUCTION_GRANTS", (("fixture", commit, "record.json", pin),)):
            github._get_json.side_effect = [ref, signed, body, ref]
            self.assertEqual(gate._current_grants(github)[0]["document_utf8"], raw.decode())
            for responses in ([ref, signed, body, {"object": {"sha": "2" * 40}}],
                              [ref, signed, dict(body, content="YQ==")],
                              [ref, dict(signed, commit={"verification": {"verified": False}})]):
                github._get_json.side_effect = responses
                with self.assertRaises(DataError):
                    gate._current_grants(github)

    def test_exact_qualification_in_both_phases(self):
        target = dict(head="head", base="base", tree="tree", test="test", history="history",
                      handoff={"files": 12}, selection={"release": "sample"}, report="a" * 64, patch="patch")
        binding = dict(head="head", base="base", tree="tree", diff_sha256="patch",
                       review_history_sha256="history", review_policy_sha256="policy",
                       sces_evidence={"sces/releases/sample/qualification.json": "a" * 64})
        for phase, merge in (("queue-admission", "test"), ("queue-merge", "group")):
            binding.update(phase=phase, merge=merge, test_merge="test")
            receipt = dict(candidate=merge, tree="tree", handoff=target["handoff"], selection=target["selection"])
            def check(case):
                q = dict(scope={"target": case}, history_sha256="history", policy_sha256="policy")
                gate._qualified_candidate(q, binding, receipt)
            check(target)
            for field in target:
                with self.subTest(field=field, phase=phase), self.assertRaises(DataError):
                    check({**target, field: "unrelated"})

    def test_credential_is_restricted_to_license_index(self):
        scope = dict(app=5893334, installation=185134053, repositories=[1468281504],
                     permissions={"checks": "write", "metadata": "read"})
        self.assertEqual(gate._production_token(SimpleNamespace(scope=scope, value="fixture")), "fixture")
        for change in (dict(repositories=[1468265981, 1468281504]), dict(installation=1), dict(app=1),
                       dict(permissions={"checks": "write", "metadata": "read", "statuses": "write"})):
            with self.subTest(change=change), self.assertRaises(DataError):
                gate._production_token(SimpleNamespace(scope={**scope, **change}, value="fixture"))

    def test_bound_deployment_expiry_and_installation(self):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        seen = dict(at=now.strftime("%Y-%m-%dT%H:%M:%SZ"), app=5893334, installation=185134053,
                    owner="software-commons", visibility="private",
                    selected={gate.REPOSITORY: 1468281504, "software-commons/language-index": 1468265981},
                    permissions={"checks": "write", "statuses": "write", "metadata": "read"})
        pins = dict(history_sha256="history", policy_sha256="policy")
        assessment = dict(pins, deadline_exclusive_utc_seconds=int(now.timestamp()) + 600)
        qualification = dict(pins, administrator_observation_utf8=encode(seen).decode())
        gate._qualification_window(assessment, qualification)
        for seconds in (-1, 86401):
            with self.assertRaises(DataError):
                gate._qualification_window(dict(assessment, deadline_exclusive_utc_seconds=int(now.timestamp()) + seconds),
                                           qualification)
        with self.assertRaises(DataError):
            gate._qualification_window(assessment, dict(qualification, administrator_observation_utf8=encode(
                dict(seen, installation=42)).decode()))

    def test_final_network_read_crosses_operator_cutoff(self):
        args = SimpleNamespace(state_dir=None)
        binding = dict(deployment_sha256="a" * 64, production_qualification_sha256="b" * 64)
        confirmation = encode({"target": {}, "operator": {"request": {"issued": 100}, "observed": 101}})
        publisher = Mock()
        with patch("time.time", return_value=105) as now, \
                patch.object(gate, "production_identity", return_value=binding["deployment_sha256"]), \
                patch.object(gate, "_qualification_bytes"):
            def delayed_read(*_):
                now.return_value = 191
                return {}
            with patch.object(gate, "_operation_target", side_effect=delayed_read):
                with self.assertRaisesRegex(DataError, "expired before dispatch"):
                    gate._dispatch_confirmation(args, None, binding, confirmation)
                    publisher()
                publisher.assert_not_called()
