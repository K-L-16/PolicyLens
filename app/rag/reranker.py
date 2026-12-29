import cohere
import httpx
from langchain_core.documents import Document

from app.core.config import settings
from app.infra.retry import read_retry
from app.infra.telemetry import observed


class CohereReranker:
    def __init__(self):

        self._http_client = httpx.AsyncClient(timeout=30.0)

        self._client = cohere.AsyncClientV2(
            api_key=settings.rag.reranker_api_key,
            httpx_client=self._http_client,
        )

        self._model = settings.rag.reranker_model

    async def rerank(self, query, documents, top_n):
        return [d for d, _ in await self.scored(query, documents, top_n)]

    @observed("scored")
    @read_retry(11)
    async def scored(
        self,
        query: str,
        documents: list[Document],
        top_n: int,
    ) -> list[tuple[Document, float]]:

        if not documents or top_n <= 0:
            return []

        response = await self._client.rerank(
            model=self._model,
            query=query,
            documents=[document.page_content for document in documents],
            top_n=min(top_n, len(documents)),
        )

        return [
            (documents[result.index], result.relevance_score)
            for result in response.results
        ]

    async def close(self) -> None:
        await self._http_client.aclose()
