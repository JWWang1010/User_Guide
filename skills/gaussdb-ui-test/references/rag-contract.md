# RAG contract

Invoke `python -m rag_harness evidence --product <product> --query <intent>` from the repository root.

## Input

- `intent`: one simple user goal, expressed without invented UI steps.
- `product`: `lightweight`, `public-cloud`, or `hcs`. Require it whenever known.

## Output

- `status`: `resolved`, `ambiguous`, or `insufficient`; only `resolved` may feed case generation.
- `confidence`: coarse `high` or `low` decision confidence, not a calibrated probability.
- `target_section`: primary guide section with title, breadcrumb, page range, and score.
- `alternative_targets` and `clarification_question`: populated for same-title operations under different navigation paths.
- `reranked_candidates`: alternatives for diagnosis, not an unconditional replacement for the resolved target.
- `required_evidence`: evidence types required by the current intent.
- `evidence`: explicit excerpts grouped as `navigation`, `preconditions`, `constraints`, `fields`, `steps`, `expected_results`, and `cleanup`; every item carries its source `chunk_id` and exact PDF page.
- `coverage`: whether each evidence type was found.
- `unresolved`: required evidence not found after bounded supplementary retrieval.
- `retrieval_rounds`: one or two; never permit an open-ended retrieval loop.

## Consumption rules

1. Treat only `support=explicit` items as guide facts.
2. Preserve `section_id`, breadcrumb, and pages with downstream claims.
3. Do not turn a missing evidence type into a guessed requirement.
4. When `status` is not `resolved` or `unresolved` is non-empty, return a clarification/gap instead of silently continuing.
5. Diagnose wrong target selection separately from incomplete evidence extraction.
6. Keep product filtering enabled; cross-product retrieval is a diagnostic mode only.
