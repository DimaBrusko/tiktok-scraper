"""Browser navigation. Page markup is used only to find elements to interact with;
all data comes from intercepted API responses."""

import asyncio
import logging
import random
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from .collector import ApiCollector, ApiResponse, Endpoint, search_key
from .guard import Guard
from .parsers import TIKTOK_URL, is_regular_item, to_int, video_url

log = logging.getLogger(__name__)

NAV_SEARCH = "[data-e2e='nav-search']"
SEARCH_INPUT = "input[data-e2e='search-user-input']"
SEARCH_TABS = "#search-tabs button[data-testid='tux-web-tab-bar']"
VIDEOS_TAB_INDEX = 2
VIDEO_TILE = "[data-e2e='search_video-item']"
VIDEO_CLOSE = "[data-e2e='browse-close']"
COMMENT_ICON = "[data-e2e='comment-icon'], [data-e2e='browse-comment-icon']"
SEARCH_URL = re.compile(r"/search(/\w+)?\?")
VIDEOS_TAB_URL = re.compile(r"/search/video\?")

FIRST_TIMEOUT = 20.0
RETRY_TIMEOUT = 10.0
RETRY_ATTEMPTS = 3
RETRY_BASE_DELAY = 2.0
NO_COMMENTS_TIMEOUT = 5.0
NAVIGATION_TIMEOUT = 10_000
CLICK_TIMEOUT = 10_000

Action = Callable[[], Awaitable[None]]


class ScraperError(RuntimeError):
    pass


@dataclass
class CollectedVideo:
    item: dict[str, Any]
    comments: list[dict[str, Any]] = field(default_factory=list)
    comments_total: int | None = None


async def pause(low: float = 1.0, high: float = 3.0) -> None:
    await asyncio.sleep(random.uniform(low, high))


class TikTokScraper:
    def __init__(
        self,
        page: Page,
        collector: ApiCollector,
        guard: Guard,
        keyword: str,
        videos: int,
        comments: int,
    ) -> None:
        self.page = page
        self.collector = collector
        self.guard = guard
        self.keyword = keyword
        self.videos_limit = videos
        self.comments_limit = comments

    @property
    def videos_tab_url(self) -> str:
        return f"{TIKTOK_URL}/search/video?q={quote(self.keyword)}"

    async def run(self) -> list[CollectedVideo]:
        await self.guard.watch_login_popup()
        await self.open_home()
        items = await self.search()
        collected = []
        for position, item in enumerate(items, start=1):
            log.info("Video %d/%d: %s", position, len(items), video_url(item))
            collected.append(await self.collect_video(item))
            await pause(1.5, 3.5)
        return collected

    async def open_home(self) -> None:
        await self.page.goto(TIKTOK_URL, wait_until="domcontentloaded")
        await pause(3, 5)
        await self.guard.check()

    async def search(self) -> list[dict[str, Any]]:
        response = await self._request(
            Endpoint.SEARCH,
            search_key(self.keyword, 0),
            self._submit_search,
            self._goto_videos_tab,
            "search results",
        )
        if response is None:
            raise ScraperError("TikTok did not return search results")

        items: dict[str, dict[str, Any]] = {}
        offset = 0
        while True:
            data = response.data or {}
            for item in data.get("item_list") or []:
                if is_regular_item(item):
                    items.setdefault(str(item["id"]), item)
            cursor = to_int(data.get("cursor"))
            if len(items) >= self.videos_limit or not data.get("has_more") or cursor is None or cursor <= offset:
                break
            offset = cursor
            log.info("Got %d videos so far, loading more results", len(items))
            response = await self._request(
                Endpoint.SEARCH,
                search_key(self.keyword, offset),
                self._scroll_results,
                self._scroll_results,
                "more search results",
            )
            if response is None:
                break

        if not items:
            raise ScraperError(f"TikTok returned no videos for {self.keyword!r}")
        selected = list(items.values())[: self.videos_limit]
        if len(selected) < self.videos_limit:
            log.warning("Only %d videos found for %r", len(selected), self.keyword)
        return selected

    async def collect_video(self, item: dict[str, Any]) -> CollectedVideo:
        video_id = str(item["id"])
        expected = to_int((item.get("stats") or {}).get("commentCount"))

        async def open_video() -> None:
            await self._open_video(item)

        async def reopen_video() -> None:
            if video_id in self.page.url:
                await self.page.reload(wait_until="domcontentloaded")
            else:
                await self.page.goto(video_url(item), wait_until="domcontentloaded")
            await self._open_comments_panel()

        if expected == 0:
            future = self.collector.expect(Endpoint.COMMENTS, video_id)
            await self._run(open_video)
            response = await self.guard.await_response(future, NO_COMMENTS_TIMEOUT)
            response = response if response and response.ok else None
        else:
            response = await self._request(Endpoint.COMMENTS, video_id, open_video, reopen_video, "comments")

        collected = CollectedVideo(item=item, comments_total=expected)
        if response is not None:
            data = response.data or {}
            own = [c for c in data.get("comments") or [] if str(c.get("aweme_id", video_id)) == video_id]
            collected.comments = own[: self.comments_limit]
            total = to_int(data.get("total"))
            collected.comments_total = expected if total is None else total
            log.info("Captured %d comments (total %s)", len(collected.comments), collected.comments_total)
        elif expected:
            log.error("No comments captured for video %s", video_id)

        await pause(1, 2.5)
        await self._close_video()
        return collected

    async def _request(
        self,
        endpoint: Endpoint,
        key: str,
        action: Action,
        retry_action: Action,
        label: str,
    ) -> ApiResponse | None:
        """Run an action and wait for its API response, repeating on failure."""
        future = self.collector.expect(endpoint, key)
        await self._run(action)
        response = await self.guard.await_response(future, FIRST_TIMEOUT)
        for attempt in range(1, RETRY_ATTEMPTS + 1):
            if response is not None and response.ok:
                return response
            reason = response.error if response else "timeout"
            log.warning("No usable %s (%s), retry %d/%d", label, reason, attempt, RETRY_ATTEMPTS)
            if not await self.guard.check(expect_render=response is not None):
                await asyncio.sleep(RETRY_BASE_DELAY * attempt)
            response = await self._attempt(endpoint, key, retry_action)
        if response is not None and response.ok:
            return response
        if await self.guard.login_visible():
            await self.guard.wait_for_login()
            response = await self._attempt(endpoint, key, retry_action)
            if response is not None and response.ok:
                return response
        return None

    async def _attempt(self, endpoint: Endpoint, key: str, action: Action) -> ApiResponse | None:
        future = self.collector.expect(endpoint, key)
        await self._run(action)
        return await self.guard.await_response(future, RETRY_TIMEOUT)

    async def _run(self, action: Action) -> None:
        try:
            await action()
        except PlaywrightError as exc:
            log.warning("Browser action failed: %s", exc.message.splitlines()[0])

    async def _submit_search(self) -> None:
        try:
            await self.page.locator(NAV_SEARCH).first.click()
            await pause(0.8, 1.6)
            box = self.page.locator(SEARCH_INPUT).filter(visible=True).first
            await box.click()
            await box.press_sequentially(self.keyword, delay=random.randint(70, 150))
            await pause(0.5, 1.2)
            await box.press("Enter")
            await self.page.wait_for_url(SEARCH_URL, timeout=NAVIGATION_TIMEOUT)
        except PlaywrightError as exc:
            log.warning("Search box unavailable (%s), opening results directly", exc.message.splitlines()[0])
            await self._goto_videos_tab()
            return
        await pause(2, 4)
        await self.guard.check()
        await self._open_videos_tab()

    async def _open_videos_tab(self) -> None:
        # Tabs carry no stable attributes and their labels are localized,
        # so the tab is chosen by position and verified by the resulting URL.
        tabs = self.page.locator(SEARCH_TABS)
        try:
            await tabs.nth(VIDEOS_TAB_INDEX).click()
            await self.page.wait_for_url(VIDEOS_TAB_URL, timeout=NAVIGATION_TIMEOUT)
        except PlaywrightError:
            log.warning("Videos tab not reached by click, opening it directly")
            await self._goto_videos_tab()

    async def _goto_videos_tab(self) -> None:
        await self.page.goto(self.videos_tab_url, wait_until="domcontentloaded")

    async def _scroll_results(self) -> None:
        tiles = self.page.locator(VIDEO_TILE)
        if await tiles.count():
            await tiles.last.scroll_into_view_if_needed()
        await self.page.mouse.wheel(0, 2000)
        await pause(1, 2)

    async def _open_video(self, item: dict[str, Any]) -> None:
        video_id = str(item["id"])
        link = self.page.locator(f"{VIDEO_TILE} a[href*='/{video_id}']").first
        if await link.count():
            try:
                await link.scroll_into_view_if_needed(timeout=CLICK_TIMEOUT)
                await pause(0.5, 1.2)
                await link.click(timeout=CLICK_TIMEOUT)
                await self.page.wait_for_url(re.compile(video_id), timeout=NAVIGATION_TIMEOUT)
                return
            except PlaywrightError:
                log.warning("Video %s not opened from its tile (%s), opening it directly", video_id, self.page.url)
        else:
            log.warning("Tile for video %s not found on the results page, opening it directly", video_id)
        await self.page.goto(video_url(item), wait_until="domcontentloaded")
        await self._open_comments_panel()

    async def _open_comments_panel(self) -> None:
        # A standalone video page requests comments only when the panel is opened.
        await pause(1.5, 3)
        await self.guard.check()
        icon = self.page.locator(COMMENT_ICON).filter(visible=True).first
        await icon.click(timeout=CLICK_TIMEOUT)

    async def _close_video(self) -> None:
        close = self.page.locator(VIDEO_CLOSE).filter(visible=True).first
        try:
            if await close.count():
                await close.click()
                await self.page.wait_for_url(VIDEOS_TAB_URL, timeout=NAVIGATION_TIMEOUT)
                return
        except PlaywrightError:
            pass
        if not VIDEOS_TAB_URL.search(self.page.url):
            await self._run(self._goto_videos_tab)
            await pause(2, 3)
