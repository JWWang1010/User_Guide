# GaussDB 用户指南 RAG Harness

当前阶段只负责把简单 UI 测试意图转换为可追溯的用户指南证据包，不生成文本用例，也不运行 Playwright。

## 可移植边界

**整个 Git 仓库才是可移植包，`SKILL.md` 只是 Agent 入口。** 不要单独复制 `skills/gaussdb-ui-test/` 或 `.claude/skills/gaussdb-ui-test/`，因为运行和自优化还依赖检索代码、评测集、Schema、门禁及文本用例接口。

`portable-package.json` 是机器可读的包清单；`CLAUDE.md` 负责把 Claude Code 路由到项目 Skill；`.claude/skills/gaussdb-ui-test/SKILL.md` 是 Claude Code 的薄发现入口，规范工作流仍以 `skills/gaussdb-ui-test/SKILL.md` 为唯一来源。

迁移步骤：

1. 克隆整个仓库并固定到一个已验证提交或版本标签。
2. 单独提供清单中的三份用户指南 PDF 到 `用户指南/`。
3. 创建虚拟环境、安装 `requirements.txt`。
4. 执行 `python -m rag_harness all` 重建未跟踪的 SQLite/FAISS 产物。
5. 运行 `python -m unittest discover -s tests -v`，确认仓库级契约完整。

## 架构

1. 按 PDF 目录层级和页内标题边界读取到下一标题，逐页切分并保留 chunk/章节页码，写入 SQLite；不对长章节设置固定页数截断。
2. 使用 SQLite FTS5 + Jieba 提供 BM25 召回。
3. 使用 `BAAI/bge-small-zh-v1.5` 生成归一化向量，写入 FAISS `IndexFlatIP`。
4. 通过 RRF 融合 BM25 和 Dense 结果。
5. 对候选标题/面包屑做轻量 Dense 排序，再使用动作和范围槽位对相邻操作、实例/节点、自动/手动、模板/规则等冲突做可解释消歧。
6. 使用 `BAAI/bge-reranker-base` 校验候选，并按导航、约束、字段、步骤、预期结果等类型组织证据。
7. 缺少必需证据时最多执行一轮补检；只允许目标自身、父子章节或文档明确引用的章节，并且只合并当前缺失的证据类型。仍缺失的内容写入 `unresolved`，不得编造。
8. 同名操作出现在不同导航路径时返回 `ambiguous` 和澄清问题；证据精确引用到 chunk 和实际 PDF 页，只有 `resolved` 可进入文本用例生成。
9. 向量索引记录语料指纹与 ID 文件摘要；PDF/SQLite 变化后旧索引会被拒绝并要求重建。

## 安装与构建

PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe -m rag_harness all
```

`all` 会解析 `用户指南/` 下的三份 PDF、构建 SQLite 和 FAISS 索引，并执行两套评测。生成的索引位于 `data/`，可由源 PDF 重建，因此默认不提交 Git。三份源 PDF 也作为本地输入排除，迁移时需单独提供或改为可配置的文档目录。

当前完整索引包含 1,339 个目录章节和 5,220 个逐页 chunk。公有云指南的超长参数章节 `15.1 数据库实例支持修改的参数` 完整覆盖 PDF 第 373–652 页，不再只保留开头数页。

## 日常检索

仅查看候选章节：

```powershell
.\.venv\Scripts\python.exe -m rag_harness query `
  --product lightweight `
  --query "在TPOPS平台管理中添加一个告警通知内容模板" `
  --method resolved `
  --limit 5
```

为文本用例生成阶段取得证据包：

```powershell
.\.venv\Scripts\python.exe -m rag_harness evidence `
  --product lightweight `
  --query "在TPOPS平台管理中添加一个告警通知内容模板"
```

产品值为 `lightweight`、`public-cloud` 或 `hcs`。已知产品时必须传入产品过滤，避免不同版本的同名章节互相污染。

## Agent 消费契约

Agent 应优先调用 `evidence`，并遵循以下规则：

- `target_section` 是主操作章节，保留章节、面包屑和页码引用。
- `status=ambiguous` 时使用 `alternative_targets` 向用户澄清；不要自行选择入口。
- `evidence` 按 `navigation`、`preconditions`、`constraints`、`fields`、`steps`、`expected_results`、`cleanup` 分类。
- 只把 `support=explicit` 的内容当作指南事实。
- `coverage` 表示证据类型是否存在；`unresolved` 非空时必须显式报告缺口。
- 生成测试步骤、数据和预期结果时必须能回指证据，不得把常识或模型推断伪装为指南要求。
- Reranker 用于候选校验和补检；当前评测不支持把它无条件作为最终 Top1。

## 回归评测

```powershell
.\.venv\Scripts\python.exe -m rag_harness evaluate
.\.venv\Scripts\python.exe -m rag_harness evaluate-evidence
```

- `eval/intents.jsonl`：当前 80 条简单意图，衡量章节召回；支持 `acceptable_targets` 表达多个合法入口，评测代码不再绑定固定条数。
- `eval/evidence_intents.jsonl`：12 条多证据意图，衡量目标章节和证据完整性。
- 汇总结果写入 `results/evaluation.json` 和 `results/evidence_evaluation.json`。

当前开发集基线（固定产品、`resolved_filtered`）为 MRR@20、Top1、Hit@3/5/20 均 100%；其中两个意图明确标注了多个合法入口，运行时会返回 `ambiguous`，不会静默进入文本用例生成。12 条证据评测的目标章节、必需证据覆盖、完整包和 chunk/页可追溯率均为 100%，无关章节证据率为 0%，且不需要第二轮补检。

这些数字来自同一套 80/12 条本地开发回归集，不能代替泛化评测。Skill 门禁会把无独立隐藏集的结果限制为 `local_pass`，只有外部 holdout 通过后才允许正式晋级。

新增或替换用户指南后，必须重新执行 `all` 并比较基线；不要只凭单个演示意图判断效果。

## Skill 与文本用例框架

- `skills/gaussdb-ui-test/`：规范 Agent 工作流；它是仓库可移植包的一部分，不是独立安装包。
- `skill_lab/`：Skill 基线、变更协议、门禁配置和回归资产；不属于运行时提示词。
- `text_case_framework/`：将简单意图、测试因子和 RAG 证据交给已有 Claude Code/外部 API 生成器的薄接口。
- `schemas/`：生成请求和丰富文本用例的 JSON Schema。

本仓库不实现特定厂商的生成提示词或 API 客户端。外部生成器只需实现 `TextCaseProvider.generate(request)`；框架负责阻止缺证据生成，并验证输出中的证据引用。
