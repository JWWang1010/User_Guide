from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from rag_harness.evaluation import _is_gold, load_intents


class EvaluationContractTests(unittest.TestCase):
    def test_accepts_multiple_targets_and_non_fixed_suite_size(self) -> None:
        intent = {
            "id": "A001",
            "query": "配置指标告警",
            "product": "lightweight",
            "acceptable_targets": ["13.1.1 指标告警配置", "23.9.1 指标告警配置"],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "intents.jsonl"
            path.write_text(json.dumps(intent, ensure_ascii=False) + "\n", encoding="utf-8")
            loaded = load_intents(path)
        self.assertEqual(len(loaded), 1)
        self.assertTrue(
            _is_gold(
                {"product": "lightweight", "title": "23.9.1 指标告警配置"},
                loaded[0],
            )
        )


if __name__ == "__main__":
    unittest.main()
