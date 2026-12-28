from decimal import Decimal

from pydantic import BaseModel
from websockets.legacy.framing import serialize_close

from app.infra.database import AsyncSessionFactory
from app.modules.product.models import Product
from app.modules.product.schemas import ProductResponse
from app.modules.product.service import ProductService


async def query_candidate_products(
        categories: list[str],
        premium_min: Decimal | None = None,
        limit_per_category: int = 5,
):
    """根据险种和保费条件查询可用于推荐的候选保险产品。

    当用户咨询具体保险产品或需要保险产品推荐时使用。

    Args:
        categories: 产品分类列表，可选值为 medical、
            critical_illness、life、accident。
        premium_min: 最低保费上限，可选参数，只返回最低保费小于该值的产品。
        limit_per_category: 每个险种最多返回的产品数量，可选参数，默认5。
    """
    async with AsyncSessionFactory() as session:
        #1.出啊hi话service
        service = ProductService(session)
        #2.调用service，得到候选产品
        products:list[Product] = await service.list_candidates(
            categories,
            premium_min,
            limit_per_category
        )
        #3.返回给ai,最好吧product处理成json返回
        # 3. 返回给AI，最好把Product处理成json返回
        return [ProductResponse.model_validate(product).model_dump_json() for product in products]

from langchain_core.tools import tool

from app.rag.retriever import ParentChunkRetriever

def create_insurance_clause_tool(
        retriever: ParentChunkRetriever,
):
    @tool
    async def retrieve_insurance_clause(
            query: str,
            product_id: int,
    ) -> str:
        """查询指定保险产品的条款内容。

        Args:
            query: 需要从保险条款中查询的问题。
            product_id: 保险产品ID。
        """

        chunks = await retriever.retrieve(
            query=query,
            k=5,
            product_id=product_id,
        )

        if not chunks:
            return "没有查询到相关保险条款。"

        return "\n\n".join(
            f"章节: {' > '.join(chunk.section_path)}\n"
            f"内容: {chunk.content}"
            for chunk in chunks
        )

    return retrieve_insurance_clause


