import json
from datetime import UTC, datetime
from pathlib import Path

from tiktok_scraper.models import RunParams
from tiktok_scraper.output import build_results, raw_path, write_json
from tiktok_scraper.scraper import CollectedVideo


def test_build_and_write_results(tmp_path, search_page, comment_page):
    collected = [
        CollectedVideo(search_page["item_list"][0], comment_page["comments"], comment_page["total"]),
        CollectedVideo(search_page["item_list"][1]),
    ]
    params = RunParams(videos=2, comments=20, captcha_timeout=600)
    result, raw = build_results(
        "cats",
        params,
        collected,
        {"/api/comment/list/", "/api/search/item/full/"},
        collected_at=datetime(2026, 12, 2, 10, 0, 0, 123, tzinfo=UTC),
    )

    output = tmp_path / "out" / "result.json"
    write_json(output, result)
    write_json(raw_path(output), raw)

    data = json.loads(output.read_text())
    assert data["meta"]["keyword"] == "cats"
    assert data["meta"]["collected_at"] == "2026-12-02T10:00:00Z"
    assert data["meta"]["endpoints"] == ["/api/comment/list/", "/api/search/item/full/"]
    assert [v["position"] for v in data["videos"]] == [1, 2]
    assert len(data["videos"][0]["comments"]) == len(comment_page["comments"])
    assert data["videos"][1]["comments"] == []

    raw_data = json.loads(raw_path(output).read_text())
    assert raw_data["videos"][0]["item"]["id"] == search_page["item_list"][0]["id"]
    assert raw_data["videos"][0]["comments"][0]["cid"] == comment_page["comments"][0]["cid"]


def test_raw_path():
    assert raw_path(Path("output/result.json")) == Path("output/result_raw.json")
