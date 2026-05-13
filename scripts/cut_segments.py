#!/usr/bin/env python3
"""
cut_segments.py — Extract and grade video segments from candidates.json.

Reuses video-use's render pipeline logic:
  - Per-segment extract with color grade + 30ms audio fades
  - HDR → SDR tone mapping if source is HDR
  - Loudness normalization to -14 LUFS (social-ready)
  - Vertical (9:16) center-crop reframe

Usage:
    python scripts/cut_segments.py candidates.json --video video.mp4 --out-dir clips/
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Reuse video-use's grade and HDR helpers
VIDEO_USE_HELPERS = Path(__file__).resolve().parent.parent.parent / "video-use" / "helpers"
sys.path.insert(0, str(VIDEO_USE_HELPERS))

try:
    from render import is_hdr_source, TONEMAP_CHAIN, apply_loudnorm_two_pass
    from grade import get_preset
    HAS_GRADE = True
except ImportError:
    HAS_GRADE = False
    def is_hdr_source(p): return False
    TONEMAP_CHAIN = "format=yuv420p"
    def get_preset(name): return ""
    def apply_loudnorm_two_pass(inp, out, preview=False): return False


# ── Vertical reframe ──────────────────────────────────────────────────────────
# Center-crop from any aspect ratio to 9:16 (1080×1920).
# Uses ffmpeg's crop filter: crop=w:h:x:y
# For a 1920×1080 source → crop 607×1080 from center, then scale to 1080×1920.
# For a 1080×1920 source → already vertical, just scale.

VERTICAL_CROP = (
    "crop=ih*9/16:ih:(iw-ih*9/16)/2:0,"
    "scale=1080:1920:flags=lanczos"
)

LANDSCAPE_SCALE = "scale=1920:1080:flags=lanczos"


def build_fit_blur_filter_complex(source: Path, grade_filter: str) -> str:
    """Build a 9:16 blurred-background reframe that preserves the full frame."""
    pre_filters: list[str] = []
    if is_hdr_source(source):
        pre_filters.append(TONEMAP_CHAIN)

    pre = ",".join(pre_filters)
    if pre:
        pre = f"{pre},"

    post_filters = ["setsar=1"]
    if grade_filter:
        post_filters.append(grade_filter)

    post = ",".join(post_filters)
    return (
        f"[0:v]{pre}split=2[bgsrc][fgsrc];"
        "[bgsrc]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,boxblur=28:2,eq=brightness=-0.035:saturation=0.85[bg];"
        "[fgsrc]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2,{post}[vout]"
    )


def build_vf(source: Path, grade_filter: str, vertical: bool) -> str:
    """Build the complete video filter chain for a segment."""
    parts: list[str] = []

    if is_hdr_source(source):
        parts.append(TONEMAP_CHAIN)

    if vertical:
        parts.append(VERTICAL_CROP)
    else:
        parts.append(LANDSCAPE_SCALE)

    if grade_filter:
        parts.append(grade_filter)

    return ",".join(parts) if parts else "null"


def resolve_grade(grade_field: str) -> str:
    """Resolve a grade preset name or raw filter string."""
    if not grade_field or grade_field == "none":
        return ""
    if grade_field == "auto":
        # Auto: apply a subtle neutral correction — safe for any content
        return "eq=contrast=1.05:brightness=0.02:saturation=1.1"
    if HAS_GRADE:
        try:
            return get_preset(grade_field)
        except (KeyError, Exception):
            pass
    # Treat as raw ffmpeg filter
    return grade_field


def extract_segment(
    source: Path,
    start: float,
    end: float,
    out_path: Path,
    grade_filter: str,
    vertical: bool = True,
    reframe: str = "crop",
) -> None:
    """Extract a segment with grade + 30ms audio fades baked in."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    duration = end - start

    fade_out_start = max(0.0, duration - 0.03)
    af = f"afade=t=in:st=0:d=0.03,afade=t=out:st={fade_out_start:.3f}:d=0.03"

    cmd = ["ffmpeg", "-y", "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{duration:.3f}"]

    if vertical and reframe == "fit-blur":
        cmd.extend([
            "-filter_complex", build_fit_blur_filter_complex(source, grade_filter),
            "-map", "[vout]",
            "-map", "0:a?",
        ])
    else:
        vf = build_vf(source, grade_filter, vertical)
        cmd.extend(["-vf", vf])

    cmd.extend([
        "-af", af,
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(out_path),
    ])
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        print(f"  ffmpeg stderr: {result.stderr.decode()[-500:]}")
        raise RuntimeError(f"ffmpeg failed for segment {out_path.name}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract and grade video segments from candidates")
    ap.add_argument("candidates", type=Path, help="Path to candidates.json")
    ap.add_argument("--video",     type=Path, required=True, help="Source video path")
    ap.add_argument("--out-dir",   type=Path, required=True, help="Output directory for clips")
    ap.add_argument("--grade",     type=str,  default="auto", help="Grade preset or raw filter")
    ap.add_argument("--reframe",   type=str,  default="crop",
                    choices=["crop", "fit-blur"],
                    help="Vertical reframe mode (default: crop)")
    ap.add_argument("--landscape", action="store_true",       help="Keep landscape (16:9) instead of vertical crop")
    ap.add_argument("--no-loudnorm", action="store_true",     help="Skip loudness normalization")
    args = ap.parse_args()

    if not args.candidates.exists():
        sys.exit(f"candidates.json not found: {args.candidates}")
    if not args.video.exists():
        sys.exit(f"Video not found: {args.video}")

    candidates = json.loads(args.candidates.read_text(encoding="utf-8-sig"))
    args.out_dir.mkdir(parents=True, exist_ok=True)

    grade_filter = resolve_grade(args.grade)
    vertical = not args.landscape

    print(f"  extracting {len(candidates)} segment(s) → {args.out_dir}")
    if grade_filter:
        print(f"  grade: {grade_filter[:60]}")
    print(f"  format: {'9:16 vertical' if vertical else '16:9 landscape'}")
    if vertical:
        print(f"  reframe: {args.reframe}")

    for i, candidate in enumerate(candidates):
        start = float(candidate["start"])
        end   = float(candidate["end"])
        duration = end - start

        raw_path  = args.out_dir / f"seg_{i:02d}_raw.mp4"
        final_path = args.out_dir / f"seg_{i:02d}.mp4"

        print(f"  [{i:02d}] {start:.2f}s–{end:.2f}s ({duration:.1f}s)  \"{candidate['hook_quote'][:50]}\"")

        extract_segment(
            source=args.video,
            start=start,
            end=end,
            out_path=raw_path,
            grade_filter=grade_filter,
            vertical=vertical,
            reframe=args.reframe,
        )

        # Loudness normalization → social-ready (-14 LUFS)
        if not args.no_loudnorm:
            success = apply_loudnorm_two_pass(raw_path, final_path)
            if not success:
                # Fallback: just rename
                raw_path.rename(final_path)
            else:
                raw_path.unlink(missing_ok=True)
        else:
            raw_path.rename(final_path)

        size_mb = final_path.stat().st_size / (1024 * 1024)
        print(f"       → {final_path.name} ({size_mb:.1f} MB)")

    print(f"  done: {len(candidates)} segment(s) in {args.out_dir}")


if __name__ == "__main__":
    main()
