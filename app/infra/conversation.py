from contextlib import asynccontextmanager
from fastapi import HTTPException
from app.infra.security import cache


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
