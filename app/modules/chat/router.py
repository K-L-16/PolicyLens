from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.security import cache, limit
from app.modules.auth import current_id
from app.modules.chat.schema import ChatRequest

from ...infra.database import get_session
from .service import ChatService

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


async def get_chat_service(
    request: ChatRequest,
    http_request: Request,
    user_id: Annotated[int, Depends(current_id)],
    session: AsyncSession = Depends(get_session),
):
    agent = http_request.app.state.agent
    service = ChatService(session, agent)
    await service.require_owner(request, user_id)
    await limit(
        cache(http_request),
        f"chat:{user_id}",
        http_request.app.state.security.chat_per_minute,
    )
    return service


@router.post("", response_class=EventSourceResponse)
async def chat(request: ChatRequest, service: ChatService = Depends(get_chat_service)):
    async for sse in service.chat_stream(request):
        yield sse
