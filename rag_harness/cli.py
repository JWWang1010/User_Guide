from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .corpus import build_database, dump_manifest
from .evidence import EvidenceRetriever
from .evidence_evaluation import evaluate_evidence
from .evaluation import evaluate
from .retrieval import DEFAULT_MODEL, DEFAULT_RERANKER, HybridRetriever, build_vector_index


def _paths(root: Path) -> dict[str, Path]:
    return {
        "database": root / "data" / "rag.sqlite3",
        "manifest": root / "data" / "manifest.json",
        "index": root / "data" / "vectors.faiss",
        "ids": root / "data" / "vector_ids.json",
        "intents": root / "eval" / "intents.jsonl",
        "evidence_intents": root / "eval" / "evidence_intents.jsonl",
        "results": root / "results",
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="GaussDB user-guide hybrid retrieval harness")
    parser.add_argument(
        "command",
        choices=(
            "ingest",
            "index",
            "query",
            "evidence",
            "evaluate",
            "evaluate-evidence",
            "all",
        ),
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--source", type=Path, default=Path("用户指南"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--reranker", default=DEFAULT_RERANKER)
    parser.add_argument("--query")
    parser.add_argument("--product", choices=("lightweight", "public-cloud", "hcs"))
    parser.add_argument(
        "--method",
        choices=("bm25", "dense", "hybrid", "resolved", "rerank"),
        default="resolved",
    )
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    root = args.root.resolve()
    paths = _paths(root)
    source = args.source if args.source.is_absolute() else root / args.source

    if args.command in {"ingest", "all"}:
        payload = build_database(source, paths["database"])
        dump_manifest(paths["database"], paths["manifest"])
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.command in {"index", "all"}:
        payload = build_vector_index(paths["database"], paths["index"], paths["ids"], args.model)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.command in {"query", "evidence"}:
        if not args.query:
            parser.error(f"{args.command} requires --query")
        if args.command == "evidence" and not args.product:
            parser.error("evidence requires --product")
        retriever = HybridRetriever(
            paths["database"], paths["index"], paths["ids"], args.model, args.reranker
        )
        try:
            if args.command == "evidence":
                payload = EvidenceRetriever(retriever).retrieve(args.query, args.product)
            else:
                results = retriever.search(args.query, args.product, args.method, args.limit)
                payload = {
                    "query": args.query,
                    "product_filter": args.product,
                    "method": args.method,
                    "results": [
                        {
                            "rank": rank,
                            "section_id": item["section_id"],
                            "product": item["product"],
                            "title": item["title"],
                            "breadcrumb": item["breadcrumb"],
                            "page_start": item["page_start"],
                            "page_end": item["page_end"],
                            "chunk_page_start": item.get("chunk_page_start"),
                            "chunk_page_end": item.get("chunk_page_end"),
                            "score": item["score"],
                            "snippet": item["content"][:500],
                        }
                        for rank, item in enumerate(results, start=1)
                    ],
                }
                if args.method == "resolved":
                    decision = retriever.decision(results, args.query)
                    payload["status"] = decision["status"]
                    payload["confidence"] = decision["confidence"]
                    payload["clarification_question"] = decision["clarification_question"]
        finally:
            retriever.close()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.command in {"evaluate", "all"}:
        retriever = HybridRetriever(
            paths["database"], paths["index"], paths["ids"], args.model, args.reranker
        )
        try:
            payload = evaluate(retriever, paths["intents"], paths["results"])
        finally:
            retriever.close()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.command in {"evaluate-evidence", "all"}:
        retriever = HybridRetriever(
            paths["database"], paths["index"], paths["ids"], args.model, args.reranker
        )
        try:
            payload = evaluate_evidence(
                EvidenceRetriever(retriever), paths["evidence_intents"], paths["results"]
            )
        finally:
            retriever.close()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
