"""Five paired retrieval conditions on synthetic plans. Default runs lexical checks only."""

import argparse
import json
import os
from collections import Counter
from statistics import mean

import httpx

from .benchmark import Index, metrics
from .benefits import fixtures
from .providers import COHERE_MODEL, cosine, rrf
from .retrieval_api import RetrievalAPI

DEPTH = 20
CUTOFFS = (3, 5, 10)
LABELS = ("recall@3", "recall@5", "recall@10", "mrr@5", "ndcg@5", "complete@5")


def scores(gold, order):
    by_k = {k: metrics(gold, order, k) for k in CUTOFFS}
    return {
        **{f"recall@{k}": values[0] for k, values in by_k.items()},
        "mrr@5": by_k[5][2],
        "ndcg@5": by_k[5][3],
        "complete@5": int(set(gold).issubset(order[:5])),
    }


def summarize(cases):
    methods = {}
    for key in cases[0]["top10"]:
        values = [scores(c["gold"], c["top10"][key]) for c in cases]
        methods[key] = {
            "n": len(values),
            **{label: mean(row[label] for row in values) for label in LABELS},
        }
    return methods


def finish(split, cases):
    report = {
        "split": split,
        "methods": summarize(cases),
        "by_kind": {
            kind: summarize([c for c in cases if c["kind"] == kind])
            for kind in sorted({c["kind"] for c in cases})
        },
        "cases": cases,
    }
    if "pools" in cases[0]:
        report["candidate_recall@20"] = {
            name: mean(metrics(c["gold"], c["pools"][name], DEPTH)[0] for c in cases)
            for name in ("dense", "rrf")
        }
        report["different_pools"] = sum(
            set(c["pools"]["dense"]) != set(c["pools"]["rrf"]) for c in cases
        )
        delta = Counter()
        for c in cases:
            ranks = c["top10"]
            a, b = (
                metrics(c["gold"], ranks[k], 5)[3]
                for k in ("dense_rerank", "rrf_rerank")
            )
            delta["win" if b > a else "loss" if b < a else "tie"] += 1
        report["rrf_vs_dense_after_rerank_ndcg@5"] = dict(delta)
    return report


def query(row):
    # Same literal history for every method. No model rewrites or answer labels.
    return " ".join(filter(None, [row["previous"], row["question"]]))


def offline(split):
    docs, samples = fixtures(split)
    indexes = {"raw_bm25": Index(docs), "bm25": Index(docs, english=True)}
    try:
        cases = []
        for row in samples:
            item = dict(row, question=query(row))
            top = {k: idx.rank(item, "bm25")[:10] for k, idx in indexes.items()}
            cases.append(dict(**row, top10=top))
        return finish(split, cases)
    finally:
        for idx in indexes.values():
            idx.db.close()


def paired_rankings(api, model, question, docs, dense, sparse):
    """Keep the candidate budget and reranker identical for both retrieval arms."""
    dense = dense[:DEPTH]
    sparse = sparse[:DEPTH]
    fused = rrf(dense, sparse)[:DEPTH]
    pools = {"dense": dense, "rrf": fused}
    top = {"bm25": sparse[:10], "dense": dense[:10], "rrf": fused[:10]}
    cache = {}
    for name, candidates in pools.items():
        # Canonical order prevents original ranks from affecting the reranker.
        key = tuple(sorted(candidates))
        if key not in cache:
            cache[key] = api.rerank(
                model, question, key, docs, depth=DEPTH, top_n=max(CUTOFFS)
            )
        top[f"{name}_rerank"] = cache[key]
    return top, pools


def evaluate(api, model, split):
    docs, samples = fixtures(split)
    vectors = dict(
        zip(
            docs,
            api.embed(COHERE_MODEL, list(docs.values()), "search_document"),
            strict=True,
        )
    )
    queries = [query(row) for row in samples]
    embeddings = api.embed(COHERE_MODEL, queries, "search_query")
    index = Index(docs, english=True)
    cases = []
    try:
        for row, q, emb in zip(samples, queries, embeddings, strict=True):
            scope = [k for k in docs if k.split(":")[0] in row["documents"]]
            dense = sorted(scope, key=lambda k: -cosine(vectors[k], emb))
            sparse = index.rank(dict(row, question=q), "bm25")
            top, pools = paired_rankings(api, model, q, docs, dense, sparse)
            cases.append(dict(**row, top10=top, pools=pools))
    finally:
        index.db.close()
    return dict(
        embedding=COHERE_MODEL,
        reranker=model,
        depth=DEPTH,
        rrf_k=60,
        requests=dict(api.calls),
        reported_usage=dict(api.usage),
        wait_seconds=round(api.wait_seconds, 2),
        **finish(split, cases),
    )


def table(report):
    lines = [
        f"## {report['split'].capitalize()} · {len(report['cases'])} synthetic cases",
        "",
        "| Method | " + " | ".join(LABELS) + " |",
        "|---|" + "---:|" * len(LABELS),
    ]
    for name, vals in report["methods"].items():
        lines.append(
            f"| {name} | " + " | ".join(f"{vals[k]:.4f}" for k in LABELS) + " |"
        )
    if "different_pools" in report:
        lines += [
            "",
            f"Different candidate sets on {report['different_pools']} cases.",
            "Mean candidate recall at 20 "
            + ", ".join(
                f"{name} {value:.4f}"
                for name, value in report["candidate_recall@20"].items()
            )
            + ".",
        ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cohere", action="store_true", help="Use Cohere trial or paid quota"
    )
    parser.add_argument("--split", choices=("dev", "test"))
    args = parser.parse_args()
    if not args.cohere:
        print(
            "# Synthetic lexical baselines\n\nRaw BM25 and English BM25. Complete@5 requires every labelled clause. No model calls.\n"
        )
        splits = [args.split] if args.split else ["dev", "test"]
        print("\n".join(table(offline(split)) for split in splits), end="")
        return
    key = os.getenv("RERANKER_API_KEY", "").strip()
    if not args.split or not key:
        parser.error("Live comparison requires --split and RERANKER_API_KEY")
    with httpx.Client(timeout=45) as client:
        report = evaluate(
            RetrievalAPI(client, cohere_key=key),
            os.getenv("RERANKER_MODEL") or "rerank-v3.5",
            args.split,
        )
    print(json.dumps(report, indent=2, allow_nan=False))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
            print(table(report), file=output)


if __name__ == "__main__":
    main()
