import argparse
import asyncio
import logging
import sys
from pathlib import Path

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright

from .browser import launch_context
from .collector import ApiCollector
from .guard import CaptchaError, Guard, LoginRequiredError
from .models import RunParams
from .output import build_results, raw_path, write_json
from .scraper import ScraperError, TikTokScraper

log = logging.getLogger("tiktok_scraper")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CAPTCHA = 3
EXIT_LOGIN = 4
EXIT_INTERRUPTED = 130


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tiktok-scraper",
        description="Collect TikTok search results and their comments from intercepted API responses.",
    )
    parser.add_argument("--keyword", default="cats", help="search keyword (default: %(default)s)")
    parser.add_argument("--videos", type=positive_int, default=5, help="number of videos (default: %(default)s)")
    parser.add_argument(
        "--comments",
        type=positive_int,
        default=20,
        help="max comments per video, taken from the first API page (default: %(default)s)",
    )
    parser.add_argument(
        "--captcha-timeout",
        type=positive_int,
        default=600,
        help="seconds to wait for a manual captcha or login (default: %(default)s)",
    )
    parser.add_argument("--output", type=Path, default=Path("output/result.json"), help="result file")
    parser.add_argument("--profile-dir", type=Path, default=Path(".profile"), help="persistent browser profile")
    parser.add_argument("--verbose", action="store_true", help="debug logging")
    return parser.parse_args(argv)


async def scrape(args: argparse.Namespace) -> None:
    collector = ApiCollector()
    async with async_playwright() as playwright:
        context = await launch_context(playwright, args.profile_dir)
        context.on("response", collector.on_response)
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            guard = Guard(page, collector, args.captcha_timeout)
            scraper = TikTokScraper(page, collector, guard, args.keyword, args.videos, args.comments)
            collected = await scraper.run()
        finally:
            await context.close()

    params = RunParams(videos=args.videos, comments=args.comments, captcha_timeout=args.captcha_timeout)
    result, raw = build_results(args.keyword, params, collected, collector.endpoints_seen)
    write_json(args.output, result)
    write_json(raw_path(args.output), raw)
    log.info("Saved %d videos to %s and %s", len(result.videos), args.output, raw_path(args.output))


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        asyncio.run(scrape(args))
    except CaptchaError as exc:
        log.error("Stopped: %s", exc)
        return EXIT_CAPTCHA
    except LoginRequiredError as exc:
        log.error("Stopped: %s", exc)
        return EXIT_LOGIN
    except ScraperError as exc:
        log.error("Stopped: %s", exc)
        return EXIT_ERROR
    except PlaywrightError as exc:
        log.error("Browser error: %s", exc.message.splitlines()[0])
        return EXIT_ERROR
    except KeyboardInterrupt:
        log.error("Interrupted")
        return EXIT_INTERRUPTED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
