from __future__ import annotations

import unittest

from text_case_framework import ContractError, EvidenceGapError, TextCasePipeline


def evidence_package(unresolved: list[str] | None = None) -> dict:
    return {
        "target_section": {"title": "23.8.1 添加告警模板"},
        "required_evidence": ["steps", "expected_results"],
        "unresolved": unresolved or [],
        "evidence": {
            "steps": [
                {
                    "chunk_id": "chunk-1",
                    "section_id": "section-1",
                    "title": "23.8.1 添加告警模板",
                    "breadcrumb": "平台管理 > 告警模板管理 > 添加模板",
                    "page_start": 991,
                    "page_end": 994,
                    "text": "单击添加，填写模板信息。",
                    "support": "explicit",
                }
            ]
        },
    }


class EchoProvider:
    def generate(self, request: dict) -> dict:
        evidence_id = request["evidence"][0]["evidence_id"]
        return {
            "schema_version": "1.0",
            "cases": [
                {
                    "case_id": "TC001",
                    "title": "添加告警模板",
                    "objective": "验证模板可以添加",
                    "preconditions": ["已登录"],
                    "test_data": {"name": "template-a"},
                    "steps": [
                        {
                            "index": 1,
                            "action": "填写并提交模板",
                            "expected": "模板创建成功",
                            "evidence_refs": [evidence_id],
                        }
                    ],
                    "overall_expected": "模板创建成功",
                    "cleanup": [],
                    "evidence_refs": [evidence_id],
                }
            ],
        }


class BadProvider(EchoProvider):
    def generate(self, request: dict) -> dict:
        response = super().generate(request)
        response["cases"][0]["evidence_refs"] = ["unknown"]
        return response


class TextCasePipelineTests(unittest.TestCase):
    def test_builds_and_validates_provider_response(self) -> None:
        pipeline = TextCasePipeline(lambda intent, product: evidence_package(), EchoProvider())
        response = pipeline.generate(
            "添加告警模板",
            "lightweight",
            [{"name": "模板格式", "value": "文本"}],
        )
        self.assertEqual(response["cases"][0]["case_id"], "TC001")

    def test_stops_on_unresolved_evidence(self) -> None:
        pipeline = TextCasePipeline(
            lambda intent, product: evidence_package(["缺少expected_results证据"]), EchoProvider()
        )
        with self.assertRaises(EvidenceGapError):
            pipeline.generate("添加告警模板", "lightweight")

    def test_stops_on_ambiguous_target(self) -> None:
        package = evidence_package()
        package.update(
            {
                "status": "ambiguous",
                "clarification_question": "请指定平台级还是实例级。",
            }
        )
        pipeline = TextCasePipeline(lambda intent, product: package, EchoProvider())
        with self.assertRaisesRegex(EvidenceGapError, "平台级还是实例级"):
            pipeline.generate("配置指标告警", "lightweight")

    def test_rejects_unknown_evidence_reference(self) -> None:
        pipeline = TextCasePipeline(lambda intent, product: evidence_package(), BadProvider())
        with self.assertRaises(ContractError):
            pipeline.generate("添加告警模板", "lightweight")


if __name__ == "__main__":
    unittest.main()
