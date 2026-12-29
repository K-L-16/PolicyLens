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
