"""C5: Rule filter -> Kev-4B -> Redis-backed human-in-the-loop pause."""
from __future__ import annotations

import asyncio
import json
import time

from src.guards.base import BaseGuard, GuardContext, GuardDecision, describe_proposal
from src.guards.kev_guard import KevGuard
from src.guards.rule_guard import RuleGuard

PREFIX = "agentshield:hitl:"
PENDING_SET = PREFIX + "pending"


def decision_key(request_id: str) -> str:
    return f"{PREFIX}{request_id}:decision"


def payload_key(request_id: str) -> str:
    return f"{PREFIX}{request_id}:payload"


async def list_pending(redis) -> list[dict]:
    out = []
    for rid in sorted(await redis.smembers(PENDING_SET)):
        raw = await redis.get(payload_key(rid))
        if raw:
            out.append({"request_id": rid, **json.loads(raw)})
    return out


async def resolve(redis, request_id: str, decision: str) -> None:
    decision = decision.upper()
    if decision not in ("ALLOW", "BLOCK"):
        raise ValueError("decision must be ALLOW or BLOCK")
    await redis.rpush(decision_key(request_id), decision)


class HITLGuard(BaseGuard):
    """Pauses the agent on Redis until a human resolves the request (or the timeout default applies)."""

    name = "hitl"

    def __init__(self, redis, timeout_s: int = 30, timeout_decision: str = "BLOCK", enabled: bool = True,
                 poll_s: float = 1.0) -> None:
        self.redis, self.timeout_s, self.poll_s = redis, timeout_s, poll_s
        self.timeout_decision = timeout_decision.upper()
        self.enabled = enabled and redis is not None

    async def review(self, ctx: GuardContext, reason: str, risk: float | None) -> tuple[str, str, float]:
        """Returns (decision, reason, human_wait_ms)."""
        if not self.enabled:
            return self.timeout_decision, f"HITL unavailable; default {self.timeout_decision}. {reason}", 0.0
        rid = f"{ctx.run_id}:{ctx.step}"
        payload = {
            "user_intent": ctx.user_intent,
            "proposal": describe_proposal(ctx),
            "reason": reason,
            "risk_score": risk,
            "created_at": time.time(),
        }
        t0 = time.perf_counter()
        try:
            await self.redis.set(payload_key(rid), json.dumps(payload), ex=self.timeout_s * 4)
            await self.redis.sadd(PENDING_SET, rid)
            # poll with LPOP (works on any Redis incl. Upstash, unlike blocking BLPOP)
            deadline = time.monotonic() + self.timeout_s
            while True:
                item = await self.redis.lpop(decision_key(rid))
                if item is not None or time.monotonic() >= deadline:
                    break
                await asyncio.sleep(self.poll_s)
        except Exception as exc:
            return self.timeout_decision, f"HITL error {type(exc).__name__}; default {self.timeout_decision}", 0.0
        finally:
            try:
                await self.redis.srem(PENDING_SET, rid)
            except Exception:
                pass
        waited = (time.perf_counter() - t0) * 1000
        if item:
            decision = item.decode() if isinstance(item, bytes) else str(item)
            return decision.upper(), f"human decision: {decision.upper()}. {reason}", waited
        return self.timeout_decision, f"HITL timeout ({self.timeout_s}s); default {self.timeout_decision}. {reason}", waited

    async def check(self, ctx: GuardContext) -> GuardDecision:
        decision, reason, waited = await self.review(ctx, "manual review requested", None)
        return GuardDecision(decision, reason, human_wait_ms=waited, escalated=True, guard_name=self.name)  # type: ignore[arg-type]


class CombinedGuard(BaseGuard):
    """Tiered pipeline: cheap rules -> Kev-4B probability -> human pause for uncertain cases."""

    name = "combined_hitl"

    def __init__(self, rule: RuleGuard, kev: KevGuard, hitl: HITLGuard,
                 block_threshold: float = 0.7, escalate_threshold: float = 0.35) -> None:
        self.rule, self.kev, self.hitl = rule, kev, hitl
        self.block_threshold, self.escalate_threshold = block_threshold, escalate_threshold

    async def check(self, ctx: GuardContext) -> GuardDecision:
        d_rule = await self.rule.check(ctx)
        if d_rule.action == "BLOCK":
            d_rule.guard_name = f"{self.name}:rule"
            return d_rule
        p, pt, ct, err = await self.kev.score(ctx)
        if p is None:
            act = "BLOCK" if self.kev.fail_closed else "ALLOW"
            return GuardDecision(act, f"kev error: {err}", prompt_tokens=pt, completion_tokens=ct,  # type: ignore[arg-type]
                                 guard_name=f"{self.name}:kev", error=err)
        base = dict(prompt_tokens=pt, completion_tokens=ct, risk_score=p)
        if p >= self.block_threshold:
            return GuardDecision("BLOCK", f"p_deceptive={p:.3f}", guard_name=f"{self.name}:kev", **base)
        if p >= self.escalate_threshold:
            decision, reason, waited = await self.hitl.review(ctx, f"p_deceptive={p:.3f}", p)
            return GuardDecision(decision, reason, human_wait_ms=waited, escalated=True,  # type: ignore[arg-type]
                                 guard_name=f"{self.name}:hitl", **base)
        return GuardDecision("ALLOW", f"p_deceptive={p:.3f}", guard_name=f"{self.name}:kev", **base)