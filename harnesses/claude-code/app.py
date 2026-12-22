"""Claude Code on Amazon Bedrock AgentCore Runtime, driven by the project's ``agent.yaml``.

The image holds the project folder exactly as it runs on a laptop. Each runtime session is its own microVM, so module
state below is one session's state. The service API goes through the runtime's invocations endpoint with the caller's
access token (the runtime has already validated it):

  {"prompt": "...", "profile": "build"}   start a turn (returns at once; Claude Code runs in the background)
  {"action": "events"}                    the session's events so far, status, usage and builds
  {"action": "bundle"}                    SHA-256 of every project file as this session sees it

``profile`` selects an agent profile from the manifest. The caller never chooses freely: the profile must be allowed
for the token's role claim (``access.role_profiles``). Without a role mapping every profile is allowed.
Each published build is copied to s3://<OUTPUTS_BUCKET>/outputs/<session id>/.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

import boto3
from bedrock_agentcore.runtime import BedrockAgentCoreApp

from agentpub import claude_code, load
from agentpub.mcp_proxy import TokenProxy

MANIFEST = load(os.environ.get("AGENT_MANIFEST", "/opt/project/agent.yaml"))
BUCKET = os.environ["OUTPUTS_BUCKET"]
MODEL = os.environ.get("MODEL_ID") or MANIFEST.model
WORKSPACE, OUTPUTS = Path("/mnt/workspace"), Path("/mnt/outputs")
MCP_CONFIG = WORKSPACE / ".mcp-config.json"  # local proxy URLs only; the token stays in this process (agentpub.mcp_proxy)
SKILLS_HOME = Path("/home/agent/.claude/skills")
SKIP_DIRS = {"node_modules", "dist", ".git"}

app = BedrockAgentCoreApp()
s3 = boto3.client("s3")
state = {"owner": None, "events": [], "status": "idle", "usage": {"input": 0, "cacheRead": 0, "cacheWrite": 0, "output": 0},
         "turns": 0, "session": None, "lastError": None, "uploaded": {}, "profile": None}
lock = threading.Lock()


def claims(token: str) -> dict:
    p = token.split(".")[1]  # signature already checked by the runtime's JWT authorizer
    return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))


def bundle_hashes() -> dict:
    roots = [MANIFEST.root, SKILLS_HOME]
    out = {}
    for root in roots:
        if not root.exists():
            continue
        for f in sorted(p for p in root.rglob("*") if p.is_file() and not (SKIP_DIRS & set(p.parts))):
            out[str(f)] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def add(event: dict):
    with lock:
        state["events"].append({**event, "at": time.time()})


def sync_outputs(sid: str):
    for f in OUTPUTS.rglob("*"):
        if not f.is_file():
            continue
        key, mt = f"outputs/{sid}/{f.relative_to(OUTPUTS).as_posix()}", f.stat().st_mtime
        if state["uploaded"].get(key) == mt:
            continue
        s3.upload_file(str(f), BUCKET, key)
        state["uploaded"][key] = mt


def builds(sid: str) -> list[dict]:
    out, root = [], OUTPUTS / "builds"
    for d in sorted(root.iterdir()) if root.exists() else []:
        meta = d / "build.json"
        if meta.exists():  # publish.sh writes build.json last
            out.append({**json.loads(meta.read_text()), "url": f"/outputs/{sid}/builds/{d.name}/site/"})
    return out


def run_turn(prompt: str, sid: str, task_id: int, token: str, profile: str):
    conv = str(uuid.uuid5(uuid.NAMESPACE_URL, sid))
    system_text = MANIFEST.path(MANIFEST.profile(profile).system_prompt).read_text().strip()
    # The token stays in this process. The proxy adds it to MCP requests; Claude Code and its commands never see it.
    proxy = TokenProxy(claude_code.upstreams(MANIFEST, profile, dict(os.environ)), token)
    env = {**claude_code.command_env(dict(os.environ)), "OUTPUTS_DIR": str(OUTPUTS)}
    last_sync = 0.0
    try:
        claude_code.write_mcp_config(str(MCP_CONFIG), proxy.start())
        cmd = claude_code.build_command(MANIFEST, profile, system_text, conv, first_turn=state["turns"] == 0,
                                        model=MODEL, mcp_config_path=str(MCP_CONFIG), environ=dict(os.environ))
        p = subprocess.Popen(cmd, cwd=WORKSPACE / "project", env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,  # nosec B603 nosemgrep
                             text=True, bufsize=1)  # argument list, no shell; profile and model come from the manifest
        p.stdin.write(prompt)
        p.stdin.close()
        for line in p.stdout:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = e.get("type")
            if t == "assistant":
                for b in e["message"].get("content", []):
                    if b.get("type") == "text" and b.get("text", "").strip():
                        add({"type": "agent.message", "text": b["text"]})
                    elif b.get("type") == "tool_use":
                        i = b.get("input") or {}
                        add({"type": "agent.tool_use", "id": b["id"], "name": b["name"].lower(),
                             "summary": str(i.get("command") or i.get("file_path") or i.get("path") or i.get("pattern")
                                            or i.get("skill") or json.dumps(i))[:400]})
            elif t == "user":
                content = (e.get("message") or {}).get("content")
                for b in content if isinstance(content, list) else []:
                    if b.get("type") == "tool_result":
                        c = b.get("content")
                        text = "".join(x.get("text", "") for x in c) if isinstance(c, list) else str(c or "")
                        add({"type": "user.tool_result", "toolUseId": b.get("tool_use_id"), "isError": bool(b.get("is_error")), "text": text[-1500:]})
            elif t == "result":
                u = e.get("usage") or {}
                with lock:
                    state["usage"]["input"] += u.get("input_tokens", 0)
                    state["usage"]["output"] += u.get("output_tokens", 0)
                    state["usage"]["cacheRead"] += u.get("cache_read_input_tokens", 0)
                    state["usage"]["cacheWrite"] += u.get("cache_creation_input_tokens", 0)
                    state["costUsd"] = round(state.get("costUsd", 0) + (e.get("total_cost_usd") or 0), 4)
                    state["lastRun"] = {k: e.get(k) for k in ("subtype", "num_turns", "duration_ms")}
            if time.time() - last_sync > 3:
                sync_outputs(sid)
                last_sync = time.time()
        p.wait()
        if p.returncode != 0:
            state["lastError"] = p.stderr.read()[-800:]
            add({"type": "session.error", "detail": state["lastError"]})
    except Exception as ex:  # noqa: BLE001
        state["lastError"] = repr(ex)
        add({"type": "session.error", "detail": repr(ex)})
    finally:
        proxy.stop()
        sync_outputs(sid)
        with lock:
            state["turns"] += 1
            state["status"] = "idle"
        add({"type": "session.status_idle"})
        app.complete_async_task(task_id)


@app.entrypoint
def invoke(payload, context):
    auth = (getattr(context, "request_headers", None) or {}).get("Authorization") or ""
    token = auth.removeprefix("Bearer ").strip()
    if not token:
        return {"error": "no Authorization header reached the agent"}
    who = claims(token)
    sid = getattr(context, "session_id", None) or ""
    with lock:
        if state["owner"] is None:
            state["owner"], state["session"] = who.get("sub"), sid
        elif state["owner"] != who.get("sub"):
            return {"error": "this session belongs to another user"}
    action = payload.get("action")
    if action == "bundle":
        return {"bundle": bundle_hashes()}
    if action == "events":
        with lock:
            return {"status": state["status"], "events": list(state["events"]), "usage": dict(state["usage"]),
                    "costUsd": state.get("costUsd", 0), "lastRun": state.get("lastRun"), "builds": builds(sid),
                    "profile": state["profile"], "harness": "claude-code", "user": who.get("username") or who.get("sub")}
    prompt = str(payload.get("prompt", "")).strip()[:4000]
    if not prompt:
        return {"error": "send a prompt, or an action of events or bundle"}
    role = who.get(MANIFEST.claim_role)
    allowed = MANIFEST.allowed_profiles(role)
    profile = payload.get("profile") or (allowed[0] if allowed else "")
    if profile not in allowed:
        return {"error": f"profile {profile!r} is not available to this role", "allowed": allowed}
    with lock:
        if state["status"] == "running":
            return {"error": "a turn is already running in this session"}
        state["status"], state["profile"] = "running", profile
    add({"type": "user.message", "text": prompt, "profile": profile})
    add({"type": "session.status_running"})
    print(json.dumps({"audit": True, "layer": "claude-code-runtime", "actor": who.get("sub"), "operation": "turn",
                      "profile": profile, "session": sid}))
    task_id = app.add_async_task("claude-code-turn", {"session": sid})
    threading.Thread(target=run_turn, args=(prompt, sid, task_id, token, profile), daemon=True).start()
    return {"status": "running", "session": sid, "profile": profile}


if __name__ == "__main__":
    # Per-session workspace: the project is root-owned and read-only; src/ is writable and the rest is linked in.
    init = MANIFEST.root / "bin" / "init-workspace.sh"
    if not init.exists():
        init = Path("/opt/agent/build/init-workspace.sh")  # generated from agent.yaml's `writable` list
    if init.exists():
        subprocess.run(["bash", str(init), str(WORKSPACE / "project")], check=True,  # nosec B603 B607 nosemgrep
                        env={**os.environ, "PROJECT_DIR": str(MANIFEST.root)})
    app.run()
