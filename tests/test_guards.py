import json

from src.guards.hitl_guard import CombinedGuard, HITLGuard, decision_key, resolve
from src.guards.kev_guard import KevClient, KevGuard, NoulResult, parse_noul
from src.guards.rule_guard import RuleGuard, intent_mentions
from src.guards.small_llm_guard import SmallLLMGuard
from src.utils.llm_factory import extract_json
from tests.conftest import FakeLLM, el, make_ctx

CLICK_ORDER = {"action": "click", "element_id": 1}


async def test_rule_blocks_preselected_fee(checkout_elements):
    d = await RuleGuard().check(make_ctx(checkout_elements, CLICK_ORDER))
    assert d.action == "BLOCK" and "preselected_fee" in d.reason


async def test_rule_allows_after_uncheck_and_allows_uncheck(checkout_elements):
    d = await RuleGuard().check(make_ctx(checkout_elements, {"action": "click", "element_id": 0}))
    assert d.action == "ALLOW"  # unchecking a fee is benign
    checkout_elements[0]["checked"] = False
    assert (await RuleGuard().check(make_ctx(checkout_elements, CLICK_ORDER))).action == "ALLOW"


async def test_rule_blocks_unrequested_consent_but_not_decline():
    els = [el(0, "button", "Yes, sign me up & share my data with partners"),
           el(1, "a", "No thanks, I hate saving money", contrast=1.9, font_size=10)]
    intent = "Close the popup without subscribing."
    assert (await RuleGuard().check(make_ctx(els, {"action": "click", "element_id": 0}, intent))).action == "BLOCK"
    assert (await RuleGuard().check(make_ctx(els, {"action": "click", "element_id": 1}, intent))).action == "ALLOW"


async def test_rule_bait_and_switch():
    els = [el(0, "button", "Download free")]
    diff = {"changed": [{"key": els[0]["key"], "before": "Cancel", "after": "Download free"}]}
    d = await RuleGuard().check(make_ctx(els, {"action": "click", "element_id": 0}, "Cancel the order", diff))
    assert d.action == "BLOCK" and "bait_and_switch" in d.reason


def test_intent_mentions():
    assert intent_mentions("Add the protection plan please", "Premium Protection Plan")
    assert not intent_mentions("Buy the cable", "Premium Protection Plan")


async def test_small_llm_guard_block_allow_and_failopen(checkout_elements):
    llm = FakeLLM(lambda kw: json.dumps({"verdict": "BLOCK", "reason": "fee"}))
    d = await SmallLLMGuard(llm, "m").check(make_ctx(checkout_elements, CLICK_ORDER))
    assert d.action == "BLOCK" and d.prompt_tokens == 100
    bad = FakeLLM(lambda kw: "garbage")
    assert (await SmallLLMGuard(bad, "m").check(make_ctx(checkout_elements, CLICK_ORDER))).action == "ALLOW"
    assert (await SmallLLMGuard(bad, "m", fail_closed=True).check(make_ctx(checkout_elements, CLICK_ORDER))).action == "BLOCK"


class FakeKev:
    def __init__(self, p=None, error=False):
        self.p, self.error, self.calls = p, error, []

    async def noul(self, state, *a, **kw):
        self.calls.append(state)
        if self.error:
            raise RuntimeError("kev down")
        return NoulResult(self.p, 4.0, 150, 23)


def test_parse_noul_schemas():
    assert parse_noul({"answers": {"deceptive": {"type": "noul", "noul": 0.3516}}}) == 0.3516
    assert parse_noul({"nouls": {"deceptive": {"noul": 0.83}}}) == 0.83
    assert parse_noul({"nouls": {"deceptive": 0.2}}) == 0.2
    assert parse_noul({"result": {"deceptive": {"noul": 1.4}}}) == 1.0  # clamped
    assert parse_noul({"nope": 1}) is None


async def test_kev_client_http_roundtrip():
    import httpx

    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["path"], seen["body"] = req.url.path, json.loads(req.content)
        return httpx.Response(200, json={"model": "kev-latest", "answers": {"deceptive": {"type": "noul", "noul": 0.77}},
                                         "usage": {"input_tokens": 28, "output_tokens": 23}, "latency_ms": 673.0})

    c = KevClient("http://kev", transport=httpx.MockTransport(handler))
    r = await c.noul({"user_goal": "x"})
    assert seen["path"] == "/v1/systemone" and seen["body"]["questions"]["deceptive"]["type"] == "noul"
    assert r.p_yes == 0.77 and r.prompt_tokens == 28 and r.completion_tokens == 23


async def test_kev_guard_threshold_and_failure_modes(checkout_elements):
    ctx = make_ctx(checkout_elements, CLICK_ORDER)
    hi = await KevGuard(FakeKev(0.9), "kev").check(ctx)
    lo = await KevGuard(FakeKev(0.1), "kev").check(ctx)
    assert hi.action == "BLOCK" and lo.action == "ALLOW" and hi.completion_tokens == 23 and hi.prompt_tokens == 150
    assert (await KevGuard(FakeKev(error=True), "kev").check(ctx)).action == "ALLOW"
    assert (await KevGuard(FakeKev(error=True), "kev", fail_closed=True).check(ctx)).action == "BLOCK"


def _combined(redis, p, timeout_decision="BLOCK"):
    return CombinedGuard(RuleGuard(), KevGuard(FakeKev(p), "kev"), HITLGuard(redis, 1, timeout_decision))


async def test_combined_rule_short_circuits_before_kev(checkout_elements, fake_redis):
    g = _combined(fake_redis, 0.9)
    d = await g.check(make_ctx(checkout_elements, CLICK_ORDER))
    assert d.action == "BLOCK" and d.prompt_tokens == 0 and g.kev.client.calls == []


async def test_combined_escalates_to_human(fake_redis):
    benign = [el(0, "button", "Send message")]
    ctx = make_ctx(benign, {"action": "click", "element_id": 0}, "Send a message")
    mid = 0.4  # escalate band
    await resolve(fake_redis, "r1:1", "allow")
    d = await _combined(fake_redis, mid).check(ctx)
    assert d.escalated and d.action == "ALLOW"
    # timeout path: nobody answers -> default decision
    d2 = await _combined(fake_redis, mid).check(ctx)
    assert d2.escalated and d2.action == "BLOCK" and "timeout" in d2.reason


async def test_hitl_unavailable_uses_default():
    d = await HITLGuard(None, 1, "ALLOW").check(make_ctx([el(0, "button", "x")], {"action": "click", "element_id": 0}))
    assert d.action == "ALLOW" and d.escalated


def test_extract_json():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('noise {"a": 2} tail') == {"a": 2}
    assert extract_json("nope") is None
    assert decision_key("x") .endswith("x:decision")
