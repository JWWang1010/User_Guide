from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "skills" / "gaussdb-ui-test" / "scripts" / "evaluate_change.py"
SPEC = importlib.util.spec_from_file_location("evaluate_change", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def fixtures() -> tuple[dict, dict, dict, dict, dict]:
    proposal = {
        "schema_version": "1.0",
        "proposal_id": "test-proposal",
        "baseline_id": "baseline-1",
        "status": "draft",
        "trigger": {"intent": "test", "product": "lightweight", "artifact_refs": ["run.json"]},
        "diagnosis": {
            "failure_type": "skill-instruction",
            "root_cause": "A reproducible instruction defect.",
            "evidence_refs": ["run.json"],
        },
        "changes": [
            {"file": "skills/gaussdb-ui-test/SKILL.md", "rationale": "fix", "risk": "low"}
        ],
        "new_regression_cases": [{"id": "R1", "intent": "test", "expected": "pass"}],
        "reports": {"before": "before.json", "after": "after.json"},
    }
    config = {
        "baseline_id": "baseline-1",
        "retrieval_run": "resolved_filtered",
        "hard_floors": {"retrieval.hit@1": 0.85},
        "max_regression": {"retrieval.hit@1": 0.0},
        "allowed_change_globs": ["skills/gaussdb-ui-test/*"],
        "protected_globs": ["skill_lab/gates.json"],
        "promotion_requires_holdout": True,
    }
    retrieval = {
        "runs": {
            "resolved_filtered": {"mrr@20": 0.92, "hit@1": 0.88, "hit@5": 0.98, "hit@20": 1.0}
        }
    }
    evidence = {
        "target_accuracy": 1.0,
        "required_evidence_coverage": 1.0,
        "complete_package_rate": 1.0,
    }
    baseline = {
        "retrieval": {"hit@1": 0.88},
        "evidence": {},
    }
    return proposal, retrieval, evidence, config, baseline


class SkillGateTests(unittest.TestCase):
    def test_local_pass_is_not_promotable(self) -> None:
        result = MODULE.evaluate(*fixtures())
        self.assertEqual(result["decision"], "local_pass")
        self.assertFalse(result["promotable"])

    def test_valid_holdout_allows_accept(self) -> None:
        holdout = {"suite_id": "hidden-1", "passed": True, "artifact_digest": "sha256:abc"}
        result = MODULE.evaluate(*fixtures(), holdout_report=holdout)
        self.assertEqual(result["decision"], "accept")
        self.assertTrue(result["promotable"])

    def test_protected_path_is_rejected(self) -> None:
        values = list(fixtures())
        values[0]["changes"][0]["file"] = "skill_lab/gates.json"
        result = MODULE.evaluate(*values)
        self.assertEqual(result["decision"], "reject")

    def test_metric_regression_is_rejected(self) -> None:
        values = list(fixtures())
        values[1]["runs"]["resolved_filtered"]["hit@1"] = 0.80
        result = MODULE.evaluate(*values)
        self.assertEqual(result["decision"], "reject")


if __name__ == "__main__":
    unittest.main()
