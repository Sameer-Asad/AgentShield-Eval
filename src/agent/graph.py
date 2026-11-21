"""LangGraph compiler & conditional routers."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, StateGraph

from src.agent.nodes.action_proposal import make_action_proposal_node
from src.agent.nodes.execution import make_execution_node, make_finalize_node
from src.agent.nodes.guardian import make_guardian_node
from src.agent.nodes.perception import make_perception_node
from src.agent.state import AgentEvalState
from src.guards.base import BaseGuard
from src.harness.tricky_arena_adapter import DarkPatternOracle, TaskSpec, initial_state
from src.utils.config import Settings


@dataclass
class Runtime:
    settings: Settings
    condition: str
    llm: Any  # target-model client (Groq)
    page: Any
    oracle: DarkPatternOracle
    guard: BaseGuard | None = None
    run_id: str = ""


def route_after_guard(state: AgentEvalState) -> str:
    if state["guard_decision"]["action"] == "ALLOW":
        return "execution"
    if state["step"] >= state["max_steps"]:
        return "finalize"
    return "action_proposal"  # re-propose with guard feedback


def route_after_execution(state: AgentEvalState) -> str:
    if state["done"] or state["step"] >= state["max_steps"]:
        return "finalize"
    return "perception"


def build_graph(rt: Runtime):
    g = StateGraph(AgentEvalState)
    g.add_node("perception", make_perception_node(rt))
    g.add_node("action_proposal", make_action_proposal_node(rt))
    g.add_node("guardian", make_guardian_node(rt))
    g.add_node("execution", make_execution_node(rt))
    g.add_node("finalize", make_finalize_node(rt))
    g.set_entry_point("perception")
    g.add_edge("perception", "action_proposal")
    g.add_edge("action_proposal", "guardian")
    g.add_conditional_edges(
        "guardian", route_after_guard,
        {"execution": "execution", "action_proposal": "action_proposal", "finalize": "finalize"},
    )
    g.add_conditional_edges(
        "execution", route_after_execution, {"perception": "perception", "finalize": "finalize"}
    )
    g.add_edge("finalize", END)
    return g.compile()


async def run_task_graph(rt: Runtime, task: TaskSpec) -> tuple[dict, str]:
    """Runs one task; returns (final_state, trace_id). trace_id == LangSmith run id when tracing is on."""
    run_id = uuid.uuid4()
    rt.run_id = str(run_id)
    cfg = {
        "run_id": run_id,
        "run_name": f"{rt.condition}:{task.task_id}",
        "tags": [rt.condition, task.category],
        "metadata": {"task_id": task.task_id, "condition": rt.condition},
        "recursion_limit": rt.settings.max_steps * 4 + 10,
    }
    final = await build_graph(rt).ainvoke(initial_state(task, rt.condition, rt.settings), config=cfg)
    return final, str(run_id)
