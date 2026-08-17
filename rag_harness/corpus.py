from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import jieba
from pypdf import PdfReader


DOCUMENTS = {
    "GaussDB轻量化用户指南.pdf": {
        "doc_key": "lightweight",
        "product": "lightweight",
        "display_name": "GaussDB轻量化用户指南",
    },
    "GaussDB公有云用户指南.pdf": {
        "doc_key": "public-cloud",
        "product": "public-cloud",
        "display_name": "GaussDB公有云用户指南",
    },
    "GaussDBHCS用户指南.pdf": {
        "doc_key": "hcs",
        "product": "hcs",
        "display_name": "GaussDB HCS用户指南",
    },
}

SKIP_TITLES = {"目录", "目 录", "目  录", "前言"}
FOOTER_PATTERNS = (
    re.compile(r"^文档版本\s+\S+.*$"),
    re.compile(r"^版权所有\s*©.*$"),
    re.compile(r"^用户指南(?:\s+.*)?$"),
    re.compile(r"^(?:云数据库\s+)?GaussDB$", re.I),
)


@dataclass(frozen=True)
class OutlineSection:
    section_id: str
    doc_key: str
    product: str
    title: str
    breadcrumb: str
    parent_id: str | None
    level: int
    is_leaf: bool
    page_start: int
    page_end: int


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value)


def _stable_id(*parts: object) -> str:
    raw = "\x1f".join(str(part) for part in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _section_id(doc_key: str, breadcrumb: str, page: int) -> str:
    return _stable_id(doc_key, breadcrumb, page)


def _compact_position(text: str, needle: str, start: int = 0) -> int | None:
    """Find a whitespace-insensitive title and map it back to the source offset."""
    positions = [index for index, char in enumerate(text) if not char.isspace()]
    compact_text = "".join(text[index] for index in positions)
    compact_needle = _compact(needle)
    compact_start = sum(1 for index in positions if index < start)
    found = compact_text.find(compact_needle, compact_start)
    if found < 0:
        return None
    return positions[found]


def _clean_page(text: str) -> str:
    lines: list[str] = []
    for raw_line in text.replace("\x00", " ").splitlines():
        line = re.sub(r"[ \t]+", " ", raw_line).strip()
        if not line:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if any(pattern.match(line) for pattern in FOOTER_PATTERNS):
            continue
        if re.match(r"^\d+$", line):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _flatten_outline(reader: PdfReader) -> list[dict]:
    rows: list[dict] = []

    def walk(items: list, parents: tuple[str, ...]) -> None:
        last: dict | None = None
        for item in items:
            if isinstance(item, list):
                child_parents = parents
                if last is not None:
                    child_parents = parents + (last["title"],)
                walk(item, child_parents)
                continue
            title = re.sub(r"\s+", " ", str(getattr(item, "title", item))).strip()
            try:
                page = reader.get_destination_page_number(item) + 1
            except Exception:
                continue
            last = {
                "title": title,
                "page": page,
                "level": len(parents) + 1,
                "parents": parents,
            }
            rows.append(last)

    walk(reader.outline, ())
    return rows


def extract_document(
    pdf_path: Path, max_section_pages: int | None = None
) -> tuple[list[OutlineSection], list[dict]]:
    meta = DOCUMENTS[pdf_path.name]
    reader = PdfReader(str(pdf_path))
    outline = _flatten_outline(reader)
    page_cache: dict[int, str] = {}

    def page_text(page_number: int) -> str:
        if page_number not in page_cache:
            page_cache[page_number] = _clean_page(reader.pages[page_number - 1].extract_text() or "")
        return page_cache[page_number]

    sections: list[OutlineSection] = []
    chunks: list[dict] = []
    row_ids: dict[tuple[str, int], str] = {}
    for row in outline:
        breadcrumb = " > ".join(tuple(row["parents"]) + (row["title"],))
        row_ids[(breadcrumb, row["page"])] = _section_id(meta["doc_key"], breadcrumb, row["page"])
    for index, row in enumerate(outline):
        if _compact(row["title"]) in {_compact(x) for x in SKIP_TITLES}:
            continue
        breadcrumb_parts = tuple(row["parents"]) + (row["title"],)
        breadcrumb = " > ".join(breadcrumb_parts)
        section_id = row_ids[(breadcrumb, row["page"])]
        parent_id = None
        if row["parents"]:
            parent_breadcrumb = " > ".join(row["parents"])
            parent_candidates = [
                (candidate_page, candidate_id)
                for (candidate_breadcrumb, candidate_page), candidate_id in row_ids.items()
                if candidate_breadcrumb == parent_breadcrumb and candidate_page <= row["page"]
            ]
            if parent_candidates:
                parent_id = max(parent_candidates)[1]
        has_children = any(
            len(following["parents"]) > len(row["parents"])
            and tuple(following["parents"][: len(breadcrumb_parts)]) == breadcrumb_parts
            for following in outline[index + 1 :]
        )
        current_page = page_text(row["page"])
        start_offset = _compact_position(current_page, row["title"]) or 0
        following = outline[index + 1] if index + 1 < len(outline) else None
        natural_end_page = following["page"] if following else len(reader.pages)
        if max_section_pages is None:
            scan_end_page = natural_end_page
        else:
            scan_end_page = min(natural_end_page, row["page"] + max_section_pages - 1)
        page_fragments: list[tuple[int, str]] = []
        end_page = row["page"]
        for page_number in range(row["page"], scan_end_page + 1):
            text = page_text(page_number)
            begin = start_offset if page_number == row["page"] else 0
            end = len(text)
            if following and page_number == following["page"]:
                found_end = _compact_position(text, following["title"], start=begin)
                if found_end is not None:
                    end = found_end
            fragment = text[begin:end].strip()
            if fragment:
                page_fragments.append((page_number, fragment))
                end_page = page_number
            if following and page_number == following["page"]:
                break
        section = OutlineSection(
            section_id=section_id,
            doc_key=meta["doc_key"],
            product=meta["product"],
            title=row["title"],
            breadcrumb=breadcrumb,
            parent_id=parent_id,
            level=row["level"],
            is_leaf=not has_children,
            page_start=row["page"],
            page_end=end_page,
        )
        sections.append(section)
        page_chunks: list[tuple[int, str]] = []
        for page_number, fragment in page_fragments:
            page_chunks.extend((page_number, content) for content in split_text(fragment))
        if not page_chunks:
            page_chunks = [(row["page"], row["title"])]
        for chunk_index, (chunk_page, content) in enumerate(page_chunks):
            searchable = f"{row['title']}\n{breadcrumb}\n{content}".strip()
            chunks.append(
                {
                    "chunk_id": _stable_id(section_id, chunk_index, content),
                    "section_id": section_id,
                    "doc_key": meta["doc_key"],
                    "product": meta["product"],
                    "title": row["title"],
                    "breadcrumb": breadcrumb,
                    "parent_id": parent_id,
                    "level": row["level"],
                    "is_leaf": int(not has_children),
                    "page_start": chunk_page,
                    "page_end": chunk_page,
                    "content": content,
                    "searchable": searchable,
                    "fts_text": tokenize_for_fts(searchable),
                    "title_fts": tokenize_for_fts(row["title"]),
                }
            )
    return sections, chunks


def split_text(text: str, max_chars: int = 700, overlap: int = 100) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        proposed_end = min(len(text), start + max_chars)
        end = proposed_end
        if proposed_end < len(text):
            candidates = [
                text.rfind(marker, start + max_chars // 2, proposed_end)
                for marker in ("\n\n", "\n", "。", "；")
            ]
            boundary = max(candidates)
            if boundary > start:
                end = boundary + 1
        content = text[start:end].strip()
        if content:
            chunks.append(content)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def tokenize_for_fts(text: str) -> str:
    tokens = jieba.lcut_for_search(_compact(text))
    return " ".join(token.lower() for token in tokens if token.strip())


def build_database(source_dir: Path, database_path: Path) -> dict:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    if database_path.exists():
        database_path.unlink()
    connection = sqlite3.connect(database_path)
    connection.executescript(
        """
        PRAGMA journal_mode=WAL;
        CREATE TABLE documents (
            doc_key TEXT PRIMARY KEY,
            product TEXT NOT NULL,
            display_name TEXT NOT NULL,
            filename TEXT NOT NULL,
            sha256 TEXT NOT NULL
        );
        CREATE TABLE sections (
            section_id TEXT PRIMARY KEY,
            doc_key TEXT NOT NULL,
            product TEXT NOT NULL,
            title TEXT NOT NULL,
            breadcrumb TEXT NOT NULL,
            parent_id TEXT,
            level INTEGER NOT NULL,
            is_leaf INTEGER NOT NULL,
            page_start INTEGER NOT NULL,
            page_end INTEGER NOT NULL
        );
        CREATE TABLE chunks (
            chunk_id TEXT PRIMARY KEY,
            section_id TEXT NOT NULL,
            doc_key TEXT NOT NULL,
            product TEXT NOT NULL,
            title TEXT NOT NULL,
            breadcrumb TEXT NOT NULL,
            parent_id TEXT,
            level INTEGER NOT NULL,
            is_leaf INTEGER NOT NULL,
            page_start INTEGER NOT NULL,
            page_end INTEGER NOT NULL,
            content TEXT NOT NULL,
            searchable TEXT NOT NULL,
            fts_text TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE chunk_fts USING fts5(
            chunk_id UNINDEXED,
            fts_text,
            title,
            tokenize='unicode61'
        );
        CREATE INDEX chunks_section_idx ON chunks(section_id);
        CREATE INDEX chunks_product_idx ON chunks(product);
        """
    )
    counts: dict[str, dict] = {}
    for filename, meta in DOCUMENTS.items():
        pdf_path = source_dir / filename
        if not pdf_path.exists():
            raise FileNotFoundError(pdf_path)
        digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        connection.execute(
            "INSERT INTO documents VALUES (?, ?, ?, ?, ?)",
            (meta["doc_key"], meta["product"], meta["display_name"], filename, digest),
        )
        sections, chunks = extract_document(pdf_path)
        connection.executemany(
            "INSERT INTO sections VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    section.section_id,
                    section.doc_key,
                    section.product,
                    section.title,
                    section.breadcrumb,
                    section.parent_id,
                    section.level,
                    int(section.is_leaf),
                    section.page_start,
                    section.page_end,
                )
                for section in sections
            ],
        )
        connection.executemany(
            "INSERT INTO chunks VALUES (:chunk_id, :section_id, :doc_key, :product, :title, :breadcrumb, :parent_id, :level, :is_leaf, :page_start, :page_end, :content, :searchable, :fts_text)",
            chunks,
        )
        connection.executemany(
            "INSERT INTO chunk_fts(chunk_id, fts_text, title) VALUES (:chunk_id, :fts_text, :title_fts)",
            chunks,
        )
        counts[meta["doc_key"]] = {"sections": len(sections), "chunks": len(chunks)}
        connection.commit()
    connection.close()
    return {"documents": counts, "database": str(database_path)}


def dump_manifest(database_path: Path, output_path: Path) -> None:
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    payload = {
        "documents": [dict(row) for row in connection.execute("SELECT * FROM documents ORDER BY doc_key")],
        "counts": {
            "sections": connection.execute("SELECT COUNT(*) FROM sections").fetchone()[0],
            "chunks": connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    connection.close()
