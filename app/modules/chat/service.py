from fastapi.sse import ServerSentEvent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat.schema import ChatRequest
from app.modules.chat_thread.exceptions import ChatThreadNotFound
from app.modules.chat_thread.repository import ChatThreadRepository


class ChatService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.agent = agent
        self.repository = ChatThreadRepository(session)

    async def require_owner(self, request: ChatRequest, user_id: int):
        async with self.repository.session.begin():
            if not await self.repository.required_owner(user_id, request.thread_id):
                raise ChatThreadNotFound()

    async def chat_stream(self, request: ChatRequest):
        config = {"configurable": {"thread_id": str(request.thread_id)}}
        async for message, metadata in self.agent.astream(
            {"messages": [HumanMessage(request.message)]},
            config,
            stream_mode="messages",
        ):
            if (
                isinstance(message, AIMessage)
                and message.text
                and not message.tool_calls
            ):
                yield ServerSentEvent(data=message.text, event="message")
        yield ServerSentEvent(data="END", event="done")
