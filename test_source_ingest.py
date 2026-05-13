from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))

from source_ingest import build_analysis_context, is_url, is_youtube_url, slugify


def test_url_detection():
    assert is_url("https://www.youtube.com/watch?v=abc123")
    assert is_youtube_url("https://youtu.be/abc123")
    assert not is_youtube_url("https://vimeo.com/12345")
    assert not is_url(r"C:\clips\demo.mp4")


def test_slugify_ascii_fallback():
    assert slugify("AI Shorts: Best Moments!") == "ai-shorts-best-moments"
    assert slugify("🔥🔥🔥") == "video"


def test_build_analysis_context_includes_key_metadata():
    metadata = {
        "title": "How to grow a YouTube channel",
        "uploader": "Creator Lab",
        "duration": 812,
        "description": "A detailed breakdown of what actually moves the needle on channel growth.",
        "tags": ["youtube", "growth", "content strategy"],
        "chapters": [
            {"title": "Bad advice creators follow", "start_time": 0.0, "end_time": 120.0},
            {"title": "The real retention lever", "start_time": 120.0, "end_time": 260.0},
        ],
    }

    context = build_analysis_context(metadata)

    assert "Title: How to grow a YouTube channel" in context
    assert "Channel: Creator Lab" in context
    assert "Tags: youtube, growth, content strategy" in context
    assert "- 120.0s - 260.0s: The real retention lever" in context
