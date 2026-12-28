from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat.schema import ChatRequest

from ...infra.database import get_session
from .service import ChatService

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


async def get_chat_service(
    request: ChatRequest,
    http_request: Request,
    user_id: Annotated[int, Header(alias="x-user-id")],
    session: AsyncSession = Depends(get_session),
):
    agent = http_request.app.state.agent
    service = ChatService(session, agent)
    await service.require_owner(request, user_id)
    return service


@router.post("", response_class=EventSourceResponse)
async def chat(request: ChatRequest, service: ChatService = Depends(get_chat_service)):
    async for sse in service.chat_stream(request):
        yield sse
