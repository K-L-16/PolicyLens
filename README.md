# PolicyLens

**Compare insurance policies, inspect the supporting clauses, and review a claim draft before saving it.**

[![Checks](https://github.com/K-L-16/PolicyLens/actions/workflows/ci.yml/badge.svg)](https://github.com/K-L-16/PolicyLens/actions/workflows/ci.yml)
[![Evaluation](https://github.com/K-L-16/PolicyLens/actions/workflows/evaluation.yml/badge.svg)](https://github.com/K-L-16/PolicyLens/actions/workflows/evaluation.yml)

[Example](#a-policy-comparison) · [Architecture](#how-a-question-moves-through-the-system) · [Evaluation](#what-the-benchmark-measures) · [Development guide](docs/development.md)

PolicyLens is an applied AI project built around Canadian insurance documents. A FastAPI backend combines hybrid search, bounded LangGraph workflows and human review. The engineering question is simple. **Can a reader trace a comparison back to both policies, even when one policy is missing evidence?**

## A policy comparison

> Which plan covers orthodontics, and what does each policy actually say?

Illustrative reading of two fictional fixtures, with links to the source clauses.

| Plan | Finding | Source |
| --- | --- | --- |
| Oak | Orthodontics is excluded. | [Oak §8](evaluations/documents/Oak.md#L10) |
| Willow | Orthodontics is covered at 35%. | [Willow §8](evaluations/documents/Willow.md#L10) |

If a comparison cites only Oak, the system withholds the ranking and flags incomplete evidence. If a generated summary changes 35% to 50%, the numeric check rejects that finding. These checks cannot prove that every statement follows from its source.

## How a question moves through the system

```mermaid
flowchart TD
    API["FastAPI · identity and document scope"] --> R["Intent router"]
    R -->|Definition or one named product| A["Insurance advisor"]
    R -->|Selected PDFs or complex task| S["Supervisor"]
    A -->|Named policy| K["Versioned retrieval"]
    S -->|Selected documents| K
    K -->|Advisor| X["Page references"]
    K -->|Shared evidence| W["Specialists selected by the plan"]
    S -->|No documents| W
    W --> C["Comparison"]
    W --> D["Claim preparation"]
    W --> P["Product recommendation"]
    C --> F["Merge reports and recheck versions"]
    D --> F
    P --> F
    F -->|Requested draft with sources| H["Pause for approval"]
    H -->|Approve| DB[("PostgreSQL draft")]
    H -->|Discard| E["End"]
    F -->|Answer only| E
```

The diagram focuses on policy analysis. A simple clause lookup can skip specialist execution. General definitions need no retrieval. When a product name is ambiguous, the advisor asks for an explicit PDF selection.

| Engineering decision | Where to inspect it |
| --- | --- |
| One retrieval path for public products and private uploads. Check access before search, scope Milvus queries to a versioned build, fuse dense and BM25 results, rerank and validate quotations. | [Document search](app/modules/documents/search.py) · [Ingestion](app/modules/documents/service.py) |
| Share one evidence set across parallel workers. A typed plan bounds the fan-out and a reducer merges reports by task. | [Supervisor](app/agents/supervisor.py) · [State](app/agents/schemas.py) |
| Check explicit amounts, percentages and durations against cited passages. Require every selected policy to be represented in comparisons. | [Evidence checks](app/agents/evidence.py) |
| Pause a draft with a LangGraph checkpoint. Serialize chat, approval and deletion per thread with Redis. Verify ownership and document versions before persisting a unique action ID. | [Approval](app/agents/approval.py) · [Recovery tests](tests/test_workflow.py) |
| Bound retries for read operations and export optional metadata-only LangSmith traces. | [Retry policy](app/infra/retry.py) · [Tracing](app/infra/telemetry.py) |

## What the benchmark measures

Reproduce the offline retrieval table from the repository root with Python 3.14 and SQLite FTS5. No API key or running service is required.

```bash
python -m evaluations.benchmark
```

**Recall@3** on eight synthetic plans with 96 clauses. The table shows only the two diagnostic splits.

| Retrieval strategy | 19 questions on held-out plans | 10 newly worded questions |
| --- | ---: | ---: |
| Shared keyword count | 73.68% | 80.00% |
| SQLite BM25 | 73.68% | 70.00% |
| BM25 with fixed expansions and previous question | 100.00% | 70.00% |

All 19 questions reuse development wording. The expansion rules helped on those templates and gave no gain on the smaller paraphrase probe. The two sets differ in difficulty.

**Does BM25 still add value after reranking?** A [five-way retrieval experiment](evaluations/README.md#paired-retrieval-experiment) compares dense and hybrid candidates with the same reranker and a fixed budget of 20 passages. In its separate [offline lexical check](evaluations/reports/ablation.md), English stemming and query stop-word filtering increased the number of cases with all required evidence in the first five results from **87 to 111 out of 120**. The cases use synthetic plan templates. This measures the BM25 change alone. The five-way comparison requires a separate model run.

[Original results](evaluations/reports/retrieval.md) · [Methodology](evaluations/README.md) · [Agent scenarios](evaluations/datasets/agents.jsonl) · [Quality tests](tests/test_quality.py)

GitHub Actions checks the benchmark snapshot, workflow contracts, PostgreSQL and Redis integration and the React client build. Agent tests supply fixed classifier decisions to exercise routing and tool permissions. Optional metered experiments run separately.

## Scope and limitations

- This is a development project using synthetic examples. Model providers may receive document excerpts. Use non-sensitive samples only.
- The local MCP server implements real stdio tool calls with simulated provider responses. Approval saves a local draft. No claim is filed and no live insurance quote is issued.
- The UI adapts a tutorial client. The [development guide](docs/development.md) covers setup, legacy catalogue import, configuration and operational limitations.
