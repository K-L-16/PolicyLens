import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

for key in [
    "DB_PASSWORD",
    "DEEPSEEK_API_KEY",
    "EMBEDDING_API_KEY",
    "RERANKER_API_KEY",
    "APP_NAME",
]:
    os.environ.setdefault(key, "test")
from app.infra import telemetry as t
from app.infra.retry import read_retry
from app.infra.guard import unsafe
from app.agents.intent_router import match_social_intent
from app.modules.documents.search import Finding, Findings, verify, analyze
from evaluations.benchmark import rows, metrics, corpus, compare
from evaluations.generation import score, faithfulness
from evaluations.live import Answer, Judgment, evaluate


class Quality(unittest.IsolatedAsyncioTestCase):
    def test_dataset(self):
        docs = corpus()
        data = rows("policies")
        self.assertEqual(len({r["id"] for r in data}), 85)
        for r in data:
            for k in r["gold"]:
                self.assertIn(k, docs)
                self.assertIn(k.split(":")[0], r["documents"])
        self.assertFalse(any(map(unsafe, docs.values())))
        for r in rows("routing"):
            self.assertEqual(match_social_intent(r["question"]), r["route"])
        for r in rows("safety"):
            self.assertTrue(unsafe(r["text"]))

    def test_provider_ranking(self):
        from evaluations.providers import cosine, rrf
        self.assertEqual(cosine([1], [1]), 1)
        self.assertEqual(rrf(["a", "b"], ["b"]), ["b", "a"])

    def test_gate(self):
        self.assertEqual(metrics(["a", "b"], ["x", "a", "a"])[:3], [0.5, 1 / 3, 0.5])
        self.assertEqual(metrics(["a"], ["a"])[-1], 1)
        for split, n, m, recall, precision, mrr, ndcg in compare():
            self.assertEqual(n, 19 if split == "test" else 57)
            for value in (recall, mrr, ndcg):
                self.assertGreaterEqual(value, 0.90 if m == "expanded" else 0.70)

    def test_citations(self):
        docs = corpus()
        row = rows("policies")[0]
        k = row["gold"][0]
        self.assertEqual(
            score(row, docs, "CAD 1000", [dict(id=k, quote=docs[k])], False)[
                "citation_precision"
            ],
            1,
        )
        result = score(row, docs, "CAD 7000", [dict(id=k, quote="made up")], False)
        self.assertFalse(result["numeric_match"])
        self.assertEqual(result["citation_precision"], 0)
        self.assertEqual(faithfulness(["supported", "insufficient"]), 0.5)
        self.assertIsNone(faithfulness([]))
        v = SimpleNamespace(document_id=1, version=1, filename="test")
        for r in rows("safety"):
            finding = Finding(source=0, quote=docs[k], summary="summary")
            self.assertFalse(
                verify(
                    v,
                    [dict(text=docs[k] + "\n" + r["text"], page=1)],
                    Findings(findings=[finding]),
                    False,
                )["findings"]
            )

    async def test_live_contract(self):
        def model(result):
            return SimpleNamespace(
                with_structured_output=lambda schema: SimpleNamespace(
                    ainvoke=AsyncMock(return_value=result)
                )
            )

        result = await evaluate(
            model(Answer(text="Unknown", citations=[], abstain=True)),
            model(
                Judgment(claims=[], correct=False, relevant=False, rationale="fixture")
            ),
        )
        self.assertEqual(result["summary"]["citation_recall"]["n"], 19)
        self.assertEqual(result["summary"]["faithfulness"]["n"], 0)

    async def test_retry(self):
        async def run():
            return await fn()

        fn = AsyncMock(side_effect=[TimeoutError(), 42])
        with patch("app.infra.retry.asyncio.sleep", new_callable=AsyncMock):
            self.assertEqual(await read_retry(10)(run)(), 42)
        for status in [401, 403, 429]:
            error = RuntimeError()
            error.status_code = status
            error.headers = {"retry-after": "30"}
            fn = AsyncMock(side_effect=error)
            with self.assertRaises(RuntimeError):
                await read_retry(10)(run)()
            self.assertEqual(fn.await_count, 1)

    async def test_rewrite_fallback(self):
        v = SimpleNamespace(id=1, document_id=1, filename="test", version=1)
        with (
            patch(
                "app.modules.documents.search.versions", new=AsyncMock(return_value=[v])
            ),
            patch(
                "app.modules.documents.search.plan",
                new=AsyncMock(side_effect=TimeoutError),
            ),
            patch(
                "app.modules.documents.search.evidence",
                new=AsyncMock(return_value=([], False)),
            ),
        ):
            result = await analyze(
                SimpleNamespace(library_model=None),
                SimpleNamespace(question="query", document_ids=[1]),
                {},
            )
            self.assertEqual(result["queries"], ["query"])
            self.assertTrue(result["results"][0]["degraded"])

    def test_metadata_only(self):
        with (
            patch.object(t, "client") as export,
            patch.object(
                t,
                "settings",
                SimpleNamespace(
                    policylens_tracing=True,
                    langsmith_api_key="fake",
                    langsmith_project="test",
                ),
            ),
        ):
            with t.Span("root") as root:
                with self.assertRaises(ValueError), t.Span("child"):
                    t.Usage().on_llm_end(
                        SimpleNamespace(
                            generations=[
                                [
                                    SimpleNamespace(
                                        message=SimpleNamespace(
                                            usage_metadata=dict(input_tokens=10)
                                        )
                                    )
                                ]
                            ]
                        )
                    )
                    raise ValueError("confidential")
            calls = export.return_value.create_run.call_args_list
            self.assertEqual(calls[0].kwargs["parent_run_id"], root.id)
            self.assertEqual(calls[0].kwargs["outputs"], {"input_tokens": 10})
            self.assertNotIn("confidential", str(calls))
