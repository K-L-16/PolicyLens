from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.product.schemas import ProductResponse
from app.modules.product.service import ProductService

router = APIRouter(prefix="/api/v1/products", tags=["Products"])


def get_product_service(session: AsyncSession = Depends(get_session)):
    """依赖注入，获取产品服务实例"""
    service = ProductService(session)
    yield service


@router.get("", response_model=list[ProductResponse])
async def list_products(
    category: str | None = None, service: ProductService = Depends(get_product_service)
) -> list[ProductResponse]:
    # 1.调用service方法查询产品列表
    products = await service.list_products(category)
    # 2.返回结果
    return products


@router.get("/candidates", response_model=list[ProductResponse])
async def list_candidates(
    categories: list[str] = Query(min_length=1),
    premium_min: Decimal | None = None,
    limit_per_category: int = Query(5, ge=1, le=50),
    service: ProductService = Depends(get_product_service),
) -> list[ProductResponse]:
    return await service.list_candidates(
        categories=categories,
        premium_min=premium_min,
        limit_per_category=limit_per_category,
    )
