import os
import unittest
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

for name in [
    "DB_PASSWORD",
    "DEEPSEEK_API_KEY",
    "EMBEDDING_API_KEY",
    "RERANKER_API_KEY",
    "APP_NAME",
]:
    os.environ.setdefault(name,"offline")
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.orchestrator import init_insurance_agent
from app.core.config import settings
from app.main import app
from app.modules.chat.service import ChatRequest, ChatService
from app.modules.chat_thread.exceptions import ChatThreadNotFound
from app.modules.chat_thread.service import ChatThreadService
from app.modules.product.service import ProductService


class Tests(unittest.IsolatedAsyncioTestCase):
    def test_config(self):
        self.assertTrue(settings.db.checkpointer_url.endswith("/" + settings.db.name))
        self.assertTrue(settings.rag.embedding_model)

    def test_schema(self):
        paths = app.openapi()["paths"]
        for route in [
            "/api/v1/chat-threads/{thread_id}/messages",
            "/api/v1/products/candidates",
        ]:
            self.assertNotIn("requestBody", paths[route]["get"])

    async def test_products(self):
        s = ProductService(None)
        s.repository = AsyncMock()
        await s.list_products()
        s.repository.query_by_category.assert_awaited_once_with(None)

    async def test_history(self):
        key = uuid4()
        s = ChatThreadService(None, AsyncMock())
        s.repository = AsyncMock()
        s.agent.aget_state.return_value.values = {
            "messages": [HumanMessage("Hello"), AIMessage("Welcome")]
        }
        result = await s.get_chat_history(2, key)
        s.repository.required_owner.assert_awaited_once_with(2, key)
        self.assertEqual([m.role for m in result.messages], ["user", "assistant"])

    async def test_denied(self):
        s = ChatThreadService(None, AsyncMock())
        s.repository = AsyncMock()
        s.repository.required_owner.return_value = None
        with self.assertRaises(ChatThreadNotFound):
            await s.get_chat_history(3, uuid4())
        s.agent.aget_state.assert_not_called()

    async def test_delete(self):
        s = ChatThreadService(MagicMock(), MagicMock())
        s.agent.checkpointer = AsyncMock()
        s.repository = AsyncMock()
        key = uuid4()
        await s.remove(1, key)
        s.agent.checkpointer.adelete_thread.assert_awaited_once_with(str(key))
        s.repository.delete.assert_awaited_once()

    async def test_greeting(self):
        graph = await init_insurance_agent(InMemorySaver(), AsyncMock())
        req = ChatRequest(thread_id=uuid4(), message="Hello!")
        events = [e async for e in ChatService(None, graph).chat_stream(req)]
        self.assertEqual([e.event for e in events], ["message", "done"])
        self.assertIn("Canadian", events[0].data)


class Documents(unittest.IsolatedAsyncioTestCase):
    async def test_split(self):
        from app.rag.pipeline import Product, RagPipeline

        parents, children = RagPipeline(MagicMock())._split_documents(
            "# PDF page 2\n" + "Canadian dental benefits. " * 60,
            Product(id=1, clause_name="test.pdf"),
        )
        self.assertGreater(len(children), 1)
        self.assertEqual(parents[0].section_path, ["PDF page 2"])
        self.assertTrue(
            all(c.metadata["parent_id"] == str(parents[0].id) for c in children)
        )

    async def test_html(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from app.rag.pipeline import RagPipeline

        with TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.pdf"
            path.write_text("<html>challenge</html>")
            with self.assertRaises(ValueError):
                await RagPipeline(MagicMock())._parse_document(path)

    async def test_chat_access(self):
        from app.modules.chat.router import get_chat_service

        session = MagicMock()
        session.scalar = AsyncMock(return_value=None)
        with self.assertRaises(ChatThreadNotFound):
            await get_chat_service(
                ChatRequest(thread_id=uuid4(), message="Hello"),
                MagicMock(),
                42,
                session,
            )
