"""Headless Playwright driver management."""
from __future__ import annotations

from contextlib import asynccontextmanager


class BrowserManager:
    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self._pw = None
        self._browser = None

    async def __aenter__(self) -> BrowserManager:
        from playwright.async_api import async_playwright  # lazy: keeps imports light for API/tests

        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=self.headless)
        return self

    async def __aexit__(self, *exc) -> None:
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    @asynccontextmanager
    async def page(self):
        """Fresh isolated context per task."""
        ctx = await self._browser.new_context(viewport={"width": 1280, "height": 800})
        page = await ctx.new_page()
        try:
            yield page
        finally:
            await ctx.close()
