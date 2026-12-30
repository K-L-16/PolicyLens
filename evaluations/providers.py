"""Optional synthetic retrieval experiment, independent of Milvus."""

import argparse
import json
import math
import os
from collections import defaultdict
from statistics import mean
from time import perf_counter

import httpx

from .benchmark import Index, corpus, metrics, rows
from .retrieval_api import RetrievalAPI

COHERE_MODEL = "embed-english-v3.0"
LABELS = ("recall@3", "precision@3", "mrr@3", "ndcg@3", "mean_ms")


def cosine(x, y):
    return sum(a * b for a, b in zip(x, y, strict=True)) / (
        math.hypot(*x) * math.hypot(*y)
    )


def rrf(*groups):
    scores = defaultdict(float)
    for group in groups:
        for i, k in enumerate(group, 1):
            scores[k] += 1 / (60 + i)
    return sorted(scores, key=scores.get, reverse=True)


def score_split(api, index, docs, vectors, ranker, samples, queries, query_ms):
    scores = defaultdict(list)
    cases = []
    for row, vector in zip(samples, queries, strict=True):
        pool = [k for k in docs if k.split(":")[0] in row["documents"]]
        start = perf_counter()
        sparse = index.rank(row, "bm25")
        sparse_end = perf_counter()
        dense = sorted(pool, key=lambda k: cosine(vectors[k], vector), reverse=True)
        dense_end = perf_counter()
        hybrid = rrf(dense, sparse)
        fusion_end = perf_counter()
        waited = api.wait_seconds
        ranked = api.rerank(ranker, row["question"], hybrid, docs)
        end = perf_counter()
        rerank_ms = (end - fusion_end - (api.wait_seconds - waited)) * 1000
        hybrid_ms = (fusion_end - start) * 1000 + query_ms
        top = {}
        for name, order, ms in [
            ("bm25", sparse, (sparse_end - start) * 1000),
            ("dense", dense, (dense_end - sparse_end) * 1000 + query_ms),
            ("rrf", hybrid, hybrid_ms),
            ("reranked", ranked, hybrid_ms + rerank_ms),
        ]:
            top[name] = order[:3]
            scores[name].append([*metrics(row["gold"], order), ms])
        cases.append({"question": row["question"], "gold": row["gold"], "top3": top})
    methods = {
        k: dict(n=len(s), **dict(zip(LABELS, map(mean, zip(*s)))))
        for k, s in scores.items()
    }
    return {"methods": methods, "cases": cases}


def evaluate(api, model, ranker):
    docs = corpus()
    test = [r for r in rows("policies") if r["split"] == "test" and r["gold"]]
    paraphrases = rows("paraphrases")
    vectors = dict(
        zip(docs, api.embed(model, list(docs.values()), "search_document"), strict=True)
    )
    questions = [r["question"] for r in test + paraphrases]
    start = perf_counter()
    waited = api.wait_seconds
    queries = api.embed(model, questions, "search_query")
    query_ms = (
        (perf_counter() - start - (api.wait_seconds - waited)) * 1000 / len(questions)
    )
    index = Index(docs)
    try:
        original = score_split(
            api, index, docs, vectors, ranker, test, queries[: len(test)], query_ms
        )
        probe = score_split(
            api,
            index,
            docs,
            vectors,
            ranker,
            paraphrases,
            queries[len(test) :],
            query_ms,
        )
    finally:
        index.db.close()
    return dict(
        embedding_provider="openrouter" if api.openrouter_key else "cohere",
        embedding=model,
        reranker=ranker,
        # Keep the original 19-question table at report["methods"].
        **original,
        paraphrases=probe,
        requests=dict(api.calls),
        reported_usage=dict(api.usage),
        wait_seconds=round(api.wait_seconds, 2),
        timing="Amortized batch query embedding. Excludes indexing, pacing and retry sleeps.",
    )


def run(cohere=False):
    key = os.environ.get("RERANKER_API_KEY", "").strip()
    if not key:
        raise ValueError("Set RERANKER_API_KEY to a Cohere key")
    ranker = os.getenv("RERANKER_MODEL") or "rerank-v3.5"
    model = COHERE_MODEL if cohere else os.getenv("EMBEDDING_MODEL", "").strip()
    router_key = None
    if not cohere:
        router_key = os.environ.get("EMBEDDING_API_KEY", "").strip()
        if not router_key or not model:
            raise ValueError("Set EMBEDDING_MODEL and EMBEDDING_API_KEY for OpenRouter")
    with httpx.Client(timeout=45) as client:
        api = RetrievalAPI(client, cohere_key=key, openrouter_key=router_key)
        return evaluate(api, model, ranker)


def summary(report):
    lines = [
        "## Synthetic retrieval evaluation",
        "",
        (
            f"Used {report['embedding_provider']} embeddings with "
            f"{sum(report['requests'].values())} HTTP attempts across both stages "
            f"and {report['wait_seconds']:.1f} s of scheduled waits."
        ),
        "",
    ]
    for name, results in [
        ("Held-out plans", report),
        ("Paraphrases", report["paraphrases"]),
    ]:
        lines += [
            f"### {name}",
            "",
            "| Method | N | Recall@3 | Precision@3 | MRR@3 | NDCG@3 | Mean ms |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for method, row in results["methods"].items():
            values = " | ".join(f"{row[k]:.4f}" for k in LABELS)
            lines.append(f"| {method} | {row['n']} | {values} |")
        lines.append("")
    lines.append(report["timing"])
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cohere",
        action="store_true",
        help="Use Cohere for both stages, ignoring OpenRouter settings",
    )
    report = run(cohere=parser.parse_args().cohere)
    print(json.dumps(report, indent=2, allow_nan=False))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
            print(summary(report), file=output)
