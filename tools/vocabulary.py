"""Checked interpretation policy for the exact License Index adapter edition.

This file authenticates no evidence. A different policy needs its own independent
review before it may affect recommendations on selected snapshots.
"""

from pathlib import Path

from commons_engine import digest, parse
from commons_engine.expressions import infer

from .records import require

PROFILE = "interpretation-v1.json"
PROFILE_SHA256 = "014d527ff34e77fa7130fa56bc0849e18240c8f771064f71348e9aed5326a9c7"


def load_policy(raw):
    require(digest(raw) == PROFILE_SHA256, "license interpretation policy differs from the pinned input")
    policy = parse(raw)
    require(policy["authority"] == "implementation-policy" and
            policy["schema"] == "software-commons/license-interpretation-1", "unsupported policy")
    for field, output, keys in (
            ("tier", "string", ("conflict", "substantive", "unknown", "mandatoryGap", "conditional", "supported")),
            ("recommend", "boolean", ("substantive", "uniqueLeader", "uncertain", "archive"))):
        require(infer(policy[field], {}, dict.fromkeys(keys, "boolean")) == output,
                f"unexpected decision type for {field}")
    require(all(type(value) is int and value >= 0 for value in policy["questionWeightsTenths"].values()),
            "invalid question weights")
    return policy


POLICY = load_policy(Path(__file__).with_name(PROFILE).read_bytes())
QUESTION_WEIGHTS = {key: value / 10 for key, value in POLICY["questionWeightsTenths"].items()}
