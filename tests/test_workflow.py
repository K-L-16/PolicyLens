import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi import HTTPException
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.context import compact
from app.agents.orchestrator import init_insurance_agent
from app.agents.provider import provider
from app.agents.schemas import merge_reports
from app.agents.supervisor import Plan, ReportOutput
from app.modules.chat.schema import ChatRequest, Decision
from app.modules.chat.service import ChatService


class Model:
    def with_structured_output(self, schema):
        async def invoke(prompt):
            if schema is Plan:
                return Plan(tasks=["claim", "comparison", "claim"])
            if schema is ReportOutput:
                return ReportOutput(text="Sample finding", sources=[0])
            raise AssertionError(schema)

        return SimpleNamespace(with_config=lambda **kw: SimpleNamespace(ainvoke=invoke))


class Workflow(unittest.IsolatedAsyncioTestCase):
    def test_merge(self):
        self.assertEqual(merge_reports({"a": 1}, {"b": 2}), {"a": 1, "b": 2})
        self.assertEqual(merge_reports({"a": 1}, {}), {})

    def test_summary(self):
        s = {"messages": [HumanMessage("A" * 500) for _ in range(20)]}
        update = compact(s)
        self.assertLessEqual(len(update["summary"]), 800)
        self.assertEqual(update, compact({**s, **update}))

    async def test_provider(self):
        result = await provider("claim", "claim_checklist")
        self.assertTrue(result["simulated"])
        with self.assertRaises(PermissionError):
            await provider("claim", "sample_quote")

    async def test_resume(self):
        await self.exercise(InMemorySaver(), 1, False)

    @unittest.skipUnless(
        os.getenv("POLICYLENS_INTEGRATION") == "1", "requires PostgreSQL"
    )
    async def test_save_after_restart(self):
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        from app.core.config import settings
        from app.infra.database import close_database
        from app.modules.auth import one

        self.addAsyncCleanup(close_database)
        name = uuid4().hex
        row = await one(
            "INSERT INTO users(username,email,password_hash) VALUES (:name,:email,'unused') RETURNING id",
            name=name,
            email=name + "@example.org",
        )
        async with AsyncPostgresSaver.from_conn_string(
            settings.db.checkpointer_url
        ) as saver:
            await saver.setup()
            await self.exercise(saver, row["id"], True)

    async def exercise(self, saver, uid, approve):
        from app.modules.auth import one

        graph = await init_insurance_agent(saver, AsyncMock(), Model())
        thread = uuid4()
        if approve:
            await one(
                "INSERT INTO chat_threads(id,user_id) VALUES (:k,:uid) RETURNING id",
                k=thread,
                uid=uid,
            )
        service = ChatService(None, graph)
        service.context = {
            "services": MagicMock(),
            "thread": str(thread),
            "user": {"id": uid},
        }
        ids = [uuid4(), uuid4()]
        results = [
            dict(
                document_id=k,
                filename="test.pdf",
                version=1,
                degraded=False,
                findings=[dict(page=2, summary="Test", quote="Sample wording")],
            )
            for k in ids
        ]
        with (
            patch(
                "app.agents.supervisor.analyze",
                new=AsyncMock(return_value={"results": results}),
            ),
            patch(
                "app.agents.supervisor.versions",
                new=AsyncMock(return_value=[SimpleNamespace(version=1)] * 2),
            ),
            patch(
                "app.agents.provider.provider",
                new=AsyncMock(return_value={"items": ["Receipt"]}),
            ),
        ):
            request = ChatRequest(
                thread_id=thread,
                message="Compare and prepare a claim",
                draft_requested=True,
                document_ids=ids,
            )
            events = [e async for e in service.chat_stream(request)]
            self.assertIn("approval", [e.event for e in events])
            self.assertTrue(
                any(
                    "Comparison" in str(e.data) and "Claim" in str(e.data)
                    for e in events
                )
            )
            service.agent = await init_insurance_agent(saver, AsyncMock(), Model())
            item = await service.review(thread)
            decision = Decision(
                thread_id=thread, action_id=item["action_id"], approved=approve
            )
            result = await service.resume(decision)
            self.assertIn("saved" if approve else "cancelled", result["message"])
            with self.assertRaises(HTTPException):
                await service.resume(decision)
            if approve:
                row = await one(
                    "SELECT count(*) AS n FROM claim_drafts WHERE thread_id=:k AND user_id=:uid",
                    k=thread,
                    uid=uid,
                )
                self.assertEqual(row["n"], 1)
