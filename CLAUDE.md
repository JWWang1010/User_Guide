# Project instructions

Treat this entire Git repository as the portable GaussDB RAG package. The Skill directory alone is not runnable because it depends on `rag_harness/`, `eval/`, `skill_lab/`, `schemas/`, and `text_case_framework/`.

For GaussDB guide retrieval, evidence extraction, or UI-test intent resolution, invoke the `gaussdb-ui-test` project Skill. Continue to case generation only when RAG returns `status=resolved` and `unresolved` is empty.

Preserve exact `chunk_id` and PDF pages with every guide claim. When improving retrieval or the Skill, reproduce the failure, add a regression, run the gate, and require an independent holdout before promotion.

The three guide PDFs are required external inputs and are intentionally not tracked. SQLite and FAISS files are generated artifacts; rebuild them after supplying the PDFs.
