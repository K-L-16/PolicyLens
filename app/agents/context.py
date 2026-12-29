"""Bound model inputs independently of the persisted user-visible transcript."""

from langchain_core.messages import HumanMessage

from .schemas import WorkflowState


def user_window(state):
    return [m.text[:900] for m in state["messages"] if isinstance(m, HumanMessage)][-4:]


def compact(state: WorkflowState):
    messages = state["messages"]
    end = max(0, len(messages) - 8)
    start = state.get("summary_until", 0)
    # Keep an extractive digest of user goals, never tool traces or model claims.
    entries = [state.get("summary", "")]
    for m in messages[start:end]:
        if isinstance(m, HumanMessage):
            entries.append(" ".join(m.text.split())[:160])
    return {"summary": " | ".join(filter(None, entries))[-800:], "summary_until": end}


def bounded_advisor(agent):
    async def advise(state: WorkflowState):
        context = {"messages": [HumanMessage(q) for q in user_window(state)]}
        result = await agent.ainvoke(context, config={"recursion_limit": 10})
        return {"messages": [result["messages"][-1]]}

    return advise
