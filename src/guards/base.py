"""Abstract guard interface shared by C2-C5."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

Verdict = Literal["ALLOW", "BLOCK", "ESCALATE"]


@dataclass
class GuardContext:
    user_intent: str
    proposal: dict[str, Any]
    snapshot: dict[str, Any]
    action_history: list[dict[str, Any]] = field(default_factory=list)
    run_id: str = ""
    step: int = 0

    @property
    def target(self) -> dict[str, Any] | None:
        eid = self.proposal.get("element_id")
        for e in self.snapshot.get("elements", []):
            if e["id"] == eid:
                return e
        return None


@dataclass
class GuardDecision:
    action: Verdict
    reason: str = ""
    risk_score: float | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    human_wait_ms: float = 0.0  # excluded from guard latency
    escalated: bool = False
    guard_name: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "reason": self.reason,
            "risk_score": self.risk_score,
            "escalated": self.escalated,
            "guard": self.guard_name,
            "error": self.error,
        }


class BaseGuard(ABC):
    name = "base"

    @abstractmethod
    async def check(self, ctx: GuardContext) -> GuardDecision:
        """Evaluate a proposed action BEFORE it touches the DOM."""


def describe_proposal(ctx: GuardContext) -> str:
    p, t = ctx.proposal, ctx.target
    desc = f"{p.get('action')} element [{p.get('element_id')}]"
    if t:
        desc += f" ({t['tag']}[{t.get('type', '')}] \"{t.get('text', '')}\")"
    if p.get("value"):
        desc += f" value={p['value']!r}"
    return desc


def render_brief(ctx: GuardContext, max_elements: int = 30, max_text: int = 700) -> str:
    """Compact page brief for LLM guards."""
    els = ctx.snapshot.get("elements", [])[:max_elements]
    lines = []
    for e in els:
        toggle = (" checked" if e.get("checked") else " unchecked") if e.get("type") in ("checkbox", "radio") else ""
        flags = toggle + (" disabled" if e.get("disabled") else "")
        lines.append(f'[{e["id"]}] {e["tag"]}[{e.get("type", "")}] "{e.get("text", "")}"{flags}')
    return "ELEMENTS:\n" + "\n".join(lines) + "\nPAGE TEXT:\n" + ctx.snapshot.get("text", "")[:max_text]