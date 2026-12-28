
import asyncio

from app.core.logging import get_logger

from app.infra.database import (
    AsyncSessionFactory,
    close_database,
)

from app.modules.product.service import ProductService

from app.rag.factory import (
    create_vector_store,
    close_vector_store,
)

from app.rag.pipeline import RagPipeline


logger = get_logger(__name__)


async def main() -> None:

    vector_store = None

    try:
        # 1. Initialize vector store
        vector_store = create_vector_store()

        # 2. Initialize ingestion pipeline
        pipeline = RagPipeline(vector_store)

        # 3. Load insurance products
        async with AsyncSessionFactory() as session:

            service = ProductService(session)

            products = await service.list_products()

        logger.info(f"查询到 {len(products)} 个产品")

        # 4. Build knowledge base
        for product in products:

            logger.info(
                f"正在构建知识库: {product.name}"
            )

            await pipeline.ingest(product)

            logger.info(
                f"完成: {product.name}"
            )

        logger.info("RAG 知识库构建完毕")

    finally:
        try:
            if vector_store is not None:
                await close_vector_store(vector_store)

        finally:
            await close_database()


if __name__ == "__main__":
    asyncio.run(main())
