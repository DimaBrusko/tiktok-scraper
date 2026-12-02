import asyncio
import json

import pytest

from tiktok_scraper import guard as guard_module
from tiktok_scraper import scraper as scraper_module
from tiktok_scraper.collector import ApiCollector, Endpoint, search_key
from tiktok_scraper.guard import Guard
from tiktok_scraper.scraper import ScraperError, TikTokScraper


@pytest.fixture(autouse=True)
def no_delays(monkeypatch):
    async def instant(*_):
        return None

    monkeypatch.setattr(scraper_module, "pause", instant)
    monkeypatch.setattr(scraper_module, "RETRY_BASE_DELAY", 0)
    monkeypatch.setattr(scraper_module, "FIRST_TIMEOUT", 0.05)
    monkeypatch.setattr(scraper_module, "RETRY_TIMEOUT", 0.05)
    monkeypatch.setattr(scraper_module, "NO_COMMENTS_TIMEOUT", 0.05)
    monkeypatch.setattr(guard_module, "POLL_INTERVAL", 0.01)
    monkeypatch.setattr(guard_module, "CAPTCHA_RENDER_TIMEOUT", 0.1)


@pytest.fixture
def scraper(fake_page):
    collector = ApiCollector()
    guard = Guard(fake_page, collector, captcha_timeout=1)
    return TikTokScraper(fake_page, collector, guard, keyword="cats", videos=2, comments=2)


def make_action(scraper, endpoint, query, payloads):
    """Return an action that feeds the next payload into the collector, like a browser request would."""
    calls = []

    async def action():
        payload = payloads[len(calls)] if len(calls) < len(payloads) else None
        calls.append(payload)
        if payload is not None:
            scraper.collector.feed(endpoint, query, 200, payload)

    return action, calls


async def test_request_retries_after_empty_response(scraper, comment_page):
    good = json.dumps(comment_page).encode()
    action, calls = make_action(scraper, Endpoint.COMMENTS, {"aweme_id": "1"}, [b"", b"", good])

    response = await scraper._request(Endpoint.COMMENTS, "1", action, action, "comments")

    assert response.ok
    assert len(calls) == 3


async def test_request_gives_up_after_three_retries(scraper):
    action, calls = make_action(scraper, Endpoint.COMMENTS, {"aweme_id": "1"}, [])

    assert await scraper._request(Endpoint.COMMENTS, "1", action, action, "comments") is None
    assert len(calls) == 4


async def test_search_skips_ads_and_paginates(scraper, search_page):
    first = dict(search_page, item_list=[dict(search_page["item_list"][0], isAd=True)], cursor=12)
    second = dict(search_page, item_list=search_page["item_list"][1:], has_more=0)

    async def submit():
        scraper.collector.feed(Endpoint.SEARCH, {"keyword": "cats", "offset": "0"}, 200, json.dumps(first).encode())

    async def scroll():
        scraper.collector.feed(Endpoint.SEARCH, {"keyword": "cats", "offset": "12"}, 200, json.dumps(second).encode())

    scraper._submit_search = submit
    scraper._goto_videos_tab = submit
    scraper._scroll_results = scroll

    items = await scraper.search()

    assert [i["id"] for i in items] == [i["id"] for i in search_page["item_list"][1:3]]
    assert (Endpoint.SEARCH, search_key("cats", 12)) in scraper.collector.responses


async def test_search_stops_when_cursor_does_not_advance(scraper, search_page):
    page = dict(search_page, item_list=search_page["item_list"][:1], has_more=1, cursor=0)
    submit, _ = make_action(scraper, Endpoint.SEARCH, {"keyword": "cats", "offset": "0"}, [json.dumps(page).encode()])
    scroll, scrolls = make_action(scraper, Endpoint.SEARCH, {"keyword": "cats", "offset": "0"}, [])
    scraper._submit_search = submit
    scraper._scroll_results = scroll

    items = await scraper.search()

    assert [i["id"] for i in items] == [search_page["item_list"][0]["id"]]
    assert scrolls == []


async def test_search_without_videos_fails(scraper, search_page):
    page = dict(search_page, item_list=[], has_more=0)
    submit, _ = make_action(scraper, Endpoint.SEARCH, {"keyword": "cats", "offset": "0"}, [json.dumps(page).encode()])
    scraper._submit_search = submit

    with pytest.raises(ScraperError):
        await scraper.search()


async def test_collect_video_keeps_only_own_comments(scraper, search_page, comment_page):
    item = search_page["item_list"][0]
    foreign = dict(comment_page["comments"][0], cid="999", aweme_id="123")
    page = dict(comment_page, comments=[foreign, *comment_page["comments"]])

    async def open_video(_item):
        scraper.collector.feed(Endpoint.COMMENTS, {"aweme_id": "123"}, 200, b"{}")
        scraper.collector.feed(Endpoint.COMMENTS, {"aweme_id": item["id"]}, 200, json.dumps(page).encode())

    async def close_video():
        return None

    scraper._open_video = open_video
    scraper._close_video = close_video

    collected = await scraper.collect_video(item)

    assert [c["cid"] for c in collected.comments] == [c["cid"] for c in comment_page["comments"][:2]]
    assert collected.comments_total == 142


async def test_comment_total_falls_back_to_search_stats(scraper, search_page, comment_page):
    item = search_page["item_list"][0]
    page = {key: value for key, value in comment_page.items() if key != "total"}

    async def open_video(_item):
        scraper.collector.feed(Endpoint.COMMENTS, {"aweme_id": item["id"]}, 200, json.dumps(page).encode())

    async def close_video():
        return None

    scraper._open_video = open_video
    scraper._close_video = close_video

    collected = await scraper.collect_video(item)

    assert collected.comments_total == item["stats"]["commentCount"]


async def test_video_without_comments_gives_empty_list(scraper, search_page):
    item = dict(search_page["item_list"][0], stats={"commentCount": 0})

    async def noop(*_):
        return None

    scraper._open_video = noop
    scraper._close_video = noop

    collected = await scraper.collect_video(item)
    assert collected.comments == []
    assert collected.comments_total == 0


async def test_captcha_after_empty_response_is_handled_before_retry(scraper, fake_page, comment_page, monkeypatch):
    good = json.dumps(comment_page).encode()
    handled = []

    async def first_action():
        scraper.collector.feed(Endpoint.COMMENTS, {"aweme_id": "1"}, 200, b"")
        asyncio.get_running_loop().call_later(0.02, fake_page.shown.add, guard_module.CAPTCHA_SELECTOR)

    async def retry_action():
        scraper.collector.feed(Endpoint.COMMENTS, {"aweme_id": "1"}, 200, good)

    async def handle_captcha():
        handled.append(True)
        fake_page.shown.clear()

    monkeypatch.setattr(scraper.guard, "handle_captcha", handle_captcha)
    response = await scraper._request(Endpoint.COMMENTS, "1", first_action, retry_action, "comments")

    assert response.ok
    assert handled == [True]
