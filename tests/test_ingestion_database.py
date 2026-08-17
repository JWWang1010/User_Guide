from __future__ import annotations

import inspect
import sqlite3
import unittest
from pathlib import Path

from rag_harness.corpus import extract_document


ROOT = Path(__file__).parents[1]
DATABASE = ROOT / "data" / "rag.sqlite3"


class IngestionDatabaseTests(unittest.TestCase):
    def test_extraction_has_no_default_page_cap(self) -> None:
        self.assertIsNone(inspect.signature(extract_document).parameters["max_section_pages"].default)

    @unittest.skipUnless(DATABASE.exists(), "generated RAG database is not available")
    def test_long_parameter_section_reaches_its_next_heading(self) -> None:
        connection = sqlite3.connect(DATABASE)
        try:
            section = connection.execute(
                """
                SELECT page_start, page_end
                FROM sections
                WHERE product = ? AND title = ?
                """,
                ("public-cloud", "15.1 数据库实例支持修改的参数"),
            ).fetchone()
            page_500 = connection.execute(
                """
                SELECT COUNT(*)
                FROM chunks
                WHERE product = ? AND title = ? AND page_start = 500
                """,
                ("public-cloud", "15.1 数据库实例支持修改的参数"),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(section, (373, 652))
        self.assertGreater(page_500, 0)

    @unittest.skipUnless(DATABASE.exists(), "generated RAG database is not available")
    def test_chunk_pages_stay_inside_section_ranges(self) -> None:
        connection = sqlite3.connect(DATABASE)
        try:
            invalid = connection.execute(
                """
                SELECT COUNT(*)
                FROM chunks c
                JOIN sections s ON s.section_id = c.section_id
                WHERE c.page_start < s.page_start OR c.page_end > s.page_end
                """
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(invalid, 0)


if __name__ == "__main__":
    unittest.main()
