"""Exercise fixed-source configuration, retrieval, and MCP stdio responses."""

from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, patch

from tools.audit_receipts import retained_source_bytes, retained_source_excerpts
from tools.public_source_mcp import load_manifest, respond, serve, source_spec
from tools.records import DataError


URL = "https://example.invalid/pinned/license.txt"
BODY = b"\xef\xbb\xbfEvidence\xc3\xa9\r\n"
SHA = sha256(BODY).hexdigest()


def rpc(method, request_id, params):
    return (json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}) + "\n").encode()


def open_source(name, request_id=9):
    return rpc("tools/call", request_id, {"name": "open_original_source", "arguments": {"source": name}})


class PublicSourceTests(unittest.TestCase):
    def test_full_receipts_preserve_bytes_and_record_each_fresh_call(self):
        sources = {"publisher": source_spec({"url": URL, "ranges": [[3, 11]],
                                              "expected_bytes": len(BODY), "expected_sha256": SHA})}
        input_stream = BytesIO(rpc("initialize", 1, {"protocolVersion": "2025-06-18"}) +
                               rpc("tools/list", 2, {}) + open_source("publisher", 3) + open_source("publisher", 4))
        output = BytesIO()
        with patch("tools.public_source_mcp.download", return_value=(BODY, "text/plain")) as download:
            serve(input_stream, output, sources)
        self.assertEqual(download.call_args_list, [call(URL, len(BODY), direct=True)] * 2)
        init, listing, *responses = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        tool, = listing["result"]["tools"]
        self.assertEqual(tool["inputSchema"]["properties"]["source"]["enum"], ["publisher"])
        self.assertTrue(tool["annotations"]["readOnlyHint"])
        first, second = (json.loads(res["result"]["content"][0]["text"]) for res in responses)
        self.assertNotEqual(first["acquisition_id"], second["acquisition_id"])
        self.assertEqual(first["sha256"], second["sha256"])
        self.assertEqual(b64decode(first["body_base64"], validate=True), BODY)
        self.assertEqual(first["source_text"].encode("utf-8"), BODY)
        self.assertEqual(first["ranges"], [{"start": 3, "end": 11, "sha256": sha256(BODY[3:11]).hexdigest()}])

    def test_utf8_delivery_preserves_the_complete_body_with_less_output(self):
        body = BODY + '"quoted" \\ \x00 e\u0301 \U0001f4c4\r\n'.encode("utf-8")
        compact = source_spec({"url": URL, "mode": "full-utf8", "ranges": [[0, len(body)]]})
        default = source_spec({"url": URL, "ranges": [[0, len(body)]]})
        output = BytesIO()
        with patch("tools.public_source_mcp.download", return_value=(body, "text/plain")):
            serve(BytesIO(open_source("compact", 1) + open_source("default", 2)), output,
                  {"compact": compact, "default": default})
        result, legacy = (json.loads(line)["result"] for line in output.getvalue().splitlines())
        self.assertFalse(result["isError"])
        text = result["content"][0]["text"]
        self.assertLess(len(text.encode("utf-8")), len(legacy["content"][0]["text"].encode("utf-8")))
        observation = json.loads(text)
        digest = sha256(body).hexdigest()
        self.assertEqual(observation["body_encoding"], "utf-8")
        self.assertNotIn("body_base64", observation)
        self.assertEqual(observation["source_text"].encode("utf-8"), body)
        self.assertEqual(observation["bytes"], len(body))
        self.assertEqual(observation["sha256"], digest)
        self.assertEqual(observation["ranges"], [{"start": 0, "end": len(body), "sha256": digest}])

    def test_comparison_excerpts_exclude_the_complete_body(self):
        sources = {"control": source_spec({"url": URL, "mode": "excerpts", "ranges": [[3, 11]]})}
        with patch("tools.public_source_mcp.download", return_value=(BODY, "text/plain")):
            result = respond(open_source("control"), sources)["result"]
        self.assertFalse(result["isError"])
        data = json.loads(result["content"][0]["text"])
        self.assertEqual(data["sha256"], SHA)
        self.assertEqual(data["excerpts"], [{"start": 3, "end": 11, "text": "Evidence"}])
        self.assertNotIn("body_base64", data)
        self.assertNotIn("source_text", data)

    def test_bounded_excerpt_receipt_checks_delivered_bytes_and_boundaries(self):
        sources = {"control": source_spec({"url": URL, "mode": "excerpts",
                                           "expected_bytes": len(BODY), "expected_sha256": SHA,
                                           "ranges": [[3, 11]]})}
        with patch("tools.public_source_mcp.download", return_value=(BODY, "text/plain")):
            result = respond(open_source("control"), sources)["result"]
        data = json.loads(result["content"][0]["text"])
        self.assertEqual(retained_source_excerpts(data),
                         {"bytes": len(BODY), "sha256": SHA, "ranges": data["ranges"]})
        altered = (
            {"excerpts": [{**data["excerpts"][0], "text": "EvidencE"}]},
            {"excerpts": [{**data["excerpts"][0], "end": 10}]},
            {"ranges": [{**data["ranges"][0], "sha256": "0" * 64}]},
            {"body_base64": "unexpected"},
        )
        for change in altered:
            with self.subTest(change=change), self.assertRaises(DataError):
                retained_source_excerpts({**data, **change})

    def test_bounded_excerpt_receipt_accepts_independently_pinned_caller_order(self):
        ranges = [[11, len(BODY)], [3, 11]]
        sources = {"control": source_spec({"url": URL, "mode": "excerpts",
                                           "expected_bytes": len(BODY), "expected_sha256": SHA,
                                           "ranges": ranges})}
        with patch("tools.public_source_mcp.download", return_value=(BODY, "text/plain")):
            result = respond(open_source("control"), sources)["result"]
        self.assertFalse(result["isError"])
        data = json.loads(result["content"][0]["text"])
        self.assertEqual([area["start"] for area in data["ranges"]], [11, 3])
        self.assertEqual(retained_source_excerpts(data),
                         {"bytes": len(BODY), "sha256": SHA, "ranges": data["ranges"]})
        altered = json.loads(json.dumps(data))
        altered["excerpts"][0]["text"] = "e\r\n"
        with self.assertRaises(DataError):
            retained_source_excerpts(altered)

    def test_rejects_model_overrides_and_duplicate_fields_without_fetching(self):
        sources = {"publisher": source_spec({"url": URL})}
        override = rpc("tools/call", 2, {"name": "open_original_source",
                                         "arguments": {"source": "publisher", "url": URL}})
        duplicate = b'{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"source":"secret","source":"public"}}'
        with patch("tools.public_source_mcp.download") as download:
            self.assertEqual(respond(override, sources)["error"]["code"], -32602)
            self.assertEqual(respond(open_source("unknown"), sources)["error"]["code"], -32602)
            self.assertEqual(respond(duplicate, sources)["error"]["code"], -32700)
            download.assert_not_called()

    def test_manifest_pins_and_limits_are_validated_before_any_acquisition(self):
        with TemporaryDirectory() as directory, patch("tools.public_source_mcp.download") as download:
            path = Path(directory).resolve() / "sources.json"
            path.write_bytes(json.dumps({"version": 1, "sources": {"publisher": {"url": URL}}}).encode())
            self.assertEqual(load_manifest(path, sha256(path.read_bytes()).hexdigest())["publisher"].url, URL)
            with self.assertRaisesRegex(DataError, "manifest differs"):
                load_manifest(path, "a" * 64)
            path.write_bytes(b" " * (64 * 1024 + 1))
            with self.assertRaisesRegex(DataError, "manifest is too large"):
                load_manifest(path)
            for options in ({"url": URL + "?secret=query"}, {"ranges": [[0, True]]},
                            {"mode": "excerpts"}, {"mode": "excerpts", "ranges": [[0, 20000]]},
                            {"mode": "full-utf8", "max_bytes": 64 * 1024 + 1},
                            {"expected_bytes": 13, "max_bytes": 12}):
                with self.subTest(options=options), self.assertRaises(DataError):
                    source_spec({"url": URL, **options})
            download.assert_not_called()

    def test_full_base64_requires_exact_pins_and_preserves_non_utf8_bytes(self):
        body = b"PK\x03\x04\x00\xff\x80\xff"
        digest = sha256(body).hexdigest()
        spec = {"url": URL, "mode": "full-base64", "expected_bytes": len(body),
                "expected_sha256": digest, "ranges": [[4, 8]]}
        with patch("tools.public_source_mcp.download", return_value=(body, None)) as retrieve:
            result = respond(open_source("publisher"), {"publisher": source_spec(spec)})["result"]
        retrieve.assert_called_once_with(URL, len(body), direct=True)
        self.assertFalse(result["isError"])
        data = json.loads(result["content"][0]["text"])
        self.assertEqual(retained_source_bytes(data), body)
        self.assertEqual(data["sha256"], digest)
        self.assertEqual(data["ranges"], [{"start": 4, "end": 8, "sha256": sha256(body[4:]).hexdigest()}])
        self.assertNotIn("source_text", data)
        for changed in ({"body_base64": ""}, {"body_base64": "/x=="},
                        {"body_base64": "A A=="}, {"body_base64": 1},
                        {"source_text": "unexpected"}):
            with self.subTest(changed=changed), self.assertRaises(DataError):
                retained_source_bytes({**data, **changed})
        for field in ("expected_bytes", "expected_sha256"):
            with self.subTest(field=field), self.assertRaisesRegex(DataError, "requires exact"):
                source_spec({key: value for key, value in spec.items() if key != field})

    def test_invalid_request_identifier_leaves_the_stream_usable(self):
        input_stream = BytesIO(b'{"jsonrpc":"2.0","id":"\\ud800","method":"ping"}\n' + rpc("ping", 2, {}))
        output = BytesIO()
        serve(input_stream, output, {})
        invalid, valid = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(invalid["error"]["code"], -32600)
        self.assertEqual(valid, {"jsonrpc": "2.0", "id": 2, "result": {}})

    def test_mismatched_pin_and_invalid_utf8_do_not_deliver_evidence(self):
        for options, body in (({"expected_sha256": "a" * 64}, BODY), ({}, b"\xff"),
                              ({"mode": "full-utf8"}, b"\xff")):
            sources = {"publisher": source_spec({"url": URL, **options})}
            with self.subTest(options=options), patch("tools.public_source_mcp.download", return_value=(body, None)):
                result = respond(open_source("publisher"), sources)["result"]
                self.assertTrue(result["isError"])
                self.assertEqual(result["content"][0]["text"], "Public source acquisition failed.")


if __name__ == "__main__":
    unittest.main()
