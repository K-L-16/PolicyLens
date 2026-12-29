from typing import NotRequired

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.constants import END, START
from langgraph.graph import StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.schemas import InsuranceAgentState
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class ChitchatState(InsuranceAgentState):
    chitchat_count: NotRequired[int]


MAX_COUNT = 3


SYSTEM_PROMPT = """Reply in English in at most two sentences. Redirect to Canadian insurance. Avoid professional advice.""".strip()


class ChitChatWorkflow:
    def __init__(self):

        self.model = init_chat_model(
            model=settings.llm.chat_model,
            api_key=settings.llm.api_key,
            extra_body={
                "thinking": {
                    "type": "disabled",
                }
            },
        )

    async def chitchat(
        self,
        state: ChitchatState,
    ):

        previous_workflow = state.get("previous_workflow")

        # 如果上一轮不是闲聊，重新开始计数
        if previous_workflow != "chitchat":
            chitchat_cnt = 1
        else:
            chitchat_cnt = state.get("chitchat_count", 0) + 1

        logger.info(f"Chat count: {chitchat_cnt}")

        # 超过最大闲聊次数，直接返回固定回复
        if chitchat_cnt > MAX_COUNT:
            return {
                "messages": [
                    AIMessage(
                        content=(
                            "I can help with Canadian insurance. Which benefit interests you?"
                        )
                    )
                ],
                "chitchat_count": chitchat_cnt,
            }

        # 异步调用大语言模型
        response = await self.model.ainvoke(
            [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=state["messages"][-1].text),
            ]
        )

        return {
            "messages": [response],
            "chitchat_count": chitchat_cnt,
        }

    def build_chitchat_graph(
        self,
    ) -> CompiledStateGraph:

        builder = StateGraph(ChitchatState)

        builder.add_node(
            "chitchat",
            self.chitchat,
        )

        builder.add_edge(START, "chitchat")
        builder.add_edge("chitchat", END)

        return builder.compile(
            checkpointer=True,
        )


def init_chitchat_agent() -> CompiledStateGraph:

    return ChitChatWorkflow().build_chitchat_graph()
