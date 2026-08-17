from __future__ import annotations

import json
from pathlib import Path

from .evidence import EvidenceRetriever


def evaluate_evidence(
    evidence_retriever: EvidenceRetriever,
    intents_path: Path,
    output_dir: Path,
) -> dict:
    intents = [
        json.loads(line)
        for line in intents_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    traces: list[dict] = []
    target_hits = 0
    complete = 0
    covered = 0
    required_total = 0
    traceable_items = 0
    evidence_items = 0
    unrelated_items = 0
    for intent in intents:
        package = evidence_retriever.retrieve(intent["query"], intent["product"])
        target_title = (package.get("target_section") or {}).get("title")
        acceptable_targets = intent.get("acceptable_targets") or [intent["gold_title"]]
        target_hit = target_title in acceptable_targets
        target_hits += int(target_hit)
        required = intent["required_evidence"]
        required_total += len(required)
        missing = [name for name in required if not package["coverage"].get(name, False)]
        covered += len(required) - len(missing)
        complete += int(target_hit and not missing)
        target = package.get("target_section") or {}
        target_text = (
            evidence_retriever.retriever.section_text(target["section_id"], max_chars=None)
            if target.get("section_id")
            else ""
        )
        for items in package["evidence"].values():
            for item in items:
                evidence_items += 1
                chunk = evidence_retriever.retriever.connection.execute(
                    "SELECT section_id, page_start, page_end FROM chunks WHERE chunk_id = ?",
                    (item.get("chunk_id"),),
                ).fetchone()
                traceable_items += int(
                    chunk is not None
                    and chunk[0] == item["section_id"]
                    and chunk[1] == item["page_start"]
                    and chunk[2] == item["page_end"]
                )
                if target and not evidence_retriever._is_related(target, item, target_text):
                    unrelated_items += 1
        traces.append(
            {
                "id": intent["id"],
                "query": intent["query"],
                "product": intent["product"],
                "gold_title": intent["gold_title"],
                "acceptable_targets": acceptable_targets,
                "target_title": target_title,
                "target_hit": target_hit,
                "required_evidence": required,
                "missing_evidence": missing,
                "retrieval_rounds": package["retrieval_rounds"],
            }
        )
    report = {
        "intent_count": len(intents),
        "target_accuracy": round(target_hits / len(intents), 4),
        "required_evidence_coverage": round(covered / required_total, 4),
        "complete_package_rate": round(complete / len(intents), 4),
        "second_round_rate": round(
            sum(trace["retrieval_rounds"] > 1 for trace in traces) / len(traces), 4
        ),
        "traceable_evidence_rate": round(traceable_items / evidence_items, 4),
        "unrelated_evidence_rate": round(unrelated_items / evidence_items, 4),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "evidence_evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (output_dir / "evidence_traces.jsonl").open("w", encoding="utf-8") as handle:
        for trace in traces:
            handle.write(json.dumps(trace, ensure_ascii=False) + "\n")
    return report
