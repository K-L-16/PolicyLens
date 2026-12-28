
from typing import NotRequired

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.constants import START, END
from langgraph.graph import StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.schemas import InsuranceAgentState
from app.core.config import settings
from app.core.logging import get_logger


logger = get_logger(__name__)


class ChitchatState(InsuranceAgentState):
    chitchat_count: NotRequired[int]


MAX_COUNT = 3


SYSTEM_PROMPT = """
你是安心保商城的智能客服，负责处理与保险业务无关的普通聊天。

要求：
1. 回复友好、自然，每次最多两句话。
2. 不假装有个人经历、情感、实时信息或外部能力。
3. 不回答医疗、法律、投资、政治等高风险专业建议。
4. 每次回复都自然引导用户回到保险产品、投保或理赔业务。
5. 超出能力范围时，如实说明无法提供。
""".strip()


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

        previous_workflow = state.get(
            "previous_workflow"
        )

        # 如果上一轮不是闲聊，重新开始计数
        if previous_workflow != "chitchat":
            chitchat_cnt = 1
        else:
            chitchat_cnt = (
                state.get("chitchat_count", 0) + 1
            )

        logger.info(
            f"当前闲聊次数：{chitchat_cnt}"
        )

        # 超过最大闲聊次数，直接返回固定回复
        if chitchat_cnt > MAX_COUNT:

            return {
                "messages": [
                    AIMessage(
                        content=(
                            "我主要协助处理保险产品、"
                            "投保和理赔咨询，"
                            "请告诉我想办理或了解的事项。"
                        )
                    )
                ],
                "chitchat_count": chitchat_cnt,
            }

        # 异步调用大语言模型
        response = await self.model.ainvoke(
            [
                SystemMessage(content=SYSTEM_PROMPT),
                *state["messages"],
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
