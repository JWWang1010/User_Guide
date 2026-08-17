# Change protocol

Use `skill_lab/schemas/change-proposal.schema.json` as the machine-readable contract and `skill_lab/templates/change-proposal.json` as the starting document.

## Required evidence

Record raw artifact paths rather than conclusions alone:

- original intent and product;
- RAG evidence JSON;
- observed output or failure log;
- root-cause explanation;
- exact files proposed for change;
- a new regression case reproducing the failure;
- before and after report paths.

## Scope rules

- Change `skills/gaussdb-ui-test/**` for instruction or deterministic helper improvements.
- Add new cases under `skill_lab/regressions/**`.
- Do not edit `eval/**`, `skill_lab/baselines/**`, `skill_lab/gates.json`, or the gate script in the same proposal.
- Change `rag_harness/**` only in a separately reviewed RAG proposal; this Skill gate intentionally rejects it.
- Do not combine unrelated failure classes in one proposal.

## Decision states

- `draft`: diagnosis or patch is incomplete.
- `local_pass`: visible regressions pass; do not promote.
- `accept`: visible regressions and independent hidden holdout pass.
- `reject`: at least one integrity, scope, metric, or holdout check fails.

Never let the optimizing agent write its own final `accept` decision. The gate produces the decision from reports.
