"""Bounded plan: one research barrier, up to three peers, one finalizer."""

import asyncio, json
from typing import Literal
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END
from langgraph.types import Command
from pydantic import BaseModel, Field
from .schemas import WorkflowState


class Plan(BaseModel):
    tasks: list[Literal["comparison", "claim", "recommendation"]] = Field(max_length=3)


async def structured(model, schema, instruction, payload):
    runnable = model.with_structured_output(schema).with_config(tags=["nostream"])
    for attempt in range(2):
        try:
            return await asyncio.wait_for(
                runnable.ainvoke(
                    [
                        ("system", instruction),
                        ("human", json.dumps(payload, default=str)),
                    ]
                ),
                25,
            )
        except TimeoutError, ConnectionError:
            if attempt:
                raise


def supervisor(model):
    async def schedule(state: WorkflowState):
        q = state["messages"][-1].text
        docs = state.get("document_ids", [])
        plan = await structured(
            model,
            Plan,
            "Select only requested tasks: comparison for comparing multiple policies, claim for claim preparation, recommendation for finding new products. For a clause lookup use an empty list. Never authorize writes.",
            dict(question=q, count=len(docs)),
        )
        tasks = list(dict.fromkeys(plan.tasks))
        if len(docs) > 1 and "comparison" not in tasks:
            tasks.append("comparison")
        if (
            state.get("draft_requested") or state.get("active_workflow") == "claim"
        ) and "claim" not in tasks:
            tasks.append("claim")
        if not docs and not tasks:
            tasks = ["recommendation"]
        return dict(
            tasks=tasks,
            reports={},
            evidence=[],
            selected_versions=[],
            approved=False,
            action_id="",
            degraded=False,
        )

    return schedule


def dispatch(state):
    return state["tasks"] or ["finalize"]
