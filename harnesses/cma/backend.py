"""A backend for Claude Managed Agents sessions that run the agent's data tools as the signed-in person.

A Managed Agents session acts as its IAM session role, not as the end user (acting on behalf of the user is in private preview).
So the agent gets *custom tools*, which run here, in your application. This backend holds the person's access token, calls the
data service through AgentCore Gateway with that token, and returns the result to the session. The gateway's Cedar policies,
rate limits and the data service's organization scoping then apply to the agent exactly as they apply to the person.

  from backend import TOOLS, run_session
  result = run_session(agent_id, runtime_arn, user_token, gateway_url, "List my P1 tickets")
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import cma_api

import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parents[2] / "src"))
from agentpub.net import urlopen_https  # noqa: E402

TOOLS = [
    {"type": "custom", "name": "list_tickets", "description": "List the signed-in person's organization's tickets. Optional status filter.",
     "input_schema": {"type": "object", "properties": {"status": {"type": "string"}}}},
    {"type": "custom", "name": "get_ticket", "description": "Get one ticket by ID.",
     "input_schema": {"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}},
    {"type": "custom", "name": "update_ticket_status", "description": "Move a ticket to a new status.",
     "input_schema": {"type": "object", "properties": {"ticket_id": {"type": "string"}, "status": {"type": "string"}, "reason": {"type": "string"}},
                      "required": ["ticket_id", "status"]}},
]


def call_gateway(gateway_url: str, token: str, name: str, arguments: dict) -> tuple[int, str]:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    req = urllib.request.Request(gateway_url.rstrip("/") + "/tickets/mcp", data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    try:
        with urlopen_https(req, timeout=30) as r:
            raw, code = r.read().decode(), r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read().decode(), e.code
    if code == 200:
        try:
            return code, json.loads(raw)["result"]["content"][0]["text"]
        except (KeyError, ValueError, IndexError):
            pass
    return code, raw[:400]


def run_session(agent_id: str, runtime_arn: str, token: str, gateway_url: str, text: str, *, resources: list[dict] | None = None,
                timeout: int = 420) -> dict:
    session = cma_api.call("POST", "/sessions", {"agent": agent_id, "environment_id": runtime_arn, **({"resources": resources} if resources else {})})
    sid = session["id"]
    cma_api.call("POST", f"/sessions/{sid}/events", {"events": [{"type": "user.message", "content": [{"type": "text", "text": text}]}]})
    seen: set[str] = set()
    calls, messages, t0 = [], [], time.time()
    while time.time() - t0 < timeout:
        time.sleep(3)  # nosemgrep: arbitrary-sleep  (intended wait between status polls)
        for e in cma_api.list_all(f"/sessions/{sid}/events"):
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            if e["type"] == "agent.message":
                messages.append("".join(b.get("text", "") for b in e.get("content", [])))
            elif e["type"] == "agent.custom_tool_use":
                code, out = call_gateway(gateway_url, token, e["name"], e.get("input") or {})
                calls.append({"tool": e["name"], "http": code})
                cma_api.call("POST", f"/sessions/{sid}/events", {"events": [{
                    "type": "user.custom_tool_result", "custom_tool_use_id": e["id"], "is_error": code != 200,
                    "content": [{"type": "text", "text": out if code == 200 else f"The service refused the call (HTTP {code}): {out}"}]}]})
            elif e["type"] == "session.status_idle" and (e.get("stop_reason") or {}).get("type") != "requires_action":
                s = cma_api.call("GET", f"/sessions/{sid}")
                return {"session": sid, "seconds": round(time.time() - t0, 1), "calls": calls, "messages": messages, "usage": s.get("usage")}
            elif e["type"] in ("session.status_terminated", "session.error"):
                return {"session": sid, "seconds": round(time.time() - t0, 1), "calls": calls, "messages": messages, "error": str(e)[:300]}
    return {"session": sid, "seconds": round(time.time() - t0, 1), "calls": calls, "messages": messages, "error": "timeout"}
