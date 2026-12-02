from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class Author(BaseModel):
    id: str | None = None
    unique_id: str | None = None
    sec_uid: str | None = None
    nickname: str | None = None
    verified: bool | None = None
    private_account: bool | None = None
    signature: str | None = None
    avatar_url: str | None = None
    followers: int | None = None
    following: int | None = None
    total_likes: int | None = None
    videos_count: int | None = None


class Stats(BaseModel):
    likes: int | None = None
    comments: int | None = None
    views: int | None = None
    shares: int | None = None
    saves: int | None = None
    reposts: int | None = None


class Media(BaseModel):
    cover: str | None = None
    origin_cover: str | None = None
    dynamic_cover: str | None = None
    play_url: str | None = None
    download_url: str | None = None
    duration: int | None = None
    width: int | None = None
    height: int | None = None
    definition: str | None = None
    format: str | None = None
    codec: str | None = None
    bitrate: int | None = None
    size: int | None = None
    images: list[str] = Field(default_factory=list)


class Music(BaseModel):
    id: str | None = None
    title: str | None = None
    author: str | None = None
    album: str | None = None
    original: bool | None = None
    duration: int | None = None
    play_url: str | None = None
    cover: str | None = None


class Location(BaseModel):
    id: str | None = None
    name: str | None = None
    address: str | None = None
    category: str | None = None


class CommentAuthor(BaseModel):
    id: str | None = None
    unique_id: str | None = None
    sec_uid: str | None = None
    nickname: str | None = None
    avatar_url: str | None = None


class Comment(BaseModel):
    id: str
    video_id: str | None = None
    text: str | None = None
    created_at: datetime | None = None
    created_at_unix: int | None = None
    likes: int | None = None
    replies_count: int | None = None
    author: CommentAuthor
    language: str | None = None
    liked_by_author: bool | None = None
    pinned: bool | None = None
    pinned_by_author: bool | None = None
    images: list[str] = Field(default_factory=list)
    mentions: list[str] = Field(default_factory=list)


class Video(BaseModel):
    position: int
    id: str
    url: str
    description: str | None = None
    language: str | None = None
    created_at: datetime | None = None
    created_at_unix: int | None = None
    author: Author
    stats: Stats
    media: Media
    music: Music | None = None
    hashtags: list[str] = Field(default_factory=list)
    mentions: list[str] = Field(default_factory=list)
    location: Location | None = None
    is_photo_post: bool = False
    is_ad: bool | None = None
    ai_generated_label: str | None = None
    duet_enabled: bool | None = None
    stitch_enabled: bool | None = None
    share_enabled: bool | None = None
    comments_total: int | None = None
    comments: list[Comment] = Field(default_factory=list)


class RunParams(BaseModel):
    videos: int
    comments: int
    captcha_timeout: int


class Meta(BaseModel):
    keyword: str
    collected_at: datetime
    endpoints: list[str]
    params: RunParams


class Result(BaseModel):
    meta: Meta
    videos: list[Video]


class RawVideo(BaseModel):
    position: int
    id: str
    item: dict[str, Any]
    comments_total: int | None = None
    comments: list[dict[str, Any]] = Field(default_factory=list)


class RawResult(BaseModel):
    meta: Meta
    videos: list[RawVideo]
