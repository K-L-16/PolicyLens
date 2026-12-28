
from langchain_milvus import Milvus

from app.infra.database import AsyncSessionFactory

from .models import ParentChunk
from .repository import ParentChunkRepository
from .reranker import CohereReranker


class ParentChunkRetriever:

    def __init__(
        self,
        vector_store: Milvus,
        reranker: CohereReranker,
    ):
        self.vector_store = vector_store
        self.reranker = reranker

    async def retrieve(
        self,
        query: str,
        k: int,
        product_id: int,
    ) -> list[ParentChunk]:

        if k <= 0:
            return []

        # 1. Hybrid search and RRF fusion
        candidate_chunks = (
            await self.vector_store.asimilarity_search(
                query=query,
                k=max(20, k),
                expr=f"product_id == {product_id}",
                ranker_type="rrf",
                ranker_params={"k": 60},
            )
        )

        if not candidate_chunks:
            return []

        # 2. Semantic reranking using Cohere
        child_chunks = await self.reranker.rerank(
            query=query,
            documents=candidate_chunks,
            top_n=k,
        )

        # 3. Deduplicate parent IDs while preserving order
        parent_ids = list(dict.fromkeys(
            str(child_chunk.metadata["parent_id"])
            for child_chunk in child_chunks
            if child_chunk.metadata.get("parent_id")
        ))

        if not parent_ids:
            return []

        # 4. Retrieve parent chunks from PostgreSQL
        async with AsyncSessionFactory() as session:
            repo = ParentChunkRepository(session)

            parents = await repo.query_by_ids(parent_ids)

        # 5. Build parent ID mapping
        parent_id_dict = {
            str(parent.id): parent
            for parent in parents
        }

        # 6. Preserve reranking order
        parent_chunks = [
            parent_id_dict[parent_id]
            for parent_id in parent_ids
            if parent_id in parent_id_dict
        ]

        return parent_chunks
