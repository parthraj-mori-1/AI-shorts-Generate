#!/usr/bin/env python3
"""
render_short.py — Render a hyperframes composition to MP4.

Calls the hyperframes CLI to render a short's index.html to a final MP4.
Handles Node.js/npx availability check and provides clear error messages.

Usage:
    python scripts/render_short.py ./shorts/short_01 --output ./shorts/short_01/short_01.mp4
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def find_node() -> str | None:
    """Find node executable."""
    return shutil.which("node")


def find_npx() -> str | None:
    """Find npx executable."""
    return shutil.which("npx")


def render_with_hyperframes(short_dir: Path, output: Path) -> bool:
    """Render using hyperframes CLI via npx."""
    npx = find_npx()
    if not npx:
        print("  error: npx not found. Install Node.js 22+ from https://nodejs.org")
        return False

    # Check if hyperframes is available locally or globally
    cmd = [
        npx, "hyperframes", "render",
        "--output", str(output),
        "--fps", "30",
        "--quality", "standard",
        "--quiet",
    ]

    print(f"  $ npx hyperframes render --output {output.name} ...")
    result = subprocess.run(cmd, cwd=str(short_dir), capture_output=True, text=True)

    if result.returncode != 0:
        print(f"  hyperframes render failed:")
        print(f"  stdout: {result.stdout[-500:]}")
        print(f"  stderr: {result.stderr[-500:]}")
        return False

    return True


def render_fallback_ffmpeg(short_dir: Path, output: Path) -> bool:
    """
    Fallback: if hyperframes is not available, produce a basic MP4 from the
    clip directly (no captions/overlays, just the graded clip).
    This ensures the pipeline always produces output.
    """
    clip = short_dir / "assets" / "clip.mp4"
    if not clip.exists():
        print(f"  fallback: clip not found at {clip}")
        return False

    print(f"  fallback: copying clip directly (hyperframes not available)")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(clip),
        "-c", "copy",
        "-movflags", "+faststart",
        str(output),
    ]
    result = subprocess.run(cmd, capture_output=True)
    return result.returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser(description="Render a hyperframes composition to MP4")
    ap.add_argument("short_dir", type=Path, help="Path to the short's project directory")
    ap.add_argument("--output",  type=Path, required=True, help="Output MP4 path")
    ap.add_argument("--fps",     type=int,  default=30,    help="Frames per second (default: 30)")
    ap.add_argument("--quality", type=str,  default="standard",
                    choices=["draft", "standard", "high"],
                    help="Render quality (default: standard)")
    args = ap.parse_args()

    if not args.short_dir.exists():
        sys.exit(f"Short directory not found: {args.short_dir}")

    index_html = args.short_dir / "index.html"
    if not index_html.exists():
        sys.exit(f"index.html not found in {args.short_dir}")

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    # Try hyperframes first
    success = render_with_hyperframes(args.short_dir, output)

    if not success:
        print("  hyperframes render failed, trying fallback...")
        success = render_fallback_ffmpeg(args.short_dir, output)

    if not success:
        sys.exit(f"All render methods failed for {args.short_dir.name}")

    if output.exists():
        size_mb = output.stat().st_size / (1024 * 1024)
        print(f"  rendered: {output.name} ({size_mb:.1f} MB)")
    else:
        sys.exit(f"Output file not created: {output}")


if __name__ == "__main__":
    main()
