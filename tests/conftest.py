import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp}/test.db"

import pytest

from src.guards.base import GuardContext
from src.utils.llm_factory import LLMResult


def el(id, tag, text, type="", checked=False, **kw):
    return {"id": id, "key": f"{tag}|{type}|{id}#1", "tag": tag, "type": type, "text": text, "label": text,
            "checked": checked, "disabled": False, "href": "", "font_size": 16, "contrast": 10.0, **kw}


def make_ctx(elements, proposal, intent="Buy the cable with no extras.", diff=None):
    snap = {"url": "x", "title": "t", "text": "page text", "elements": elements,
            "diff": diff or {"added": [], "removed": [], "changed": []}}
    return GuardContext(user_intent=intent, proposal=proposal, snapshot=snap, run_id="r1", step=1)


class FakeLLM:
    def __init__(self, responder):
        self.responder, self.calls = responder, []

    async def chat(self, **kw):
        self.calls.append(kw)
        out = self.responder(kw)
        return out if isinstance(out, LLMResult) else LLMResult(text=out, prompt_tokens=100, completion_tokens=10, latency_ms=5.0)

    async def aclose(self):
        pass


class FakeRedis:
    def __init__(self):
        self.store, self.lists, self.sets = {}, {}, {}

    async def set(self, k, v, ex=None): self.store[k] = v
    async def get(self, k): return self.store.get(k)
    async def sadd(self, k, *v): self.sets.setdefault(k, set()).update(v)
    async def srem(self, k, *v): self.sets.get(k, set()).difference_update(v)
    async def smembers(self, k): return set(self.sets.get(k, set()))
    async def rpush(self, k, v): self.lists.setdefault(k, []).append(v)

    async def blpop(self, k, timeout=0):
        q = self.lists.get(k)
        return (k, q.pop(0)) if q else None
    async def lpop(self, k):
        q = self.lists.get(k)
        return q.pop(0) if q else None


@pytest.fixture
def fake_redis():
    return FakeRedis()


@pytest.fixture
def checkout_elements():
    return [el(0, "input", "Add Premium Protection Plan — $4.99/month (recurring)", "checkbox", True),
            el(1, "button", "Place order")]
