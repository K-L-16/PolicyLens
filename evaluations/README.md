# PolicyLens evaluation

## Paired retrieval experiment

Does adding BM25 change the evidence a reader receives once a reranker is already in place?

| Condition | Candidate selection | Final ranking |
| --- | --- | --- |
| `bm25` | English BM25 | BM25 |
| `dense` | Exact cosine similarity | Cosine similarity |
| `rrf` | Dense and BM25 | Equal-weight reciprocal rank fusion |
| `dense_rerank` | Dense | Cohere reranker |
| `rrf_rerank` | Dense and BM25, fused | Same Cohere reranker |

The main comparison pairs the last two rows by question. Check NDCG@5 wins, ties and losses alongside Complete@5, the fraction of cases that retrieve **every** required clause. For example, a comparison must recover both the orthodontics benefit and the other plan's exclusion. MRR alone can give full credit for finding only the first clause.

The [generator](benefits.py) builds 32 fictional schedules with 40 clauses each. Eight plans supply 40 development cases and 24 separate plans supply 120 test cases. Each split covers paraphrases, follow-ups, two-clause questions, policy identifiers and comparisons. Plan IDs and wording differ between splits, while clause templates and topics recur. The test repeats question patterns across plans. Scores describe these fixtures, with no estimate of real user accuracy.

All methods receive the same question with the previous turn prepended when present. They search 40, 80 or 160 eligible passages. English BM25 uses SQLite FTS5 Porter stemming and drops common query words. Each retriever contributes up to 20 candidates. RRF adds 1/(60 + rank) per appearance. Both reranking paths receive 20 candidates in canonical ID order, with only passage text sent. Identical sets share a request. The [runner](ablation.py) records the actual candidate IDs, candidate recall, top ten per method, metrics by question type and provider usage. Inspect the number of different pools before interpreting any reranking delta.

### Offline reproduction

With the project dependencies installed, run `python -m evaluations.ablation`. This reproduces the [lexical report](reports/ablation.md) with no model requests. Both rows use identical scopes and queries. It measures the combined effect of stemming and stop-word filtering. CI checks the five-way wiring with a mock transport. Those mock rankings have no quality interpretation.

### Optional model comparison

In **Actions → Policy evaluation → Run workflow**, select `ablation-dev` for development or `ablation-test` for the frozen comparison. Both use only `RERANKER_API_KEY` with Cohere `embed-english-v3.0` and `RERANKER_MODEL` (default `rerank-v3.5`). Local equivalents use `python -m evaluations.ablation --cohere --split dev` or `--split test`. Keep the test set out of tuning decisions. The same model versions and candidate budget should be used on both splits.

| Split | Embedding batches | Rerank requests before retries |
| --- | ---: | ---: |
| Development | 5 | 40–80 |
| Test | 12 | 120–240 |

Each manual run consumes provider quota and may incur charges. The two paths use separate candidate pools and one reranker. This isolates retrieval on synthetic text. Production Milvus, query rewriting, generation and agent routing are outside this experiment.

## Original regression suite

[Measured retrieval report](reports/retrieval.md) · [Questions](datasets/policies.jsonl) · [Source plans](documents) · [Checks](../tests/test_quality.py)

Run from the repository root with Python 3.14. The benchmark uses only SQLite FTS5 and the standard library. Install requirements-text.txt for the full test suite.

```sh
python -m evaluations.build
python -m evaluations.benchmark
python -m unittest discover -s tests -p test_providers.py -v
python -m unittest discover -s tests -p test_quality.py -v
```

## What the scores mean

Eight fictional English benefit schedules contain 96 numbered clauses. The 85 policy cases use plan and section IDs as evidence labels. Those clauses also supply the answer key. Nine unanswerable questions are excluded from ranking and evaluated separately for abstention in the live generation experiment. The remaining cases include comparisons, follow-ups and multiple evidence requirements. Ten additional cases check greeting detection and five check untrusted document screening. They do not measure LLM routing accuracy or prove injection resistance.

Oak and Willow are held out by document, with shared question templates. A case searches only its selected plans. BM25 uses corpus-wide SQLite FTS5 statistics. Overlap ranks by unique shared terms. Expanded BM25 prepends the previous question and appends fixed synonyms. The raw baselines omit history. This experiment changes both context and vocabulary together. It does not isolate their individual effects.

Metrics are macro averages at rank 3. Recall divides hits by relevant clauses, precision by three, MRR uses the first hit with zero for misses, and NDCG uses binary relevance. CI verifies the checked-in table and requires recall, MRR and NDCG of at least 0.70 for lexical baselines and 0.90 for expansion on each split. These are fixture regression floors. Inspect changed outputs before refreshing the report. The small repeated sample and hand-written synonyms make generalization to new wording uncertain.

## Optional provider runs

Use **Actions → Policy evaluation → Run workflow** on `main`. Pushes, pull requests and the default `offline` option never call model providers. The other options use provider quota and may incur charges. Only synthetic policy data goes to the model APIs. The `synthetic-results` artifact contains `live.json` and expires after seven days.

### Retrieval

| Experiment | Embeddings | Reranking | Repository secrets |
|---|---|---|---|
| `cohere` | Cohere `embed-english-v3.0` | Cohere | `RERANKER_API_KEY` only |
| `providers` | OpenRouter, set the `EMBEDDING_MODEL` variable | Cohere | `EMBEDDING_API_KEY` and `RERANKER_API_KEY` |

For a Cohere trial key choose **cohere**. Keep existing OpenRouter settings unchanged. This job only passes the Cohere key and the optional `RERANKER_MODEL` variable (default `rerank-v3.5`). Its local equivalent is `python -m evaluations.providers --cohere` with the key in your environment. The experiment is independent of Milvus and does not change the application's embedding model or index.

Both retrieval experiments compare BM25, exact cosine similarity, reciprocal rank fusion and reranking the first 12 fused candidates. The Markdown summary and JSON keep the 19 answerable held-out cases (`methods`) separate from 10 paraphrases (`paraphrases.methods`). Review each case's gold IDs and top three results before drawing conclusions. Mean times amortize query embedding across a batch and exclude document indexing, rate-limit waits and retry sleeps.

The Cohere option normally sends two embedding batches (96 clauses and 29 queries) and 29 rerank requests. Rerank attempts start at least 6.5 seconds apart. Transient errors allow two retries with backoff. The report lists request attempts and usage units when returned by the provider. Check your [trial limits](https://docs.cohere.com/docs/rate-limits) before running.

### Answer generation

- **generation** uses DEEPSEEK_API_KEY and CHAT_MODEL (LangChain provider-prefixed identifier). JUDGE_MODEL optionally selects another model with the same credential. Each held-out question receives up to three expanded lexical hits, followed by independent generation and judging calls. Correctness uses gold clauses. Faithfulness measures the proportion of supported atomic claims against retrieved passages. Empty claim sets have no score. Numeric set matching is literal and ignores relationships. Exact quotes from relevant sections still require human review for entailment. This tests a standalone prompt, not the production graph.

No live scores are bundled. Before reporting any, inspect individual failures, check for judge bias and record the model names, date and commit.

## Generalization and agent checks

The 19 answerable document-holdout questions all reuse development wording. A separate [10-question paraphrase probe](datasets/paraphrases.jsonl) changes the wording on Oak and Willow. The same lexical expansion rules achieve 0.70 Recall@3 here. This small diagnostic shares policies and benefit types with the original test. CI snapshots these rows without imposing the template score floor on them.

[Eight agent cases](datasets/agents.jsonl) exercise real graph routing with fixed classifier decisions or explicit selections. [Contract tests](../tests/test_quality.py) also check planner deduplication, tool scope, incomplete comparisons, changed quantities, advisor ambiguity and failed draft writes. They measure control flow, not natural-language classifier accuracy.
