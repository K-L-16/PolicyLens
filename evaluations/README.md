# PolicyLens evaluation

[Measured retrieval report](reports/retrieval.md) · [Questions](datasets/policies.jsonl) · [Source plans](documents) · [Checks](../tests/test_quality.py)

Run from the repository root with Python 3.14. The benchmark uses only SQLite FTS5 and the standard library. Install requirements-text.txt for the full test suite.

```sh
python -m evaluations.build
python -m evaluations.benchmark
python -m unittest discover -s tests -p test_quality.py -v
```

## What the scores mean

Eight fictional English benefit schedules contain 96 numbered clauses. The 85 policy cases use plan and section IDs as evidence labels. Those clauses also supply the answer key. Nine unanswerable questions are excluded from ranking and evaluated separately for abstention in the live generation experiment. The remaining cases include comparisons, follow-ups and multiple evidence requirements. Ten additional cases check greeting detection and five check untrusted document screening. They do not measure LLM routing accuracy or prove injection resistance.

Oak and Willow are held out by document, with shared question templates. A case searches only its selected plans. BM25 uses corpus-wide SQLite FTS5 statistics. Overlap ranks by unique shared terms. Expanded BM25 prepends the previous question and appends fixed synonyms. The raw baselines omit history. This experiment changes both context and vocabulary together. It does not isolate their individual effects.

Metrics are macro averages at rank 3. Recall divides hits by relevant clauses, precision by three, MRR uses the first hit with zero for misses, and NDCG uses binary relevance. CI verifies the checked-in table and requires recall, MRR and NDCG of at least 0.70 for lexical baselines and 0.90 for expansion on each split. These are fixture regression floors. Inspect changed outputs before refreshing the report. The small repeated sample and hand-written synonyms make generalization to new wording uncertain.

## Optional metered runs

Use GitHub Actions → Policy evaluation → Run workflow on main. The default is offline. Set credentials as repository secrets and model names as variables. No customer records are needed. The live job writes a JSON artifact retained for seven days.

- **generation** uses DEEPSEEK_API_KEY and CHAT_MODEL (LangChain provider-prefixed identifier). JUDGE_MODEL optionally selects another model with the same credential. Each held-out question receives up to three expanded lexical hits, followed by independent generation and judging calls. Correctness uses gold clauses. Faithfulness measures the proportion of supported atomic claims against retrieved passages. Empty claim sets have no score. Numeric set matching is literal and ignores relationships. Exact quotes from relevant sections still require human review for entailment. This tests a standalone prompt, not the production graph.
- **providers** uses EMBEDDING_API_KEY for OpenRouter and RERANKER_API_KEY for Cohere, plus EMBEDDING_MODEL and RERANKER_MODEL. Compare exact cosine, lexical search, reciprocal rank fusion and reranking the first twelve fused candidates. Mean query times exclude index construction. This isolates providers without a Milvus deployment.

No live scores are bundled. Before reporting any, inspect individual failures, check for judge bias and record the model names, date and commit.

## Generalization and agent checks

The 19 answerable document-holdout questions all reuse development wording. A separate [10-question paraphrase probe](datasets/paraphrases.jsonl) changes the wording on Oak and Willow. The same lexical expansion rules achieve 0.70 Recall@3 here. This small diagnostic shares policies and benefit types with the original test. CI snapshots these rows without imposing the template score floor on them.

[Eight agent cases](datasets/agents.jsonl) exercise real graph routing with fixed classifier decisions or explicit selections. [Contract tests](../tests/test_quality.py) also check planner deduplication, tool scope, incomplete comparisons, changed quantities, advisor ambiguity and failed draft writes. They measure control flow, not natural-language classifier accuracy.
