"""Interception of TikTok API responses.

Responses are matched to waiters by (endpoint, key): search pages by keyword
and offset, comment pages by aweme_id. Matching never relies on the order in
which responses arrive.
"""

import asyncio
import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Response

log = logging.getLogger(__name__)

CAPTCHA_URL_MARKERS = ("/captcha/", "verification")


class Endpoint(StrEnum):
    SEARCH = "/api/search/item/full/"
    COMMENTS = "/api/comment/list/"

    @classmethod
    def from_path(cls, path: str) -> "Endpoint | None":
        normalized = path if path.endswith("/") else f"{path}/"
        for endpoint in cls:
            if normalized == endpoint.value:
                return endpoint
        return None


def search_key(keyword: str, offset: int | str) -> str:
    return f"{keyword.strip().lower()}:{offset}"


@dataclass(frozen=True)
class ApiResponse:
    endpoint: Endpoint
    key: str | None
    status: int
    data: dict[str, Any] | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.data is not None


@dataclass
class ApiCollector:
    responses: dict[tuple[Endpoint, str], ApiResponse] = field(default_factory=dict)
    endpoints_seen: set[str] = field(default_factory=set)
    captcha_signal: bool = False
    _waiters: dict[tuple[Endpoint, str], list[asyncio.Future[ApiResponse]]] = field(
        default_factory=lambda: defaultdict(list)
    )

    async def on_response(self, response: Response) -> None:
        """Handler for BrowserContext 'response' events."""
        url = urlsplit(response.url)
        if any(marker in url.netloc or marker in url.path for marker in CAPTCHA_URL_MARKERS):
            self.captcha_signal = True
            log.info("Verification service request: %s%s", url.netloc, url.path)
            return
        endpoint = Endpoint.from_path(url.path)
        if endpoint is None:
            return
        try:
            body = await response.body()
        except PlaywrightError as exc:
            log.warning("Cannot read body of %s: %s", endpoint.value, exc)
            body = b""
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.feed(endpoint, query, response.status, body)

    def feed(self, endpoint: Endpoint, query: dict[str, str], status: int, body: bytes) -> ApiResponse:
        response = self._parse(endpoint, query, status, body)
        if response.ok:
            log.info("Captured %s key=%s", endpoint.value, response.key)
            self.endpoints_seen.add(endpoint.value)
        else:
            log.warning("Unusable %s key=%s status=%s: %s", endpoint.value, response.key, status, response.error)
        if response.key is None:
            return response
        slot = (endpoint, response.key)
        if response.ok or slot not in self.responses:
            self.responses[slot] = response
        for future in self._waiters.pop(slot, []):
            if not future.done():
                future.set_result(response)
        return response

    def expect(self, endpoint: Endpoint, key: str, *, use_cached: bool = True) -> asyncio.Future[ApiResponse]:
        """Return a future resolved by the next response for (endpoint, key).

        With use_cached, an already captured successful response resolves it at once.
        """
        future: asyncio.Future[ApiResponse] = asyncio.get_running_loop().create_future()
        cached = self.responses.get((endpoint, key))
        if use_cached and cached is not None and cached.ok:
            future.set_result(cached)
        else:
            self._waiters[(endpoint, key)].append(future)
        return future

    def consume_captcha_signal(self) -> bool:
        """Return True once per burst of verification service requests."""
        signaled, self.captcha_signal = self.captcha_signal, False
        return signaled

    @staticmethod
    def _parse(endpoint: Endpoint, query: dict[str, str], status: int, body: bytes) -> ApiResponse:
        key = _key_from_query(endpoint, query)
        if not body:
            return ApiResponse(endpoint, key, status, error="empty body")
        try:
            data = json.loads(body)
        except ValueError:
            return ApiResponse(endpoint, key, status, error="non-JSON body")
        if not isinstance(data, dict):
            return ApiResponse(endpoint, key, status, error="unexpected JSON type")
        if key is None and endpoint is Endpoint.COMMENTS:
            key = next((c.get("aweme_id") for c in data.get("comments") or [] if c.get("aweme_id")), None)
        if status >= 400:
            return ApiResponse(endpoint, key, status, data, error=f"HTTP {status}")
        code = data.get("status_code", 0)
        if code not in (0, None):
            return ApiResponse(endpoint, key, status, data, error=f"status_code={code} {data.get('status_msg', '')}")
        return ApiResponse(endpoint, key, status, data)


def _key_from_query(endpoint: Endpoint, query: dict[str, str]) -> str | None:
    if endpoint is Endpoint.COMMENTS:
        return query.get("aweme_id")
    keyword = query.get("keyword")
    if keyword is None:
        return None
    return search_key(keyword, query.get("offset") or query.get("cursor") or 0)
