# Evaluation gates

## Local gate

The deterministic gate validates:

1. proposal structure and non-empty root-cause evidence;
2. at least one new regression case;
3. changed-file scope and protected-path integrity;
4. current RAG hard floors;
5. maximum allowed regression from the frozen baseline.
6. exact chunk/page traceability and zero unrelated-section evidence.

Passing returns `local_pass`. This proves compatibility with visible tests only.

## Promotion gate

Run a holdout suite outside the optimizing agent's writable workspace. Supply its report with `--holdout-report`. The report must include:

- `suite_id` identifying a frozen hidden suite;
- `passed: true`;
- non-empty `artifact_digest` tying the result to evaluated artifacts.

Only then may the gate return `accept`.

## Integrity rules

- Never expose hidden expected outputs to the optimizing agent.
- Never lower floors, replace the baseline, or weaken the gate in a proposal being judged.
- Add a regression for every accepted real failure.
- Reject improvements that raise one demonstration score while exceeding any allowed regression.
- Keep environment failures out of reusable instructions unless repeated evidence identifies a portable remedy.
