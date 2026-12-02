import copy

from tiktok_scraper.parsers import is_regular_item, parse_comment, parse_video, video_url


def test_parse_video_core_fields(search_page):
    item = search_page["item_list"][0]
    video = parse_video(item, position=1)

    assert video.id == "7706191862138277138"
    assert video.url == "https://www.tiktok.com/@kittensklout/video/7706191862138277138"
    assert video.description.startswith("so cute")
    assert video.created_at_unix == 1794237617
    assert video.created_at.isoformat() == "2026-11-09T15:20:17+00:00"
    assert video.author.unique_id == "kittensklout"
    assert video.author.followers == 325100
    assert video.stats.likes == 55700
    assert video.stats.comments == 142
    assert video.stats.views == 290800
    assert video.media.play_url and video.media.cover
    assert video.media.duration == 61
    assert video.music.title.startswith("Solo piano")
    assert video.hashtags[:2] == ["catsoftiktok", "fyp"]
    assert not video.is_photo_post


def test_missing_values_stay_null(search_page):
    item = search_page["item_list"][2]
    video = parse_video(item, position=3)

    assert video.media.download_url is None
    assert video.location.name == "Kips Bay"

    bare = parse_video({"id": "1"}, position=1)
    assert bare.author.unique_id is None
    assert bare.stats.likes is None
    assert bare.music is None
    assert bare.created_at is None
    assert bare.url == "https://www.tiktok.com/@_/video/1"


def test_stats_fall_back_to_v2():
    item = {"id": "1", "stats": {}, "statsV2": {"playCount": "1200", "diggCount": "7"}}
    stats = parse_video(item, position=1).stats
    assert stats.views == 1200
    assert stats.likes == 7


def test_photo_post(search_page):
    item = copy.deepcopy(search_page["item_list"][0])
    item["imagePost"] = {
        "cover": {"imageURL": {"urlList": ["https://example.com/cover.jpg"]}},
        "images": [
            {"imageURL": {"urlList": ["https://example.com/1.jpg"]}},
            {"imageURL": {"urlList": ["https://example.com/2.jpg"]}},
        ],
    }
    item["video"] = {}
    video = parse_video(item, position=1)

    assert video.is_photo_post
    assert video.url.endswith(f"/photo/{item['id']}")
    assert video.media.images == ["https://example.com/1.jpg", "https://example.com/2.jpg"]
    assert video.media.cover == "https://example.com/cover.jpg"


def test_regular_items_filter(search_page):
    item = search_page["item_list"][0]
    assert is_regular_item(item)
    assert not is_regular_item({**item, "isAd": True})
    assert not is_regular_item({**item, "liveRoomInfo": {"roomId": "1"}})
    assert not is_regular_item({"desc": "no id"})


def test_parse_comment(comment_page):
    raw = comment_page["comments"][0]
    comment = parse_comment(raw)

    assert comment.id == raw["cid"]
    assert comment.video_id == "7706191862138277138"
    assert comment.text == raw["text"]
    assert comment.created_at_unix == raw["create_time"]
    assert comment.likes == raw["digg_count"]
    assert comment.replies_count == raw["reply_comment_total"]
    assert comment.author.unique_id == raw["user"]["unique_id"]
    assert comment.author.avatar_url
    assert comment.pinned is False


def test_parse_comment_pinned_with_image(comment_page):
    raw = {
        **comment_page["comments"][1],
        "stick_position": 1,
        "image_list": [{"origin_url": {"url_list": ["https://example.com/c.jpg"]}}],
    }
    comment = parse_comment(raw)
    assert comment.pinned is True
    assert comment.images == ["https://example.com/c.jpg"]


def test_video_comments_attached(search_page, comment_page):
    item = search_page["item_list"][0]
    video = parse_video(item, 1, comment_page["comments"], comment_page["total"])
    assert video.comments_total == 142
    assert {c.video_id for c in video.comments} == {item["id"]}


def test_video_url_without_author():
    assert video_url({"id": "5"}) == "https://www.tiktok.com/@_/video/5"
