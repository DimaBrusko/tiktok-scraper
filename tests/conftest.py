import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def search_page() -> dict[str, Any]:
    return load("search_item_full.json")


@pytest.fixture
def comment_page() -> dict[str, Any]:
    return load("comment_list.json")


class FakeLocator:
    def __init__(self, page: "FakePage", selector: str) -> None:
        self.page = page
        self.selector = selector

    def filter(self, **_: Any) -> "FakeLocator":
        return self

    @property
    def first(self) -> "FakeLocator":
        return self

    async def count(self) -> int:
        return 1 if self.page.visible(self.selector) else 0

    async def wait_for(self, state: str, timeout: float) -> None:
        if state == "hidden":
            self.page.hidden.update(self.page.shown)
            self.page.shown.clear()
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout / 1000
        while not self.page.visible(self.selector):
            if loop.time() >= deadline:
                raise PlaywrightTimeoutError(f"{self.selector} is not visible")
            await asyncio.sleep(0.01)


class FakePage:
    """Minimal stand-in for playwright Page used by Guard."""

    def __init__(self) -> None:
        self.url = "https://www.tiktok.com/search/video?q=cats"
        self.shown: set[str] = set()
        self.hidden: set[str] = set()
        self.reloads = 0

    def visible(self, selector: str) -> bool:
        return selector in self.shown

    def locator(self, selector: str) -> FakeLocator:
        return FakeLocator(self, selector)

    async def reload(self, **_: Any) -> None:
        self.reloads += 1


@pytest.fixture
def fake_page() -> FakePage:
    return FakePage()
