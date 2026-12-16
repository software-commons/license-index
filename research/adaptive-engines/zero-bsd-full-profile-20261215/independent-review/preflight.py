import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

root = Path(__file__).resolve().parents[4]
staging = root / "research/adaptive-engines/zero-bsd-full-profile-20261215/registry-candidate"
policy = Path("C:/Users/timdi/Documents/Codex/2026-12-13/task-license-index-adaptive-license-selection/custody/lppl-warranty-20261214/pinned-validator/evidence/v1/contracts.schema.json")
contracts = json.loads(policy.read_text(encoding="utf-8"))
errors = []
counts = {}
for kind in ("source", "claim", "dependency", "verification"):
    validator = Draft202012Validator({"$defs": contracts["$defs"], "$ref": f"#/$defs/{kind}"}, format_checker=FormatChecker())
    files = sorted((staging / kind).glob("*.json"))
    counts[kind] = len(files)
    for file in files:
        record = json.loads(file.read_text(encoding="utf-8"))
        errors.extend({"path": str(file.relative_to(root)), "error": str(error)} for error in validator.iter_errors(record))
print(json.dumps({"counts": counts, "schema_errors": errors}, indent=2))
raise SystemExit(bool(errors))
