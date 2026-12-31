# Synthetic lexical baselines

Raw BM25 and English BM25. Complete@5 requires every labelled clause. No model calls.

## Dev · 40 synthetic cases

| Method | recall@3 | recall@5 | recall@10 | mrr@5 | ndcg@5 | complete@5 |
|---|---:|---:|---:|---:|---:|---:|
| raw_bm25 | 0.7750 | 0.8375 | 0.8750 | 0.7100 | 0.7399 | 0.8250 |
| bm25 | 0.9625 | 0.9750 | 0.9750 | 0.9625 | 0.9600 | 0.9750 |

## Test · 120 synthetic cases

| Method | recall@3 | recall@5 | recall@10 | mrr@5 | ndcg@5 | complete@5 |
|---|---:|---:|---:|---:|---:|---:|
| raw_bm25 | 0.7125 | 0.7375 | 0.8250 | 0.6667 | 0.6721 | 0.7250 |
| bm25 | 0.9125 | 0.9375 | 0.9500 | 0.8758 | 0.8836 | 0.9250 |
