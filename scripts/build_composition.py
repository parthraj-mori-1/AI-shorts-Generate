#!/usr/bin/env python3
"""
build_composition.py — Generate a hyperframes HTML composition for a short.

Creates a 9:16 (1080×1920) composition with:
  - The graded video clip as the base layer
  - Animated word-level captions synced to Scribe timestamps
  - Optional social overlay (TikTok/Instagram follow card)
  - Cinematic intro flash (white flash on first frame)
  - Fade-in/fade-out at edges

Usage:
    python scripts/build_composition.py candidate.json \
        --short-dir ./shorts/short_01 \
        --clip ./shorts/short_01/assets/clip.mp4 \
        --style tiktok \
        --handle "@yourhandle" \
        --transcript ./edit/transcripts/video.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE.parent / "templates"
VIDEO_USE_HELPERS = HERE.parent.parent / "video-use" / "helpers"
sys.path.insert(0, str(VIDEO_USE_HELPERS))


# ── Caption generation ────────────────────────────────────────────────────────

def load_words_for_range(
    transcript_path: Path,
    seg_start: float,
    seg_end: float,
) -> list[dict]:
    """Load word-level entries from Scribe transcript for a time range."""
    if not transcript_path.exists():
        return []
    data = json.loads(transcript_path.read_text())
    words = []
    for w in data.get("words", []):
        if w.get("type") != "word":
            continue
        ws = w.get("start")
        we = w.get("end")
        if ws is None or we is None:
            continue
        if we <= seg_start or ws >= seg_end:
            continue
        # Normalize to segment-local time
        words.append({
            "text": (w.get("text") or "").strip(),
            "start": max(0.0, ws - seg_start),
            "end": min(seg_end - seg_start, we - seg_start),
        })
    return [w for w in words if w["text"]]


def chunk_words(words: list[dict], chunk_size: int = 2) -> list[dict]:
    """Group words into caption chunks of `chunk_size` words."""
    chunks = []
    for i in range(0, len(words), chunk_size):
        group = words[i : i + chunk_size]
        if not group:
            continue
        chunks.append({
            "text": " ".join(w["text"] for w in group).upper(),
            "start": group[0]["start"],
            "end": group[-1]["end"],
        })
    return chunks


def build_caption_gsap(chunks: list[dict], duration: float) -> str:
    """Generate GSAP timeline entries for word-by-word caption animation."""
    if not chunks:
        return "// no captions"

    lines = []
    for chunk in chunks:
        start = chunk["start"]
        end = min(chunk["end"], duration)
        fade_out = max(end - 0.1, start + 0.05)
        text_escaped = chunk["text"].replace("'", "\\'").replace('"', '\\"')
        lines.append(
            f"  tl.call(() => {{ captionEl.textContent = '{text_escaped}'; }}, [], {start:.3f});"
        )
        lines.append(f"  tl.to(captionEl, {{ opacity: 1, y: 0, duration: 0.12 }}, {start:.3f});")
        lines.append(f"  tl.to(captionEl, {{ opacity: 0, duration: 0.1 }}, {fade_out:.3f});")

    return "\n".join(lines)


# ── Overlay HTML snippets ─────────────────────────────────────────────────────

def overlay_html(style: str, handle: str, duration: float) -> str:
    """Return the HTML snippet for the social overlay, or empty string."""
    if style == "none" or not style:
        return ""

    # Show overlay at 60% through the video, for 4 seconds
    overlay_start = max(0.5, duration * 0.6)
    overlay_end = min(duration - 0.5, overlay_start + 4.0)
    if overlay_end <= overlay_start:
        return ""

    handle_display = handle or "@creator"

    if style == "tiktok":
        return f"""
  <!-- TikTok-style follow overlay -->
  <div id="follow-overlay" class="clip"
       data-start="{overlay_start:.2f}" data-duration="{overlay_end - overlay_start:.2f}"
       data-track-index="2"
       style="position:absolute; bottom:180px; left:50%; transform:translateX(-50%);
              background:rgba(0,0,0,0.75); border-radius:50px; padding:12px 24px;
              display:flex; align-items:center; gap:12px; white-space:nowrap;
              font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;">
    <div style="width:44px;height:44px;border-radius:50%;background:#333;
                border:2px solid #fff;overflow:hidden;flex-shrink:0;">
      <div style="width:100%;height:100%;background:linear-gradient(135deg,#667eea,#764ba2);"></div>
    </div>
    <div style="display:flex;flex-direction:column;">
      <span style="color:#fff;font-size:15px;font-weight:700;line-height:1.2;">{handle_display}</span>
      <span style="color:rgba(255,255,255,0.7);font-size:12px;">Follow for more</span>
    </div>
    <div style="background:#fe2c55;color:#fff;font-size:13px;font-weight:700;
                padding:8px 16px;border-radius:4px;margin-left:8px;">Follow</div>
  </div>"""

    if style == "instagram":
        return f"""
  <!-- Instagram-style follow overlay -->
  <div id="follow-overlay" class="clip"
       data-start="{overlay_start:.2f}" data-duration="{overlay_end - overlay_start:.2f}"
       data-track-index="2"
       style="position:absolute; bottom:180px; left:50%; transform:translateX(-50%);
              background:rgba(0,0,0,0.8); border-radius:12px; padding:14px 20px;
              display:flex; align-items:center; gap:14px; white-space:nowrap;
              font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
    <div style="width:48px;height:48px;border-radius:50%;
                background:linear-gradient(45deg,#f09433,#e6683c,#dc2743,#cc2366,#bc1888);
                padding:2px;flex-shrink:0;">
      <div style="width:100%;height:100%;border-radius:50%;background:#222;
                  border:2px solid #000;"></div>
    </div>
    <div style="display:flex;flex-direction:column;">
      <span style="color:#fff;font-size:14px;font-weight:600;">{handle_display}</span>
      <span style="color:rgba(255,255,255,0.6);font-size:12px;">Instagram</span>
    </div>
    <div style="background:linear-gradient(45deg,#f09433,#dc2743,#bc1888);
                color:#fff;font-size:13px;font-weight:600;
                padding:8px 18px;border-radius:6px;margin-left:8px;">Follow</div>
  </div>"""

    if style == "minimal":
        return f"""
  <!-- Minimal handle overlay -->
  <div id="follow-overlay" class="clip"
       data-start="{overlay_start:.2f}" data-duration="{overlay_end - overlay_start:.2f}"
       data-track-index="2"
       style="position:absolute; bottom:160px; left:50%; transform:translateX(-50%);
              color:rgba(255,255,255,0.9); font-size:18px; font-weight:600;
              font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;
              text-shadow:0 1px 4px rgba(0,0,0,0.8); letter-spacing:0.02em;">
    {handle_display}
  </div>"""

    return ""


# ── Composition HTML builder ──────────────────────────────────────────────────

def build_composition_html(
    clip_path: Path,
    duration: float,
    caption_chunks: list[dict],
    overlay_html_str: str,
    short_dir: Path,
    candidate: dict,
) -> str:
    """Generate the full hyperframes index.html for a short."""

    # Make clip path relative to short_dir, always using forward slashes (browser-safe)
    try:
        clip_rel = clip_path.relative_to(short_dir).as_posix()
    except ValueError:
        clip_rel = clip_path.as_posix()  # fallback to absolute

    caption_gsap = build_caption_gsap(caption_chunks, duration)
    has_captions = bool(caption_chunks)

    # Fade in/out durations
    fade_in  = 0.4
    fade_out = 0.4

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Short — {candidate.get('emotional_beat', 'clip')}</title>
  <script src="https://cdn.jsdelivr.net/npm/gsap@3/dist/gsap.min.js"></script>
  <style>
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{ background: #000; overflow: hidden; }}

    #caption {{
      position: absolute;
      bottom: 220px;
      left: 50%;
      transform: translateX(-50%);
      width: 90%;
      text-align: center;
      font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
      font-size: 52px;
      font-weight: 900;
      color: #ffffff;
      text-shadow:
        -3px -3px 0 #000,
         3px -3px 0 #000,
        -3px  3px 0 #000,
         3px  3px 0 #000,
         0    4px 8px rgba(0,0,0,0.8);
      letter-spacing: -0.01em;
      line-height: 1.15;
      opacity: 0;
      pointer-events: none;
      z-index: 10;
    }}

    #flash {{
      position: absolute;
      inset: 0;
      background: #fff;
      opacity: 0;
      pointer-events: none;
      z-index: 20;
    }}

    #vignette {{
      position: absolute;
      inset: 0;
      background: radial-gradient(ellipse at center,
        transparent 50%,
        rgba(0,0,0,0.4) 100%);
      pointer-events: none;
      z-index: 5;
    }}
  </style>
</head>
<body>
<div id="root" data-composition-id="short"
     data-start="0" data-width="1080" data-height="1920">

  <!-- Base video clip -->
  <video id="clip"
         class="clip"
         data-start="0"
         data-duration="{duration:.3f}"
         data-track-index="0"
         src="{clip_rel}"
         muted
         playsinline
         style="position:absolute; inset:0; width:100%; height:100%; object-fit:cover;">
  </video>

  <!-- Vignette overlay for cinematic feel -->
  <div id="vignette"></div>

  <!-- Animated captions -->
  {'<div id="caption"></div>' if has_captions else '<!-- captions disabled -->'}

  <!-- Flash element for intro effect -->
  <div id="flash"></div>

  {overlay_html_str}

  <script>
    const tl = gsap.timeline({{ paused: true }});
    window.__timelines = window.__timelines || {{}};
    window.__timelines["short"] = tl;

    // ── Intro flash ──────────────────────────────────────────────────────────
    tl.fromTo("#flash",
      {{ opacity: 0.6 }},
      {{ opacity: 0, duration: {fade_in:.2f}, ease: "power2.out" }},
      0
    );

    // ── Fade in ──────────────────────────────────────────────────────────────
    tl.from("#clip",
      {{ opacity: 0, duration: {fade_in:.2f}, ease: "power2.out" }},
      0
    );

    // ── Fade out ─────────────────────────────────────────────────────────────
    tl.to("#clip",
      {{ opacity: 0, duration: {fade_out:.2f}, ease: "power2.in" }},
      {max(0.0, duration - fade_out):.3f}
    );

    // ── Captions ─────────────────────────────────────────────────────────────
    {'const captionEl = document.getElementById("caption");' if has_captions else ''}
    {caption_gsap}

    // ── Overlay fade in/out ──────────────────────────────────────────────────
    {'tl.from("#follow-overlay", { opacity: 0, y: 20, duration: 0.4, ease: "power2.out" }, "+=0");' if overlay_html_str else ''}

    // Extend timeline to full duration
    tl.set({{}}, {{}}, {duration:.3f});
  </script>
</div>
</body>
</html>"""


# ── Main ──────────────────────────────────────────────────────────────────────

def get_video_duration(video_path: Path) -> float:
    """Get video duration via ffprobe."""
    import subprocess
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True, text=True,
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def main() -> None:
    ap = argparse.ArgumentParser(description="Build a hyperframes composition for a short")
    ap.add_argument("candidate",      type=Path, help="Path to candidate JSON file")
    ap.add_argument("--short-dir",    type=Path, required=True, help="Output directory for the short")
    ap.add_argument("--clip",         type=Path, required=True, help="Path to the graded clip MP4")
    ap.add_argument("--style",        type=str,  default="tiktok", help="Overlay style")
    ap.add_argument("--handle",       type=str,  default="",       help="Social handle")
    ap.add_argument("--transcript",   type=Path, default=None,     help="Path to Scribe transcript JSON")
    ap.add_argument("--no-captions",  action="store_true",         help="Skip captions")
    ap.add_argument("--chunk-size",   type=int,  default=2,        help="Words per caption chunk (default: 2)")
    args = ap.parse_args()

    if not args.candidate.exists():
        sys.exit(f"Candidate file not found: {args.candidate}")
    if not args.clip.exists():
        sys.exit(f"Clip not found: {args.clip}")

    candidate = json.loads(args.candidate.read_text())
    args.short_dir.mkdir(parents=True, exist_ok=True)

    # Get actual clip duration
    duration = get_video_duration(args.clip)
    if duration <= 0:
        # Fallback to candidate range
        duration = float(candidate["end"]) - float(candidate["start"])
    print(f"  clip duration: {duration:.2f}s")

    # Build captions from transcript
    caption_chunks: list[dict] = []
    if not args.no_captions and args.transcript and args.transcript.exists():
        seg_start = float(candidate["start"])
        seg_end   = float(candidate["end"])
        words = load_words_for_range(args.transcript, seg_start, seg_end)
        caption_chunks = chunk_words(words, args.chunk_size)
        print(f"  captions: {len(caption_chunks)} chunk(s) from {len(words)} words")
    elif args.no_captions:
        print("  captions: disabled")
    else:
        print("  captions: no transcript available")

    # Build overlay HTML
    ov_html = overlay_html(args.style, args.handle, duration)

    # Generate composition HTML
    html = build_composition_html(
        clip_path=args.clip,
        duration=duration,
        caption_chunks=caption_chunks,
        overlay_html_str=ov_html,
        short_dir=args.short_dir,
        candidate=candidate,
    )

    # Write index.html
    index_path = args.short_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")
    print(f"  composition → {index_path}")

    # Write meta.json (required by hyperframes)
    meta = {
        "name": f"short-{candidate.get('emotional_beat', 'clip')}",
        "id": "short",
        "createdAt": "",
    }
    (args.short_dir / "meta.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
