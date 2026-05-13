#!/usr/bin/env python3
"""Quick test to verify AWS Bedrock connection and Claude model access."""

import json
import os
from pathlib import Path

# Load .env manually
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

import boto3

region   = os.environ.get("AWS_REGION", "us-east-1")
model_id = os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
key_id   = os.environ.get("AWS_ACCESS_KEY_ID", "")
secret   = os.environ.get("AWS_SECRET_ACCESS_KEY", "")

print(f"Region:    {region}")
print(f"Model:     {model_id}")
print(f"Key ID:    {key_id[:8]}... (last 4: {key_id[-4:]})" if key_id else "Key ID:    NOT SET")
print(f"Secret:    {'SET' if secret else 'NOT SET'}")
print()

try:
    client = boto3.client(
        "bedrock-runtime",
        region_name=region,
        aws_access_key_id=key_id,
        aws_secret_access_key=secret,
    )

    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 50,
        "messages": [{"role": "user", "content": "Say hello in one word."}],
    })

    print("Calling Bedrock...")
    response = client.invoke_model(
        modelId=model_id,
        contentType="application/json",
        accept="application/json",
        body=body,
    )
    result = json.loads(response["body"].read())
    print(f"✓ Success! Response: {result['content'][0]['text']}")

except Exception as e:
    print(f"✗ Failed: {e}")
    print()
    print("Common causes:")
    print("  1. Invalid/expired AWS credentials → regenerate in IAM console")
    print("  2. Model not enabled in this region → go to Bedrock > Model access")
    print("  3. Wrong region → try AWS_REGION=us-east-1")
    print("  4. IAM user lacks bedrock:InvokeModel permission")
