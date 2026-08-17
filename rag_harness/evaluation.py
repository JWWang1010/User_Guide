from __future__ import annotations

import json
from pathlib import Path

from .retrieval import HybridRetriever


def load_intents(path: Path) -> list[dict]:
    intents = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not intents:
        raise ValueError("Evaluation set is empty")
    for intent in intents:
        targets = intent.get("acceptable_targets") or [intent.get("gold_title")]
        if not all(isinstance(target, str) and target.strip() for target in targets):
            raise ValueError(f"Intent {intent.get('id')} has no acceptable target")
    return intents


def _is_gold(item: dict, intent: dict) -> bool:
    targets = intent.get("acceptable_targets") or [intent["gold_title"]]
    return item["product"] == intent["product"] and item["title"] in targets


def evaluate(
    retriever: HybridRetriever,
    intents_path: Path,
    output_dir: Path,
) -> dict:
    intents = load_intents(intents_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {"intent_count": len(intents), "runs": {}}
    decision_counts = {
        "multi_target": 0,
        "multi_target_ambiguous": 0,
        "single_target": 0,
        "single_target_ambiguous": 0,
    }
    failure_rows: list[dict] = []
    trace_rows: list[dict] = []
    for scope_name, use_filter in (("filtered", True), ("unfiltered", False)):
        cached_results: list[dict[str, list[dict]]] = []
        for intent in intents:
            product = intent["product"] if use_filter else None
            result_sets = retriever.search_all(intent["query"], product, limit=20)
            cached_results.append(result_sets)
        reranked: list[list[dict]] | None = None
        resolved = retriever.resolve_batch(
            [
                (intent["query"], cached_results[index]["hybrid"])
                for index, intent in enumerate(intents)
            ],
            limit=20,
        )
        if use_filter:
            for intent, candidates in zip(intents, resolved):
                is_multi = len(intent.get("acceptable_targets", [])) > 1
                is_ambiguous = retriever.decision(candidates, intent["query"])["status"] == "ambiguous"
                decision_counts["multi_target" if is_multi else "single_target"] += 1
                if is_ambiguous:
                    decision_counts[
                        "multi_target_ambiguous" if is_multi else "single_target_ambiguous"
                    ] += 1
        if use_filter:
            reranked = retriever.rerank_batch(
                [
                    (intent["query"], cached_results[index]["hybrid"])
                    for index, intent in enumerate(intents)
                ],
                limit=20,
            )
        methods = ("bm25", "dense", "hybrid", "resolved", "rerank") if use_filter else (
            "bm25",
            "dense",
            "hybrid",
            "resolved",
        )
        accumulators = {
            method: {"rr": [], "hits": {1: 0, 3: 0, 5: 0, 10: 0, 20: 0}}
            for method in methods
        }
        for intent_index, intent in enumerate(intents):
            result_sets = {name: rows[:20] for name, rows in cached_results[intent_index].items()}
            result_sets["resolved"] = resolved[intent_index]
            if reranked is not None:
                result_sets["rerank"] = reranked[intent_index]
            for method, results in result_sets.items():
                run_key = f"{method}_{scope_name}"
                rank = next((i for i, item in enumerate(results, start=1) if _is_gold(item, intent)), None)
                accumulators[method]["rr"].append(0.0 if rank is None else 1.0 / rank)
                for cutoff in accumulators[method]["hits"]:
                    if rank is not None and rank <= cutoff:
                        accumulators[method]["hits"][cutoff] += 1
                trace_rows.append(
                    {
                        "run": run_key,
                        "intent_id": intent["id"],
                        "query": intent["query"],
                        "gold_product": intent["product"],
                        "acceptable_targets": intent.get("acceptable_targets")
                        or [intent["gold_title"]],
                        "rank": rank,
                        "top5": [
                            {"product": item["product"], "title": item["title"], "page": item["page_start"]}
                            for item in results[:5]
                        ],
                    }
                )
                if rank is None or rank > 5:
                    failure_rows.append(trace_rows[-1])
        for method, values in accumulators.items():
            run_key = f"{method}_{scope_name}"
            report["runs"][run_key] = {
                "mrr@20": round(sum(values["rr"]) / len(intents), 4),
                **{
                    f"hit@{cutoff}": round(count / len(intents), 4)
                    for cutoff, count in values["hits"].items()
                },
            }
    (output_dir / "evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (output_dir / "traces.jsonl").open("w", encoding="utf-8") as handle:
        for row in trace_rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (output_dir / "failures.jsonl").open("w", encoding="utf-8") as handle:
        for row in failure_rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    intent_by_id = {intent["id"]: intent for intent in intents}
    report["decision"] = {
        "multi_target_count": decision_counts["multi_target"],
        "ambiguity_recall": round(
            decision_counts["multi_target_ambiguous"] / decision_counts["multi_target"], 4
        )
        if decision_counts["multi_target"]
        else None,
        "false_ambiguity_rate": round(
            decision_counts["single_target_ambiguous"] / decision_counts["single_target"], 4
        )
        if decision_counts["single_target"]
        else None,
    }
    report["groups"] = {}
    for run_key in report["runs"]:
        rows = [row for row in trace_rows if row["run"] == run_key]
        groups: dict[str, list[dict]] = {}
        for row in rows:
            group = intent_by_id[row["intent_id"]]["group"]
            groups.setdefault(group, []).append(row)
        report["groups"][run_key] = {
            group: {
                "count": len(group_rows),
                "mrr@20": round(
                    sum(0.0 if row["rank"] is None else 1.0 / row["rank"] for row in group_rows)
                    / len(group_rows),
                    4,
                ),
                "hit@1": round(sum(row["rank"] == 1 for row in group_rows) / len(group_rows), 4),
                "hit@5": round(
                    sum(row["rank"] is not None and row["rank"] <= 5 for row in group_rows)
                    / len(group_rows),
                    4,
                ),
            }
            for group, group_rows in sorted(groups.items())
        }
    (output_dir / "evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report
