import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from .models import Meta, RawResult, RawVideo, Result, RunParams
from .parsers import parse_video
from .scraper import CollectedVideo


def build_results(
    keyword: str,
    params: RunParams,
    collected: list[CollectedVideo],
    endpoints: Iterable[str],
    collected_at: datetime | None = None,
) -> tuple[Result, RawResult]:
    meta = Meta(
        keyword=keyword,
        collected_at=(collected_at or datetime.now(UTC)).replace(microsecond=0),
        endpoints=sorted(endpoints),
        params=params,
    )
    videos = [
        parse_video(v.item, position, v.comments, v.comments_total) for position, v in enumerate(collected, start=1)
    ]
    raw_videos = [
        RawVideo(
            position=position,
            id=str(v.item["id"]),
            item=v.item,
            comments_total=v.comments_total,
            comments=v.comments,
        )
        for position, v in enumerate(collected, start=1)
    ]
    return Result(meta=meta, videos=videos), RawResult(meta=meta, videos=raw_videos)


def raw_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}_raw{path.suffix}")


def write_json(path: Path, model: BaseModel) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = model.model_dump(mode="json")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
