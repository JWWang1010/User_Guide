---
name: gaussdb-ui-test
description: Retrieve traceable GaussDB user-guide evidence for UI testing and improve this skill through controlled, regression-gated changes. Use when an agent must resolve a simple GaussDB UI test intent, inspect RAG evidence gaps, diagnose a failed skill run, propose changes to this skill, or evaluate whether a skill revision is safe to promote. Do not use it to generate or execute Playwright cases until those phases are explicitly enabled.
---

# GaussDB UI Test

Ground every decision in the local RAG evidence package. Keep retrieval, skill optimization, and future test generation as separate stages.

## Portable boundary

Treat the entire Git repository as the portable unit. This Skill is the canonical workflow, but it is not standalone: it requires `rag_harness/`, `eval/`, `skill_lab/`, `schemas/`, `text_case_framework/`, and `requirements.txt`. Read `portable-package.json` when installing or handing the project to another agent.

Supply the three user-guide PDFs separately under `用户指南/`. Rebuild ignored SQLite and FAISS artifacts after cloning. Never present a copied `skills/gaussdb-ui-test/` directory as a complete installation.

## Resolve an intent

Run from the repository root:

```powershell
$env:PYTHONUTF8='1'
.\.venv\Scripts\python.exe -m rag_harness evidence --product <product> --query "<intent>"
```

Use `lightweight`, `public-cloud`, or `hcs` for `<product>`. Read [references/rag-contract.md](references/rag-contract.md) before consuming the JSON. Continue only when `status=resolved` and `unresolved` is empty; ask the returned clarification question when `status=ambiguous`.

When integrating an existing Claude Code generator, read [references/text-case-contract.md](references/text-case-contract.md) and use `text_case_framework.TextCasePipeline` as the provider-neutral boundary. Do not add a vendor-specific prompt, external API client, or Playwright generation in this repository.

## Improve this skill

Treat a failure as data, not permission to rewrite instructions immediately.

1. Preserve the raw intent, evidence package, generated artifact if any, execution log, and observed failure.
2. Classify the root cause as `retrieval`, `evidence`, `generation`, `execution`, `environment`, or `skill-instruction`.
3. Read [references/change-protocol.md](references/change-protocol.md).
4. Create a proposal from `skill_lab/templates/change-proposal.json`; add at least one regression case reproducing the failure.
5. Change only the diagnosed layer. Never edit baselines, existing gold labels, gate configuration, or gate code as part of the same proposal.
6. Rebuild affected artifacts and run the relevant evaluations.
7. Run the local gate:

```powershell
.\.venv\Scripts\python.exe skills\gaussdb-ui-test\scripts\evaluate_change.py `
  --proposal skill_lab\proposals\<proposal>.json `
  --retrieval-report results\evaluation.json `
  --evidence-report results\evidence_evaluation.json
```

8. Accept `local_pass` only as permission to request independent holdout evaluation. Promote only when the gate returns `accept` with an external holdout report.
9. Reject or revise the proposal when any check fails. Do not lower a gate to make a patch pass.

Read [references/evaluation-gates.md](references/evaluation-gates.md) before changing this skill or its references/scripts.

## Learning policy

- Store one-off selectors, timing values, and environment incidents with the run artifact, not in this skill.
- Add a reusable rule only when evidence shows a recurring failure class and a regression case protects it.
- Prefer a narrow deterministic script change over adding lengthy prose.
- Keep claims traceable to a guide page, run artifact, or metric report.
- Preserve Git rollback: use a focused commit only after independent promotion succeeds.
