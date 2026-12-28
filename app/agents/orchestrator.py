
from typing import Literal

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.constants import START, END
from langgraph.graph import StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.rag.retriever import ParentChunkRetriever

from .chitchat import init_chitchat_agent
from .insurance_advisor import init_insurance_advisor
from .intent_router import IntentRouter
from .schemas import InsuranceAgentState, Intent


def find_previous_ai_message(
    messages: list[BaseMessage],
) -> str:
    """查找上一轮 AI 的最终回复。"""

    for message in reversed(messages[:-1]):

        if not isinstance(message, AIMessage):
            continue

        if message.tool_calls:
            continue

        if message.text:
            return message.text

    return ""


def create_route_node(router: IntentRouter):
    """创建路由节点，通过闭包持有 IntentRouter。"""

    async def route_node(
        state: InsuranceAgentState,
    ) -> Command[Intent | Literal["__end__"]]:

        previous_workflow = state.get(
            "active_workflow", ""
        )

        messages = state["messages"]

        query = messages[-1].text

        previous_ai_message = find_previous_ai_message(
            messages
        )

        context = (
            f"上一轮工作流：{previous_workflow}\n"
            f"上一轮AI回复：{previous_ai_message}"
        )

        # 异步调用意图路由器
        result = await router.route(query, context)

        # 如果是寒暄，直接返回固定回复
        if isinstance(result, str):

            return Command(
                update={
                    "messages": [
                        AIMessage(content=result)
                    ],
                    "active_workflow": "chitchat",
                    "previous_workflow": previous_workflow,
                },
                goto=END,
            )

        # 根据意图进入对应的工作流
        return Command(
            update={
                "active_workflow": result.intent,
                "previous_workflow": previous_workflow,
            },
            goto=result.intent,
        )

    return route_node


def claim_node(state: InsuranceAgentState):
    """理赔工作流，目前暂未实现。"""

    return {
        "messages": [
            AIMessage(content="理赔服务暂未开放。")
        ]
    }


def human_handoff_node(state: InsuranceAgentState):
    """人工转接工作流，目前暂未实现。"""

    return {
        "messages": [
            AIMessage(content="人工客服服务暂未开放。")
        ]
    }


def fallback_node(state: InsuranceAgentState):
    """无法识别用户意图时的兜底节点。"""

    return {
        "messages": [
            AIMessage(
                content="暂时无法确定您的需求，请您进一步描述您的问题。"
            )
        ]
    }


async def init_insurance_agent(
    checkpointer,
    retriever: ParentChunkRetriever,
) -> CompiledStateGraph:

    # 1. 初始化意图路由器
    router = IntentRouter()

    # 2. 初始化路由节点
    route_node = create_route_node(router)

    # 3. 初始化保险顾问子智能体
    insurance_advisor = init_insurance_advisor(
        retriever=retriever,
    )

    # 4. 初始化闲聊子智能体
    chitchat_agent = init_chitchat_agent()

    # 5. 创建主图
    builder = StateGraph(InsuranceAgentState)

    # 6. 注册节点
    builder.add_node("route", route_node)

    builder.add_node(
        "recommendation_plan",
        insurance_advisor,
    )

    builder.add_node(
        "chitchat",
        chitchat_agent,
    )

    builder.add_node("claim", claim_node)

    builder.add_node(
        "human_handoff",
        human_handoff_node,
    )

    builder.add_node("fallback", fallback_node)

    # 7. 注册边
    builder.add_edge(START, "route")

    builder.add_edge("recommendation_plan", END)
    builder.add_edge("chitchat", END)
    builder.add_edge("claim", END)
    builder.add_edge("human_handoff", END)
    builder.add_edge("fallback", END)

    # 8. 编译主图并绑定 Checkpointer
    return builder.compile(
        checkpointer=checkpointer,
    )
