# shorts-maker

Turn any long-form video or YouTube URL into meaningful, polished short-form clips automatically.

Built on top of [video-use](../video-use) for transcript analysis and [hyperframes](../hyperframes) for HTML-based short rendering.

## What makes these shorts meaningful

Most tools cut on silence or scene changes. This tool instead asks an LLM to find moments that are:

- Self-contained
- Strong in the first 3 seconds
- Clearly resolved by the end
- Emotionally complete
- Relevant to the video's real promise, based on title, description, and chapters when available

## Pipeline

```text
Input video or YouTube URL
    ↓
[1] Ingest       local file or yt-dlp download + metadata cache
    ↓
[2] Transcribe   ElevenLabs Scribe → word-level timestamps
    ↓
[3] Analyze      LLM reads packed transcript + source context
    ↓
[4] Cut          ffmpeg extracts and grades the best segments
    ↓
[5] Compose      hyperframes builds a 9:16 short with captions/overlay
    ↓
[6] Render       hyperframes CLI renders final MP4 shorts
```

## Prerequisites

- Python 3.11+
- Node.js 22+
- `ffmpeg` and `ffprobe` on PATH
- ElevenLabs API key for transcription

## Install

```bash
cd shorts-maker
pip install -e .
npm install
```

## Configure

`video-use` already looks for `ELEVENLABS_API_KEY` in either `.env` or the environment.

Example `.env`:

```bash
ELEVENLABS_API_KEY=your_key_here
OPENAI_API_KEY=your_key_here
```

`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or a local Ollama server can be used for the clip-selection step.

## Usage

```bash
# Local video
python make_shorts.py path/to/video.mp4

# Direct YouTube input
python make_shorts.py "https://www.youtube.com/watch?v=VIDEO_ID"

# Review candidates without rendering
python make_shorts.py video.mp4 --dry-run

# Tune the selection window and branding
python make_shorts.py video.mp4 \
  --max-shorts 5 \
  --min-duration 25 \
  --max-duration 60 \
  --style tiktok \
  --reframe fit-blur \
  --caption-style boxed \
  --handle "@yourhandle"
```

## Key options

- `--max-shorts`: maximum number of shorts to produce
- `--min-duration`: minimum short length in seconds
- `--max-duration`: maximum short length in seconds
- `--style`: `tiktok`, `instagram`, `minimal`, or `none`
- `--reframe`: `crop` for punchy vertical crops, or `fit-blur` to preserve horizontal/screen-recorded footage with a blurred background
- `--caption-style`: `bold`, `boxed`, or `clean`
- `--handle`: handle shown in the social overlay
- `--out`: output directory
- `--grade`: color grade preset or `none`
- `--dry-run`: analyze only, do not cut/render
- `--skip-transcribe`: reuse a cached transcript
- `--no-hook-card`: skip the opening hook card
- `--no-verify`: skip post-render QC frames and report
- `--no-captions`: skip animated captions

## Output

For local videos, shorts default to `<video-folder>/shorts/`.

For YouTube sources, the source download and metadata are cached under `runs/<video-title>-<id>/`, and the rendered shorts go into that folder's `shorts/` directory.

Each run produces:

```text
shorts/
├── candidates.json
├── session.md
├── short_01/
│   ├── index.html
│   ├── assets/clip.mp4
│   └── short_01.mp4
└── short_02/
```

## Meaningful-moment scoring

The analyzer scores each candidate on:

1. Hook strength
2. Payoff clarity
3. Self-containment

Only candidates averaging at least `7.0/10` survive filtering. The LLM also returns a `short_title` for easier review before rendering.

## Architecture

```text
make_shorts.py
analyze_only.py
scripts/
  analyze.py
  source_ingest.py
  cut_segments.py
  build_composition.py
  render_short.py
```
