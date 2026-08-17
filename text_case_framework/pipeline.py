from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .provider import TextCaseProvider
from .validation import validate_response


class EvidenceGapError(RuntimeError):
    pass


EvidenceRetriever = Callable[[str, str], dict[str, Any]]


class TextCasePipeline:
    """Provider-neutral bridge from a simple intent and RAG evidence to text cases."""

    def __init__(self, retrieve: EvidenceRetriever, provider: TextCaseProvider):
        self.retrieve = retrieve
        self.provider = provider

    @staticmethod
    def _flatten_evidence(package: dict[str, Any]) -> list[dict[str, Any]]:
        flattened: list[dict[str, Any]] = []
        for evidence_type, items in package.get("evidence", {}).items():
            for index, item in enumerate(items, start=1):
                flattened.append(
                    {
                        "evidence_id": f"{item['section_id']}:{evidence_type}:{index}",
                        "chunk_id": item.get("chunk_id"),
                        "type": evidence_type,
                        "section_id": item["section_id"],
                        "title": item["title"],
                        "breadcrumb": item["breadcrumb"],
                        "page_start": item["page_start"],
                        "page_end": item["page_end"],
                        "text": item["text"],
                        "support": item.get("support", "explicit"),
                    }
                )
        return flattened

    def build_request(
        self,
        intent: str,
        product: str,
        test_factors: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        package = self.retrieve(intent, product)
        if package.get("status", "resolved") != "resolved":
            reason = package.get("clarification_question") or "RAG target is not resolved"
            raise EvidenceGapError(str(reason))
        unresolved = package.get("unresolved", [])
        if unresolved:
            raise EvidenceGapError("; ".join(str(item) for item in unresolved))
        evidence = self._flatten_evidence(package)
        if not evidence:
            raise EvidenceGapError("RAG returned no explicit evidence")
        return {
            "schema_version": "1.0",
            "intent": intent,
            "product": product,
            "test_factors": test_factors or [],
            "target_section": package.get("target_section"),
            "required_evidence": package.get("required_evidence", []),
            "evidence": evidence,
        }

    def generate(
        self,
        intent: str,
        product: str,
        test_factors: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        request = self.build_request(intent, product, test_factors)
        response = self.provider.generate(request)
        allowed = {item["evidence_id"] for item in request["evidence"]}
        validate_response(response, allowed)
        return response
