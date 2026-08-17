# Text-case framework contract

Use `text_case_framework.TextCasePipeline` as a thin boundary around an existing Claude Code or external-API generator.

## Request

The pipeline accepts:

- one simple `intent`;
- one explicit `product`;
- zero or more caller-owned `test_factors`;
- the RAG evidence package.

It flattens explicit RAG items into stable `evidence_id` values, preserves `chunk_id` and exact source pages, and passes a JSON-compatible request to the injected provider.

## Response

Return one or more rich textual cases. Each case contains a title, objective, preconditions, test data, ordered steps, overall expected result, optional cleanup, and case-level evidence references. Each step contains an action, expected result, and evidence references.

The validator requires every reference to exist in the request evidence. It does not judge prose quality or choose test factors; those responsibilities remain in the existing Claude Code implementation.

## Stop conditions

- Raise an evidence gap before generation when RAG status is ambiguous/insufficient or `unresolved` is non-empty.
- Reject an empty case list.
- Reject unknown evidence references.
- Do not call Playwright from this framework.

See `schemas/test-intent.schema.json` and `schemas/rich-text-case.schema.json` for the portable wire format.
