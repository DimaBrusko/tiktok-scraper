"""Conversion of raw TikTok API objects into result models."""

from datetime import UTC, datetime
from typing import Any

from .models import (
    Author,
    Comment,
    CommentAuthor,
    Location,
    Media,
    Music,
    Stats,
    Video,
)

TIKTOK_URL = "https://www.tiktok.com"
HASHTAG_TYPE = 1
MENTION_TYPE = 0


def is_regular_item(item: dict[str, Any]) -> bool:
    """Return False for ads, live rooms and entries without an id."""
    if not item.get("id") or item.get("isAd"):
        return False
    return not (item.get("liveRoomInfo") or item.get("is_live"))


def video_url(item: dict[str, Any]) -> str:
    unique_id = (item.get("author") or {}).get("uniqueId") or "_"
    kind = "photo" if item.get("imagePost") else "video"
    return f"{TIKTOK_URL}/@{unique_id}/{kind}/{item['id']}"


def to_datetime(timestamp: Any) -> datetime | None:
    try:
        value = int(timestamp)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(value, tz=UTC) if value > 0 else None


def to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def first_url(container: Any) -> str | None:
    """Return the first URL of a TikTok image container (urlList / url_list)."""
    if not isinstance(container, dict):
        return None
    urls = container.get("urlList") or container.get("url_list") or []
    return urls[0] if urls else None


def _stat(primary: dict[str, Any], fallback: dict[str, Any], key: str) -> int | None:
    value = to_int(primary.get(key))
    return value if value is not None else to_int(fallback.get(key))


def parse_author(item: dict[str, Any]) -> Author:
    author = item.get("author") or {}
    stats = item.get("authorStats") or {}
    stats_v2 = item.get("authorStatsV2") or {}
    return Author(
        id=author.get("id"),
        unique_id=author.get("uniqueId"),
        sec_uid=author.get("secUid"),
        nickname=author.get("nickname"),
        verified=author.get("verified"),
        private_account=author.get("privateAccount"),
        signature=author.get("signature"),
        avatar_url=author.get("avatarLarger") or author.get("avatarMedium") or author.get("avatarThumb"),
        followers=_stat(stats, stats_v2, "followerCount"),
        following=_stat(stats, stats_v2, "followingCount"),
        total_likes=_stat(stats, stats_v2, "heartCount"),
        videos_count=_stat(stats, stats_v2, "videoCount"),
    )


def parse_stats(item: dict[str, Any]) -> Stats:
    stats = item.get("stats") or {}
    stats_v2 = item.get("statsV2") or {}
    return Stats(
        likes=_stat(stats, stats_v2, "diggCount"),
        comments=_stat(stats, stats_v2, "commentCount"),
        views=_stat(stats, stats_v2, "playCount"),
        shares=_stat(stats, stats_v2, "shareCount"),
        saves=_stat(stats, stats_v2, "collectCount"),
        reposts=_stat(stats, stats_v2, "repostCount"),
    )


def parse_media(item: dict[str, Any]) -> Media:
    video = item.get("video") or {}
    image_post = item.get("imagePost") or {}
    images = [url for image in image_post.get("images") or [] if (url := first_url(image.get("imageURL")))]
    return Media(
        cover=video.get("cover") or first_url((image_post.get("cover") or {}).get("imageURL")),
        origin_cover=video.get("originCover"),
        dynamic_cover=video.get("dynamicCover"),
        play_url=video.get("playAddr") or None,
        download_url=video.get("downloadAddr") or None,
        duration=to_int(video.get("duration")),
        width=to_int(video.get("width")),
        height=to_int(video.get("height")),
        definition=video.get("definition"),
        format=video.get("format"),
        codec=video.get("codecType"),
        bitrate=to_int(video.get("bitrate")),
        size=to_int(video.get("size")),
        images=images,
    )


def parse_music(item: dict[str, Any]) -> Music | None:
    music = item.get("music")
    if not music:
        return None
    return Music(
        id=music.get("id"),
        title=music.get("title"),
        author=music.get("authorName"),
        album=music.get("album"),
        original=music.get("original"),
        duration=to_int(music.get("duration")),
        play_url=music.get("playUrl"),
        cover=music.get("coverLarge") or music.get("coverMedium") or music.get("coverThumb"),
    )


def parse_location(item: dict[str, Any]) -> Location | None:
    poi = item.get("poi")
    if not poi:
        return None
    return Location(
        id=poi.get("id"),
        name=poi.get("name"),
        address=poi.get("address"),
        category=poi.get("category"),
    )


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


def parse_hashtags(item: dict[str, Any]) -> list[str]:
    tags = [e.get("hashtagName") for e in item.get("textExtra") or [] if e.get("type") == HASHTAG_TYPE]
    if not tags:
        tags = [c.get("title") for c in item.get("challenges") or []]
    return _unique(tags)


def parse_mentions(item: dict[str, Any]) -> list[str]:
    return _unique([e.get("userUniqueId") for e in item.get("textExtra") or [] if e.get("type") == MENTION_TYPE])


def parse_video(
    item: dict[str, Any],
    position: int,
    comments: list[dict[str, Any]] | None = None,
    comments_total: int | None = None,
) -> Video:
    created = item.get("createTime")
    return Video(
        position=position,
        id=str(item["id"]),
        url=video_url(item),
        description=item.get("desc"),
        language=item.get("textLanguage") or None,
        created_at=to_datetime(created),
        created_at_unix=to_int(created),
        author=parse_author(item),
        stats=parse_stats(item),
        media=parse_media(item),
        music=parse_music(item),
        hashtags=parse_hashtags(item),
        mentions=parse_mentions(item),
        location=parse_location(item),
        is_photo_post=bool(item.get("imagePost")),
        is_ad=item.get("isAd"),
        ai_generated_label=item.get("AIGCDescription") or None,
        duet_enabled=item.get("duetEnabled"),
        stitch_enabled=item.get("stitchEnabled"),
        share_enabled=item.get("shareEnabled"),
        comments_total=comments_total,
        comments=[parse_comment(c) for c in comments or []],
    )


def parse_comment(raw: dict[str, Any]) -> Comment:
    user = raw.get("user") or {}
    created = raw.get("create_time")
    stick_position = to_int(raw.get("stick_position"))
    images = [url for image in raw.get("image_list") or [] if (url := first_url(image.get("origin_url")))]
    mentions = [e.get("user_unique_id") or e.get("user_id") for e in raw.get("text_extra") or []]
    return Comment(
        id=str(raw["cid"]),
        video_id=raw.get("aweme_id"),
        text=raw.get("text"),
        created_at=to_datetime(created),
        created_at_unix=to_int(created),
        likes=to_int(raw.get("digg_count")),
        replies_count=to_int(raw.get("reply_comment_total")),
        author=CommentAuthor(
            id=user.get("uid"),
            unique_id=user.get("unique_id"),
            sec_uid=user.get("sec_uid"),
            nickname=user.get("nickname"),
            avatar_url=first_url(user.get("avatar_thumb")),
        ),
        language=raw.get("comment_language") or None,
        liked_by_author=raw.get("is_author_digged"),
        pinned=stick_position > 0 if stick_position is not None else None,
        pinned_by_author=raw.get("author_pin"),
        images=images,
        mentions=_unique(mentions),
    )
