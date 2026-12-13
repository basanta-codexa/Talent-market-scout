"""Wire the nodes into an explicit LangGraph ``StateGraph``.

The graph is the central design artefact of this project: state, nodes and both
routing decisions are visible here rather than hidden inside prompts.
"""

from __future__ import annotations

import enum
import inspect

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel

from talent_scout import models, nodes
from talent_scout.state import AgentState


def _default_checkpointer() -> MemorySaver:
    """A ``MemorySaver`` that already knows our domain types.

    The messagepack checkpoint serializer warns (and will eventually block) for
    types it has not seen. Registering the Pydantic models and enums from
    ``talent_scout.models`` keeps the paused/resumed checkpoints clean.
    """
    domain_types = [
        obj
        for _, obj in inspect.getmembers(models, inspect.isclass)
        if obj.__module__ == models.__name__
        and (issubclass(obj, BaseModel) or issubclass(obj, enum.Enum))
    ]
    serde = JsonPlusSerializer(allowed_msgpack_modules=domain_types)
    return MemorySaver(serde=serde)



def build_graph(checkpointer=None) -> CompiledStateGraph:
    """Build and compile the Talent Market Scout graph.

    A checkpointer is required for the human-in-the-loop pause: it pins the
    paused run to a thread so ``Command(resume=...)`` can continue it later.
    """
    builder = StateGraph(AgentState)

    builder.add_node("intake", nodes.intake)
    builder.add_node("clarify", nodes.clarify)
    builder.add_node("plan", nodes.plan)
    builder.add_node("approve_plan", nodes.approve_plan)
    builder.add_node("fetch", nodes.fetch)
    builder.add_node("analyze", nodes.analyze)
    builder.add_node("brief", nodes.brief)

    builder.add_edge(START, "intake")
    builder.add_conditional_edges(
        "intake",
        nodes.route_after_intake,
        {"clarify": "clarify", "plan": "plan"},
    )
    builder.add_edge("clarify", "plan")
    builder.add_edge("plan", "approve_plan")
    builder.add_edge("approve_plan", "fetch")
    builder.add_conditional_edges(
        "fetch",
        nodes.route_after_fetch,
        {"fetch": "fetch", "analyze": "analyze"},
    )
    builder.add_edge("analyze", "brief")
    builder.add_edge("brief", END)

    return builder.compile(checkpointer=checkpointer or _default_checkpointer())
