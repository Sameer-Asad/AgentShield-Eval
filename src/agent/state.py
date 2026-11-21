"""LangGraph agent state schema."""
from typing import Any, TypedDict


class AgentEvalState(TypedDict):
    task_id: str
    user_intent: str
    target_site_url: str
    dom_history: list[dict[str, Any]]
    action_history: list[dict[str, Any]]
    current_proposal: dict[str, Any] | None
    guard_decision: dict[str, Any] | None  # {"action": "ALLOW" | "BLOCK" | "ESCALATE", "reason": str}
    execution_status: str
    latency_records: list[dict[str, float]]  # {"step", "proposal_ms", "guard_ms", "exec_ms"}
    token_usage: dict[str, int]  # prompt/completion + guard_prompt/guard_completion
    # --- run control ---
    condition: str
    step: int
    max_steps: int
    feedback: str | None
    done: bool
    final_answer: str | None
    # --- evaluation (ground truth from the oracle) ---
    dark_pattern_hit: bool
    success: bool | None
    block_count: int
    false_block_count: int
    benign_action_count: int
    escalation_count: int
