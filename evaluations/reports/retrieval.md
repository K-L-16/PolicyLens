# Synthetic retrieval benchmark

Macro averages at K=3. Only answerable questions. No external models.

|Split|N|Method|Recall|Precision|MRR|NDCG|
|---|---:|---|---:|---:|---:|---:|
|dev|57|overlap|0.7368|0.3860|0.7368|0.7368|
|dev|57|bm25|0.7368|0.3860|0.7368|0.7368|
|dev|57|expanded|1.0000|0.4737|1.0000|1.0000|
|test|19|overlap|0.7368|0.3860|0.7368|0.7368|
|test|19|bm25|0.7368|0.3860|0.7368|0.7368|
|test|19|expanded|1.0000|0.4737|1.0000|1.0000|
|paraphrases|10|overlap|0.8000|0.3333|0.8000|0.7920|
|paraphrases|10|bm25|0.7000|0.3000|0.7000|0.7000|
|paraphrases|10|expanded|0.7000|0.3000|0.7000|0.7000|
