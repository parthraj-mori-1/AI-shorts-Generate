#!/usr/bin/env python3
"""
analyze.py — Find meaningful short-form moments in a packed transcript.

Reads the takes_packed.md produced by video-use's pack_transcripts.py and
uses an LLM to identify self-contained moments that work as standalone shorts.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _load_env() -> None:
    """Load .env from the project root (AI-shorts-Generate/) into os.environ."""
    # Look for .env relative to this script: scripts/../.env
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        env_path = Path(".env")  # fallback to cwd
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        # Use direct assignment (not setdefault) so .env always wins
        os.environ[k.strip()] = v.strip().strip('"').strip("'")


_load_env()


def call_llm(prompt: str) -> str:
    # AWS Bedrock (Anthropic Claude via boto3) — preferred when AWS credentials are available.
    # Credentials are picked up automatically from the environment, ~/.aws/credentials,
    # or an IAM role.  Optionally set AWS_REGION and BEDROCK_MODEL_ID to override defaults.
    try:
        return _call_bedrock(prompt)
    except Exception as exc:
        print(f"  Bedrock unavailable ({exc}), falling back to other providers...")

    openai_key = os.environ.get("OPENAI_API_KEY", "")
    if openai_key:
        return _call_openai(prompt, openai_key)

    try:
        return _call_ollama(prompt)
    except Exception:
        pass

    raise SystemExit(
        "No LLM available. Configure AWS credentials for Bedrock, set OPENAI_API_KEY, "
        "or run Ollama locally."
    )


def _call_bedrock(prompt: str) -> str:
    """Call Anthropic Claude via AWS Bedrock using boto3.

    AWS credentials are resolved by boto3 in the standard order:
      1. Environment variables (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY)
      2. ~/.aws/credentials profile
      3. IAM instance / task role

    Override defaults with environment variables:
      AWS_REGION        — AWS region (default: us-east-1)
      BEDROCK_MODEL_ID  — Bedrock model ID (default: anthropic.claude-opus-4-5-v1:0)
    """
    import boto3  # type: ignore

    region = os.environ.get("AWS_REGION", "us-east-1")
    model_id = os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
    print(model_id)
    client = boto3.client("bedrock-runtime", region_name=region)

    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": prompt}],
    })

    response = client.invoke_model(
        modelId=model_id,
        contentType="application/json",
        accept="application/json",
        body=body,
    )

    result = json.loads(response["body"].read())
    return result["content"][0]["text"]


def _call_openai(prompt: str, api_key: str) -> str:
    import urllib.request

    body = json.dumps({
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 4096,
    }).encode()

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read())
    return data["choices"][0]["message"]["content"]


def _call_ollama(prompt: str) -> str:
    import urllib.request

    body = json.dumps({
        "model": "llama3.1",
        "prompt": prompt,
        "stream": False,
    }).encode()

    req = urllib.request.Request(
        "http://localhost:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read())
    return data["response"]


ANALYSIS_PROMPT = """You are an expert short-form video editor. Your job is to find moments in a long-form video transcript that would make compelling, self-contained short-form clips.

## What makes a great short

A great short has ALL of these:
1. A hook in the first 3 seconds
2. A payoff that resolves the idea
3. Self-containment without needing the rest of the video
4. Emotional completeness

## Retention-first editing method

Think like a video-use/Claude Code editor, not a transcript highlighter:
- Trim away verbal runway. Do not start on "well", "so", "basically", or setup unless the next words are already a strong claim.
- Prefer specific claims, conflict, counterintuitive insight, numbers, personal stakes, or a clear before/after.
- Prefer 20-60 second clips unless the idea truly needs more time.
- Make the viewer understand the clip in the first sentence.
- End on the payoff, answer, laugh, lesson, or final contrast. Do not trail into the next topic.
- Pick moments that can support captions and a small visual hook card without needing extra context.

## What to avoid

- Moments that start mid-thought
- Moments that end without resolution
- Moments that require missing context
- Sponsor reads, housekeeping, or "like and subscribe" sections
- Filler, transitions, or setup without payoff
- Bland "good advice" that has no sharp angle
- Long clips that only become interesting near the middle
- Moments shorter than {min_duration}s or longer than {max_duration}s

## Scoring

- hook: 0-10
- payoff: 0-10
- self_contained: 0-10

Only include moments with average score >= 7.0.

## Source context

{context_block}

Use the source context only as supporting information for what the video is about.
The transcript is the source of truth for wording and timestamps.

## Transcript

{transcript}

## Task

Find up to {max_shorts} moments that would make great short-form clips. For each moment:
- Start and end must fall on transcript word boundaries
- Pad cut edges by 50-100ms to avoid clipping words
- Prefer moments that start with a strong claim, question, or emotionally clear opening
- Prefer moments that end with a natural resolution
- Prefer moments aligned with the strongest idea, promise, or chapter from the source context
- Reject clips that sound interesting but rely on missing setup

Return ONLY a JSON array:

[
  {{
    "short_title": "<6-10 word title for the short>",
    "source": "<filename from transcript header>",
    "start": <float seconds>,
    "end": <float seconds>,
    "hook_quote": "<the opening hook>",
    "payoff_quote": "<the closing payoff>",
    "emotional_beat": "<one of: insight, surprise, humor, inspiration, tension, story, tutorial, debate>",
    "visual_hook": "<3-8 word on-screen hook card, sharper than the title>",
    "caption_keywords": ["<1-5 important words to emphasize in captions>"],
    "visual_notes": "<one sentence describing the visual treatment/reframe that would help this clip>",
    "scores": {{
      "hook": <0-10>,
      "payoff": <0-10>,
      "self_contained": <0-10>
    }},
    "reason": "<one sentence describing why this works as a standalone short>"
  }}
]
"""


def main() -> None:
    ap = argparse.ArgumentParser(description="Find meaningful short-form moments in a transcript")
    ap.add_argument("transcript", type=Path, help="Path to takes_packed.md")
    ap.add_argument("--video",        type=Path, required=True, help="Source video path")
    ap.add_argument("--out",          type=Path, required=True, help="Output candidates.json path")
    ap.add_argument("--context",      type=Path, default=None,  help="Optional source context file")
    ap.add_argument("--max-shorts",   type=int,  default=5,     help="Max candidates to return")
    ap.add_argument("--min-duration", type=float, default=20.0, help="Min duration in seconds")
    ap.add_argument("--max-duration", type=float, default=90.0, help="Max duration in seconds")
    args = ap.parse_args()

    if not args.transcript.exists():
        raise SystemExit(f"Transcript not found: {args.transcript}")

    transcript_text = args.transcript.read_text(encoding="utf-8")
    if len(transcript_text) > 80_000:
        transcript_text = transcript_text[:80_000] + "\n\n[... transcript truncated for length ...]"
        print("  note: transcript trimmed to 80KB for LLM context")

    context_block = "No extra source context provided."
    if args.context and args.context.exists():
        context_block = args.context.read_text(encoding="utf-8").strip()
        if len(context_block) > 4_000:
            context_block = context_block[:4_000].rstrip() + "\n..."

    prompt = ANALYSIS_PROMPT.format(
        transcript=transcript_text,
        context_block=context_block,
        max_shorts=args.max_shorts,
        min_duration=args.min_duration,
        max_duration=args.max_duration,
    )

    print(f"  calling LLM to analyze {len(transcript_text):,} chars of transcript...")
    raw = call_llm(prompt).strip()

    # Strip markdown code fences if present
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    # Strip any leading text before the JSON array (e.g. "Here is a potential clip:")
    bracket = raw.find("[")
    if bracket > 0:
        raw = raw[bracket:]

    # Strip any trailing text after the closing bracket
    last_bracket = raw.rfind("]")
    if last_bracket != -1 and last_bracket < len(raw) - 1:
        raw = raw[:last_bracket + 1]

    try:
        candidates = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"  LLM response (first 500 chars):\n{raw[:500]}")
        raise SystemExit(f"Failed to parse LLM response as JSON: {exc}") from exc

    if not isinstance(candidates, list):
        raise SystemExit(f"Expected JSON array, got: {type(candidates)}")

    valid: list[dict] = []
    for candidate in candidates:
        required = {
            "short_title",
            "source",
            "start",
            "end",
            "hook_quote",
            "payoff_quote",
            "emotional_beat",
            "scores",
            "reason",
        }
        if not required.issubset(candidate.keys()):
            print(f"  skipping candidate missing fields: {required - candidate.keys()}")
            continue

        duration = float(candidate["end"]) - float(candidate["start"])
        if duration < args.min_duration:
            print(f"  skipping too-short candidate ({duration:.1f}s < {args.min_duration}s)")
            continue
        if duration > args.max_duration:
            print(f"  skipping too-long candidate ({duration:.1f}s > {args.max_duration}s)")
            continue

        scores = candidate["scores"]
        avg = (
            scores.get("hook", 0)
            + scores.get("payoff", 0)
            + scores.get("self_contained", 0)
        ) / 3
        if avg < 7.0:
            print(f"  skipping low-score candidate (avg={avg:.1f})")
            continue

        candidate["avg_score"] = round(avg, 2)
        valid.append(candidate)

    valid.sort(key=lambda item: item["avg_score"], reverse=True)
    valid = valid[:args.max_shorts]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(valid, indent=2), encoding="utf-8")
    print(f"  saved {len(valid)} candidate(s) → {args.out}")


if __name__ == "__main__":
    main()
