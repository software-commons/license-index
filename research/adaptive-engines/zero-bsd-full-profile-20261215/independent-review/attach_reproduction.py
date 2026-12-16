"""Bind the independent recomputation to derived reviews after the eligibility finding."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "research/adaptive-engines/zero-bsd-full-profile-20261215"
SOURCE = BASE / "independent-review/reproduction.json"
ARTIFACT = ROOT / "sces/artifacts/zero-bsd-full-profile-20261215/independent-reproduction.json"
REVIEWS = BASE / "registry-candidate/verification"
CORRECTION_COMPLETED = "2026-12-15T12:00:40Z"


def write(path, value):
    path.write_text(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main():
    result = json.loads(SOURCE.read_text(encoding="utf-8"))
    assert result["counts"]["mapping_claims"] == 33
    assert result["research_discrepancies"] == []
    assert len([row for row in result["rows"] if row["kind"] == "attribute-mapping" and row["conclusion"] == "supported"]) == 33
    ARTIFACT.write_bytes(SOURCE.read_bytes())
    ref = {"path": ARTIFACT.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(ARTIFACT.read_bytes()).hexdigest()}
    completed = CORRECTION_COMPLETED
    files = sorted(REVIEWS.glob("*independent-review--1.json"))
    assert len(files) == 66
    for path in files:
        review = json.loads(path.read_text(encoding="utf-8"))
        review["run"]["completed"] = completed
        if review["claim"]["id"].endswith("-attribute-mapping"):
            review["reproduction"] = {"result": "reproduced", "reason": "Independently recomputed the exact term-to-question state, premise, scope, method digest, and all 33 mappings; see row for this claim in the retained artifact.", "artifact": ref}
        else:
            assert "reproduction" not in review
        write(path, review)
    print(json.dumps({"completed": completed, "artifact": ref, "mapping_reproductions": 33, "review_records": len(files)}))


if __name__ == "__main__":
    main()
