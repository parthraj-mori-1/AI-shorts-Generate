#!/usr/bin/env python3
"""
verify_short.py - Create lightweight QC artifacts for a rendered short.

Writes:
  review/quality_report.json
  review/quality_report.md
  review/frame_start.jpg
  review/frame_middle.jpg
  review/frame_end.jpg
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


def run_json(cmd: list[str]) -> dict:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-700:])
    return json.loads(result.stdout)


def probe(video: Path) -> dict:
    return run_json([
        "ffprobe",
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,duration:format=duration,size",
        "-of", "json",
        str(video),
    ])


def parse_rate(value: str) -> float:
    if "/" in value:
        num, den = value.split("/", 1)
        den_value = float(den)
        return float(num) / den_value if den_value else 0.0
    return float(value or 0)


def capture_frame(video: Path, at_s: float, out_path: Path) -> bool:
    cmd = [
        "ffmpeg",
        "-y",
        "-ss", f"{max(0.0, at_s):.3f}",
        "-i", str(video),
        "-frames:v", "1",
        "-q:v", "3",
        str(out_path),
    ]
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return result.returncode == 0 and out_path.exists()


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate QC frames and checks for a rendered short")
    ap.add_argument("video", type=Path, help="Rendered short MP4")
    ap.add_argument("--out-dir", type=Path, required=True, help="Review output directory")
    ap.add_argument("--expect-width", type=int, default=1080)
    ap.add_argument("--expect-height", type=int, default=1920)
    ap.add_argument("--min-fps", type=float, default=24.0)
    args = ap.parse_args()

    video = args.video.resolve()
    if not video.exists():
        sys.exit(f"video not found: {video}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    meta = probe(video)
    stream = (meta.get("streams") or [{}])[0]
    fmt = meta.get("format") or {}

    duration = float(stream.get("duration") or fmt.get("duration") or 0.0)
    fps = parse_rate(stream.get("r_frame_rate") or "0")
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    size_mb = int(fmt.get("size") or video.stat().st_size) / (1024 * 1024)

    frames = {
        "start": 0.5,
        "middle": duration / 2 if duration > 1 else 0.0,
        "end": max(0.0, duration - 0.5),
    }
    frame_results: dict[str, str | None] = {}
    for name, at_s in frames.items():
        out_path = args.out_dir / f"frame_{name}.jpg"
        frame_results[name] = str(out_path) if capture_frame(video, at_s, out_path) else None

    checks = {
        "exists": video.exists(),
        "non_empty": video.stat().st_size > 0,
        "vertical_1080x1920": width == args.expect_width and height == args.expect_height,
        "duration_positive": duration > 0,
        "fps_ok": fps >= args.min_fps,
        "frames_captured": all(frame_results.values()),
    }
    passed = all(checks.values())

    report = {
        "video": str(video),
        "passed": passed,
        "checks": checks,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "duration_s": round(duration, 3),
        "size_mb": round(size_mb, 2),
        "frames": frame_results,
    }

    json_path = args.out_dir / "quality_report.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        f"# Quality report - {video.name}",
        "",
        f"- Status: {'PASS' if passed else 'CHECK'}",
        f"- Resolution: {width}x{height}",
        f"- Duration: {duration:.2f}s",
        f"- FPS: {fps:.2f}",
        f"- Size: {size_mb:.2f} MB",
        "",
        "## Checks",
        "",
    ]
    for name, ok in checks.items():
        md_lines.append(f"- [{'x' if ok else ' '}] {name}")
    md_lines.extend([
        "",
        "## Frames",
        "",
        *[f"- {name}: `{path}`" for name, path in frame_results.items() if path],
        "",
    ])
    (args.out_dir / "quality_report.md").write_text("\n".join(md_lines), encoding="utf-8")

    print(f"  QC {'passed' if passed else 'needs review'} -> {args.out_dir}")


if __name__ == "__main__":
    main()
