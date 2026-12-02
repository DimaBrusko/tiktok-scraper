"""Waiting for API responses while watching for captcha and login walls."""

import asyncio
import logging

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page

from .collector import ApiCollector, ApiResponse

log = logging.getLogger(__name__)

CAPTCHA_SELECTOR = ", ".join(
    [
        "#captcha-verify-container-main-page",
        "#captcha_container",
        ".captcha-verify-container",
        ".captcha_verify_container",
        "[id^='secsdk-captcha']",
        "iframe[src*='captcha']",
    ]
)
LOGIN_SELECTOR = "#loginContainer, [data-e2e='login-modal']"
LOGIN_CLOSE_SELECTOR = "[data-e2e='modal-close-inner-button']"
POLL_INTERVAL = 0.5
CAPTCHA_RENDER_TIMEOUT = 5.0
POPUP_CLOSE_TIMEOUT = 3.0
RELOAD_SETTLE = 5.0


class CaptchaError(RuntimeError):
    pass


class LoginRequiredError(RuntimeError):
    pass


class Guard:
    def __init__(self, page: Page, collector: ApiCollector, captcha_timeout: float) -> None:
        self.page = page
        self.collector = collector
        self.captcha_timeout = captcha_timeout
        self._reloaded = False

    def _shown(self, selector: str) -> Locator:
        return self.page.locator(selector).filter(visible=True).first

    async def _visible(self, selector: str) -> bool:
        try:
            return await self._shown(selector).count() > 0
        except PlaywrightError:
            return False

    async def captcha_visible(self) -> bool:
        return await self._visible(CAPTCHA_SELECTOR)

    async def login_visible(self) -> bool:
        return await self._visible(LOGIN_SELECTOR)

    async def watch_login_popup(self) -> None:
        """Close the login suggestion before any click or typing it would block."""
        # Playwright checks the handler locator in strict mode, so it must resolve to one element.
        await self.page.add_locator_handler(self._shown(LOGIN_SELECTOR), self.dismiss_login_popup)

    async def await_response(self, future: asyncio.Future[ApiResponse], timeout: float) -> ApiResponse | None:
        """Wait for a response; time spent on a captcha does not count toward timeout."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            done, _ = await asyncio.wait({future}, timeout=POLL_INTERVAL)
            if done:
                return future.result()
            if await self.captcha_appeared():
                await self.handle_captcha()
                deadline = loop.time() + timeout
        return None

    async def captcha_appeared(self, expect_render: bool = False) -> bool:
        """Detect a captcha by its container or by requests to the verification service.

        The widget renders a few seconds after its first request, so on a signal
        (or when the caller expects a captcha) its container is awaited briefly.
        """
        if await self.captcha_visible():
            return True
        signaled = self.collector.consume_captcha_signal()
        if not (signaled or expect_render):
            return False
        try:
            await self._shown(CAPTCHA_SELECTOR).wait_for(state="visible", timeout=CAPTCHA_RENDER_TIMEOUT * 1000)
        except PlaywrightError:
            return False
        return True

    async def check(self, expect_render: bool = False) -> bool:
        """Handle a captcha if one is on screen; return True if there was one.

        expect_render is used after an unusable API response: anti-bot answers
        come with empty bodies and the captcha shows up right after them.
        """
        if not await self.captcha_appeared(expect_render):
            return False
        await self.handle_captcha()
        return True

    async def handle_captcha(self) -> None:
        log.warning("Captcha detected: solve it in the browser window (waiting up to %ss)", int(self.captcha_timeout))
        if await self._wait_hidden(CAPTCHA_SELECTOR, self.captcha_timeout):
            log.info("Captcha solved, continuing")
            return
        # One reload per run, so an unattended run ends instead of waiting forever.
        if not self._reloaded:
            self._reloaded = True
            log.warning("Captcha not solved in time, reloading the page once")
            await self.page.reload(wait_until="domcontentloaded")
            await asyncio.sleep(RELOAD_SETTLE)
            if not await self.captcha_visible():
                return
        raise CaptchaError("captcha was not solved; rerun the scraper and solve it in the browser window")

    async def wait_for_login(self) -> None:
        """Wait for a manual login unless the login window is the closable suggestion."""
        await self.dismiss_login_popup()
        if await self._wait_hidden(LOGIN_SELECTOR, POPUP_CLOSE_TIMEOUT):
            return
        log.warning("Login required: log in in the browser window (waiting up to %ss)", int(self.captcha_timeout))
        if not await self._wait_hidden(LOGIN_SELECTOR, self.captcha_timeout):
            raise LoginRequiredError("login was not completed in time")
        log.info("Login completed, continuing")

    async def dismiss_login_popup(self) -> None:
        """Close the non-blocking login suggestion TikTok shows to anonymous visitors."""
        if not await self.login_visible():
            return
        close = self.page.locator(LOGIN_CLOSE_SELECTOR).first
        try:
            if await close.is_visible():
                await close.click()
            else:
                await self.page.keyboard.press("Escape")
        except PlaywrightError as exc:
            log.debug("Cannot close login popup: %s", exc)

    async def _wait_hidden(self, selector: str, timeout: float) -> bool:
        try:
            await self._shown(selector).wait_for(state="hidden", timeout=timeout * 1000)
        except PlaywrightError:
            return False
        return True
