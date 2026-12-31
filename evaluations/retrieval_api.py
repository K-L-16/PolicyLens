"""HTTP calls for the optional synthetic retrieval experiment only."""

import math
import time
from collections import Counter
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

COHERE = "https://api.cohere.com/v2"
OPENROUTER = "https://openrouter.ai/api/v1/embeddings"
RERANK_INTERVAL = 6.5  # Leave margin below the trial limit of 10 calls/minute.
TRANSIENT = {408, 429, 500, 502, 503, 504}


def retry_after(value):
    if not value:
        return 0
    try:
        return max(0, float(value))
    except ValueError:
        try:
            return max(
                0,
                (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds(),
            )
        except (TypeError, ValueError, OverflowError):
            return 0


class RetrievalAPI:
    def __init__(self, client, *, cohere_key, openrouter_key=None):
        self.client = client
        self.cohere_key = cohere_key
        self.openrouter_key = openrouter_key
        self.calls = Counter()
        self.usage = Counter()
        self.next_rerank = 0
        self.wait_seconds = 0.0

    def _wait(self, seconds):
        if seconds > 0:
            self.wait_seconds += seconds
            time.sleep(seconds)

    def _post(self, endpoint, payload):
        # No transparent failover. Each credential is bound to one origin.
        if endpoint == "openrouter":
            url, key = OPENROUTER, self.openrouter_key
        else:
            url, key = f"{COHERE}/{endpoint}", self.cohere_key
        if not key:
            raise ValueError(f"Missing credential for {endpoint}")
        for attempt in range(3):
            if endpoint == "rerank":
                self._wait(self.next_rerank - time.monotonic())
                self.next_rerank = time.monotonic() + RERANK_INTERVAL
            self.calls[endpoint] += 1
            try:
                response = self.client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {key}"},
                    follow_redirects=False,
                )
                response.raise_for_status()
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                delay = retry_after(error.response.headers.get("retry-after"))
                if status not in TRANSIENT or attempt == 2 or delay > 120:
                    raise RuntimeError(f"{endpoint} failed (HTTP {status})") from None
                self._wait(max(delay, (8 if status == 429 else 1) * 2**attempt))
            except httpx.TransportError:
                if attempt == 2:
                    raise RuntimeError(f"{endpoint} transport failure") from None
                self._wait(2**attempt)
            else:
                result = response.json()
                units = result.get("meta", {}).get("billed_units", {})
                for unit in ("input_tokens", "search_units"):
                    if units.get(unit) is not None:
                        self.usage[f"{endpoint}_{unit}"] += units[unit]
                if endpoint == "openrouter":
                    count = result.get("usage", {}).get("prompt_tokens")
                    if count is not None:
                        self.usage["openrouter_input_tokens"] += count
                return result

    def embed(self, model, texts, input_type):
        # Cohere accepts 96 texts per batch. Keep the original OpenRouter size.
        size = 16 if self.openrouter_key else 96
        vectors = []
        for start in range(0, len(texts), size):
            batch = texts[start : start + size]
            if self.openrouter_key:
                response = self._post(
                    "openrouter",
                    {"model": model, "input": batch, "encoding_format": "float"},
                )
                items = sorted(response["data"], key=lambda x: x["index"])
                if [x["index"] for x in items] != list(range(len(batch))):
                    raise ValueError("Embedding indices do not match inputs")
                part = [x["embedding"] for x in items]
            else:
                response = self._post(
                    "embed",
                    {
                        "model": model,
                        "texts": batch,
                        "input_type": input_type,
                        "embedding_types": ["float"],
                    },
                )
                part = response["embeddings"]["float"]
            if len(part) != len(batch) or any(
                not v or not all(map(math.isfinite, v)) or not any(v) for v in part
            ):
                raise ValueError("Invalid or missing embedding vector")
            vectors.extend(part)
        return vectors

    def rerank(self, model, question, candidates, docs, *, depth=12, top_n=3):
        pool = candidates[:depth]
        count = min(top_n, len(pool))
        result = self._post(
            "rerank",
            {
                "model": model,
                "query": question,
                "documents": [docs[k] for k in pool],
                "top_n": count,
            },
        )
        indices = [item["index"] for item in result["results"]]
        if (
            len(set(indices)) != count
            or len(indices) != count
            or any(type(i) is not int or not 0 <= i < len(pool) for i in indices)
        ):
            raise ValueError("Invalid reranker indices")
        return [pool[i] for i in indices]
