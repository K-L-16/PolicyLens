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
from evaluations.live import Answer, Judgment, create, evaluate, request_json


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
            if split == "paraphrases":
                self.assertEqual(n, 10)
                self.assertFalse(
                    {r["question"] for r in rows(split)}
                    & {r["question"] for r in rows("policies")}
                )
                continue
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
                ainvoke=AsyncMock(
                    return_value=SimpleNamespace(content=result.model_dump_json())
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

    async def test_live_json_recovers_on_both_stages(self):
        for result in (
            Answer(text="Unknown", citations=[], abstain=True),
            Judgment(claims=[], correct=True, relevant=True, rationale="fixture"),
        ):
            invoke = AsyncMock(
                side_effect=[None, SimpleNamespace(content=result.model_dump_json())]
            )
            parsed = await request_json(
                SimpleNamespace(ainvoke=invoke), type(result), "case", "Check.", {}
            )
            self.assertEqual(parsed, result)
            self.assertEqual(invoke.await_count, 2)
            self.assertEqual(
                invoke.await_args.kwargs["response_format"], {"type": "json_object"}
            )
            self.assertIn("JSON", invoke.await_args.args[0][0][1])

    async def test_live_bad_output_is_bounded_and_redacted(self):
        for content in ("", "secret-text", '{"text":"missing fields"}'):
            invoke = AsyncMock(return_value=SimpleNamespace(content=content))
            with self.assertRaisesRegex(
                RuntimeError, "case-1 Judgment failed twice"
            ) as exc:
                await request_json(
                    SimpleNamespace(ainvoke=invoke), Judgment, "case-1", "Check.", {}
                )
            self.assertNotIn("secret-text", str(exc.exception))
            self.assertEqual(invoke.await_count, 2)

    def test_live_key_normalization(self):
        with (
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": " dummy-key\r\n"}),
            patch("evaluations.live.init_chat_model") as init,
        ):
            create("deepseek:deepseek-flash")
            self.assertEqual(init.call_args.kwargs["api_key"], "dummy-key")
            os.environ["DEEPSEEK_API_KEY"] = "bad\nkey"
            with self.assertRaisesRegex(ValueError, "formatting"):
                create("deepseek:deepseek-flash")
            init.assert_called_once()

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

    async def test_agent_routes(self):
        from app.agents.orchestrator import create_route_node
        from app.agents.schemas import RouteResult
        from langchain_core.messages import HumanMessage

        for case in rows("agents"):
            classifier = AsyncMock()
            if "intent" in case:
                classifier.route.return_value = RouteResult(
                    intent=case["intent"], reason="fixture"
                )
            result = await create_route_node(classifier)(
                dict(
                    messages=[HumanMessage(case["question"])],
                    document_ids=list(range(case.get("selected", 0))),
                    draft_requested=case.get("draft", False),
                )
            )
            self.assertEqual(result.goto, case["node"])
            self.assertEqual(classifier.route.await_count, int("intent" in case))

    def test_numeric_evidence(self):
        from app.agents.evidence import supported

        self.assertTrue(supported("CAD 1,500 and 80 percent", ["$1500 and 80%"]))
        self.assertFalse(supported("30 days", ["30 months"]))
        v = SimpleNamespace(document_id=1, version=1, filename="Demo")
        quote = "Dental coverage is 80%."
        finding = Finding(source=0, quote=quote, summary="Dental coverage is 100%.")
        self.assertEqual(
            verify(v, [dict(text=quote, page=1)], Findings(findings=[finding]), False)[
                "findings"
            ],
            [],
        )

    def test_document_coverage(self):
        from app.agents.evidence import report
        from app.agents.supervisor import ReportOutput

        evidence = [
            dict(document=k, quote=q) for k, q in zip("AB", ["Basic 80%", "Basic 90%"])
        ]

        def compare(refs, answer="Compare the terms"):
            return report(
                ReportOutput(text=answer, sources=refs),
                evidence,
                ["A", "B"],
                "comparison",
            )

        self.assertFalse(compare([0, 0])["sources"])
        self.assertEqual(compare([1, 0, 1])["sources"], [1, 0])
        self.assertIsNone(compare([0, 1], "100%"))
        self.assertIsNone(compare([-1]))

    async def test_advisor(self):
        from app.agents.insurance_advisor import advise
        from langchain_core.messages import HumanMessage
        from uuid import uuid4

        runtime = SimpleNamespace(context=dict(services=object(), user=dict(id=12)))
        state = dict(messages=[HumanMessage("What is in my plan?")])
        key = uuid4()
        with (
            patch(
                "app.agents.insurance_advisor.public_matches",
                new=AsyncMock(return_value=[key]),
            ) as lookup,
            patch(
                "app.agents.insurance_advisor.analyze",
                new=AsyncMock(
                    return_value={"results": [dict(degraded=False, findings=[])]}
                ),
            ) as search,
        ):
            await advise(state, runtime)
            self.assertEqual(search.await_args.args[1].document_ids, [key])
            lookup.return_value = [key, uuid4()]
            result = await advise(state, runtime)
            self.assertIn("Select", result["messages"][0].text)
            search.assert_awaited_once()

    async def test_planner_and_tool_scope(self):
        from app.agents.supervisor import Plan, supervisor, worker
        from langchain_core.messages import HumanMessage

        state = dict(
            messages=[HumanMessage("Check claim status")],
            document_ids=["A", "B"],
            draft_requested=True,
            evidence=[],
        )
        with patch(
            "app.agents.supervisor.structured",
            new=AsyncMock(return_value=Plan(tasks=["claim", "claim"])),
        ):
            update = await supervisor(None)(state)
            self.assertEqual(update["tasks"], ["claim", "comparison"])
        with patch(
            "app.agents.provider.provider",
            new=AsyncMock(return_value=dict(status="Example")),
        ) as tool:
            result = await worker(None, "claim")(state)
            tool.assert_awaited_once_with("claim", "sample_status")
            self.assertFalse(result["reports"]["claim"]["sources"])
            await worker(None, "comparison")(state)
            tool.assert_awaited_once()

    async def test_missing_thread_is_not_success(self):
        from app.agents.approval import save
        from uuid import uuid4
        from fastapi import HTTPException

        key = str(uuid4())
        state = dict(
            document_ids=[],
            approved=True,
            draft_owner=1,
            draft_thread=key,
            action_id=str(uuid4()),
            reports=dict(claim=dict(text="demo")),
        )
        with patch("app.agents.approval.AsyncSessionFactory") as sessions:
            db = sessions.begin.return_value.__aenter__.return_value
            db.execute = AsyncMock(
                return_value=SimpleNamespace(scalar_one_or_none=lambda: None)
            )
            with self.assertRaises(HTTPException) as error:
                await save(
                    state, SimpleNamespace(context=dict(thread=key, user=dict(id=1)))
                )
            self.assertEqual(error.exception.status_code, 409)
