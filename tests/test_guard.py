import asyncio

import pytest

from tiktok_scraper import guard as guard_module
from tiktok_scraper.collector import ApiCollector, ApiResponse, Endpoint
from tiktok_scraper.guard import CAPTCHA_SELECTOR, LOGIN_SELECTOR, CaptchaError, Guard, LoginRequiredError


@pytest.fixture(autouse=True)
def fast_polling(monkeypatch):
    monkeypatch.setattr(guard_module, "POLL_INTERVAL", 0.01)
    monkeypatch.setattr(guard_module, "RELOAD_SETTLE", 0)


async def test_await_response_times_out(fake_page):
    guard = Guard(fake_page, ApiCollector(), captcha_timeout=1)
    future = asyncio.get_running_loop().create_future()
    assert await guard.await_response(future, timeout=0.05) is None


async def test_await_response_returns_result(fake_page):
    guard = Guard(fake_page, ApiCollector(), captcha_timeout=1)
    future = asyncio.get_running_loop().create_future()
    expected = ApiResponse(Endpoint.COMMENTS, "1", 200, {"comments": []})
    asyncio.get_running_loop().call_later(0.02, future.set_result, expected)
    assert await guard.await_response(future, timeout=1) is expected


async def test_captcha_solved_then_waiting_continues(fake_page):
    guard = Guard(fake_page, ApiCollector(), captcha_timeout=1)
    fake_page.shown.add(CAPTCHA_SELECTOR)
    future = asyncio.get_running_loop().create_future()
    asyncio.get_running_loop().call_later(0.05, future.set_result, "done")

    assert await guard.await_response(future, timeout=1) == "done"
    assert CAPTCHA_SELECTOR in fake_page.hidden
    assert fake_page.reloads == 0


async def test_unsolved_captcha_reloads_once_then_aborts(fake_page, monkeypatch):
    guard = Guard(fake_page, ApiCollector(), captcha_timeout=1)
    fake_page.shown.add(CAPTCHA_SELECTOR)

    async def never_hidden(selector, timeout):
        return False

    monkeypatch.setattr(guard, "_wait_hidden", never_hidden)
    with pytest.raises(CaptchaError):
        await guard.check()
    assert fake_page.reloads == 1


async def test_page_is_reloaded_once_per_run(fake_page, monkeypatch):
    guard = Guard(fake_page, ApiCollector(), captcha_timeout=1)
    fake_page.shown.add(CAPTCHA_SELECTOR)

    async def never_hidden(selector, timeout):
        return False

    async def reload(**_):
        fake_page.reloads += 1
        fake_page.shown.clear()

    monkeypatch.setattr(guard, "_wait_hidden", never_hidden)
    monkeypatch.setattr(fake_page, "reload", reload)
    await guard.check()
    assert fake_page.reloads == 1

    fake_page.shown.add(CAPTCHA_SELECTOR)
    with pytest.raises(CaptchaError):
        await guard.check()
    assert fake_page.reloads == 1


async def test_closable_login_popup_is_not_a_login_wall(fake_page, monkeypatch):
    guard = Guard(fake_page, ApiCollector(), captcha_timeout=1)
    fake_page.shown.add(LOGIN_SELECTOR)
    waits = []

    async def dismiss():
        fake_page.shown.discard(LOGIN_SELECTOR)

    async def wait_hidden(selector, timeout):
        waits.append(timeout)
        return not fake_page.visible(selector)

    monkeypatch.setattr(guard, "dismiss_login_popup", dismiss)
    monkeypatch.setattr(guard, "_wait_hidden", wait_hidden)
    await guard.wait_for_login()
    assert waits == [guard_module.POPUP_CLOSE_TIMEOUT]


async def test_login_window_that_stays_requires_login(fake_page, monkeypatch):
    guard = Guard(fake_page, ApiCollector(), captcha_timeout=1)
    fake_page.shown.add(LOGIN_SELECTOR)

    async def ignore():
        return None

    async def wait_hidden(selector, timeout):
        return not fake_page.visible(selector)

    monkeypatch.setattr(guard, "dismiss_login_popup", ignore)
    monkeypatch.setattr(guard, "_wait_hidden", wait_hidden)
    with pytest.raises(LoginRequiredError):
        await guard.wait_for_login()
