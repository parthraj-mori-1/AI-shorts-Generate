#!/usr/bin/env python3
"""Quick sanity test for the composition builder."""
import sys
sys.path.insert(0, "scripts")
from build_composition import build_composition_html, chunk_words, overlay_html
from pathlib import Path

candidate = {
    "emotional_beat": "insight",
    "short_title": "Tiny test hook",
    "visual_hook": "TEST HOOK",
    "start": 10.0,
    "end": 45.0,
}
chunks = chunk_words([
    {"text": "This",    "start": 0.1, "end": 0.4},
    {"text": "is",      "start": 0.5, "end": 0.7},
    {"text": "amazing", "start": 0.8, "end": 1.2},
    {"text": "content", "start": 1.3, "end": 1.8},
], chunk_size=2)

ov = overlay_html("tiktok", "@testhandle", 35.0)
html = build_composition_html(
    clip_path=Path("assets/clip.mp4"),
    duration=35.0,
    caption_chunks=chunks,
    overlay_html_str=ov,
    short_dir=Path("."),
    candidate=candidate,
    caption_style="boxed",
)

checks = {
    "composition-id present":  "data-composition-id" in html,
    "width 1080":              'data-width="1080"' in html,
    "height 1920":             'data-height="1920"' in html,
    "timelines registered":    "window.__timelines" in html,
    "gsap timeline":           "gsap.timeline" in html,
    "handle in overlay":       "@testhandle" in html,
    "captions present":        "captionEl" in html,
    "caption accent present":  'class="accent"' in html,
    "hook card present":       'id="hook-card"' in html and "TEST HOOK" in html,
    "flash element":           'id="flash"' in html,
    "vignette element":        'id="vignette"' in html,
    "fade in":                 "fade_in" not in html,  # should be resolved to number
}

all_ok = True
for name, ok in checks.items():
    status = "OK  " if ok else "FAIL"
    print(f"  {status}  {name}")
    if not ok:
        all_ok = False

print(f"\n  HTML size: {len(html):,} chars")
print(f"  Caption chunks: {[c['text'] for c in chunks]}")
sys.exit(0 if all_ok else 1)
