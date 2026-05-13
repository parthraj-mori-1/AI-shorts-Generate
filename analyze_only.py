#!/usr/bin/env python3
"""
analyze_only.py — Quick test: transcribe a local or YouTube video and find meaningful moments.

Runs steps 1-3 of the pipeline (ingest → transcribe → pack → analyze) and prints
the candidates. No cutting or rendering.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from scripts.source_ingest import prepare_source


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


HERE = Path(__file__).resolve().parent
VIDEO_USE = HERE.parent / "video-use"
SCRIPTS = HERE / "scripts"

sys.path.insert(0, str(VIDEO_USE / "helpers"))


def main() -> None:
    ap = argparse.ArgumentParser(description="Transcribe and analyze a video for short-form moments")
    ap.add_argument("source", type=str, help="Path to source video or YouTube URL")
    ap.add_argument("--max-shorts",    type=int,  default=7,     help="Max candidates (default: 7)")
    ap.add_argument("--min-duration",  type=float, default=15.0, help="Min duration in seconds")
    ap.add_argument("--max-duration",  type=float, default=60.0, help="Max duration in seconds")
    ap.add_argument("--lang",          type=str,  default=None,  help="Language code (e.g. en)")
    ap.add_argument("--skip-transcribe", action="store_true",    help="Use cached transcript")
    ap.add_argument("--out-dir",       type=Path, default=None,  help="Output directory")
    args = ap.parse_args()

    requested_out = args.out_dir.resolve() if args.out_dir else None
    download_root = requested_out.parent if requested_out else (HERE / "runs")
    source = prepare_source(args.source, download_root)
    video = source.video_path

    out_dir = requested_out or (
        source.working_dir / "shorts_analysis"
        if source.input_kind == "youtube"
        else video.parent / "shorts_analysis"
    )
    edit_dir = out_dir / "_edit"
    edit_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n{'─' * 60}")
    print(f"  analyze_only  →  {source.source_label}")
    print(f"{'─' * 60}\n")

    transcript_path = edit_dir / "transcripts" / f"{video.stem}.json"
    if args.skip_transcribe and transcript_path.exists():
        print(f"  [1/3] Using cached transcript: {transcript_path.name}")
    else:
        print("  [1/3] Transcribing...")
        from transcribe import load_api_key, transcribe_one
        api_key = load_api_key()
        transcribe_one(video=video, edit_dir=edit_dir, api_key=api_key, language=args.lang, verbose=True)

    print("\n  [2/3] Packing transcript...")
    packed_path = edit_dir / "takes_packed.md"
    result = subprocess.run(
        [sys.executable, str(VIDEO_USE / "helpers" / "pack_transcripts.py"), "--edit-dir", str(edit_dir)]
    )
    if result.returncode != 0:
        raise SystemExit("pack_transcripts.py failed")

    print("\n  [3/3] Analyzing for meaningful moments...")
    candidates_path = out_dir / "candidates.json"
    cmd = [
        sys.executable,
        str(SCRIPTS / "analyze.py"),
        str(packed_path),
        "--video", str(video),
        "--out", str(candidates_path),
        "--max-shorts", str(args.max_shorts),
        "--min-duration", str(args.min_duration),
        "--max-duration", str(args.max_duration),
    ]
    if source.context_path:
        cmd.extend(["--context", str(source.context_path)])
    result = subprocess.run(cmd)
    if result.returncode != 0:
        raise SystemExit("analyze.py failed")

    candidates = json.loads(candidates_path.read_text(encoding="utf-8"))
    print(f"\n{'─' * 60}")
    print(f"  Found {len(candidates)} meaningful moment(s)")
    print(f"{'─' * 60}\n")

    for i, candidate in enumerate(candidates, 1):
        duration = candidate["end"] - candidate["start"]
        avg = candidate.get("avg_score", 0)
        print(f"  [{i}] {candidate['start']:.1f}s – {candidate['end']:.1f}s  ({duration:.0f}s)  avg={avg:.1f}/10")
        print(f"       title:   {candidate.get('short_title', 'Untitled short')}")
        print(f"       beat:    {candidate['emotional_beat']}")
        print(f"       hook:    \"{candidate['hook_quote']}\"")
        print(f"       payoff:  \"{candidate['payoff_quote']}\"")
        print(f"       scores:  hook={candidate['scores']['hook']}  payoff={candidate['scores']['payoff']}  self_contained={candidate['scores']['self_contained']}")
        print(f"       reason:  {candidate['reason']}")
        print()

    print(f"  Candidates saved → {candidates_path}")
    print("\n  To render these into shorts, run:")
    print(f"    python make_shorts.py \"{args.source}\" --skip-transcribe\n")


if __name__ == "__main__":
    main()
