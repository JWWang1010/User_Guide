from __future__ import annotations

import unittest

from rag_harness.evidence import EvidenceRetriever
from rag_harness.retrieval import HybridRetriever, structured_slot_adjustment


class RetrievalRuleTests(unittest.TestCase):
    def test_same_title_in_different_paths_is_ambiguous(self) -> None:
        candidates = [
            {
                "section_id": "platform-alarm",
                "title": "23.9.1 指标告警配置",
                "breadcrumb": "平台管理 > 指标告警配置",
            },
            {
                "section_id": "instance-alarm",
                "title": "13.1.1 指标告警配置",
                "breadcrumb": "告警管理 > 指标告警配置",
            },
        ]
        decision = HybridRetriever.decision(candidates, "配置指标告警")
        self.assertEqual(decision["status"], "ambiguous")
        self.assertEqual(decision["alternatives"][0]["section_id"], "instance-alarm")

    def test_explicit_scope_resolves_same_title(self) -> None:
        candidates = [
            {
                "section_id": "platform-alarm",
                "title": "23.9.1 指标告警配置",
                "breadcrumb": "平台管理 > 指标告警配置",
            },
            {
                "section_id": "instance-alarm",
                "title": "13.1.1 指标告警配置",
                "breadcrumb": "告警管理 > 实例 > 指标告警配置",
            },
        ]
        decision = HybridRetriever.decision(candidates, "配置平台的指标告警")
        self.assertEqual(decision["status"], "resolved")
        self.assertEqual(decision["target"]["section_id"], "platform-alarm")

    def test_distinct_neighbor_action_is_resolved(self) -> None:
        candidates = [
            {
                "section_id": "create",
                "title": "23.8.1 添加告警模板",
                "breadcrumb": "告警模板管理 > 添加告警模板",
            },
            {
                "section_id": "edit",
                "title": "23.8.3 编辑告警模板",
                "breadcrumb": "告警模板管理 > 编辑告警模板",
            },
        ]
        self.assertEqual(HybridRetriever.decision(candidates)["status"], "resolved")

    def test_instance_intent_penalizes_node_target(self) -> None:
        query = "停止正在运行的实例"
        instance = {"title": "停止实例", "breadcrumb": "实例管理 > 停止实例"}
        node = {"title": "停止节点", "breadcrumb": "实例管理 > 停止节点"}
        self.assertGreater(
            structured_slot_adjustment(query, instance),
            structured_slot_adjustment(query, node),
        )

    def test_platform_user_intent_penalizes_monitoring_account(self) -> None:
        query = "创建一个TPOPS平台用户"
        platform_user = {
            "title": "创建用户",
            "breadcrumb": "平台管理 > 平台用户管理 > 创建用户",
        }
        monitoring_user = {
            "title": "创建用于监控接口对接的认证用户",
            "breadcrumb": "监控巡检 > 监控对接 > 认证用户",
        }
        self.assertGreater(
            structured_slot_adjustment(query, platform_user),
            structured_slot_adjustment(query, monitoring_user),
        )


class EvidenceRelationTests(unittest.TestCase):
    def test_unrelated_sibling_is_rejected(self) -> None:
        target = {
            "section_id": "backup-create",
            "title": "创建实例级手动备份",
            "breadcrumb": "数据备份 > 创建手动备份 > 创建实例级手动备份",
        }
        sibling = {
            "section_id": "backup-policy",
            "title": "修改实例级备份策略",
            "breadcrumb": "数据备份 > 备份策略 > 修改实例级备份策略",
        }
        self.assertFalse(EvidenceRetriever._is_related(target, sibling, "创建手动备份。"))

    def test_explicit_reference_is_accepted(self) -> None:
        target = {
            "section_id": "apply-template",
            "title": "应用参数模板",
            "breadcrumb": "参数管理 > 应用参数模板",
        }
        referenced = {
            "section_id": "restart-instance",
            "title": "重启实例",
            "breadcrumb": "实例管理 > 重启实例",
        }
        self.assertTrue(
            EvidenceRetriever._is_related(
                target,
                referenced,
                "部分参数需要重启才能生效，具体操作请参见重启实例。",
            )
        )


if __name__ == "__main__":
    unittest.main()
