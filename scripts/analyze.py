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


def call_llm(prompt: str) -> str:
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if anthropic_key:
        return _call_anthropic(prompt, anthropic_key)

    openai_key = os.environ.get("OPENAI_API_KEY", "")
    if openai_key:
        return _call_openai(prompt, openai_key)

    try:
        return _call_ollama(prompt)
    except Exception:
        pass

    raise SystemExit(
        "No LLM available. Set ANTHROPIC_API_KEY or OPENAI_API_KEY, or run Ollama locally."
    )


def _call_anthropic(prompt: str, api_key: str) -> str:
    import urllib.request

    body = json.dumps({
        "model": "claude-opus-4-5",
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read())
    return data["content"][0]["text"]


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

## What to avoid

- Moments that start mid-thought
- Moments that end without resolution
- Moments that require missing context
- Sponsor reads, housekeeping, or "like and subscribe" sections
- Filler, transitions, or setup without payoff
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
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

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
