import logging
from contextlib import AsyncExitStack, asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.exceptions import ApplicationError
from app.core.logging import configure_logging, get_logger
from app.infra.security import Security
from app.infra.telemetry import TraceMiddleware
from app.modules.auth import router as auth_router
from app.modules.chat.router import router as chat_router
from app.modules.chat_thread.router import router as chat_thread_router
from app.modules.documents.router import router as library_router
from app.modules.product.router import router as product_router

# 日志配置
configure_logging(settings.logging.level)

# 获取日志记录器
logger = get_logger(__name__)


# 初始化生命周期钩子
@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("Starting service")

    from app.agents.orchestrator import init_insurance_agent
    from app.infra.checkpointer import (
        close_checkpointer,
        init_checkpointer,
    )
    from app.infra.database import (
        check_database,
        close_database,
    )
    from app.rag.factory import (
        close_vector_store,
        create_vector_store,
    )
    from app.rag.reranker import CohereReranker
    from app.rag.retriever import ParentChunkRetriever

    async with AsyncExitStack() as stack:
        app.state.security = Security()
        app.state.redis = Redis.from_url(
            app.state.security.redis_url,
            decode_responses=True,
            socket_timeout=3,
            socket_connect_timeout=3,
        )
        stack.push_async_callback(app.state.redis.aclose)
        await app.state.redis.ping()
        # 1. 初始化数据库
        stack.push_async_callback(close_database)
        await check_database()

        # 2. 初始化 Checkpointer
        stack.push_async_callback(close_checkpointer)
        checkpointer = await init_checkpointer()

        # 3. 初始化 Vector Store
        vector_store = create_vector_store()
        from app.modules.documents.storage import files

        app.state.files = files()
        app.state.library_store = create_vector_store("_documents")
        stack.push_async_callback(close_vector_store, app.state.library_store)

        stack.push_async_callback(
            close_vector_store,
            vector_store,
        )

        # 4. 初始化 Cohere Reranker
        reranker = CohereReranker()
        app.state.library_ranker = reranker
        from langchain.chat_models import init_chat_model

        app.state.library_model = init_chat_model(
            settings.llm.chat_model,
            api_key=settings.llm.api_key,
            timeout=45,
            max_retries=0,
        )

        stack.push_async_callback(reranker.close)

        # 5. 初始化 Retriever
        retriever = ParentChunkRetriever(
            vector_store=vector_store,
            reranker=reranker,
        )

        # 6. 初始化 Agent，并保存到 app.state
        app.state.agent = await init_insurance_agent(
            checkpointer=checkpointer,
            retriever=retriever,
            model=app.state.library_model,
        )

        logger.info("Service ready")

        try:
            yield

        finally:
            logger.info("Stopping service")

    logger.info("Resources released")


# 初始化 FastAPI
app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan,
)


# 注册产品路由

for router in (
    library_router,
    auth_router,
    product_router,
    chat_thread_router,
    chat_router,
):
    app.include_router(router)


app.add_middleware(TraceMiddleware)


@app.exception_handler(RedisError)
async def unavailable(request: Request, exc: RedisError):
    return JSONResponse(
        status_code=503, content={"detail": "Session service unavailable"}
    )


@app.get("/healthy", summary="Health check", tags=["Health Check"])
async def health_check() -> dict[str, str]:
    """Return service health."""

    logger.info("Health check endpoint called")

    return {"status": "ok"}


# 统一处理异常信息
@app.exception_handler(ApplicationError)
def handle_exception(request: Request, exc: ApplicationError):

    logging.error(f"Failed request {request.url} error: {exc}")

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.code,
            "message": exc.message,
        },
    )


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=False,
        loop="asyncio",
    )
