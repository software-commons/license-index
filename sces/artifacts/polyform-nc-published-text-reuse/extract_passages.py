"""Deterministically fingerprint specified UTF-8 byte passages of exact acquired originals.

Inputs are local files supplied after direct acquisition. This script does not fetch or
establish origin. Its output is a calculation, not an authorization conclusion.
"""

import argparse
from hashlib import sha256
from pathlib import Path
import json


def fingerprint(path, strings):
    body = Path(path).read_bytes()
    out = {"file": Path(path).name, "bytes": len(body), "sha256": sha256(body).hexdigest(), "passages": []}
    for phrase in strings:
        needle = phrase.encode("utf-8")
        start = body.find(needle)
        if start < 0 or body.find(needle, start + 1) >= 0:
            raise ValueError("passage absent or not unique: " + phrase)
        end = start + len(needle)
        out["passages"].append({"start": start, "end": end, "sha256": sha256(body[start:end]).hexdigest(), "text": phrase})
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("rights")
    parser.add_argument("readme")
    parser.add_argument("edition")
    args = parser.parse_args()
    rows = [
        fingerprint(args.rights, [
            "Each contributor licenses you to do everything with PolyForm licenses that would otherwise infringe that contributor's copyright in it.",
            'If you make changes to a PolyForm license, you must remove all mention of "PolyForm" and polyformproject.org, as well.',
        ]),
        fingerprint(args.readme, [
            "[PolyForm-Noncommercial]: ./PolyForm-Noncommercial-1.0.0.md",
            "The license terms in `LICENSE.md` apply to the texts of published PolyForm licenses.",
        ]),
        fingerprint(args.edition, ["# PolyForm Noncommercial License 1.0.0"]),
    ]
    print(json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
