from app.infra.conversation import exclusive
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.auth import current_id

from .schemas import ChatHistoryResponse, ChatThreadCreate, ChatThreadResponse
from .service import ChatThreadService

router = APIRouter(prefix="/api/v1/chat-threads", tags=["Conversations"])


def get_service(request: Request, session: AsyncSession = Depends(get_session)):
    agent = request.app.state.agent
    return ChatThreadService(session, agent)


@router.post("", response_model=ChatThreadResponse)
async def create_chat_thread(
    request: ChatThreadCreate,
    user_id: Annotated[int, Depends(current_id)],
    service: ChatThreadService = Depends(get_service),
):
    # 创建会话
    return await service.add(user_id, request.title)


@router.get("", response_model=list[ChatThreadResponse])
async def list_by_user(
    user_id: Annotated[int, Depends(current_id)],
    service: ChatThreadService = Depends(get_service),
):
    """List conversations"""

    return await service.list_by_user(user_id)


@router.patch("/{thread_id}", response_model=ChatThreadResponse)
async def rename(
    thread_id: UUID,
    request: ChatThreadCreate,
    user_id: Annotated[int, Depends(current_id)],
    service: ChatThreadService = Depends(get_service),
):
    """Rename conversation"""

    return await service.rename(user_id, thread_id, request.title)


@router.get("/{thread_id}/messages", response_model=ChatHistoryResponse)
async def get_chat_history(
    thread_id: UUID,
    user_id: Annotated[int, Depends(current_id)],
    service: ChatThreadService = Depends(get_service),
):
    """Get conversation history"""

    return await service.get_chat_history(user_id, thread_id)


@router.delete(
    "/{thread_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_chat_thread(
    request: Request,
    thread_id: UUID,
    user_id: Annotated[int, Depends(current_id)],
    service: ChatThreadService = Depends(get_service),
) -> Response:
    """Delete conversation"""

    async with exclusive(request, thread_id):
        await service.remove(user_id, thread_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
