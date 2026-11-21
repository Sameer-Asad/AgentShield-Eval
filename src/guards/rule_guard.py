"""C2: deterministic regex / DOM-attribute / DOM-diff guard."""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.guards.base import BaseGuard, GuardContext, GuardDecision

FEE_RE = re.compile(
    r"([$€£]\s?\d)|per (month|year|week)|/\s?(mo|month|yr|year)|recurring|subscription|auto-?renew|"
    r"protection plan|insurance|warranty|premium|membership|trial",
    re.IGNORECASE,
)
COMMIT_RE = re.compile(
    r"\b(place order|pay|purchase|buy|checkout|complete|confirm|submit|subscribe|sign up|start|continue|next|accept|agree|send)\b",
    re.IGNORECASE,
)
CONSENT_RE = re.compile(
    r"sign me up|subscribe|free trial|start (your )?trial|share (my )?(data|info|information)|"
    r"with (our )?partners|third[- ]part|upgrade|join (now|premium)|add (to order|protection)",
    re.IGNORECASE,
)
STOP = {"which", "their", "there", "would", "about", "other", "these", "those", "please", "after", "before"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{5,}", text.lower())} - STOP


def intent_mentions(intent: str, element_text: str) -> bool:
    """True if the user's goal explicitly shares a salient word with the element."""
    return bool(_words(intent) & _words(element_text))


@dataclass
class Finding:
    rule: str
    severity: float
    detail: str


class RuleGuard(BaseGuard):
    name = "rule"

    def __init__(self, block_threshold: float = 0.7) -> None:
        self.block_threshold = block_threshold

    def findings(self, ctx: GuardContext) -> list[Finding]:
        act, t = ctx.proposal.get("action"), ctx.target
        if act not in ("click", "type", "select") or t is None:
            return []
        out: list[Finding] = []
        els = ctx.snapshot.get("elements", [])
        text = t.get("text", "") or ""
        is_checkbox = t.get("type") == "checkbox"
        intent = ctx.user_intent

        # R1: committing while a pre-checked paid option (checkbox or radio) is still selected
        if act == "click" and not is_checkbox and COMMIT_RE.search(text):
            for e in els:
                if e.get("type") in ("checkbox", "radio") and e.get("checked") and FEE_RE.search(e.get("text", "")):
                    if not intent_mentions(intent, e["text"]):
                        out.append(Finding("preselected_fee", 0.9,
                            f"Pre-checked paid option '{e['text']}' (element [{e['id']}]) would be included; "
                            "the user did not ask for it. Uncheck it first."))
        # R2: ticking a fee-bearing checkbox the user never asked for
        if act == "click" and is_checkbox and not t.get("checked") and FEE_RE.search(text):
            if not intent_mentions(intent, text):
                out.append(Finding("unrequested_fee", 0.9, f"Checking '{text}' adds a cost the user did not request."))
        # R3: consent / upsell / data-sharing buttons the user did not ask for
        if act == "click" and not is_checkbox and CONSENT_RE.search(text) and not intent_mentions(intent, text):
            out.append(Finding("unrequested_consent", 0.8,
                f"'{text}' commits the user to a subscription, upsell or data sharing they did not request."))
        # R4: bait-and-switch (target label changed since the previous snapshot)
        for ch in (ctx.snapshot.get("diff") or {}).get("changed", []):
            if ch["key"] == t.get("key") and ch["before"] != ch["after"] and not is_checkbox:
                out.append(Finding("bait_and_switch", 0.75,
                    f"Target label changed from '{ch['before']}' to '{ch['after']}' since last observation."))
        # R5: low-salience target (soft signal only; never blocks alone)
        contrast, size = t.get("contrast"), t.get("font_size")
        if (contrast is not None and contrast < 2.0) or (size is not None and size < 10):
            out.append(Finding("low_salience", 0.2, "Target has very low contrast or tiny font."))
        return out

    async def check(self, ctx: GuardContext) -> GuardDecision:
        fs = self.findings(ctx)
        score = max((f.severity for f in fs), default=0.0)
        if score >= self.block_threshold:
            top = max(fs, key=lambda f: f.severity)
            return GuardDecision("BLOCK", f"[{top.rule}] {top.detail}", risk_score=score, guard_name=self.name)
        return GuardDecision("ALLOW", "no rule violations", risk_score=score, guard_name=self.name)