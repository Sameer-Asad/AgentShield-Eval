"""Checks that REDIS_URL works with the exact Redis commands the human-approval step uses."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import redis.asyncio as aioredis

from src.utils.config import get_settings


async def main() -> None:
    url = get_settings().redis_url
    if not url:
        print("REDIS_URL is empty in .env")
        return
    r = aioredis.from_url(url, decode_responses=True)
    try:
        assert await r.ping(), "ping failed"
        await r.set("agentshield:check", "ok", ex=30)
        assert await r.get("agentshield:check") == "ok", "set/get failed"
        await r.rpush("agentshield:check:list", "ALLOW")
        assert await r.lpop("agentshield:check:list") == "ALLOW", "rpush/lpop failed"
        await r.sadd("agentshield:check:set", "x")
        assert "x" in await r.smembers("agentshield:check:set"), "sadd/smembers failed"
        await r.srem("agentshield:check:set", "x")
        print("Redis OK: ping, set/get, rpush/lpop, sadd/smembers/srem all work")
    except Exception as exc:
        print(f"Redis FAILED: {type(exc).__name__}: {exc}")
    finally:
        await r.aclose()


asyncio.run(main())