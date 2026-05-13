#!/usr/bin/env python3
"""
source_ingest.py - Prepare a local or YouTube source video for shorts-making.

Local files are resolved and returned directly.
YouTube URLs are downloaded with yt-dlp, and their metadata is saved so the
analysis step can pick more meaningful, context-aware shorts.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


YOUTUBE_HOST_SNIPPETS = ("youtube.com", "youtu.be")


@dataclass(slots=True)
class PreparedSource:
    input_kind: str
    source_label: str
    video_path: Path
    working_dir: Path
    metadata_path: Path | None = None
    context_path: Path | None = None
    source_url: str | None = None
    canonical_id: str | None = None


def is_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def is_youtube_url(value: str) -> bool:
    if not is_url(value):
        return False
    host = urlparse(value).netloc.lower()
    return any(snippet in host for snippet in YOUTUBE_HOST_SNIPPETS)


def slugify(value: str, fallback: str = "video") -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-")
    return slug or fallback


def build_analysis_context(metadata: dict) -> str:
    title = (metadata.get("title") or "").strip()
    uploader = (metadata.get("uploader") or metadata.get("channel") or "").strip()
    description = _truncate(_clean_text(metadata.get("description") or ""), 1800)
    webpage_url = (metadata.get("webpage_url") or metadata.get("original_url") or "").strip()
    tags = [str(tag).strip() for tag in metadata.get("tags") or [] if str(tag).strip()][:12]
    chapters = metadata.get("chapters") or []

    lines = [
        "YouTube source context",
        f"Title: {title or '(unknown)'}",
    ]
    if uploader:
        lines.append(f"Channel: {uploader}")
    if metadata.get("duration"):
        lines.append(f"Duration seconds: {metadata['duration']}")
    if webpage_url:
        lines.append(f"URL: {webpage_url}")
    if tags:
        lines.append(f"Tags: {', '.join(tags)}")
    if description:
        lines.extend(["", "Description:", description])
    if chapters:
        lines.extend(["", "Chapters:"])
        for chapter in chapters[:12]:
            start_time = float(chapter.get("start_time") or 0.0)
            end_time = chapter.get("end_time")
            chapter_title = _clean_text(chapter.get("title") or "Untitled chapter")
            if end_time is None:
                lines.append(f"- {start_time:.1f}s: {chapter_title}")
            else:
                lines.append(f"- {start_time:.1f}s - {float(end_time):.1f}s: {chapter_title}")

    return "\n".join(lines).strip() + "\n"


def prepare_source(source: str, download_root: Path) -> PreparedSource:
    if is_url(source):
        if not is_youtube_url(source):
            raise SystemExit(
                "Only YouTube URLs are supported right now. Pass a local video file or a "
                "youtube.com / youtu.be URL."
            )
        return _download_youtube_source(source, download_root)

    video_path = Path(source).expanduser().resolve()
    if not video_path.exists():
        raise SystemExit(f"Video not found: {video_path}")

    return PreparedSource(
        input_kind="file",
        source_label=video_path.name,
        video_path=video_path,
        working_dir=video_path.parent,
        canonical_id=video_path.stem,
    )


def _download_youtube_source(url: str, download_root: Path) -> PreparedSource:
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        raise SystemExit(
            "yt-dlp is required for YouTube input. Install it with `pip install yt-dlp` "
            "or install this project via `pip install -e .`."
        ) from exc

    download_root.mkdir(parents=True, exist_ok=True)

    with YoutubeDL({
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
    }) as ydl:
        metadata = ydl.extract_info(url, download=False)

    video_id = str(metadata.get("id") or slugify(url, fallback="youtube"))
    title = str(metadata.get("title") or f"youtube-{video_id}")
    work_dir = download_root / f"{slugify(title)}-{video_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    metadata["original_url"] = url
    metadata_path = work_dir / "metadata.json"
    metadata_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")

    context_path = work_dir / "analysis_context.txt"
    context_path.write_text(build_analysis_context(metadata), encoding="utf-8")

    video_path = _find_downloaded_video(work_dir)
    if video_path is None:
        with YoutubeDL({
            "noplaylist": True,
            "format": "bv*+ba/b",
            "merge_output_format": "mp4",
            "outtmpl": str(work_dir / "source.%(ext)s"),
            "restrictfilenames": True,
            "quiet": False,
            "no_warnings": True,
        }) as ydl:
            ydl.download([url])
        video_path = _find_downloaded_video(work_dir)

    if video_path is None:
        raise SystemExit(f"yt-dlp completed but no source video was found in {work_dir}")

    return PreparedSource(
        input_kind="youtube",
        source_label=title,
        video_path=video_path.resolve(),
        working_dir=work_dir,
        metadata_path=metadata_path,
        context_path=context_path,
        source_url=url,
        canonical_id=video_id,
    )


def _find_downloaded_video(work_dir: Path) -> Path | None:
    candidates = [
        path for path in work_dir.glob("source.*")
        if path.is_file() and path.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_size)


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _truncate(value: str, max_len: int) -> str:
    if len(value) <= max_len:
        return value
    return value[: max_len - 3].rstrip() + "..."
