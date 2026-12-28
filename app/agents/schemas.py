from typing import Literal

from langgraph.graph import MessagesState
from pydantic import BaseModel, Field

Intent = Literal[
    "chitchat",
    "recommendation_plan",
    "claim",
    "human_handoff",
    "fallback",
]


class RouteResult(BaseModel):
    """意图识别结果"""

    intent: Intent = Field(description="Destination workflow")
    reason: str = Field(description="Routing rationale")


class InsuranceAgentState(MessagesState):
    """保险顾问主graph状态"""

    previous_workflow: Intent
    active_workflow: Intent
