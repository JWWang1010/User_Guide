#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fnmatch
import json
from pathlib import Path
from typing import Any


REQUIRED_PROPOSAL_KEYS = {
    "schema_version",
    "proposal_id",
    "baseline_id",
    "status",
    "trigger",
    "diagnosis",
    "changes",
    "new_regression_cases",
    "reports",
}
FAILURE_TYPES = {
    "retrieval",
    "evidence",
    "generation",
    "execution",
    "environment",
    "skill-instruction",
}


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def _matches(path: str, patterns: list[str]) -> bool:
    normalized = path.replace("\\", "/")
    return any(fnmatch.fnmatchcase(normalized, pattern) for pattern in patterns)


def _validate_proposal(proposal: dict[str, Any], config: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    missing = sorted(REQUIRED_PROPOSAL_KEYS - proposal.keys())
    if missing:
        failures.append(f"proposal missing keys: {', '.join(missing)}")
        return failures
    if proposal["schema_version"] != "1.0":
        failures.append("proposal schema_version must be 1.0")
    if proposal["baseline_id"] != config["baseline_id"]:
        failures.append("proposal baseline_id does not match gate baseline")
    diagnosis = proposal.get("diagnosis", {})
    if diagnosis.get("failure_type") not in FAILURE_TYPES:
        failures.append("diagnosis.failure_type is invalid")
    if len(str(diagnosis.get("root_cause", "")).strip()) < 10:
        failures.append("diagnosis.root_cause is too short")
    if not diagnosis.get("evidence_refs"):
        failures.append("diagnosis.evidence_refs must not be empty")
    if not proposal.get("new_regression_cases"):
        failures.append("at least one new regression case is required")

    changes = proposal.get("changes", [])
    if not changes:
        failures.append("at least one changed file is required")
    for change in changes:
        path = str(change.get("file", ""))
        if _matches(path, config["protected_globs"]):
            failures.append(f"protected path changed: {path}")
        elif not _matches(path, config["allowed_change_globs"]):
            failures.append(f"path outside allowed scope: {path}")
        if not str(change.get("rationale", "")).strip():
            failures.append(f"missing rationale for: {path}")
        if change.get("risk") not in {"low", "medium", "high"}:
            failures.append(f"invalid risk for: {path}")
    return failures


def _current_metrics(
    retrieval_report: dict[str, Any], evidence_report: dict[str, Any], run: str
) -> dict[str, float]:
    retrieval = retrieval_report.get("runs", {}).get(run)
    if not isinstance(retrieval, dict):
        raise ValueError(f"Retrieval report does not contain run: {run}")
    return {
        "retrieval.mrr@20": float(retrieval["mrr@20"]),
        "retrieval.hit@1": float(retrieval["hit@1"]),
        "retrieval.hit@5": float(retrieval["hit@5"]),
        "retrieval.hit@20": float(retrieval["hit@20"]),
        "evidence.target_accuracy": float(evidence_report["target_accuracy"]),
        "evidence.required_evidence_coverage": float(
            evidence_report["required_evidence_coverage"]
        ),
        "evidence.complete_package_rate": float(evidence_report["complete_package_rate"]),
        "evidence.traceable_evidence_rate": float(
            evidence_report.get("traceable_evidence_rate", 0.0)
        ),
        "evidence.unrelated_evidence_rate": float(
            evidence_report.get("unrelated_evidence_rate", 1.0)
        ),
    }


def _baseline_metrics(baseline: dict[str, Any]) -> dict[str, float]:
    return {
        **{f"retrieval.{key}": float(value) for key, value in baseline["retrieval"].items()},
        **{f"evidence.{key}": float(value) for key, value in baseline["evidence"].items()},
    }


def evaluate(
    proposal: dict[str, Any],
    retrieval_report: dict[str, Any],
    evidence_report: dict[str, Any],
    config: dict[str, Any],
    baseline: dict[str, Any],
    holdout_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    failures = _validate_proposal(proposal, config)
    current = _current_metrics(retrieval_report, evidence_report, config["retrieval_run"])
    previous = _baseline_metrics(baseline)

    checks: list[dict[str, Any]] = []
    for name, floor in config["hard_floors"].items():
        passed = current[name] >= float(floor)
        checks.append({"check": f"floor:{name}", "passed": passed, "actual": current[name], "required": floor})
        if not passed:
            failures.append(f"metric below floor: {name}")
    for name, ceiling in config.get("hard_ceilings", {}).items():
        passed = current[name] <= float(ceiling)
        checks.append(
            {"check": f"ceiling:{name}", "passed": passed, "actual": current[name], "required": ceiling}
        )
        if not passed:
            failures.append(f"metric above ceiling: {name}")
    for name, allowed_drop in config["max_regression"].items():
        drop = previous[name] - current[name]
        passed = drop <= float(allowed_drop) + 1e-12
        checks.append(
            {
                "check": f"regression:{name}",
                "passed": passed,
                "actual_drop": round(drop, 6),
                "maximum_drop": allowed_drop,
            }
        )
        if not passed:
            failures.append(f"metric regression exceeded: {name}")

    holdout_ok = False
    if holdout_report is not None:
        holdout_ok = bool(
            holdout_report.get("passed") is True
            and str(holdout_report.get("suite_id", "")).strip()
            and str(holdout_report.get("artifact_digest", "")).strip()
        )
        if not holdout_ok:
            failures.append("independent holdout report is invalid or failed")

    if failures:
        decision = "reject"
    elif config.get("promotion_requires_holdout", True) and not holdout_ok:
        decision = "local_pass"
    else:
        decision = "accept"
    return {
        "schema_version": "1.0",
        "proposal_id": proposal.get("proposal_id"),
        "baseline_id": config["baseline_id"],
        "decision": decision,
        "promotable": decision == "accept",
        "failures": failures,
        "checks": checks,
        "metrics": current,
        "holdout_supplied": holdout_report is not None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate a GaussDB UI-test Skill change")
    parser.add_argument("--proposal", type=Path, required=True)
    parser.add_argument("--retrieval-report", type=Path, required=True)
    parser.add_argument("--evidence-report", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("skill_lab/gates.json"))
    parser.add_argument(
        "--baseline", type=Path, default=Path("skill_lab/baselines/rag-baseline.json")
    )
    parser.add_argument("--holdout-report", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    result = evaluate(
        load_json(args.proposal),
        load_json(args.retrieval_report),
        load_json(args.evidence_report),
        load_json(args.config),
        load_json(args.baseline),
        load_json(args.holdout_report) if args.holdout_report else None,
    )
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 1 if result["decision"] == "reject" else 0


if __name__ == "__main__":
    raise SystemExit(main())
