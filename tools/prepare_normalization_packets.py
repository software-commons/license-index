"""Prepare source-grouped, nonauthoritative packets from retained selected-claim leads.

This tool never creates SCES claims, source acquisitions, verifications, or reviews.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "research/adaptive-engines/attribute-coverage-30.json"
OUTPUT = ROOT / "research/adaptive-engines/source-grouped-normalization-20261211.json"
SUMMARY = ROOT / "research/adaptive-engines/source-grouped-normalization-20261211.md"


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def ref(item: dict) -> str:
    return f"{item['kind']}:{item['id']}@{item['revision']}"


def main() -> None:
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    candidates = data["provisional_candidates"]
    assert len(candidates) == 157
    by_source: dict[str, list[dict]] = defaultdict(list)
    seen: set[tuple[str, str, str]] = set()
    dispositions = []
    for row in candidates:
        claim = ref(row["selected_claim"])
        key = (row["entity_id"], row["attribute"], claim)
        assert key not in seen, f"duplicate candidate {key}"
        seen.add(key)
        sources = sorted({
            ref(source["basis"])
            for source in row.get("source_inventory", [])
            if source["basis"]["kind"] == "source"
        })
        if not sources:
            source_key = "missing-direct-source"
            route = "new-source-research"
        elif row["status"] in {"needs_narrowing", "revised_question_unreviewed"}:
            source_key = sources[0]
            route = "interpretation-and-independent-review"
        elif row["status"] == "independent_semantic_support_only":
            source_key = sources[0]
            route = "formal-mapping-and-independent-review"
        else:
            source_key = sources[0]
            route = "mapping-research-and-independent-review"
        record = {
            "entity_id": row["entity_id"],
            "attribute": row["attribute"],
            "proposed_option": row["option"],
            "selected_premise": row["selected_claim"],
            "prior_status": row["status"],
            "triage_route": route,
            "source_refs": sources,
            "scope": row["claim_scope"],
            "conditions": row["conditions"],
            "limitations": row["limitations"],
            "source_inventory": row.get("source_inventory", []),
            "decision": "pending-fresh-research-and-review",
        }
        by_source[source_key].append(record)
        dispositions.append({
            "entity_id": row["entity_id"],
            "attribute": row["attribute"],
            "selected_premise": row["selected_claim"],
            "disposition": "pending",
            "basis": row["status"],
        })
    rejected = []
    for row in data["rejected_old_question_projections"]:
        rejected.append({
            "entity_id": row["entity_id"],
            "attribute": row["attribute"],
            "selected_premise": row["claim"],
            "disposition": "rejected-prior-question",
            "reason": row["reason"],
        })
    groups = []
    for source, rows in by_source.items():
        attrs = Counter(row["attribute"] for row in rows)
        groups.append({
            "source": source,
            "candidate_count": len(rows),
            "entity_count": len({r["entity_id"] for r in rows}),
            "attributes": dict(sorted(attrs.items())),
            "candidates": sorted(rows, key=lambda r: (r["entity_id"], r["attribute"], r["selected_premise"]["id"])),
        })
    groups.sort(key=lambda g: (-g["candidate_count"], g["source"]))
    output = {
        "status": "research-packets-only-no-new-qualification",
        "input": str(INPUT.relative_to(ROOT)).replace("\\", "/"),
        "input_sha256": digest(INPUT),
        "source_release_at_census": data["basis"]["release"],
        "current_release": "adaptive-attribute-reference-0-2-74",
        "vocabulary_at_census": data["basis"]["vocabulary_version"],
        "current_vocabulary": "1.1.0",
        "candidate_count": len(candidates),
        "source_group_count": len(groups),
        "rejected_old_projection_count": len(rejected),
        "selected_term_claim_entities": len(data["selected_term_claims_by_entity"]),
        "selected_term_claim_count": sum(len(v) for v in data["selected_term_claims_by_entity"].values()),
        "deferred_entity_count": len(data["deferred_selected_term_entities"]),
        "triage_counts": dict(sorted(Counter(r["triage_route"] for g in groups for r in g["candidates"]).items())),
        "groups": groups,
        "disposition_ledger": sorted(dispositions + rejected, key=lambda r: (r["entity_id"], r["attribute"], r["selected_premise"]["id"])),
        "limits": [
            "All candidate interpretations are provisional; no new claim or source event is created.",
            "The census predates 0.2.74 and question vocabulary 1.1.0; each route requires current-scope reconciliation.",
            "One primary source groups a candidate for scheduling; additional source_refs remain dependencies.",
            "Rejected old-question projections are retained and are not qualified facts.",
        ],
    }
    OUTPUT.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = [
        "# Source-grouped normalization campaign: preparation only",
        "",
        f"Input SHA-256: `{output['input_sha256']}`. No claim, review, receipt or selection is produced.",
        "",
        f"{len(candidates)} provisional pairings; {len(groups)} source groups; {len(rejected)} prior-question rejections retained.",
        f"{output['selected_term_claim_count']} selected term claim references across {output['selected_term_claim_entities']} entities; {output['deferred_entity_count']} deferred term-claim entities.",
        "",
        "| Primary source | Leads | Entities | Top attributes |",
        "| --- | ---: | ---: | --- |",
    ]
    for group in groups:
        top = ", ".join(f"{k} {v}" for k, v in sorted(group["attributes"].items(), key=lambda kv: (-kv[1], kv[0]))[:4])
        lines.append(f"| `{group['source']}` | {group['candidate_count']} | {group['entity_count']} | {top} |")
    lines.extend(["", "The full JSON retains every candidate's exact premise, scope, conditions, limitations, source references, and a pending disposition. The ledger preserves rejected old-question projections. Research and review must inspect current source and question semantics before constructing any SCES claim.", ""])
    SUMMARY.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({key: output[key] for key in ("candidate_count", "source_group_count", "rejected_old_projection_count", "selected_term_claim_count", "deferred_entity_count", "triage_counts")}, indent=2))


if __name__ == "__main__":
    main()

