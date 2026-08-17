from __future__ import annotations

from typing import Any


class ContractError(ValueError):
    pass


def validate_response(response: dict[str, Any], allowed_evidence_ids: set[str]) -> None:
    if response.get("schema_version") != "1.0":
        raise ContractError("response schema_version must be 1.0")
    cases = response.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ContractError("response must contain at least one case")
    required_case_fields = {
        "case_id",
        "title",
        "objective",
        "preconditions",
        "test_data",
        "steps",
        "overall_expected",
        "cleanup",
        "evidence_refs",
    }
    for case_index, case in enumerate(cases):
        missing = required_case_fields - set(case)
        if missing:
            raise ContractError(f"case {case_index} missing fields: {sorted(missing)}")
        steps = case["steps"]
        if not isinstance(steps, list) or not steps:
            raise ContractError(f"case {case_index} must contain steps")
        references = list(case["evidence_refs"])
        for step_index, step in enumerate(steps):
            for field in ("index", "action", "expected", "evidence_refs"):
                if field not in step:
                    raise ContractError(f"case {case_index} step {step_index} missing {field}")
            references.extend(step["evidence_refs"])
        unknown = sorted(set(references) - allowed_evidence_ids)
        if unknown:
            raise ContractError(f"case {case_index} contains unknown evidence refs: {unknown}")
