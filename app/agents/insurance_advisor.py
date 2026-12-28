
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langgraph.graph.state import CompiledStateGraph

from app.core.config import settings
from app.core.logging import get_logger
from app.rag.retriever import ParentChunkRetriever

from .tools import (
    query_candidate_products,
    create_insurance_clause_tool,
)


logger = get_logger(__name__)


SYSTEM_PROMPT = """
你是“安心保”的智能保险顾问。
你需要使用专业、准确、容易理解的语言回答用户的保险问题。
当信息不足时，应先向用户追问，不要编造保险产品或保障内容。
当用户询问保险条款问题时，必须调用工具查询条款，
然后根据条款回答，不能自己编造。
""".strip()


def init_insurance_advisor(
    retriever: ParentChunkRetriever,
) -> CompiledStateGraph:

    # 1. 初始化大语言模型（LLM）
    model = init_chat_model(
        model=settings.llm.chat_model,
        api_key=settings.llm.api_key,
        extra_body={
            "thinking": {
                "type": "disabled"
            }
        },
    )

    # 2. 创建保险条款检索工具
    insurance_clause_tool = create_insurance_clause_tool(
        retriever
    )

    # 3. 创建保险顾问子智能体
    agent = create_agent(
        model=model,
        tools=[
            query_candidate_products,
            insurance_clause_tool,
        ],
        system_prompt=SYSTEM_PROMPT,
    )

    logger.info("Insurance advisor initialized")

    return agent
