"""Run the full provider benchmark against local HTTP fixtures, never live keys."""

import itertools
import json
import os
import unittest
from unittest.mock import patch

import httpx

from evaluations.providers import COHERE_MODEL, run, summary
from evaluations.retrieval_api import RetrievalAPI


class Clock:
    now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.enterContext(patch("evaluations.retrieval_api.time", self.clock))
        self.enterContext(
            patch("evaluations.providers.perf_counter", self.clock.monotonic)
        )

    def client(self, handler):
        return self.enterContext(httpx.Client(transport=httpx.MockTransport(handler)))

    def test_trial_ignores_openrouter_and_keeps_splits_separate(self):
        batches = []
        timestamps = []

        def serve(request):
            self.assertEqual(request.url.host, "api.cohere.com")
            self.assertEqual(request.headers["authorization"], "Bearer trial-test")
            body = json.loads(request.content)
            if request.url.path == "/v2/embed":
                self.assertEqual(body["model"], COHERE_MODEL)
                self.assertEqual(body["embedding_types"], ["float"])
                batches.append((body["input_type"], len(body["texts"])))
                return httpx.Response(
                    200,
                    json={
                        "embeddings": {"float": [[1.0, 2.0] for _ in body["texts"]]},
                        "meta": {"billed_units": {"input_tokens": 12}},
                    },
                )
            self.assertEqual(request.url.path, "/v2/rerank")
            self.assertEqual(body["model"], "rerank-v3.5")
            self.assertEqual(body["top_n"], 3)
            self.assertEqual(len(body["documents"]), 12)
            timestamps.append(self.clock.now)
            self.clock.now += 0.25
            return httpx.Response(
                200,
                json={
                    "results": [{"index": i} for i in (2, 1, 0)],
                    "meta": {"billed_units": {"search_units": 1}},
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(serve))
        config = {
            "RERANKER_API_KEY": "trial-test",
            "EMBEDDING_MODEL": "qwen/qwen3-embedding-8b",
            "EMBEDDING_API_KEY": "ignored",
        }
        with (
            patch.dict(os.environ, config, clear=True),
            patch("evaluations.providers.httpx.Client", return_value=client),
        ):
            output = run(cohere=True)
        self.assertEqual(batches, [("search_document", 96), ("search_query", 29)])
        self.assertEqual(output["requests"], {"embed": 2, "rerank": 29})
        self.assertEqual(
            output["reported_usage"],
            {"embed_input_tokens": 24, "rerank_search_units": 29},
        )
        self.assertTrue(all(b - a >= 6.5 for a, b in itertools.pairwise(timestamps)))
        for group, count in ((output, 19), (output["paraphrases"], 10)):
            self.assertEqual(len(group["cases"]), count)
            self.assertEqual(
                set(group["methods"]), {"bm25", "dense", "rrf", "reranked"}
            )
            self.assertTrue(all(r["n"] == count for r in group["methods"].values()))
            self.assertAlmostEqual(group["methods"]["reranked"]["mean_ms"], 250)
            for case in group["cases"]:
                self.assertEqual(case["top3"]["reranked"], case["top3"]["rrf"][::-1])
        self.assertEqual(summary(output).count("| reranked |"), 2)
        self.assertNotIn("trial-test", json.dumps(output))
        self.assertNotIn("ignored", json.dumps(output))

    def test_openrouter_orders_vectors_and_uses_separate_key(self):
        def serve(request):
            if request.url.host == "openrouter.ai":
                self.assertEqual(request.headers["authorization"], "Bearer router")
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {"index": 1, "embedding": [3]},
                            {"index": 0, "embedding": [1]},
                        ]
                    },
                )
            self.assertEqual(request.url.host, "api.cohere.com")
            self.assertEqual(request.headers["authorization"], "Bearer cohere")
            return httpx.Response(200, json={"results": [{"index": 0}]})

        api = RetrievalAPI(
            self.client(serve), cohere_key="cohere", openrouter_key="router"
        )
        self.assertEqual(api.embed("model", ["x", "y"], "search_query"), [[1], [3]])
        self.assertEqual(api.rerank("ranker", "q", ["a"], {"a": "passage"}), ["a"])

    def test_no_network_without_credentials(self):
        with (
            patch.dict(os.environ, {"EMBEDDING_API_KEY": "unused"}, clear=True),
            patch("evaluations.providers.httpx.Client") as factory,
        ):
            with self.assertRaisesRegex(ValueError, "RERANKER_API_KEY"):
                run(cohere=True)
            factory.assert_not_called()

    def test_retry_after_then_transient_failure(self):
        responses = iter(
            [
                httpx.Response(429, headers={"Retry-After": "13"}),
                httpx.Response(503),
                httpx.Response(200, json={"results": [{"index": 0}]}),
            ]
        )
        api = RetrievalAPI(self.client(lambda r: next(responses)), cohere_key="key")
        self.assertEqual(api.rerank("ranker", "q", ["a"], {"a": "doc"}), ["a"])
        self.assertEqual(api.calls["rerank"], 3)
        self.assertEqual(self.clock.now, 19.5)

    def test_bounded_retries_and_permanent_errors(self):
        for code, expected in [(401, 1), (429, 3), (500, 3)]:
            with self.subTest(status=code):
                api = RetrievalAPI(
                    self.client(lambda r, status=code: httpx.Response(status)),
                    cohere_key="key",
                )
                with self.assertRaisesRegex(RuntimeError, f"HTTP {code}"):
                    api.embed("model", ["doc"], "search_document")
                self.assertEqual(api.calls["embed"], expected)

    def test_bad_provider_data_fails_closed(self):
        api = RetrievalAPI(
            self.client(
                lambda r: httpx.Response(
                    200, json={"embeddings": {"float": []}, "results": [{"index": -1}]}
                )
            ),
            cohere_key="key",
        )
        with self.assertRaises(ValueError):
            api.embed("model", ["doc"], "search_document")
        with self.assertRaises(ValueError):
            api.rerank("ranker", "q", ["a"], {"a": "doc"})
