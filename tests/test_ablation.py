"""Structural and provider-contract checks. No model access or stored credentials."""

import io
import json
import os
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

import httpx

from evaluations.ablation import (
    DEPTH,
    evaluate,
    main,
    offline,
    paired_rankings,
    query,
    scores,
    table,
)
from evaluations.benchmark import Index
from evaluations.benefits import fixtures
from evaluations.retrieval_api import RetrievalAPI


class AblationTests(unittest.TestCase):
    def test_disjoint_splits_and_evidence(self):
        plans, questions = set(), set()
        for split, count in [("dev", 8), ("test", 24)]:
            docs, samples = fixtures(split)
            split_plans = {k.split(":")[0] for k in docs}
            self.assertTrue(plans.isdisjoint(split_plans))
            plans |= split_plans
            self.assertEqual(len(split_plans), count)
            self.assertEqual(len(docs), 40 * count)
            self.assertEqual(len({t["id"] for t in samples}), count * 5)
            self.assertEqual(
                Counter(t["kind"] for t in samples),
                dict.fromkeys(
                    ("semantic", "identifier", "multi", "comparison", "followup"), count
                ),
            )
            for t in samples:
                self.assertNotIn(query(t), questions)
                questions.add(query(t))
                self.assertTrue(set(t["documents"]) <= split_plans)
                self.assertTrue(t["gold"] and set(t["gold"]) <= docs.keys())
                self.assertTrue(
                    all(k.split(":")[0] in t["documents"] for k in t["gold"])
                )
                if t["kind"] == "comparison":
                    self.assertEqual(len({k.split(":")[0] for k in t["gold"]}), 2)
                if t["kind"] == "followup":
                    self.assertTrue(query(t).startswith(t["previous"] + " "))
        with self.assertRaises(ValueError):
            fixtures("typo")

    def test_partial_evidence_is_not_complete(self):
        result = scores(["a", "b"], ["a", "a", "c", "d", "e", "f", "b"])
        self.assertEqual(result["recall@5"], 0.5)
        self.assertEqual(result["complete@5"], 0)
        self.assertEqual(result["recall@10"], 1)

    def test_english_lexical_index(self):
        docs = {"A:1": "Filing claims", "A:2": "The is a", "B:1": "Claim"}
        idx = Index(docs, english=True)
        self.addCleanup(idx.db.close)
        row = {"documents": ["A"], "question": "What is the claim?"}
        self.assertEqual(idx.rank(row, "bm25"), ["A:1"])

    def test_offline_default_never_opens_client(self):
        with (
            patch.dict(os.environ, {"RERANKER_API_KEY": "unused"}, clear=True),
            patch("evaluations.ablation.httpx.Client") as client,
            patch("sys.argv", ["ablation"]),
            redirect_stdout(io.StringIO()) as out,
        ):
            main()
            client.assert_not_called()
        for split in ["dev", "test"]:
            report = offline(split)
            self.assertEqual(set(report["methods"]), {"raw_bm25", "bm25"})
            self.assertIn(table(report), out.getvalue())

    def test_live_requires_explicit_split_and_key(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("evaluations.ablation.httpx.Client") as client,
            redirect_stderr(io.StringIO()),
        ):
            for argv in [["--cohere"], ["--cohere", "--split", "test"]]:
                with (
                    patch("sys.argv", ["ablation", *argv]),
                    self.assertRaises(SystemExit),
                ):
                    main()
            client.assert_not_called()

    def test_identical_sets_share_one_request_even_if_order_differs(self):
        api = Mock()
        api.rerank.side_effect = lambda model, q, pool, docs, **kw: list(pool[:10])
        dense = [str(i) for i in range(DEPTH)]
        top, pools = paired_rankings(api, "rank", "q", {}, dense, [dense[-1]])
        self.assertNotEqual(pools["dense"], pools["rrf"])
        api.rerank.assert_called_once()
        self.assertEqual(top["dense_rerank"], top["rrf_rerank"])

    def test_five_arms_without_live_quota(self):
        def serve(request):
            body = json.loads(request.content)
            self.assertEqual(request.url.host, "api.cohere.com")
            if request.url.path == "/v2/embed":
                self.assertLessEqual(len(body["texts"]), 96)
                return httpx.Response(
                    200, json={"embeddings": {"float": [[1, 2]] * len(body["texts"])}}
                )
            self.assertEqual(request.url.path, "/v2/rerank")
            self.assertEqual(body["top_n"], 10)
            self.assertEqual(len(set(body["documents"])), DEPTH)
            return httpx.Response(
                200, json={"results": [{"index": i} for i in range(9, -1, -1)]}
            )

        with (
            httpx.Client(transport=httpx.MockTransport(serve)) as client,
            patch("evaluations.retrieval_api.RERANK_INTERVAL", 0),
        ):
            api = RetrievalAPI(client, cohere_key="dummy-trial-key")
            report = evaluate(api, "mock", "test")
        self.assertNotIn("dummy-trial-key", json.dumps(report))
        self.assertEqual(report["requests"]["embed"], 12)
        self.assertEqual(report["requests"]["rerank"], 120 + report["different_pools"])
        self.assertTrue(0 < report["different_pools"] <= 120)
        self.assertEqual(
            set(report["methods"]),
            {"bm25", "dense", "rrf", "dense_rerank", "rrf_rerank"},
        )
        self.assertEqual(sum(report["rrf_vs_dense_after_rerank_ndcg@5"].values()), 120)
        self.assertIn("candidate recall", table(report))
        for row in report["cases"]:
            for name, pool in row["pools"].items():
                self.assertEqual(len(set(pool)), DEPTH)
                self.assertEqual(
                    row["top10"][name + "_rerank"], sorted(pool)[:10][::-1]
                )
            for order in row["top10"].values():
                self.assertTrue(all(k.split(":")[0] in row["documents"] for k in order))
