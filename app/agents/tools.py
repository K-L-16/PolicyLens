from decimal import Decimal

from langchain_core.tools import tool

from app.infra.database import AsyncSessionFactory
from app.modules.product.models import Product
from app.modules.product.schemas import ProductResponse
from app.modules.product.service import ProductService
from app.rag.retriever import ParentChunkRetriever


async def query_candidate_products(
    categories: list[str],
    premium_min: Decimal | None = None,
    limit_per_category: int = 5,
):
    """Find active Canadian products by category (medical, dental, life, accident, critical_illness). premium_min is an exclusive ceiling on starting premiums."""
    if not 1 <= limit_per_category <= 50 or not 1 <= len(categories) <= 10:
        raise ValueError("Invalid candidate limits")
    async with AsyncSessionFactory() as session:
        # 1.出啊hi话service
        service = ProductService(session)
        # 2.调用service，得到候选产品
        products: list[Product] = await service.list_candidates(
            categories, premium_min, limit_per_category
        )
        # 3.返回给ai,最好吧product处理成json返回
        # 3. 返回给AI，最好把Product处理成json返回
        return [
            ProductResponse.model_validate(product).model_dump_json()
            for product in products
        ]


def create_insurance_clause_tool(
    retriever: ParentChunkRetriever,
):
    @tool
    async def retrieve_insurance_clause(
        query: str,
        product_id: int,
    ) -> str:
        """Retrieve supporting sections for one verified product ID and question."""

        chunks = await retriever.retrieve(
            query=query,
            k=5,
            product_id=product_id,
        )

        if not chunks:
            return "No matching policy evidence found."

        return "\n\n".join(
            f"Policy {product_id} | {chunk.clause_name} | Section: {' > '.join(chunk.section_path)}\n"
            f"Text: {chunk.content}"
            for chunk in chunks
        )

    return retrieve_insurance_clause
