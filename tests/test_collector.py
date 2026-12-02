import json

import pytest

from tiktok_scraper.collector import ApiCollector, Endpoint, search_key


def body(data) -> bytes:
    return json.dumps(data).encode()


class FakeResponse:
    def __init__(self, url: str, data=None, status: int = 200) -> None:
        self.url = url
        self.status = status
        self._body = b"" if data is None else body(data)

    async def body(self) -> bytes:
        return self._body


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api/search/item/full/", Endpoint.SEARCH),
        ("/api/search/item/full", Endpoint.SEARCH),
        ("/api/comment/list/", Endpoint.COMMENTS),
        ("/api/comment/list/reply/", None),
        ("/api/search/general/full/", None),
    ],
)
def test_endpoint_from_path(path, expected):
    assert Endpoint.from_path(path) is expected


async def test_search_matched_by_keyword_and_offset(search_page):
    collector = ApiCollector()
    first = collector.expect(Endpoint.SEARCH, search_key("cats", 0))
    second = collector.expect(Endpoint.SEARCH, search_key("cats", 12))

    collector.feed(Endpoint.SEARCH, {"keyword": "dogs", "offset": "0"}, 200, body(search_page))
    collector.feed(Endpoint.SEARCH, {"keyword": "cats", "offset": "12"}, 200, body(search_page))
    assert second.done() and not first.done()

    collector.feed(Endpoint.SEARCH, {"keyword": "Cats", "offset": "0"}, 200, body(search_page))
    assert first.done() and first.result().ok
    assert collector.endpoints_seen == {Endpoint.SEARCH.value}


async def test_comments_matched_by_aweme_id_regardless_of_order(comment_page):
    collector = ApiCollector()
    a = collector.expect(Endpoint.COMMENTS, "111")
    b = collector.expect(Endpoint.COMMENTS, "222")

    collector.feed(Endpoint.COMMENTS, {"aweme_id": "222"}, 200, body({"comments": [], "total": 0}))
    collector.feed(Endpoint.COMMENTS, {"aweme_id": "111"}, 200, body(comment_page))

    assert a.result().data["total"] == 142
    assert b.result().data["total"] == 0


async def test_comment_key_taken_from_body_when_query_lacks_it(comment_page):
    collector = ApiCollector()
    future = collector.expect(Endpoint.COMMENTS, "7706191862138277138")
    collector.feed(Endpoint.COMMENTS, {}, 200, body(comment_page))
    assert future.result().ok


@pytest.mark.parametrize(
    ("status", "payload", "error"),
    [
        (200, b"", "empty body"),
        (200, b"<html>", "non-JSON body"),
        (200, b"[]", "unexpected JSON type"),
        (403, body({"status_code": 0}), "HTTP 403"),
        (200, body({"status_code": 10201, "status_msg": "blocked"}), "status_code=10201"),
    ],
)
async def test_unusable_responses_resolve_with_error(status, payload, error):
    collector = ApiCollector()
    future = collector.expect(Endpoint.COMMENTS, "1")
    collector.feed(Endpoint.COMMENTS, {"aweme_id": "1"}, status, payload)

    response = future.result()
    assert not response.ok
    assert response.error.startswith(error)
    assert collector.endpoints_seen == set()


async def test_failed_response_does_not_replace_cached_success(comment_page):
    collector = ApiCollector()
    collector.feed(Endpoint.COMMENTS, {"aweme_id": "1"}, 200, body(comment_page))
    collector.feed(Endpoint.COMMENTS, {"aweme_id": "1"}, 200, b"")

    cached = collector.expect(Endpoint.COMMENTS, "1")
    assert cached.done() and cached.result().ok

    fresh = collector.expect(Endpoint.COMMENTS, "1", use_cached=False)
    assert not fresh.done()


async def test_on_response_routes_api_and_ignores_rest(comment_page):
    collector = ApiCollector()
    future = collector.expect(Endpoint.COMMENTS, "9")

    await collector.on_response(FakeResponse("https://www.tiktok.com/api/explore/item_list/?x=1", {"a": 1}))
    await collector.on_response(
        FakeResponse("https://www.tiktok.com/api/comment/list/?aweme_id=9&count=20&msToken=t", comment_page)
    )
    assert future.result().ok
    assert not collector.consume_captcha_signal()


async def test_verification_requests_raise_captcha_signal():
    collector = ApiCollector()
    await collector.on_response(FakeResponse("https://verification-va.tiktok.com/captcha/get?x=1", {}))
    assert collector.consume_captcha_signal()
    assert not collector.consume_captcha_signal()
