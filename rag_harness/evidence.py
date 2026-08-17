from __future__ import annotations

import re
from dataclasses import dataclass

from .retrieval import HybridRetriever


EVIDENCE_TYPES = (
    "navigation",
    "preconditions",
    "constraints",
    "fields",
    "steps",
    "expected_results",
    "cleanup",
)

SUPPLEMENT_QUERIES = {
    "navigation": "操作入口 登录 单击 导航",
    "preconditions": "前提条件 操作前提",
    "constraints": "约束限制 注意事项 参数范围 只能 不支持",
    "fields": "参数说明 字段 表格 取值",
    "steps": "操作步骤 步骤",
    "expected_results": "成功 完成 显示 结果",
    "cleanup": "删除 清理 恢复环境",
}


@dataclass(frozen=True)
class EvidenceItem:
    evidence_type: str
    chunk_id: str
    section_id: str
    title: str
    breadcrumb: str
    page_start: int
    page_end: int
    text: str
    support: str = "explicit"

    def as_dict(self) -> dict:
        return {
            "type": self.evidence_type,
            "chunk_id": self.chunk_id,
            "section_id": self.section_id,
            "title": self.title,
            "breadcrumb": self.breadcrumb,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "text": self.text,
            "support": self.support,
        }


def required_evidence_types(intent: str) -> list[str]:
    required = ["navigation", "steps", "expected_results"]
    if re.search(r"创建|添加|新增|修改|配置|设置|上传|安装|恢复", intent):
        required.extend(["constraints", "fields"])
    return list(dict.fromkeys(required))


def _matching_lines(text: str, evidence_type: str) -> list[str]:
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]
    if evidence_type == "fields":
        table_lines: list[str] = []
        table_starts = [index for index, line in enumerate(lines) if re.match(r"^表\s*\d", line)]
        for start in table_starts:
            end = min(len(lines), start + 45)
            for index in range(start + 1, end):
                if re.match(r"^步骤\s*\d+|^步骤\d+|^\d+(?:\.\d+)+\s", lines[index]):
                    end = index
                    break
            table_lines.extend(lines[start:end])
        if table_lines:
            return list(dict.fromkeys(table_lines))
    patterns = {
        "navigation": r"登录|单击|选择.+>|导航栏|左侧目录",
        "preconditions": r"前提条件|操作前提|使用前提|已完成|已配置|正常运行",
        "constraints": r"约束限制|限制条件|注意事项|使用须知|只能|不支持|不能|需满足|长度|字符组成|区分大小写|可以包含|可为以下|当前支持|仅支持|仅显示|不超过|格式|可应用到|生效",
        "fields": r"^表\s*\d|参数名称|参数说明|参数解释|字段|Key\s*描述|类型 可为|语言 当前支持|模板定义|填写.+(?:和|、)|步骤\s*\d+.+(?:导入|上传).+(?:证书|文件)|(?:选择|输入|填写|命名|添加).{0,50}(?:名称|描述|版本|类型|方式|地址|掩码|模板|实例)|(?:名称|描述).{0,30}(?:长度|字符|不能超过)|备份方式",
        "steps": r"操作步骤|^步骤\s*\d+|^步骤\d+|----结束",
        "expected_results": r"验证成功|创建完成|完成.+创建|配置成功|修改成功|删除成功|复制成功|新增成功|导入成功|上传成功|显示.+成功|成功.+显示|状态显示.+完成|创建的.+显示|即可完成|可查看到|状态.*正常|重启后生效|单击.+确定.+(?:创建|提交|完成|新增|上传|导入|应用|生效)|提交.+任务",
        "cleanup": r"清理|恢复环境|删除测试|删除.*模板|删除.*规则",
    }
    pattern = re.compile(patterns[evidence_type], re.I)
    matches = [line for line in lines if pattern.search(line)]
    if evidence_type == "fields":
        matches = [
            line
            for line in matches
            if not re.match(r"^[A-Z]?\d+(?:\.\d+)+\s+", line)
            and line not in {"Key 描述", "参数名称 参数说明"}
        ]
    if evidence_type == "steps":
        step_indexes = [i for i, line in enumerate(lines) if re.match(r"^步骤\s*\d+|^步骤\d+", line)]
        for index in step_indexes:
            matches.extend(lines[index : min(len(lines), index + 2)])
    return list(dict.fromkeys(matches))


class EvidenceRetriever:
    def __init__(self, retriever: HybridRetriever):
        self.retriever = retriever

    def _collect(self, section: dict) -> dict[str, list[EvidenceItem]]:
        output = {evidence_type: [] for evidence_type in EVIDENCE_TYPES}
        for chunk in self.retriever.section_chunks(section["section_id"]):
            for evidence_type in EVIDENCE_TYPES:
                matches = _matching_lines(chunk["content"], evidence_type)
                if not matches:
                    continue
                output[evidence_type].append(
                    EvidenceItem(
                        evidence_type=evidence_type,
                        chunk_id=chunk["chunk_id"],
                        section_id=section["section_id"],
                        title=section["title"],
                        breadcrumb=section["breadcrumb"],
                        page_start=chunk["page_start"],
                        page_end=chunk["page_end"],
                        text="\n".join(matches)[:3000],
                    )
                )
        return output

    @staticmethod
    def _merge_type(
        target: dict[str, list[EvidenceItem]],
        source: dict[str, list[EvidenceItem]],
        evidence_type: str,
    ) -> None:
        known = {(item.section_id, item.text) for item in target[evidence_type]}
        for item in source[evidence_type]:
            if (item.section_id, item.text) not in known:
                target[evidence_type].append(item)

    @staticmethod
    def _is_related(target: dict, candidate: dict, target_text: str) -> bool:
        if candidate["section_id"] == target["section_id"]:
            return True
        target_path = target["breadcrumb"]
        candidate_path = candidate["breadcrumb"]
        if candidate_path.startswith(target_path + " > ") or target_path.startswith(
            candidate_path + " > "
        ):
            return True
        candidate_title = re.sub(r"^[A-Z]?\d+(?:\.\d+)*\s*", "", candidate["title"]).strip()
        if not candidate_title:
            return False
        return bool(
            re.search(
                rf"参见[^\n]{{0,60}}{re.escape(candidate_title)}",
                target_text,
                re.I,
            )
        )

    def retrieve(
        self,
        intent: str,
        product: str,
        max_rounds: int = 2,
    ) -> dict:
        result_sets = self.retriever.search_all(intent, product, limit=20)
        hybrid = result_sets["hybrid"]
        if not hybrid:
            return {
                "intent": intent,
                "product": product,
                "status": "insufficient",
                "confidence": "low",
                "target_section": None,
                "alternative_targets": [],
                "clarification_question": None,
                "retrieval_rounds": 1,
                "required_evidence": required_evidence_types(intent),
                "evidence": {name: [] for name in EVIDENCE_TYPES},
                "coverage": {name: False for name in EVIDENCE_TYPES},
                "unresolved": ["未检索到候选章节"],
            }
        reranked_candidates = self.retriever.rerank(intent, hybrid, limit=8)
        resolved_candidates = self.retriever.resolve(intent, hybrid, limit=20)
        decision = self.retriever.decision(resolved_candidates, intent)
        target = decision["target"]
        if target is None:
            return {
                "intent": intent,
                "product": product,
                "status": decision["status"],
                "confidence": decision["confidence"],
                "target_section": None,
                "alternative_targets": [],
                "clarification_question": decision["clarification_question"],
                "retrieval_rounds": 1,
                "required_evidence": required_evidence_types(intent),
                "evidence": {name: [] for name in EVIDENCE_TYPES},
                "coverage": {name: False for name in EVIDENCE_TYPES},
                "unresolved": ["未检索到可支持的操作章节"],
            }
        evidence = self._collect(target)
        target_text = self.retriever.section_text(target["section_id"], max_chars=None)
        required = required_evidence_types(intent)
        missing = [name for name in required if not evidence[name]]
        rounds = 1
        if missing and max_rounds > 1:
            rounds = 2
            for evidence_type in missing:
                supplement_query = f"{target['title']} {SUPPLEMENT_QUERIES[evidence_type]}"
                supplements = self.retriever.search(supplement_query, product, "rerank", limit=3)
                for supplement in supplements:
                    if not self._is_related(target, supplement, target_text):
                        continue
                    self._merge_type(evidence, self._collect(supplement), evidence_type)
                    if evidence[evidence_type]:
                        break
        coverage = {name: bool(evidence[name]) for name in EVIDENCE_TYPES}
        unresolved = [f"缺少{evidence_type}证据" for evidence_type in required if not coverage[evidence_type]]
        if decision["status"] == "ambiguous":
            unresolved.insert(0, decision["clarification_question"])
        return {
            "intent": intent,
            "product": product,
            "status": decision["status"],
            "confidence": decision["confidence"],
            "target_section": {
                "section_id": target["section_id"],
                "title": target["title"],
                "breadcrumb": target["breadcrumb"],
                "page_start": target["page_start"],
                "page_end": target["page_end"],
                "hybrid_score": target["score"],
            },
            "alternative_targets": [
                {
                    "section_id": item["section_id"],
                    "title": item["title"],
                    "breadcrumb": item["breadcrumb"],
                    "page_start": item["page_start"],
                    "page_end": item["page_end"],
                }
                for item in decision["alternatives"]
            ],
            "clarification_question": decision["clarification_question"],
            "reranked_candidates": [
                {
                    "section_id": item["section_id"],
                    "title": item["title"],
                    "score": item["score"],
                }
                for item in reranked_candidates[:5]
            ],
            "retrieval_rounds": rounds,
            "required_evidence": required,
            "evidence": {
                evidence_type: [item.as_dict() for item in items]
                for evidence_type, items in evidence.items()
            },
            "coverage": coverage,
            "unresolved": unresolved,
        }
