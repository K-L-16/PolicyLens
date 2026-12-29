from uuid import UUID, uuid4
from langgraph.types import interrupt
from langgraph.runtime import Runtime
from langchain_core.messages import AIMessage
from fastapi import HTTPException
from sqlalchemy import text
from app.infra.database import AsyncSessionFactory
from .schemas import WorkflowState


def prepare(state: WorkflowState, runtime: Runtime):
    ctx = runtime.context
    return dict(
        action_id=str(uuid4()),
        draft_owner=ctx["user"]["id"],
        draft_thread=ctx["thread"],
    )


def review(state: WorkflowState):
    decision = interrupt(
        dict(action_id=state["action_id"], body=state["reports"]["claim"]["text"])
    )
    return {
        "approved": decision.get("approved") is True
        and decision.get("action_id") == state["action_id"]
    }


async def save(state: WorkflowState, runtime: Runtime):
    from .supervisor import check_versions

    ctx = runtime.context
    if (
        state["draft_owner"] != ctx["user"]["id"]
        or state["draft_thread"] != ctx["thread"]
    ):
        raise HTTPException(403, "Approval owner mismatch")
    message = "Draft cancelled."
    if state["approved"]:
        async with AsyncSessionFactory.begin() as db:
            from app.modules.documents.service import lock

            for key in sorted(state["document_ids"]):
                await lock(db, UUID(key))
            await check_versions(state, ctx["user"], db)
            saved = await db.execute(
                text("""INSERT INTO claim_drafts(action_id,thread_id,user_id,body)
             SELECT :action,id,user_id,:body FROM chat_threads WHERE id=:thread AND user_id=:uid
             ON CONFLICT(action_id) DO UPDATE SET body=claim_drafts.body
             WHERE claim_drafts.thread_id=excluded.thread_id
               AND claim_drafts.user_id=excluded.user_id
               AND claim_drafts.body=excluded.body RETURNING action_id"""),
                dict(
                    action=UUID(state["action_id"]),
                    thread=UUID(ctx["thread"]),
                    uid=ctx["user"]["id"],
                    body=state["reports"]["claim"]["text"],
                ),
            )
            if saved.scalar_one_or_none() is None:
                raise HTTPException(409, "Draft could not be saved")
        message = "Local claim preparation draft saved. Nothing was sent to an insurer."
    return {"messages": [AIMessage(message)], "draft_requested": False}
