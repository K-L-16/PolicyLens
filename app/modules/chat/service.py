from fastapi.sse import ServerSentEvent
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat.schema import ChatRequest
from app.modules.chat_thread.exceptions import ChatThreadNotFound
from app.modules.chat_thread.repository import ChatThreadRepository


class ChatService:

    def __init__(self,session:AsyncSession,agent: CompiledStateGraph):
        self.agent = agent
        self.repository = ChatThreadRepository(session)

    async def chat_stream(self, request: ChatRequest,user_id:int):
        "实现agent六十对话的函数"

        #1. 校验，判断当前用户是否有权限访问当前会话
        chat_thread = await self.repository.required_owner(user_id, request.thread_id)
        if not chat_thread:
            raise ChatThreadNotFound()
        #1.组织消息
        _input = {"messages":[HumanMessage(request.message)]}
        #2.组织config，实现绘画以及
        _config = {"configurable":{"thread_id":request.thread_id}}
        #3.调用agent的ainvoke方法，传入消息和config
        stream = await self.agent.astream_events(
            _input,
            _config,
            version="v3"
        )

        async for event in stream:
            method = event["method"]

            if method == "messages":
                data = event["params"]["data"][0]

                if isinstance(data, AIMessage):
                    yield ServerSentEvent(
                        data=data.text,
                        event="message"
                    )

                elif data.get("delta") and data["delta"].get("text"):
                    yield ServerSentEvent(
                        data=data["delta"]["text"],
                        event="message"
                    )

        yield ServerSentEvent(data="END", event="done")
