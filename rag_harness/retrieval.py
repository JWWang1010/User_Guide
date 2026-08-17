from __future__ import annotations

import json
import hashlib
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

import faiss
import jieba
import numpy as np
from sentence_transformers import CrossEncoder, SentenceTransformer


QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
DEFAULT_MODEL = "BAAI/bge-small-zh-v1.5"
DEFAULT_RERANKER = "BAAI/bge-reranker-base"
TITLE_DENSE_WEIGHT = 0.02
STRUCTURED_SLOT_WEIGHT = 0.002

INTENT_SLOT_GROUPS = (
    ("告警规则模板", "告警规则"),
    ("非透明多写", "透明多写"),
    ("自动", "手动"),
    ("平台用户", "认证用户", "监控接口"),
    ("用户", "通道"),
    ("平台", "监控", "实例", "节点", "租户", "库表", "数据库"),
    ("配置", "示例"),
)

ACTION_GROUPS = (
    ("创建", "添加", "新增", "新建"),
    ("修改", "编辑", "更改"),
    ("删除", "移除"),
    ("查看", "查询"),
    ("应用",),
    ("复制",),
    ("启动", "开启", "启用"),
    ("停止", "关闭", "禁用"),
    ("重启", "重新启动"),
    ("上传", "导入"),
    ("下载", "导出"),
    ("恢复",),
    ("备份",),
)


def resolve_action_target(query: str, candidates: list[dict], window: int = 20) -> dict | None:
    """Resolve close retrieval ties using the UI action stated by the user.

    Hybrid search remains the primary ranker.  This deterministic tie-break only
    considers its first few candidates and only acts when a candidate title
    matches an action explicitly present in the intent.
    """
    if not candidates:
        return None
    query_actions = sorted(
        (
            (query.index(term), -len(term), term, group)
            for group in ACTION_GROUPS
            for term in group
            if term in query
        )
    )
    if not query_actions:
        return candidates[0]
    _, _, action, group = query_actions[0]
    first = candidates[0]
    if any(alias in first["title"] for alias in group):
        return first

    # Neighboring operations (create/apply/copy, create/view, and so on) usually
    # share the same parent breadcrumb.  Restricting the tie-break to that parent
    # prevents a generic action word from pulling in an unrelated feature.
    parent = first["breadcrumb"].rsplit(" > ", 1)[0]
    siblings = [
        item
        for item in candidates[1:window]
        if item["breadcrumb"].rsplit(" > ", 1)[0] == parent
        and any(alias in item["title"] for alias in group)
    ]
    if not siblings:
        return candidates[0]
    return next((item for item in siblings if action in item["title"]), siblings[0])


def _slot_concepts(text: str, group: tuple[str, ...]) -> set[str]:
    selected: list[str] = []
    for term in sorted(group, key=len, reverse=True):
        if term in text and not any(term in known or known in term for known in selected):
            selected.append(term)
    return set(selected)


def structured_slot_adjustment(query: str, item: dict) -> float:
    document = f"{item['title']} {item['breadcrumb']}"
    adjustment = 0.0
    for group in INTENT_SLOT_GROUPS:
        query_concepts = _slot_concepts(query, group)
        if not query_concepts:
            continue
        document_concepts = _slot_concepts(document, group)
        adjustment += STRUCTURED_SLOT_WEIGHT * len(query_concepts & document_concepts)
        adjustment -= STRUCTURED_SLOT_WEIGHT * len(document_concepts - query_concepts)
    return adjustment


def _fts_query(query: str) -> str:
    compact = re.sub(r"\s+", "", query)
    tokens = jieba.lcut_for_search(compact)
    unique: list[str] = []
    for token in tokens:
        token = token.strip().lower().replace('"', '""')
        if token and token not in unique:
            unique.append(token)
    return " OR ".join(f'"{token}"' for token in unique)


def _corpus_fingerprint(connection: sqlite3.Connection) -> str:
    documents = [
        [str(row[0]), str(row[1])]
        for row in connection.execute(
            "SELECT doc_key, sha256 FROM documents ORDER BY doc_key"
        )
    ]
    chunk_count = connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    payload = json.dumps(
        {"documents": documents, "chunks": chunk_count},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_vector_index(database_path: Path, index_path: Path, ids_path: Path, model_name: str = DEFAULT_MODEL) -> dict:
    connection = sqlite3.connect(database_path)
    rows = connection.execute("SELECT chunk_id, searchable FROM chunks ORDER BY rowid").fetchall()
    corpus_fingerprint = _corpus_fingerprint(connection)
    connection.close()
    model = SentenceTransformer(model_name)
    texts = [row[1] for row in rows]
    embeddings = model.encode(
        texts,
        batch_size=16,
        show_progress_bar=True,
        normalize_embeddings=True,
        convert_to_numpy=True,
    ).astype("float32")
    index = faiss.IndexFlatIP(embeddings.shape[1])
    index.add(embeddings)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(index_path))
    vector_ids = json.dumps([row[0] for row in rows], ensure_ascii=False)
    ids_path.write_text(vector_ids, encoding="utf-8")
    metadata = {
        "schema_version": "2.0",
        "model": model_name,
        "vectors": len(rows),
        "dimensions": embeddings.shape[1],
        "corpus_fingerprint": corpus_fingerprint,
        "vector_ids_sha256": hashlib.sha256(vector_ids.encode("utf-8")).hexdigest(),
    }
    index_path.with_suffix(".meta.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return metadata


class HybridRetriever:
    def __init__(
        self,
        database_path: Path,
        index_path: Path,
        ids_path: Path,
        model_name: str = DEFAULT_MODEL,
        reranker_name: str = DEFAULT_RERANKER,
    ):
        self.connection = sqlite3.connect(database_path)
        self.connection.row_factory = sqlite3.Row
        self.section_metadata = {
            row["section_id"]: dict(row)
            for row in self.connection.execute(
                "SELECT section_id, page_start, page_end FROM sections"
            )
        }
        self.index = faiss.read_index(str(index_path))
        self.vector_ids = json.loads(ids_path.read_text(encoding="utf-8"))
        metadata_path = index_path.with_suffix(".meta.json")
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            if metadata["model"] != model_name:
                raise ValueError(
                    f"Index model mismatch: index={metadata['model']}, requested={model_name}"
                )
            if metadata.get("corpus_fingerprint") != _corpus_fingerprint(self.connection):
                raise ValueError("Vector index does not match the current corpus; rebuild the index")
            ids_digest = hashlib.sha256(ids_path.read_bytes()).hexdigest()
            if metadata.get("vector_ids_sha256") != ids_digest:
                raise ValueError("vector_ids.json does not match the vector index metadata")
        if self.index.ntotal != len(self.vector_ids):
            raise ValueError("FAISS vector count does not match vector_ids.json")
        self.model = SentenceTransformer(model_name)
        self.reranker_name = reranker_name
        self._reranker: CrossEncoder | None = None

    def close(self) -> None:
        self.connection.close()

    def _chunk(self, chunk_id: str) -> dict:
        row = self.connection.execute("SELECT * FROM chunks WHERE chunk_id = ?", (chunk_id,)).fetchone()
        return dict(row)

    def section_chunks(self, section_id: str) -> list[dict]:
        return [
            dict(row)
            for row in self.connection.execute(
                "SELECT chunk_id, page_start, page_end, content FROM chunks "
                "WHERE section_id = ? ORDER BY rowid",
                (section_id,),
            )
        ]

    def section_text(self, section_id: str, max_chars: int | None = 2400) -> str:
        rows = self.connection.execute(
            "SELECT content FROM chunks WHERE section_id = ? ORDER BY rowid", (section_id,)
        ).fetchall()
        merged = ""
        for row in rows:
            content = row[0]
            if not merged:
                merged = content
                continue
            max_overlap = min(160, len(merged), len(content))
            overlap = next(
                (size for size in range(max_overlap, 19, -1) if merged.endswith(content[:size])),
                0,
            )
            merged += "\n" + content[overlap:]
        return merged if max_chars is None else merged[:max_chars]

    def bm25(self, query: str, product: str | None, limit: int = 40) -> list[dict]:
        match = _fts_query(query)
        if not match:
            return []
        sql = """
            SELECT c.*, bm25(chunk_fts, 1.0, 3.0) AS score
            FROM chunk_fts
            JOIN chunks c ON c.chunk_id = chunk_fts.chunk_id
            WHERE chunk_fts MATCH ?
        """
        parameters: list[object] = [match]
        if product:
            sql += " AND c.product = ?"
            parameters.append(product)
        sql += " ORDER BY score LIMIT ?"
        parameters.append(limit)
        return [dict(row) for row in self.connection.execute(sql, parameters)]

    def dense(self, query: str, product: str | None, limit: int = 40) -> list[dict]:
        vector = self.model.encode(
            [QUERY_INSTRUCTION + query], normalize_embeddings=True, convert_to_numpy=True
        ).astype("float32")
        search_k = min(self.index.ntotal, limit * (8 if product else 2))
        scores, indices = self.index.search(vector, search_k)
        results: list[dict] = []
        for score, index_id in zip(scores[0], indices[0]):
            if index_id < 0:
                continue
            row = self._chunk(self.vector_ids[index_id])
            if product and row["product"] != product:
                continue
            row["score"] = float(score)
            results.append(row)
            if len(results) >= limit:
                break
        return results

    def _section_rank(self, chunks: list[dict]) -> list[dict]:
        sections: list[dict] = []
        seen: set[str] = set()
        for chunk in chunks:
            if chunk["section_id"] in seen:
                continue
            seen.add(chunk["section_id"])
            item = dict(chunk)
            item["chunk_page_start"] = item["page_start"]
            item["chunk_page_end"] = item["page_end"]
            metadata = self.section_metadata[item["section_id"]]
            item["page_start"] = metadata["page_start"]
            item["page_end"] = metadata["page_end"]
            sections.append(item)
        return sections

    @staticmethod
    def _fuse(bm25: list[dict], dense: list[dict], limit: int) -> list[dict]:
        scores: dict[str, float] = defaultdict(float)
        representatives: dict[str, dict] = {}
        for result_list in (bm25, dense):
            for rank, item in enumerate(result_list, start=1):
                scores[item["section_id"]] += 1.0 / (60 + rank)
                representatives.setdefault(item["section_id"], item)
        ranked_ids = sorted(scores, key=scores.get, reverse=True)
        output: list[dict] = []
        for section_id in ranked_ids[:limit]:
            item = dict(representatives[section_id])
            item["score"] = scores[section_id]
            output.append(item)
        return output

    def rerank(self, query: str, candidates: list[dict], limit: int = 10) -> list[dict]:
        if not candidates:
            return []
        if self._reranker is None:
            self._reranker = CrossEncoder(self.reranker_name, max_length=512)
        documents = [
            f"{item['title']}\n{item['breadcrumb']}\n{self.section_text(item['section_id'])}"
            for item in candidates
        ]
        scores = self._reranker.predict(
            [(query, document) for document in documents],
            batch_size=16,
            show_progress_bar=False,
        )
        ranked: list[dict] = []
        for item, score in sorted(zip(candidates, scores), key=lambda pair: float(pair[1]), reverse=True):
            result = dict(item)
            result["score"] = float(score)
            ranked.append(result)
        return ranked[:limit]

    def rerank_batch(
        self,
        requests: list[tuple[str, list[dict]]],
        limit: int = 20,
    ) -> list[list[dict]]:
        if self._reranker is None:
            self._reranker = CrossEncoder(self.reranker_name, max_length=512)
        pairs: list[tuple[str, str]] = []
        offsets: list[tuple[int, int]] = []
        for query, candidates in requests:
            start = len(pairs)
            for item in candidates:
                document = (
                    f"{item['title']}\n{item['breadcrumb']}\n"
                    f"{self.section_text(item['section_id'])}"
                )
                pairs.append((query, document))
            offsets.append((start, len(pairs)))
        scores = self._reranker.predict(pairs, batch_size=32, show_progress_bar=True)
        outputs: list[list[dict]] = []
        for (_, candidates), (start, end) in zip(requests, offsets):
            ranked: list[dict] = []
            local_scores = scores[start:end]
            for item, score in sorted(
                zip(candidates, local_scores), key=lambda pair: float(pair[1]), reverse=True
            ):
                result = dict(item)
                result["score"] = float(score)
                ranked.append(result)
            outputs.append(ranked[:limit])
        return outputs

    def resolve(self, query: str, candidates: list[dict], limit: int = 20) -> list[dict]:
        if not candidates:
            return []
        query_vector = self.model.encode(
            [QUERY_INSTRUCTION + query], normalize_embeddings=True, convert_to_numpy=True
        )[0]
        documents = [f"{item['title']}\n{item['breadcrumb']}" for item in candidates]
        document_vectors = self.model.encode(
            documents, normalize_embeddings=True, convert_to_numpy=True, batch_size=64
        )
        ranked: list[dict] = []
        for item, similarity in sorted(
            zip(candidates, document_vectors @ query_vector),
            key=lambda pair: pair[0]["score"]
            + TITLE_DENSE_WEIGHT * float(pair[1])
            + structured_slot_adjustment(query, pair[0]),
            reverse=True,
        ):
            result = dict(item)
            result["title_similarity"] = float(similarity)
            result["slot_adjustment"] = structured_slot_adjustment(query, result)
            result["resolved_score"] = (
                result["score"]
                + TITLE_DENSE_WEIGHT * float(similarity)
                + result["slot_adjustment"]
            )
            ranked.append(result)
        target = resolve_action_target(query, ranked)
        if target is not None:
            ranked = [target, *(item for item in ranked if item["section_id"] != target["section_id"])]
        return ranked[:limit]

    def resolve_batch(
        self, requests: list[tuple[str, list[dict]]], limit: int = 20
    ) -> list[list[dict]]:
        query_vectors = self.model.encode(
            [QUERY_INSTRUCTION + query for query, _ in requests],
            normalize_embeddings=True,
            convert_to_numpy=True,
            batch_size=64,
        )
        documents: list[str] = []
        offsets: list[tuple[int, int]] = []
        for _, candidates in requests:
            start = len(documents)
            documents.extend(f"{item['title']}\n{item['breadcrumb']}" for item in candidates)
            offsets.append((start, len(documents)))
        document_vectors = self.model.encode(
            documents, normalize_embeddings=True, convert_to_numpy=True, batch_size=64
        )
        outputs: list[list[dict]] = []
        for request_index, ((query, candidates), (start, end)) in enumerate(
            zip(requests, offsets)
        ):
            similarities = document_vectors[start:end] @ query_vectors[request_index]
            ranked: list[dict] = []
            for item, similarity in sorted(
                zip(candidates, similarities),
                key=lambda pair: pair[0]["score"]
                + TITLE_DENSE_WEIGHT * float(pair[1])
                + structured_slot_adjustment(query, pair[0]),
                reverse=True,
            ):
                result = dict(item)
                result["title_similarity"] = float(similarity)
                result["slot_adjustment"] = structured_slot_adjustment(query, result)
                result["resolved_score"] = (
                    result["score"]
                    + TITLE_DENSE_WEIGHT * float(similarity)
                    + result["slot_adjustment"]
                )
                ranked.append(result)
            target = resolve_action_target(query, ranked)
            if target is not None:
                ranked = [
                    target,
                    *(item for item in ranked if item["section_id"] != target["section_id"]),
                ]
            outputs.append(ranked[:limit])
        return outputs

    @staticmethod
    def decision(candidates: list[dict], query: str = "") -> dict:
        if not candidates:
            return {
                "status": "insufficient",
                "confidence": "low",
                "target": None,
                "alternatives": [],
                "clarification_question": None,
            }
        target = candidates[0]
        normalized_title = re.sub(r"^[A-Z]?\d+(?:\.\d+)*\s*", "", target["title"]).strip()
        alternatives = [
            item
            for item in candidates[1:5]
            if re.sub(r"^[A-Z]?\d+(?:\.\d+)*\s*", "", item["title"]).strip()
            == normalized_title
            and item["breadcrumb"] != target["breadcrumb"]
        ]
        if alternatives and query:
            scope_terms = ("平台", "数据库", "实例", "租户", "库表", "应急恢复", "实例变更")
            paths = [target, *alternatives]
            matched_paths = [
                item
                for item in paths
                if any(term in query and term in item["breadcrumb"] for term in scope_terms)
            ]
            if len(matched_paths) == 1:
                chosen = matched_paths[0]
                return {
                    "status": "resolved",
                    "confidence": "high",
                    "target": chosen,
                    "alternatives": [],
                    "clarification_question": None,
                }
        if alternatives:
            return {
                "status": "ambiguous",
                "confidence": "low",
                "target": target,
                "alternatives": alternatives,
                "clarification_question": (
                    f"找到多个“{normalized_title}”入口，请指定所属模块或导航路径。"
                ),
            }
        return {
            "status": "resolved",
            "confidence": "high",
            "target": target,
            "alternatives": [],
            "clarification_question": None,
        }

    def search_all(self, query: str, product: str | None, limit: int = 20) -> dict[str, list[dict]]:
        bm25 = self._section_rank(self.bm25(query, product, limit=60))
        dense = self._section_rank(self.dense(query, product, limit=60))
        return {
            "bm25": bm25[:limit],
            "dense": dense[:limit],
            "hybrid": self._fuse(bm25, dense, limit),
        }

    def search(self, query: str, product: str | None, method: str, limit: int = 20) -> list[dict]:
        if method not in {"bm25", "dense", "hybrid", "resolved", "rerank"}:
            raise ValueError(f"Unknown method: {method}")
        if method == "rerank":
            result_sets = self.search_all(query, product, limit=30)
            return self.rerank(query, result_sets["hybrid"], limit)
        if method == "resolved":
            hybrid = self.search_all(query, product, max(limit, 5))["hybrid"]
            return self.resolve(query, hybrid, limit)
        return self.search_all(query, product, limit)[method]
