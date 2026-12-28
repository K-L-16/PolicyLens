
from langchain_milvus import Milvus, BM25BuiltInFunction
from langchain_openai import OpenAIEmbeddings

from app.core.config import settings


def create_vector_store() -> Milvus:

    embeddings = OpenAIEmbeddings(
        model=settings.rag.embedding_model,
        base_url=settings.rag.embedding_base_url,
        api_key=settings.rag.embedding_api_key,
        check_embedding_ctx_length=False,
    )

    return Milvus(
        embedding_function=embeddings,
        collection_name="insurance_collection",
        builtin_function=BM25BuiltInFunction(
            analyzer_params={"type": "chinese"}
        ),
        vector_field=["dense", "sparse"],
        connection_args={
            "uri": settings.rag.url
        },
        auto_id=True,
    )


async def close_vector_store(vector_store: Milvus) -> None:

    try:
        async_client = getattr(
            vector_store,
            "_async_milvus_client",
            None,
        )

        if async_client is not None:
            await async_client.close()

    finally:
        vector_store.client.close()
