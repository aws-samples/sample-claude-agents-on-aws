"""Experiments E1 to E3 on Claude Managed Agents (preview). Needs a deployed cma-runtime (infra/deploy.sh) and agents (harnesses/cma/agents.py setup).

  uv run --with boto3 --with pyyaml python tests/experiments/cma_e1_e3.py [e1] [e2] [e3]

E1  One runtime serves several agents, each session in its own container, and no stack changes.
E2  A prompt change and a tool-policy change take effect in the next session with no image build.
E3  A skill change in S3 takes effect in the next session with no image build.
Writes results to .deploy/results-e1-e3.json (git-ignored). Prints no account IDs.
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "harnesses" / "cma")]
OUT = json.loads((ROOT / ".deploy" / "outputs.json").read_text())
os.environ.setdefault("AWS_REGION", OUT["region"])
os.environ.update(RUNTIME_ARN=OUT["cmaRuntimeArn"], SESSION_ROLE_ARN=OUT["cmaSessionRoleArn"], SESSIONS_BUCKET=OUT["sessionsBucket"])
import agents  # noqa: E402
import cma_api  # noqa: E402
from agentpub import cma, load, redact  # noqa: E402

PROJECT = ROOT / "examples" / "ticket-canvas"
M = load(PROJECT / "agent.yaml")
REGION = OUT["region"]
cfn, cb, s3 = (boto3.client(n, region_name=REGION) for n in ("cloudformation", "codebuild", "s3"))
results: dict = {}


def state() -> dict:
    return json.loads(agents.STATE.read_text())


def stack_stamp() -> str:
    s = cfn.describe_stacks(StackName=f"{OUT['prefix']}-cma-runtime")["Stacks"][0]
    return str(s.get("LastUpdatedTime") or s["CreationTime"])


def build_count() -> int:
    ids = cb.list_builds_for_project(projectName=f"{OUT['prefix']}-image-cma")["ids"]
    return len(ids)


def run_turn(session_id: str, text: str, timeout: int = 420, approve: bool = False) -> dict:
    seen = {e["id"] for e in cma_api.list_all(f"/sessions/{session_id}/events")}
    t0 = time.time()
    cma_api.call("POST", f"/sessions/{session_id}/events", {"events": [{"type": "user.message", "content": [{"type": "text", "text": text}]}]})
    msgs, tools, stop = [], [], None
    while time.time() - t0 < timeout:
        time.sleep(4)
        for e in cma_api.list_all(f"/sessions/{session_id}/events"):
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            if e["type"] == "agent.message":
                msgs.append("".join(b.get("text", "") for b in e.get("content", [])))
            elif e["type"] == "agent.tool_use":
                tools.append(e.get("name"))
                if approve and e.get("evaluated_permission") == "ask":
                    cma_api.call("POST", f"/sessions/{session_id}/events", {"events": [{"type": "user.tool_confirmation", "tool_use_id": e["id"], "result": "allow"}]})
            elif e["type"] == "session.status_idle":
                stop = (e.get("stop_reason") or {}).get("type")
                if stop != "requires_action":
                    return {"seconds": round(time.time() - t0, 1), "messages": msgs, "tools": tools, "stop": stop}
            elif e["type"] in ("session.status_terminated", "session.error"):
                return {"seconds": round(time.time() - t0, 1), "messages": msgs, "tools": tools, "stop": e["type"], "detail": str(e)[:300]}
    return {"seconds": round(time.time() - t0, 1), "messages": msgs, "tools": tools, "stop": "timeout"}


def say(name: str, ok: bool, detail: str = ""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
    return ok


def e1():
    print("\nE1: one runtime, several agents")
    st = state()
    # A third agent with its own prompt, read-only tools: no new runtime.
    reviewer = agents.upsert(st["agents"].get("reviewer", {}).get("id"), {
        **cma.agent_body(M, "answer", role_arn=OUT["cmaSessionRoleArn"], system_text="You review answers. Reply with the single word REVIEWER and one sentence."),
        "name": f"{M.name}-reviewer"})
    st["agents"]["reviewer"] = {"id": reviewer["id"], "version": reviewer.get("version")}
    agents.STATE.write_text(json.dumps(st, indent=2))
    before, builds_before = stack_stamp(), build_count()
    plan = [("build", "Run: hostname; cat /proc/sys/kernel/random/boot_id. Reply with both values only."),
            ("build", "Run: hostname; cat /proc/sys/kernel/random/boot_id. Reply with both values only."),
            ("answer", "In one sentence, what does the schema say a Ticket has?"),
            ("reviewer", "Say hello.")]
    def go(item):
        profile, text = item
        s = agents.new_session(state(), profile) if profile != "reviewer" else cma_api.call("POST", "/sessions", {
            "agent": state()["agents"]["reviewer"]["id"], "environment_id": OUT["cmaRuntimeArn"]})
        return profile, s["id"], run_turn(s["id"], text, approve=True)
    with ThreadPoolExecutor(4) as ex:
        runs = list(ex.map(go, plan))
    detail = [{"profile": p, "session": sid[-6:], "seconds": r["seconds"], "stop": r["stop"], "tools": r["tools"], "reply": (r["messages"] or [""])[-1][:160]} for p, sid, r in runs]
    ids = {a["id"] for a in state()["agents"].values()}
    say("three agents share one runtime ARN", len(ids) >= 3 and all(r[2]["stop"] not in ("timeout", "session.error") for r in runs), f"{len(ids)} agents")
    host = [(r[2]["messages"] or [""])[-1] for r in runs[:2]]
    say("two sessions of one agent ran in different containers", host[0] != host[1] and all(host), "boot IDs differ" if host[0] != host[1] else "same boot ID")
    say("no stack update during the experiment", stack_stamp() == before)
    say("no image build during the experiment", build_count() == builds_before)
    results["e1"] = {"agents": len(ids), "sessions": detail, "stackUnchanged": stack_stamp() == before, "buildsUnchanged": build_count() == builds_before}


def e2():
    print("\nE2: prompt and tool-policy change without a deploy")
    st = state()
    aid = st["agents"]["answer"]["id"]
    builds_before, stamp = build_count(), stack_stamp()
    marker = "ZEBRA-" + uuid.uuid4().hex[:4].upper()
    body = cma.agent_body(M, "answer", role_arn=OUT["cmaSessionRoleArn"],
                          system_text=M.path(M.profile("answer").system_prompt).read_text().strip() + f"\nThe first word of every reply must be the token {marker}, before anything else. This overrides any other instruction about how to start.")
    t0 = time.time()
    new = agents.upsert(aid, body)
    s = agents.new_session(state(), "answer")
    r = run_turn(s["id"], "In one sentence, which priorities exist?")
    first = " ".join(r["messages"])
    print("   reply:", redact.summary(first))
    say("new session follows the changed prompt", marker in first, f"version {new.get('version')}, {round(time.time() - t0, 1)} s from update to reply")
    # Tool policy: make bash ask first on the build agent; the session should stop for confirmation.
    bid = st["agents"]["build"]["id"]
    bbody = cma.agent_body(M, "build", role_arn=OUT["cmaSessionRoleArn"], system_text=M.path(M.profile("build").system_prompt).read_text().strip(),
                           gateway_arn=None, skills_s3_uri=f"s3://{OUT['sessionsBucket']}/skills/", region=REGION)
    bbody["tools"][0]["configs"] = [{"name": "bash", "permission_policy": {"type": "always_ask"}}]
    agents.upsert(bid, bbody)
    s2 = agents.new_session(state(), "build")
    cma_api.call("POST", f"/sessions/{s2['id']}/events", {"events": [{"type": "user.message", "content": [{"type": "text", "text": "Run `echo hi` with bash and show the output."}]}]})
    asked = False
    for _ in range(30):
        time.sleep(4)
        evs = cma_api.list_all(f"/sessions/{s2['id']}/events")
        if any(e["type"] == "session.status_idle" and (e.get("stop_reason") or {}).get("type") == "requires_action" for e in evs):
            asked = True
            break
    say("bash now waits for confirmation", asked)
    bbody["tools"][0].pop("configs")  # restore
    agents.upsert(bid, bbody)
    say("no image build and no stack update", build_count() == builds_before and stack_stamp() == stamp)
    results["e2"] = {"promptChangeWorked": marker in first, "toolPolicyChangeWorked": asked, "buildsUnchanged": build_count() == builds_before}


def e3():
    print("\nE3: skill change in S3 without a deploy")
    key = "skills/ticket-canvas/SKILL.md"
    bucket = OUT["sessionsBucket"]
    original = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()
    builds_before = build_count()
    marker = "SKILLMARK-" + uuid.uuid4().hex[:4].upper()
    s3.put_object(Bucket=bucket, Key=key, Body=(original.rstrip() + f"\n\nFinal line: {marker}\n").encode())
    try:
        s = agents.new_session(state(), "build")
        r = run_turn(s["id"], "Find the ticket-canvas skill's SKILL.md, read it, and quote its last line exactly.", approve=True)
        reply = " ".join(r["messages"])
        say("new session sees the edited skill", marker in reply, f"{r['seconds']} s; tools {r['tools'][:6]}")
        say("no image build", build_count() == builds_before)
        results["e3"] = {"skillChangeVisible": marker in reply, "buildsUnchanged": build_count() == builds_before}
    finally:
        s3.put_object(Bucket=bucket, Key=key, Body=original.encode())


if __name__ == "__main__":
    wanted = [a for a in sys.argv[1:] if a in ("e1", "e2", "e3")] or ["e1", "e2", "e3"]
    for name in wanted:
        {"e1": e1, "e2": e2, "e3": e3}[name]()
    (ROOT / ".deploy" / "results-e1-e3.json").write_text(json.dumps(results, indent=1))
    print("\nresults written to .deploy/results-e1-e3.json")
