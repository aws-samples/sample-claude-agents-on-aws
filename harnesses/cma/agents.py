"""Create and drive Claude Managed Agents (preview) from a project's agent.yaml: one agent per profile, one runtime for all.

  python harnesses/cma/agents.py setup --project examples/ticket-canvas
  python harnesses/cma/agents.py ask --profile build "Show tickets that breached their SLA"
  python harnesses/cma/agents.py ask --profile answer --session sesn_... "Which priority breaches most?"

Settings come from the environment (see .env.example): AWS_REGION, RUNTIME_ARN (the AgentCore Runtime that runs the tool
runner image), SESSION_ROLE_ARN, SESSIONS_BUCKET, and optionally GATEWAY_ARN. Every profile points at the same runtime ARN:
changing a prompt, a tool policy or an S3-mounted skill is an agent update, not an image build.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).parent))
import cma_api  # noqa: E402
from agentpub import cma, load, redact  # noqa: E402

REGION = cma_api.REGION
STATE = Path(__file__).parent / "state.json"  # git-ignored: agent ids and resource names


def env(name: str, required: bool = True) -> str:
    v = os.environ.get(name, "")
    if required and not v:
        sys.exit(f"set {name} (see .env.example)")
    return v


def upsert(agent_id: str | None, body: dict) -> dict:
    if agent_id:
        cur = cma_api.call("GET", f"/agents/{agent_id}")
        return cma_api.call("POST", f"/agents/{agent_id}", {**body, "version": cur["version"]})
    return cma_api.call("POST", "/agents", body)


def setup(project: str) -> None:
    m = load(Path(project) / "agent.yaml")
    bucket, role = env("SESSIONS_BUCKET"), env("SESSION_ROLE_ARN")
    gateway = env("GATEWAY_ARN", required=False) or None
    s3 = boto3.client("s3", region_name=REGION)
    if m.skills_dir and m.path(m.skills_dir).is_dir():
        for f in m.path(m.skills_dir).rglob("*"):
            if f.is_file():
                s3.upload_file(str(f), bucket, f"skills/{f.relative_to(m.path(m.skills_dir)).as_posix()}")
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    state.setdefault("agents", {})
    for name, p in m.profiles.items():
        for rel in p.files:  # files a read-only profile copies into its working directory
            s3.upload_file(str(m.path(rel)), bucket, cma.REF_PREFIX + rel.replace(".github/", "github/"))
        body = cma.agent_body(m, name, role_arn=role, system_text=m.path(p.system_prompt).read_text().strip(),
                              gateway_arn=gateway, skills_s3_uri=f"s3://{bucket}/skills/", region=REGION)
        agent = upsert(state["agents"].get(name, {}).get("id"), body)
        state["agents"][name] = {"id": agent["id"], "version": agent.get("version")}
        print(f"profile {name}: agent {agent['id']} version {agent.get('version')}")
    state.update({"project": project, "runtimeArn": env("RUNTIME_ARN"), "bucket": bucket})
    STATE.write_text(json.dumps(state, indent=2))


def new_session(state: dict, profile: str) -> dict:
    m = load(Path(state["project"]) / "agent.yaml")
    resources = [{"type": "s3_mount", "s3_uri": f"s3://{state['bucket']}/outputs/{{session_id}}/", "region": REGION,
                  "mount_path": "/mnt/outputs", "mount_as": "read_write", "is_output": True,
                  "description": "This session's own folder. bin/publish.sh writes each build here."}]
    resources += cma.read_only_resources(m, profile, bucket=state["bucket"], region=REGION) if "Bash" not in m.profile(profile).tool_names else []
    return cma_api.call("POST", "/sessions", {"agent": state["agents"][profile]["id"], "environment_id": state["runtimeArn"],
                                              "resources": resources})


def ask(text: str, profile: str, session_id: str | None) -> None:
    state = json.loads(STATE.read_text())
    session_id = session_id or new_session(state, profile)["id"]
    print("session", session_id)
    seen = {e["id"] for e in cma_api.list_all(f"/sessions/{session_id}/events")}
    t0 = time.time()
    cma_api.call("POST", f"/sessions/{session_id}/events", {"events": [{"type": "user.message", "content": [{"type": "text", "text": text}]}]})
    while time.time() - t0 < 900:
        for e in cma_api.list_all(f"/sessions/{session_id}/events"):
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            if e["type"] == "agent.message":
                print("\n[agent]", redact.summary("".join(b.get("text", "") for b in e.get("content", []))))
            elif e["type"] == "agent.tool_use":
                i = e.get("input") or {}
                print(f"[tool] {e.get('name')}")  # tool inputs are not printed: they can hold data
            elif e["type"] == "session.status_terminated":
                return
            elif e["type"] == "session.status_idle" and (e.get("stop_reason") or {}).get("type") != "requires_action":
                print(f"\nturn took {time.time() - t0:.0f}s")
                return
        time.sleep(4)  # nosemgrep: arbitrary-sleep  (intended wait between status polls)
    raise TimeoutError("session did not go idle")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--project", required=True)
    a = sub.add_parser("ask")
    a.add_argument("text")
    a.add_argument("--profile", default="build")
    a.add_argument("--session")
    args = ap.parse_args()
    setup(args.project) if args.cmd == "setup" else ask(args.text, args.profile, args.session)
