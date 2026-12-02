import logging
from pathlib import Path

from playwright.async_api import BrowserContext, Playwright
from playwright.async_api import Error as PlaywrightError

log = logging.getLogger(__name__)

VIEWPORT = {"width": 1280, "height": 800}
LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled", "--hide-crash-restore-bubble"]


async def launch_context(playwright: Playwright, profile_dir: Path) -> BrowserContext:
    """Launch a visible browser with a persistent profile.

    Installed Google Chrome is preferred; bundled Chromium is the fallback.
    """
    profile_dir.mkdir(parents=True, exist_ok=True)
    options = {
        "headless": False,
        "viewport": VIEWPORT,
        "args": LAUNCH_ARGS,
        "ignore_default_args": ["--enable-automation"],
    }
    try:
        context = await playwright.chromium.launch_persistent_context(profile_dir, channel="chrome", **options)
        log.info("Using installed Google Chrome")
    except PlaywrightError:
        log.info("Google Chrome not found, using Playwright Chromium")
        context = await playwright.chromium.launch_persistent_context(profile_dir, **options)
    return context
