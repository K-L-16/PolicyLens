from typing import Literal

from langgraph.graph import MessagesState
from pydantic import BaseModel, Field

Intent = Literal[
    "chitchat",
    "recommendation_plan",
    "claim",
    "supervisor",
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


from typing import Annotated, TypedDict


class Report(TypedDict):
    text: str
    sources: list[int]


def merge_reports(old: dict[str, Report], new: dict[str, Report]) -> dict[str, Report]:
    # Only the planner submits an empty mapping to start a new turn.
    return {**old, **new} if new else {}


class WorkflowState(InsuranceAgentState, total=False):
    document_ids: list[str]
    selected_versions: list[str]
    tasks: list[str]
    evidence: list[dict]
    reports: Annotated[dict[str, Report], merge_reports]
    summary: str
    summary_until: int
    action_id: str
    approved: bool
    draft_requested: bool
    draft_owner: int
    draft_thread: str
    degraded: bool
