"""Minimal SigV4 client for the Claude Managed Agents for Amazon Bedrock preview API (no SDK needed).

The API accepts only IAM role credentials. Region and account come from the environment (see .env.example).
"""
from __future__ import annotations

import json
import os

import boto3

import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "src"))
from agentpub.net import urlopen_https  # noqa: E402
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
import urllib.error
import urllib.request

REGION = os.environ.get("AWS_REGION", "us-west-2")
ENDPOINT = os.environ.get("CMA_ENDPOINT_URL", f"https://bedrock.{REGION}.amazonaws.com/anthropic/v1")
HEADERS = {"anthropic-version": "2023-06-01", "anthropic-beta": "managed-agents-2026-04-01", "content-type": "application/json"}


def call(method: str, route: str, body: dict | None = None) -> dict:
    url = f"{ENDPOINT}/{route.lstrip('/')}"
    data = json.dumps(body).encode() if body is not None else None
    req = AWSRequest(method=method, url=url, data=data, headers=HEADERS)
    SigV4Auth(boto3.Session().get_credentials().get_frozen_credentials(), "bedrock", REGION).add_auth(req)
    r = urllib.request.Request(url, data=data, method=method, headers=dict(req.headers))
    try:
        with urlopen_https(r, timeout=60) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {route}: HTTP {e.code} {e.read().decode()[:500]}") from None
    return json.loads(raw) if raw else {}


def list_all(route: str) -> list[dict]:
    out, token = [], None
    while True:
        r = call("GET", route + (f"?page={token}" if token else ""))
        out += r.get("data", [])
        token = r.get("next_page")
        if not token:
            return out
