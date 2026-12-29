from app.infra.telemetry import Usage
import asyncio

from fastapi import HTTPException
from fastapi.sse import ServerSentEvent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat.schema import ChatRequest
from app.modules.chat_thread.exceptions import ChatThreadNotFound
from app.modules.chat_thread.repository import ChatThreadRepository


def config(key):
    return {
        "configurable": {"thread_id": str(key)},
        "recursion_limit": 24,
        "callbacks": [Usage()],
    }


def pending(snapshot):
    return next((i.value for t in snapshot.tasks for i in t.interrupts), None)


class ChatService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.agent = agent
        self.repository = ChatThreadRepository(session)
        self.context = None

    async def require_owner(self, request, user_id):
        async with self.repository.session.begin():
            if not await self.repository.required_owner(user_id, request.thread_id):
                raise ChatThreadNotFound()

    async def review(self, key):
        return pending(await self.agent.aget_state(config(key)))

    async def resume(self, decision):
        key = decision.thread_id
        snapshot = await self.agent.aget_state(config(key))
        item = pending(snapshot)
        if not item or item["action_id"] != str(decision.action_id):
            raise HTTPException(409, "No matching pending approval")
        if decision.approved:
            from app.agents.supervisor import check_versions

            try:
                await check_versions(snapshot.values, self.context["user"])
            except ValueError as exc:
                raise HTTPException(
                    409, "Document changed. Discard this draft and start again."
                ) from exc
        async with asyncio.timeout(30):
            result = await self.agent.ainvoke(
                Command(resume=decision.model_dump(mode="json")),
                config(key),
                context=self.context,
            )
        return {"message": result["messages"][-1].text}

    async def chat_stream(self, request: ChatRequest):
        graph_input = dict(
            messages=[HumanMessage(request.message)],
            document_ids=list(map(str, request.document_ids)),
            draft_requested=request.draft_requested,
        )
        kwargs = {"context": self.context} if self.context else {}
        try:
            async with asyncio.timeout(90):
                async for message, metadata in self.agent.astream(
                    graph_input,
                    config(request.thread_id),
                    stream_mode="messages",
                    **kwargs,
                ):
                    if metadata.get("langgraph_node") in {
                        "supervisor",
                        "research",
                        "compact",
                        "specialist_comparison",
                        "specialist_recommendation",
                        "specialist_claim",
                    }:
                        continue
                    if (
                        isinstance(message, AIMessage)
                        and message.text
                        and not message.tool_calls
                    ):
                        yield ServerSentEvent(data=message.text, event="message")
                if self.context:
                    item = await self.review(request.thread_id)
                    if item:
                        yield ServerSentEvent(data=item, event="approval")
        except Exception:
            import logging

            logging.getLogger(__name__).warning("Chat workflow failed")
            yield ServerSentEvent(
                data="Workflow interrupted. Reload the conversation before retrying.",
                event="error",
            )
            return
        yield ServerSentEvent(data="END", event="done")
