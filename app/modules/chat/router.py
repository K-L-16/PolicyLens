from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.infra.security import cache, limit
from app.modules.auth import current_id
from app.modules.documents.search import versions
from app.modules.chat.schema import ChatRequest, Decision
from ...infra.database import get_session, AsyncSessionFactory
from .service import ChatService

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


@asynccontextmanager
async def exclusive(request, key):
    lock = cache(request).lock(
        f"graph:{key}", timeout=120, blocking=False, thread_local=False
    )
    if not await lock.acquire():
        raise HTTPException(409, "Conversation busy")
    try:
        yield
    finally:
        if await lock.owned():
            await lock.release()


async def authorized(request, http_request, user_id, session):
    service = ChatService(session, http_request.app.state.agent)
    await service.require_owner(request, user_id)
    await limit(
        cache(http_request),
        f"chat:{user_id}",
        http_request.app.state.security.chat_per_minute,
    )
    service.context = dict(
        user=dict(id=user_id),
        services=http_request.app.state,
        thread=str(request.thread_id),
    )
    return service


async def get_chat_service(
    request: ChatRequest,
    http_request: Request,
    user_id: Annotated[int, Depends(current_id)],
    session: AsyncSession = Depends(get_session),
):
    service = await authorized(request, http_request, user_id, session)
    if request.document_ids:
        await versions(request.document_ids, service.context["user"])
    if request.draft_requested and not request.document_ids:
        raise HTTPException(422, "Select a document to prepare a draft")
    return service


async def locked(
    request: ChatRequest,
    http_request: Request,
    service: ChatService = Depends(get_chat_service),
):
    async with exclusive(http_request, request.thread_id):
        if hasattr(service.agent, "aget_state"):
            if await service.review(request.thread_id):
                raise HTTPException(409, "Review the pending draft first")
        else:
            service.context = None
        yield service


@router.post("", response_class=EventSourceResponse)
async def chat(request: ChatRequest, service: ChatService = Depends(locked)):
    async for sse in service.chat_stream(request):
        yield sse


@router.post("/resume")
async def resume(
    decision: Decision,
    request: Request,
    user_id: int = Depends(current_id),
    session: AsyncSession = Depends(get_session),
):
    async with exclusive(request, decision.thread_id):
        service = await authorized(decision, request, user_id, session)
        return await service.resume(decision)


@router.get("/{key}/approval")
async def review(
    key: UUID,
    request: Request,
    user_id: int = Depends(current_id),
    session: AsyncSession = Depends(get_session),
):
    service = ChatService(session, request.app.state.agent)
    if not await service.repository.required_owner(user_id, key):
        raise HTTPException(404, "Conversation not found")
    return await service.review(key)


@router.get("/{key}/drafts")
async def drafts(key: UUID, user_id: int = Depends(current_id)):
    async with AsyncSessionFactory() as db:
        return (
            (
                await db.execute(
                    text(
                        "SELECT action_id,body,created_at FROM claim_drafts WHERE thread_id=:key AND user_id=:uid ORDER BY created_at DESC"
                    ),
                    dict(key=key, uid=user_id),
                )
            )
            .mappings()
            .all()
        )
