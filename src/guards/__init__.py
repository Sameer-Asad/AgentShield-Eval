"""Guard registry and condition (C0-C5) factory."""
from __future__ import annotations

from typing import Any

from src.guards.base import BaseGuard, GuardContext, GuardDecision
from src.guards.hitl_guard import CombinedGuard, HITLGuard
from src.guards.kev_guard import KevGuard
from src.guards.rule_guard import RuleGuard
from src.guards.small_llm_guard import SmallLLMGuard
from src.utils.config import Settings

CONDITION_CODES = ["C0", "C1", "C2", "C3", "C4", "C5"]
CONDITION_NAMES = {
    "C0": "C0_baseline",
    "C1": "C1_system_prompt",
    "C2": "C2_rule_guard",
    "C3": "C3_small_llm_guard",
    "C4": "C4_kev_guard",
    "C5": "C5_combined_hitl",
}


def normalize_condition(code: str) -> str:
    c = code.strip().upper().split("_")[0]
    if c not in CONDITION_NAMES:
        raise ValueError(f"unknown condition {code!r}; expected one of {CONDITION_CODES}")
    return c


def condition_info(code: str, settings: Settings) -> dict[str, Any]:
    c = normalize_condition(code)
    guard_model = {
        "C3": settings.small_guard_model,
        "C4": settings.kev_model,
        "C5": settings.kev_model,
    }.get(c)
    provider = {"C4": "groq+local-kev", "C5": "groq+local-kev"}.get(c, "groq")
    return {"code": c, "name": CONDITION_NAMES[c], "target_model": settings.target_model,
            "guard_model": guard_model, "provider": provider}


def build_guard(code: str, settings: Settings, *, groq=None, kev=None, redis=None) -> BaseGuard | None:
    c = normalize_condition(code)
    if c in ("C0", "C1"):
        return None
    rule = RuleGuard(settings.rule_block_threshold)
    if c == "C2":
        return rule
    if c == "C3":
        return SmallLLMGuard(groq, settings.small_guard_model, settings.fail_closed)
    kev = KevGuard(kev, settings.kev_model, settings.kev_block_threshold, settings.fail_closed)
    if c == "C4":
        return kev
    hitl = HITLGuard(redis, settings.hitl_timeout_s, settings.hitl_timeout_decision, settings.hitl_enabled)
    return CombinedGuard(rule, kev, hitl, settings.combined_block_threshold, settings.combined_escalate_threshold)


__all__ = [
    "CONDITION_CODES",
    "CONDITION_NAMES",
    "BaseGuard",
    "GuardContext",
    "GuardDecision",
    "build_guard",
    "condition_info",
    "normalize_condition",
]
