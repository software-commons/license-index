"""Run the pinned SCES registry and eligibility gates on an isolated staged cohort."""
import importlib.util
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[4]
STAGE = ROOT / "research/adaptive-engines/zero-bsd-full-profile-20261215/registry-candidate"
POLICY = Path("C:/Users/timdi/Documents/Codex/2026-12-13/task-license-index-adaptive-license-selection/custody/lppl-warranty-20261214/pinned-validator/tools/sces/validate.py")
spec = importlib.util.spec_from_file_location("pinned_sces_validator", POLICY)
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


def copy(root, relative):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / relative, target)


def main():
    now = datetime.now(timezone.utc)
    recorded = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    with TemporaryDirectory(prefix="zero-bsd-sces-preflight-") as folder:
        isolated = Path(folder)
        copy(isolated, "sces/adoption.json")
        for relative in (
            "sces/artifacts/zero-bsd-full-profile-20261215/toybox-license.txt",
            "sces/artifacts/zero-bsd-full-profile-20261215/method.json",
            "sces/artifacts/zero-bsd-full-profile-20261215/research-source-inspections.jsonl",
            "sces/artifacts/zero-bsd-full-profile-20261215/independent-source-inspections.jsonl",
            "sces/artifacts/zero-bsd-full-profile-20261215/independent-reproduction.json",
            "sces/records/source/zero-bsd-applied-notice-reference--1.json",
        ):
            copy(isolated, relative)
        for kind in ("source", "claim", "dependency", "verification"):
            target_dir = isolated / "sces/records" / kind
            target_dir.mkdir(parents=True, exist_ok=True)
            for file in (STAGE / kind).glob("*.json"):
                shutil.copyfile(file, target_dir / file.name)
        disposition_dir = isolated / "sces/records/disposition"
        disposition_dir.mkdir(parents=True, exist_ok=True)
        for file in (STAGE / "claim").glob("*.json"):
            claim = json.loads(file.read_text(encoding="utf-8"))
            cid = claim["id"]
            row = {"kind": "disposition", "id": cid + "-isolated-preflight", "revision": 1,
                   "target": {"kind": "claim", "id": cid, "revision": 1},
                   "evidence": "supported", "verification": "independently-reviewed", "finding": "none",
                   "reason": "Ephemeral eligibility gate fixture; not a publication disposition.", "recorded": recorded,
                   "research": {"kind": "verification", "id": cid + "-research", "revision": 1},
                   "review": {"kind": "verification", "id": cid + "-independent-review", "revision": 1}}
            (disposition_dir / f"{row['id']}--1.json").write_text(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
        registry = validator.Registry(isolated, validator.policy_bundle(), now)
        passed = []
        for file in sorted((STAGE / "claim").glob("*.json")):
            cid = json.loads(file.read_text(encoding="utf-8"))["id"]
            registry.check_eligibility(("claim", cid, 1), now)
            passed.append(cid)
        assert len(passed) == 66
        print(json.dumps({"policy_sha256": validator.policy_bundle(), "loaded_records": len(registry.records),
                          "term_eligibility_passed": sum(cid.endswith("-term") for cid in passed),
                          "mapping_eligibility_passed": sum(cid.endswith("-attribute-mapping") for cid in passed),
                          "failed": []}, indent=2))


if __name__ == "__main__":
    main()
