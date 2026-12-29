"""Optional provider ablation with exhaustive cosine ranking, independent of Milvus."""

import os, json, math
from collections import defaultdict
from statistics import mean
from time import perf_counter
from openai import OpenAI
from cohere import ClientV2
from .benchmark import corpus, rows, Index, metrics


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


def run():
    docs = corpus()
    index = Index(docs)
    model = os.environ["EMBEDDING_MODEL"]
    ranker = os.environ["RERANKER_MODEL"]
    co = ClientV2(api_key=os.environ["RERANKER_API_KEY"], timeout=30)
    client = OpenAI(
        api_key=os.environ["EMBEDDING_API_KEY"],
        base_url="https://openrouter.ai/api/v1",
        timeout=45,
    )

    def embed(batch):
        return [
            e.embedding
            for e in sorted(
                client.embeddings.create(
                    input=batch, model=model, encoding_format="float"
                ).data,
                key=lambda e: e.index,
            )
        ]

    keys = list(docs)
    vectors = dict(
        zip(
            keys,
            [
                v
                for i in range(0, len(keys), 16)
                for v in embed([docs[k] for k in keys[i : i + 16]])
            ],
            strict=True,
        )
    )
    scores = defaultdict(list)
    for row in rows("policies"):
        if row["split"] != "test" or not row["gold"]:
            continue
        q = row["question"]
        pool = [k for k in keys if k.split(":")[0] in row["documents"]]
        start = perf_counter()
        sparse = index.rank(row, "bm25")
        a = perf_counter()
        v = embed([q])[0]
        dense = sorted(pool, key=lambda k: cosine(vectors[k], v), reverse=True)
        b = perf_counter()
        hybrid = rrf(dense, sparse)
        c = perf_counter()
        hits = co.rerank(
            query=q, documents=[docs[k] for k in hybrid[:12]], model=ranker, top_n=3
        )
        ranked = [hybrid[r.index] for r in hits.results]
        end = perf_counter()
        for name, order, duration in [
            ("bm25", sparse, a - start),
            ("dense", dense, b - a),
            ("rrf", hybrid, c - start),
            ("reranked", ranked, end - start),
        ]:
            scores[name].append([*metrics(row["gold"], order), duration * 1000])
    index.db.close()
    labels = ("recall@3", "precision@3", "mrr@3", "ndcg@3", "mean_ms")
    return dict(
        embedding=model,
        reranker=ranker,
        methods={
            k: dict(n=len(s), **dict(zip(labels, map(mean, zip(*s)))))
            for k, s in scores.items()
        },
    )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
