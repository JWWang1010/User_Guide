---
name: gaussdb-ui-test
description: Resolve GaussDB UI-test intents into traceable guide evidence and improve the repository's RAG Skill through regression-gated changes. Use for GaussDB guide retrieval, evidence gaps, ambiguous UI paths, or Skill optimization.
---

# GaussDB UI Test entrypoint

Treat the repository root, not this directory, as the portable package.

Before acting, read `skills/gaussdb-ui-test/SKILL.md` as the canonical workflow. Load only the referenced contract needed for the task. Run its commands from the repository root.

Do not copy or distribute `.claude/skills/gaussdb-ui-test/` by itself. It depends on the canonical Skill, RAG implementation, schemas, evaluation assets, gates, and text-case boundary listed in `portable-package.json`.
