from typing import Annotated

from fastapi import APIRouter, Depends, Request, Header
from langchain_core.messages import ChatMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat.schema import ChatRequest
from .service import ChatService
from ...infra.database import get_session
from fastapi.sse import EventSourceResponse,ServerSentEvent

router = APIRouter(
    prefix="/api/v1/chat",
    tags=["ai聊天相关接口"]
)

def get_chat_service(http_request:Request, session: AsyncSession = Depends(get_session)):
    agent = http_request.app.state.agent
    return ChatService(session, agent)

@router.post("",response_class=EventSourceResponse)
async def chat(
        request:ChatRequest,
        user_id: Annotated[int, Header(alias="x-user-id")],
        service: ChatService = Depends(get_chat_service)
):
    #generator,用yield不断生成内容，生成动态列表
    async for sse in service.chat_stream(request,user_id):
        yield sse