"""Validate this unselected packet against the pinned SCES record contracts."""
import hashlib
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
POLICY = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))
from tools.qualification import _pinned_validator  # noqa: E402

_pinned_validator(POLICY)
schema = json.loads((POLICY / "evidence/v1/contracts.schema.json").read_bytes())
base = "polyform-perimeter-"
ids = [
    "qualified-competition-scope-provide-competing-product-attribute-mapping",
    "recipient-notice-obligation-carry-notice-attributions-attribute-mapping",
]
original = (ROOT / "sces/artifacts/polyform-retained-publisher-source/perimeter-1-0-1.txt").read_bytes()
source = json.loads((ROOT / "sces/records/source/polyform-perimeter-site--2.json").read_bytes())
assert hashlib.sha256(original).hexdigest() == source["artifact"]["sha256"]
method = ROOT / "sces/artifacts/attribute-mapping-polyform-perimeter-two-20261214/method.json"
assert method.is_file()
checked = 0
for suffix in ids:
    name = base + suffix
    paths = [
        ("claim", name + "--1.json"),
        ("dependency", name + "-premise--1.json"),
        ("dependency", name + "-publisher--1.json"),
        ("verification", name + "-source-first-20261214-research--1.json"),
        ("disposition", name + "-source-first-20261214-disposition--1.json"),
    ]
    rows = {}
    for kind, filename in paths:
        path = ROOT / "sces/records" / kind / filename
        data = path.read_bytes()
        obj = json.loads(data)
        Draft202012Validator({"$defs": schema["$defs"], "$ref": f"#/$defs/{kind}"}).validate(obj)
        assert data == (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
        rows[(kind, filename)] = (obj, hashlib.sha256(data).hexdigest())
        checked += 1
    claim = rows[("claim", name + "--1.json")][0]
    citation = rows[("dependency", name + "-publisher--1.json")][0]["citation"]
    assert hashlib.sha256(original[citation["start"]:citation["end"]]).hexdigest() == citation["sha256"]
    assert hashlib.sha256(method.read_bytes()).hexdigest() == claim["method"]["sha256"]
    verify = rows[("verification", name + "-source-first-20261214-research--1.json")][0]
    assert verify["claim_sha256"] == rows[("claim", name + "--1.json")][1]
    receipt = verify["acquisitions"][0]
    trace_path = ROOT / verify["run"]["trace"]["path"]
    trace = trace_path.read_bytes()
    assert hashlib.sha256(trace).hexdigest() == verify["run"]["trace"]["sha256"]
    entry = json.loads(trace)
    expected = {key: value for key, value in receipt.items() if key != "dependency"}
    expected.update(execution=verify["run"]["execution"], event="direct-inspection")
    assert entry == expected
    assert receipt["locator"] == source["locator"] and receipt["sha256"] == source["artifact"]["sha256"]
    print(name, claim["value"])
print("pinned SCES schema, canonical records, source ranges, method, receipt and claim hashes: PASS", checked)
