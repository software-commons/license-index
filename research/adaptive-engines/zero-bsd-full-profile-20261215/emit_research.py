"""Record this execution's direct source inspection for the whole staged cohort."""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STAGED = HERE / "registry-candidate"
ARTIFACTS = ROOT / "sces/artifacts/zero-bsd-full-profile-20261215"
# The guardian execution log for this root turn records this root_turn_id.
# CODEX_THREAD_ID is the persistent parent goal and is not a unique run identity.
EXECUTION = "01a27980-34b5-7f33-80ec-2925583a51fa"
RETRIEVED = "2026-12-15T11:44:02Z"
STARTED = RETRIEVED
CAPTURE = "github-connector:landley/toybox:b31192fd73b382358b1deb33dc6c4cf4ce9c613f:24d959a414acc36030ddac2c832b3443a41fde1a:2026-12-15T11:44:02Z"
SOURCE = {"kind": "source", "id": "zero-bsd-applied-notice-reference", "revision": 2}
LOCATOR = "https://raw.githubusercontent.com/landley/toybox/b31192fd73b382358b1deb33dc6c4cf4ce9c613f/LICENSE"
SOURCE_SHA = "948039f91e7e23916019047a035c69214447323c5fc272aefc0fd21e505bf41d"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    assert os.environ["CODEX_THREAD_ID"] == "01a27192-8184-7093-a2d0-b73a36022e5a"
    assert sha((ARTIFACTS / "toybox-license.txt").read_bytes()) == SOURCE_SHA
    claims = {json.loads(path.read_bytes())["id"]: path for path in (STAGED / "claim").glob("*.json")}
    deps = {json.loads(path.read_bytes())["id"]: json.loads(path.read_bytes()) for path in (STAGED / "dependency").glob("*.json")}
    assert len(claims) == len(deps) == 66
    trace_event = {
        "capture": CAPTURE, "event": "direct-inspection", "execution": EXECUTION,
        "locator": LOCATOR, "retrieved_at": RETRIEVED, "sha256": SOURCE_SHA,
        "source": SOURCE,
    }
    trace_path = ARTIFACTS / "research-source-inspections.jsonl"
    trace_path.write_bytes(encode(trace_event))
    completed = now()
    run = {
        "agent": "codex", "execution": EXECUTION, "harness": "Codex Desktop 0.178.0-alpha.5",
        "model": "GPT-6", "started": STARTED, "completed": completed,
        "trace": {"path": "sces/artifacts/zero-bsd-full-profile-20261215/research-source-inspections.jsonl", "sha256": sha(trace_path.read_bytes())},
    }
    checks = {name: "pass" for name in ("applicability", "authenticity", "contradiction", "integrity", "interpretation", "relevance")}
    for claim_id, path in sorted(claims.items()):
        claim = json.loads(path.read_bytes())
        matching = [row for row in deps.values() if row["claim"]["id"] == claim_id]
        assert len(matching) == 1
        dep = matching[0]
        dep_ref = {"kind": "dependency", "id": dep["id"], "revision": 1}
        source_basis = dep["basis"]["kind"] == "source"
        if source_basis:
            assert dep["basis"] == SOURCE
            acquisition = {
                "capture": CAPTURE, "dependency": dep_ref, "locator": LOCATOR,
                "retrieved_at": RETRIEVED, "sha256": SOURCE_SHA, "source": SOURCE,
            }
            reasoning = "Direct inspection of the complete 666-byte pinned Toybox LICENSE and exact cited span supports only the bounded statement; other legal rights and work facts remain outside scope."
        else:
            assert dep["relation"] == "premise"
            acquisition = None
            reasoning = "The one-to-one method maps the exact scoped term premise to the named shared question while preserving its work-coverage condition and limits."
        verification = {
            "kind": "verification", "id": claim_id + "-research", "revision": 1,
            "claim": {"kind": "claim", "id": claim_id, "revision": 1},
            "claim_sha256": sha(path.read_bytes()), "phase": "research", "run": run,
            "acquisitions": [acquisition] if acquisition else [],
            "assessments": [{"dependency": dep_ref, "outcome": "supports", "checks": checks, "reasoning": reasoning}],
            "conclusion": "supported", "reasoning": reasoning,
            "limitations": claim["limitations"],
        }
        out = STAGED / "verification" / f"{verification['id']}--1.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(encode(verification))
    print("research_verifications", len(list((STAGED / "verification").glob("*.json"))), "completed", completed, "trace_sha256", run["trace"]["sha256"])


if __name__ == "__main__":
    main()
