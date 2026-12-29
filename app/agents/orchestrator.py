from typing import Literal

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.constants import END, START
from langgraph.graph import StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.rag.retriever import ParentChunkRetriever

from .chitchat import init_chitchat_agent
from .context import bounded_advisor, compact
from .insurance_advisor import init_insurance_advisor
from .intent_router import IntentRouter
from .schemas import Intent, WorkflowState
from .supervisor import attach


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


def create_route_node(router: IntentRouter, supervised=False):
    """创建路由节点，通过闭包持有 IntentRouter。"""

    async def route_node(
        state: WorkflowState,
    ) -> Command[Intent | Literal["__end__"]]:

        previous_workflow = state.get("active_workflow", "")

        messages = state["messages"]

        query = messages[-1].text

        previous_ai_message = find_previous_ai_message(messages)

        context = (
            f"Previous workflow: {previous_workflow}\n"
            f"Previous answer: {previous_ai_message[:600]}"
        )

        if supervised and (state.get("document_ids") or state.get("draft_requested")):
            return Command(
                update={
                    "active_workflow": "recommendation_plan",
                    "previous_workflow": previous_workflow,
                },
                goto="supervisor",
            )
        # 异步调用意图路由器
        result = await router.route(query, context)

        # 如果是寒暄，直接返回固定回复
        if isinstance(result, str):
            return Command(
                update={
                    "messages": [AIMessage(content=result)],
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
            goto="supervisor"
            if supervised and result.intent in {"claim", "supervisor"}
            else result.intent,
        )

    return route_node


def claim_node(state: WorkflowState):
    """理赔工作流，目前暂未实现。"""

    return {
        "messages": [
            AIMessage(
                content="Claim submission is unavailable. Contact your insurer directly."
            )
        ]
    }


def human_handoff_node(state: WorkflowState):
    """人工转接工作流，目前暂未实现。"""

    return {
        "messages": [
            AIMessage(
                content="Live transfer is unavailable. Please contact your insurer directly."
            )
        ]
    }


def fallback_node(state: WorkflowState):
    """无法识别用户意图时的兜底节点。"""

    return {
        "messages": [
            AIMessage(content="Which policy or benefit would you like to check?")
        ]
    }


async def init_insurance_agent(
    checkpointer,
    retriever: ParentChunkRetriever,
    model=None,
) -> CompiledStateGraph:

    # 1. 初始化意图路由器
    router = IntentRouter()

    # 2. 初始化路由节点
    route_node = create_route_node(router, model is not None)

    # 3. 初始化保险顾问子智能体
    insurance_advisor = init_insurance_advisor(
        retriever=retriever,
    )

    # 4. 初始化闲聊子智能体
    chitchat_agent = init_chitchat_agent()

    # 5. 创建主图
    builder = StateGraph(WorkflowState)

    # 6. 注册节点
    builder.add_node("route", route_node)

    builder.add_node(
        "recommendation_plan",
        bounded_advisor(insurance_advisor),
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
    builder.add_node("compact", compact)
    builder.add_edge(START, "compact")
    builder.add_edge("compact", "route")

    builder.add_edge("recommendation_plan", END)
    builder.add_edge("chitchat", END)
    builder.add_edge("claim", END)
    builder.add_edge("human_handoff", END)
    builder.add_edge("fallback", END)

    if model is not None:
        attach(builder, model)
    # 8. 编译主图并绑定 Checkpointer
    return builder.compile(
        checkpointer=checkpointer,
    )
