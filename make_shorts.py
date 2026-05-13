#!/usr/bin/env python3
"""
make_shorts.py — Turn a local or YouTube video into meaningful short-form clips.

Pipeline:
  1. Ingest      — resolve local file or download YouTube source + metadata
  2. Transcribe  — ElevenLabs Scribe → word-level timestamps
  3. Analyze     — LLM reads packed transcript + source context → meaningful moments
  4. Cut         — ffmpeg extracts + grades each segment
  5. Compose     — hyperframes HTML composition per short (captions + overlay)
  6. Render      — hyperframes CLI renders each composition → final MP4

Usage:
    python make_shorts.py video.mp4
    python make_shorts.py "https://www.youtube.com/watch?v=..."
    python make_shorts.py video.mp4 --max-shorts 5 --style tiktok --handle "@you"
    python make_shorts.py video.mp4 --dry-run
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from scripts.source_ingest import PreparedSource, prepare_source


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


HERE = Path(__file__).resolve().parent
VIDEO_USE = HERE.parent / "video-use"
SCRIPTS = HERE / "scripts"

sys.path.insert(0, str(VIDEO_USE / "helpers"))


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() else text


def info(msg: str) -> None:
    print(_c("36", f"  ▸ {msg}"))


def ok(msg: str) -> None:
    print(_c("32", f"  ✓ {msg}"))


def warn(msg: str) -> None:
    print(_c("33", f"  ⚠ {msg}"))


def header(msg: str) -> None:
    print(_c("1;35", f"\n{'─' * 60}\n  {msg}\n{'─' * 60}"))


def step(n: int, total: int, msg: str) -> None:
    print(_c("1;34", f"\n[{n}/{total}] {msg}"))


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Turn a long-form video into meaningful short-form clips.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("source", type=str, help="Path to source video file or YouTube URL")
    ap.add_argument("--max-shorts",      type=int,   default=5,        help="Max number of shorts to produce (default: 5)")
    ap.add_argument("--min-duration",    type=float, default=20.0,     help="Min short duration in seconds (default: 20)")
    ap.add_argument("--max-duration",    type=float, default=60.0,     help="Max short duration in seconds (default: 60)")
    ap.add_argument("--style",           type=str,   default="tiktok",
                    choices=["tiktok", "instagram", "minimal", "none"],
                    help="Social overlay style (default: tiktok)")
    ap.add_argument("--handle",          type=str,   default="",       help="Social handle for overlay card (e.g. @yourhandle)")
    ap.add_argument("--out",             type=Path,  default=None,     help="Output directory")
    ap.add_argument("--grade",           type=str,   default="auto",   help="Color grade preset: auto, warm_cinematic, neutral_punch, none")
    ap.add_argument("--reframe",         type=str,   default="crop",
                    choices=["crop", "fit-blur"],
                    help="Vertical reframe mode: crop or fit-blur (default: crop)")
    ap.add_argument("--caption-style",   type=str,   default="bold",
                    choices=["bold", "boxed", "clean"],
                    help="Caption treatment for rendered shorts (default: bold)")
    ap.add_argument("--no-hook-card",    action="store_true",
                    help="Skip the short title hook card at the top of the frame")
    ap.add_argument("--no-verify",       action="store_true",
                    help="Skip post-render QC frame/report generation")
    ap.add_argument("--no-captions",     action="store_true",          help="Skip animated captions")
    ap.add_argument("--lang",            type=str,   default=None,     help="Language code for transcription (e.g. en)")
    ap.add_argument("--dry-run",         action="store_true",          help="Analyze and print candidates, don't render")
    ap.add_argument("--skip-transcribe", action="store_true",          help="Skip transcription (use cached transcript)")
    ap.add_argument("--num-speakers",    type=int,   default=None,     help="Number of speakers (improves diarization)")
    args = ap.parse_args()

    requested_out = args.out.resolve() if args.out else None
    download_root = requested_out.parent if requested_out else (HERE / "runs")
    source = prepare_source(args.source, download_root)
    video = source.video_path

    out_dir = requested_out or default_output_dir(source)
    out_dir.mkdir(parents=True, exist_ok=True)

    edit_dir = out_dir / "_edit"
    edit_dir.mkdir(parents=True, exist_ok=True)

    header(f"shorts-maker  →  {source.source_label}")
    print(f"  source type:  {source.input_kind}")
    print(f"  source file:  {video}")
    if source.source_url:
        print(f"  source url:   {source.source_url}")
    print(f"  output:       {out_dir}")
    print(f"  max shorts:   {args.max_shorts}")
    print(f"  duration:     {args.min_duration}s – {args.max_duration}s")
    print(f"  style:        {args.style}")
    print(f"  reframe:      {args.reframe}")
    print(f"  captions:     {'off' if args.no_captions else args.caption_style}")
    if args.handle:
        print(f"  handle:       {args.handle}")

    total_steps = 4 if args.dry_run else 5

    step(1, total_steps, "Transcribing video")
    transcript_path = edit_dir / "transcripts" / f"{video.stem}.json"

    if args.skip_transcribe and transcript_path.exists():
        ok(f"Using cached transcript: {transcript_path.name}")
    else:
        from transcribe import load_api_key, transcribe_one
        api_key = load_api_key()
        transcribe_one(
            video=video,
            edit_dir=edit_dir,
            api_key=api_key,
            language=args.lang,
            num_speakers=args.num_speakers,
            verbose=True,
        )
        ok("Transcription complete")

    step(2, total_steps, "Packing transcript")
    packed_path = edit_dir / "takes_packed.md"
    _run_script(
        "pack_transcripts.py",
        ["--edit-dir", str(edit_dir)],
        cwd=VIDEO_USE / "helpers",
    )
    ok(f"Packed → {packed_path.name}")

    step(3, total_steps, "Analyzing for meaningful moments")
    candidates_path = out_dir / "candidates.json"
    analyze_args = [
        str(packed_path),
        "--video", str(video),
        "--out", str(candidates_path),
        "--max-shorts", str(args.max_shorts),
        "--min-duration", str(args.min_duration),
        "--max-duration", str(args.max_duration),
    ]
    if source.context_path:
        analyze_args.extend(["--context", str(source.context_path)])

    _run_script(str(SCRIPTS / "analyze.py"), analyze_args)

    candidates = json.loads(candidates_path.read_text(encoding="utf-8"))
    ok(f"Found {len(candidates)} meaningful moment(s)")

    for i, candidate in enumerate(candidates, 1):
        duration = candidate["end"] - candidate["start"]
        print(
            f"    [{i}] {candidate['start']:.1f}s–{candidate['end']:.1f}s  ({duration:.0f}s)  "
            f"hook={candidate['scores']['hook']}/10  "
            f"payoff={candidate['scores']['payoff']}/10  "
            f"self_contained={candidate['scores']['self_contained']}/10"
        )
        print(f"        title: {candidate.get('short_title', 'Untitled short')}")
        print(f"        \"{candidate['hook_quote']}\"")
        print(f"        beat: {candidate['emotional_beat']}")

    if args.dry_run:
        header("Dry run complete — candidates saved to candidates.json")
        return

    step(4, total_steps, "Cutting and grading segments")
    _run_script(
        str(SCRIPTS / "cut_segments.py"),
        [
            str(candidates_path),
            "--video", str(video),
            "--out-dir", str(edit_dir / "clips"),
            "--grade", args.grade,
            "--reframe", args.reframe,
        ],
    )
    ok("Segments extracted")

    step(5, total_steps, "Composing and rendering shorts")
    rendered: list[Path] = []
    for i, candidate in enumerate(candidates, 1):
        short_id = f"short_{i:02d}"
        short_dir = out_dir / short_id
        short_dir.mkdir(parents=True, exist_ok=True)

        info(f"[{i}/{len(candidates)}] Building composition for: \"{candidate['hook_quote'][:60]}...\"")

        clip_src = edit_dir / "clips" / f"seg_{i - 1:02d}.mp4"
        assets_dir = short_dir / "assets"
        assets_dir.mkdir(exist_ok=True)
        clip_dst = assets_dir / "clip.mp4"
        shutil.copy2(clip_src, clip_dst)

        _run_script(
            str(SCRIPTS / "build_composition.py"),
            [
                str(candidate_to_file(candidate, edit_dir, i)),
                "--short-dir", str(short_dir),
                "--clip", str(clip_dst),
                "--style", args.style,
                "--handle", args.handle,
                "--transcript", str(transcript_path),
                "--caption-style", args.caption_style,
                *(["--no-hook-card"] if args.no_hook_card else []),
                *(["--no-captions"] if args.no_captions else []),
            ],
        )

        output_mp4 = short_dir / f"{short_id}.mp4"
        _run_script(
            str(SCRIPTS / "render_short.py"),
            [str(short_dir), "--output", str(output_mp4)],
        )

        if output_mp4.exists():
            size_mb = output_mp4.stat().st_size / (1024 * 1024)
            ok(f"Rendered: {output_mp4.name} ({size_mb:.1f} MB)")
            if not args.no_verify:
                _run_script(
                    str(SCRIPTS / "verify_short.py"),
                    [
                        str(output_mp4),
                        "--out-dir", str(short_dir / "review"),
                    ],
                )
            rendered.append(output_mp4)
        else:
            warn(f"Render may have failed for {short_id} — check logs")

    _write_session_log(out_dir, source, candidates, rendered, args)

    header("Done")
    print(f"  {len(rendered)} short(s) rendered → {out_dir}")
    for output in rendered:
        print(f"    {output.relative_to(out_dir.parent)}")


def default_output_dir(source: PreparedSource) -> Path:
    if source.input_kind == "youtube":
        return source.working_dir / "shorts"
    return source.video_path.parent / "shorts"


def candidate_to_file(candidate: dict, edit_dir: Path, index: int) -> Path:
    path = edit_dir / f"candidate_{index:02d}.json"
    path.write_text(json.dumps(candidate, indent=2), encoding="utf-8")
    return path


def _run_script(script: str, args: list[str], cwd: Path | None = None) -> None:
    cmd = [sys.executable, script, *args]
    result = subprocess.run(cmd, cwd=cwd)
    if result.returncode != 0:
        raise SystemExit(f"Script failed: {script}")


def _write_session_log(
    out_dir: Path,
    source: PreparedSource,
    candidates: list[dict],
    rendered: list[Path],
    args: argparse.Namespace,
) -> None:
    log_path = out_dir / "session.md"
    lines = [
        f"## Session — {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        f"**Source label:** `{source.source_label}`",
        f"**Source file:** `{source.video_path}`",
        f"**Source type:** {source.input_kind}",
        f"**Style:** {args.style}",
        f"**Handle:** {args.handle or '(none)'}",
        f"**Grade:** {args.grade}",
        f"**Reframe:** {args.reframe}",
        f"**Caption style:** {args.caption_style}",
        f"**Hook card:** {'no' if args.no_hook_card else 'yes'}",
        f"**Verification:** {'no' if args.no_verify else 'yes'}",
        f"**Captions:** {'no' if args.no_captions else 'yes'}",
        "",
    ]
    if source.source_url:
        lines.extend([f"**Source URL:** {source.source_url}", ""])

    lines.extend([f"### Candidates found: {len(candidates)}", ""])
    for i, candidate in enumerate(candidates, 1):
        duration = candidate["end"] - candidate["start"]
        lines.extend([
            f"#### Short {i:02d} — {candidate.get('short_title', candidate['emotional_beat'])}",
            f"- **Range:** {candidate['start']:.2f}s – {candidate['end']:.2f}s ({duration:.0f}s)",
            f"- **Hook:** \"{candidate['hook_quote']}\"",
            f"- **Visual hook:** {candidate.get('visual_hook', candidate.get('short_title', '(none)'))}",
            f"- **Scores:** hook={candidate['scores']['hook']}/10  payoff={candidate['scores']['payoff']}/10  self_contained={candidate['scores']['self_contained']}/10",
            f"- **Reason:** {candidate['reason']}",
            "",
        ])

    lines.extend([
        f"### Rendered: {len(rendered)}",
        "",
        *[f"- `{path.name}`" for path in rendered],
        "",
    ])

    existing = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    log_path.write_text("\n".join(lines) + "\n\n" + existing, encoding="utf-8")


if __name__ == "__main__":
    main()
