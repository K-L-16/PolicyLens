from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from app.infra.database import AsyncSessionFactory
from app.infra.security import cache
from app.modules.auth import admin, principal, one

router = APIRouter(prefix="/api/v1", tags=["Policy library"])


class ProductInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    insurer: str = Field(min_length=1, max_length=120)
    category: Literal["medical", "life", "accident", "critical_illness"]
    description: str | None = None


@router.post("/admin/products", status_code=201, dependencies=[Depends(admin)])
async def create_product(data: ProductInput, request: Request):
    result = await one(
        """INSERT INTO products(name,insurer,category,description,clause_name)
 VALUES(:name,:insurer,:category,:description,'') RETURNING id,name""",
        **data.model_dump(),
    )
    await cache(request).incr("products:version")
    return result


@router.patch("/admin/products/{key}", dependencies=[Depends(admin)])
async def change_product(key: int, data: ProductInput, request: Request):
    result = await one(
        """UPDATE products SET name=:name,insurer=:insurer,category=:category,
 description=:description,updated_at=now() WHERE id=:key RETURNING id,name""",
        key=key,
        **data.model_dump(),
    )
    if not result:
        raise HTTPException(404, "Unknown product")
    await cache(request).incr("products:version")
    return result


async def listing(uid, public):
    condition = (
        "d.product_id IS NOT NULL"
        if public
        else "d.product_id IS NULL AND d.owner_id=:uid"
    )
    async with AsyncSessionFactory() as db:
        return (
            (
                await db.execute(
                    text(f"""SELECT d.id,d.product_id,v.version,v.filename,v.state,v.pages,v.created_at
 FROM documents d JOIN document_versions v ON d.id=v.document_id
 WHERE {condition} ORDER BY v.created_at DESC"""),
                    dict(uid=uid),
                )
            )
            .mappings()
            .all()
        )


@router.get("/documents")
async def private(u=Depends(principal)):
    return await listing(u["id"], False)


@router.get("/admin/documents", dependencies=[Depends(admin)])
@router.get("/public/documents")
async def public(u=Depends(principal)):
    return await listing(u["id"], True)


import asyncio
from urllib.parse import quote
from fastapi import UploadFile, Response, Query
from .service import authorize, ingest, lock, row


async def upload(request, u, file, **kwargs):
    data = await file.read(12 * 1024 * 1024 + 1)
    return await ingest(
        request.app.state, u, data, file.filename or "policy.pdf", **kwargs
    )


@router.post("/documents")
async def create(request: Request, file: UploadFile, u=Depends(principal)):
    return await upload(request, u, file)


@router.post("/admin/products/{product}/documents")
async def publish(product: int, request: Request, file: UploadFile, u=Depends(admin)):
    return await upload(request, u, file, product=product)


@router.post("/documents/{key}/versions")
async def revise(key: UUID, request: Request, file: UploadFile, u=Depends(principal)):
    return await upload(request, u, file, key=key)


@router.get("/documents/{key}")
async def detail(key: UUID, u=Depends(principal)):
    async with AsyncSessionFactory() as db:
        await authorize(db, key, u)
        return (
            (
                await db.execute(
                    text(
                        "SELECT version,filename,state,pages,created_at FROM document_versions WHERE document_id=:id ORDER BY version DESC"
                    ),
                    dict(id=key),
                )
            )
            .mappings()
            .all()
        )


async def original(key, u, request, version=None, write=False):
    async with AsyncSessionFactory() as db:
        await authorize(db, key, u, write)
        item = await row(
            db,
            """SELECT id,filename FROM document_versions WHERE document_id=:key
   AND ((CAST(:v AS int) IS NULL AND state='ready') OR (version=:v AND state IN ('ready','archived')))""",
            key=key,
            v=version,
        )
        if not item:
            raise HTTPException(404, "No published version")
        return item.filename, await asyncio.to_thread(
            request.app.state.files.get, item.id
        )


@router.get("/documents/{key}/download")
async def download(
    key: UUID,
    request: Request,
    version: int | None = Query(None, gt=0),
    u=Depends(principal),
):
    name, data = await original(key, u, request, version)
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": "inline; filename*=UTF-8''" + quote(name, safe=""),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/admin/documents/{key}/reindex", dependencies=[Depends(admin)])
@router.post("/documents/{key}/reindex")
async def reindex(key: UUID, request: Request, u=Depends(principal)):
    name, data = await original(key, u, request, write=True)
    return await ingest(request.app.state, u, data, name, key=key, force=True)


@router.delete("/admin/documents/{key}", status_code=204, dependencies=[Depends(admin)])
@router.delete("/documents/{key}", status_code=204)
async def remove(key: UUID, request: Request, u=Depends(principal)):
    async with AsyncSessionFactory.begin() as db:
        await lock(db, key)
        await authorize(db, key, u, True)
        items = (
            (
                await db.execute(
                    text(
                        "SELECT *,created_at<now()-interval '15 minutes' AS stale FROM document_versions WHERE document_id=:key"
                    ),
                    dict(key=key),
                )
            )
            .mappings()
            .all()
        )
        if any(i.state == "indexing" and not i.stale for i in items):
            raise HTTPException(409, "Indexing in progress")
        store = request.app.state.library_store
        if await asyncio.to_thread(store.client.has_collection, store.collection_name):
            for item in items:
                if not await asyncio.to_thread(
                    store.delete, expr=f'build == "{item.build.hex}"'
                ):
                    raise HTTPException(503, "Index deletion incomplete. Retry.")
        for item in items:
            await asyncio.to_thread(request.app.state.files.remove, item.id)
        await db.execute(text("DELETE FROM documents WHERE id=:key"), dict(key=key))


from .search import Question, analyze
from app.infra.security import limit


@router.post("/library/analyze")
async def research(q: Question, request: Request, u=Depends(principal)):
    state = request.app.state
    await limit(state.redis, f"chat:{u['id']}", state.security.chat_per_minute)
    return await analyze(state, q, u)
