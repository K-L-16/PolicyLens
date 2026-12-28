
from contextlib import asynccontextmanager, AsyncExitStack

import logging
import uvicorn

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.exceptions import ApplicationError
from app.core.logging import configure_logging, get_logger
from app.core.config import settings


# 日志配置
configure_logging(settings.logging.level)

# 获取日志记录器
logger = get_logger(__name__)


# 初始化生命周期钩子
@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("项目启动中，正在初始化...")

    from app.infra.database import (
        check_database,
        close_database,
    )

    from app.infra.checkpointer import (
        init_checkpointer,
        close_checkpointer,
    )

    from app.rag.factory import (
        create_vector_store,
        close_vector_store,
    )

    from app.rag.reranker import CohereReranker
    from app.rag.retriever import ParentChunkRetriever
    from app.agents.orchestrator import init_insurance_agent

    async with AsyncExitStack() as stack:

        # 1. 初始化数据库
        stack.push_async_callback(close_database)
        await check_database()

        # 2. 初始化 Checkpointer
        stack.push_async_callback(close_checkpointer)
        checkpointer = await init_checkpointer()

        # 3. 初始化 Vector Store
        vector_store = create_vector_store()

        stack.push_async_callback(
            close_vector_store,
            vector_store,
        )

        # 4. 初始化 Cohere Reranker
        reranker = CohereReranker()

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
        )

        logger.info("项目初始化完成")

        try:
            yield

        finally:
            logger.info("项目关闭中，正在释放资源...")

    logger.info("项目资源释放完成")


# 初始化 FastAPI
app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan,
)


# 注册产品路由
from app.modules.product.router import router as product_router

app.include_router(product_router)


# 注册会话路由
from app.modules.chat_thread.router import router as chat_thread_router

app.include_router(chat_thread_router)


# 注册聊天路由
from app.modules.chat.router import router as chat_router

app.include_router(chat_router)


# 健康检查接口
@app.get("/healthy", summary="健康检查", tags=["Health Check"])
async def health_check() -> dict[str, str]:
    """健康检查接口，返回服务状态。"""

    logger.info("Health check endpoint called")

    return {"status": "ok"}


# 统一处理异常信息
@app.exception_handler(ApplicationError)
def handle_exception(request: Request, exc: ApplicationError):

    logging.error(
        f"处理异常，请求路径：{request.url}，异常信息：{exc}"
    )

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.code,
            "message": exc.message,
        },
    )


if __name__ == "__main__":

    import sys

    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=False,
        loop=(
            "asyncio:SelectorEventLoop"
            if sys.platform == "win32"
            else "auto"
        ),
    )
