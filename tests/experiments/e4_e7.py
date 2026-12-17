"""Experiments E4 to E7. Needs both harnesses deployed (see docs/experiments.md for what each answers).

  uv run --with boto3 --with pyyaml python tests/experiments/e4_e7.py e5 e6 e7
  uv run --with boto3 --with pyyaml python tests/experiments/e4_e7.py e4-cc e4-cma e4-clean

E4  What forces an image build: add a project file, rebuild, measure time to effect, check an existing session keeps the old one.
E5  Isolation on a shared runtime: IAM policy simulation per session, plus the mounts a session can see.
E6  One Claude Code runtime serves several profiles; a role cannot select a profile outside its mapping.
E7  Same requests on both harnesses: latency, tool calls, tokens, builds.
Writes .deploy/results-<name>.json (git-ignored). Prints no account IDs or tokens.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "harnesses" / "cma"), str(ROOT / "tests" / "conformance"), str(HERE.parent)]
import boto3  # noqa: E402
from common import OUT, REGION, ensure_personas, invoke, local_hashes, new_session_id, token  # noqa: E402
from agentpub import redact  # noqa: E402  (common puts src/ on the path)

os.environ.setdefault("AWS_REGION", REGION)
os.environ.update(RUNTIME_ARN=OUT["cmaRuntimeArn"], SESSION_ROLE_ARN=OUT["cmaSessionRoleArn"], SESSIONS_BUCKET=OUT["sessionsBucket"])
import agents  # noqa: E402
import cma_api  # noqa: E402
from cma_e1_e3 import run_turn, say  # noqa: E402

PROJECT = ROOT / "examples" / "ticket-canvas"
MARKER = PROJECT / "intent" / "e4-marker.md"
CC = OUT["claudeCodeRuntimeArn"]
BUILD_REQ = ("Build an SLA overview screen that shows which open tickets have breached or are close to breaching their first-response "
             "target. The decision: which ticket to escalate first.")
ANSWER_REQ = ("From the ticket data, list the org-a tickets whose priority is P1 and whose status is not RESOLVED or CLOSED. "
              "Reply with the count and the ticket IDs.")


def save(name: str, data: dict):
    (ROOT / ".deploy" / f"results-{name}.json").write_text(json.dumps(data, indent=1))


def deploy(*steps: str, tag: str | None = None) -> float:
    t0 = time.time()
    cmd = ["bash", str(ROOT / "infra" / "deploy.sh"), "--only", *steps] + (["--image-tag", tag] if tag else [])
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env={**os.environ, "AWS_REGION": REGION})  # nosec B603 nosemgrep: our own deploy script, fixed arguments
    if r.returncode != 0:
        raise SystemExit("deploy failed:\n" + r.stdout[-600:] + r.stderr[-600:])
    return round(time.time() - t0, 1)


# ---- E4 ------------------------------------------------------------------------------------------------------------
def e4_cc():
    print("\nE4 (Claude Code): add a project file")
    ensure_personas()
    tok = token("analyst-a")
    s0 = new_session_id()
    _, b0 = invoke(CC, {"action": "bundle"}, tok, s0, timeout=240)
    MARKER.write_text(f"# E4 marker {uuid.uuid4().hex[:6]}\n")
    tag = "e4-" + uuid.uuid4().hex[:6]
    t_build = deploy("build-claude-code", tag=tag)
    t_rt = deploy("claude-code-runtime")
    s1 = new_session_id()
    _, b1 = invoke(CC, {"action": "bundle"}, tok, s1, timeout=240)
    _, b0b = invoke(CC, {"action": "bundle"}, tok, s0, timeout=240)
    has = lambda b: any(k.endswith("intent/e4-marker.md") for k in b.get("bundle", {}))
    say("a new session has the new file", has(b1))
    say("an existing session keeps the old image", not has(b0b), "session started before the rebuild")
    res = {"image_build_s": t_build, "runtime_update_s": t_rt, "total_s": round(t_build + t_rt, 1), "new_session_has_file": has(b1), "old_session_has_file": has(b0b)}
    print(res)
    save("e4-cc", res)


def e4_cma():
    print("\nE4 (Managed Agents): add a project file")
    st = json.loads(agents.STATE.read_text())
    s0 = agents.new_session(st, "build")["id"]
    r0 = run_turn(s0, "Run: ls /opt/project/intent. Reply with the listing only.", approve=True)
    MARKER.write_text(f"# E4 marker {uuid.uuid4().hex[:6]}\n")
    tag = "e4-" + uuid.uuid4().hex[:6]
    t_build = deploy("build-cma", tag=tag)
    t_rt = deploy("cma-runtime")
    s1 = agents.new_session(st, "build")["id"]
    r1 = run_turn(s1, "Run: ls /opt/project/intent. Reply with the listing only.", approve=True)
    r0b = run_turn(s0, "Run: ls /opt/project/intent again. Reply with the listing only.", approve=True)
    has = lambda r: "e4-marker" in " ".join(r["messages"])
    say("a new session has the new file", has(r1))
    say("an existing session keeps the old container", not has(r0b), "may change after its container is replaced")
    res = {"image_build_s": t_build, "runtime_update_s": t_rt, "total_s": round(t_build + t_rt, 1), "new_session_has_file": has(r1),
           "old_session_has_file_before": has(r0), "old_session_has_file_after": has(r0b)}
    print(res)
    save("e4-cma", res)


def e4_clean():
    print("\nE4 cleanup: remove the marker and rebuild both images")
    MARKER.unlink(missing_ok=True)
    tag = "clean-" + uuid.uuid4().hex[:6]
    print("claude code:", deploy("build-claude-code", tag=tag), deploy("claude-code-runtime"))
    print("cma:", deploy("build-cma", tag=tag), deploy("cma-runtime"))


# ---- E5 ------------------------------------------------------------------------------------------------------------
def e5():
    print("\nE5: isolation on a shared runtime")
    iam = boto3.client("iam", region_name=REGION)
    cfn = boto3.client("cloudformation", region_name=REGION)
    bucket = OUT["sessionsBucket"]
    roles = {}
    for label, stack in (("claude-code", f"{OUT['prefix']}-claude-code-runtime"), ("managed-agents", f"{OUT['prefix']}-cma-runtime")):
        rs = cfn.describe_stack_resources(StackName=stack)["StackResources"]
        roles[label] = next(r["PhysicalResourceId"] for r in rs if r["LogicalResourceId"] == "RuntimeRole")
    a, b = "sess-" + uuid.uuid4().hex[:8], "sess-" + uuid.uuid4().hex[:8]
    out = {}

    def sim(role, action, key, as_session):
        r = iam.simulate_principal_policy(PolicySourceArn=iam.get_role(RoleName=role)["Role"]["Arn"], ActionNames=[action],
                                          ResourceArns=[f"arn:aws:s3:::{bucket}/{key}"],
                                          ContextEntries=[{"ContextKeyName": "aws:AgentCoreRuntimeSourceSid", "ContextKeyValues": [as_session], "ContextKeyType": "string"}])
        return r["EvaluationResults"][0]["EvalDecision"]

    for label, role in roles.items():
        rows = {
            "write own session folder": sim(role, "s3:PutObject", f"outputs/{a}/x", a),
            "write another session's folder": sim(role, "s3:PutObject", f"outputs/{b}/x", a),
            "read another session's folder": sim(role, "s3:GetObject", f"outputs/{b}/x", a),
            "write outside outputs/": sim(role, "s3:PutObject", "other/x", a),
            "write the skills folder": sim(role, "s3:PutObject", "skills/x", a),
            "read the skills folder": sim(role, "s3:GetObject", "skills/x", a),
        }
        out[label] = rows
        print(label, rows)
        say(f"{label}: own folder writable", rows["write own session folder"] == "allowed")
        say(f"{label}: another session's folder denied", rows["write another session's folder"] != "allowed" and rows["read another session's folder"] != "allowed")
        say(f"{label}: nothing outside outputs/ writable", rows["write outside outputs/"] != "allowed" and rows["write the skills folder"] != "allowed")
    # What a Managed Agents session can see from inside the container.
    st = json.loads(agents.STATE.read_text())
    s = agents.new_session(st, "build")["id"]
    r = run_turn(s, "Run: ls /mnt; ls /mnt/outputs | head -3; grep -c . /proc/self/mountinfo; grep ' /mnt' /proc/self/mountinfo | wc -l. Reply with the raw output only.", approve=True)
    out["managed-agents in-container"] = " ".join(r["messages"])[:400]
    print("in-container:", redact.summary(out["managed-agents in-container"]))
    save("e5", out)


# ---- E6 ------------------------------------------------------------------------------------------------------------
def e6():
    print("\nE6: one Claude Code runtime, several profiles, selected by role")
    ensure_personas()
    quick = "Reply with the single word ok and do nothing else."
    table = {}

    def try_profile(persona, profile):
        code, body = invoke(CC, {"prompt": quick, **({"profile": profile} if profile else {})}, token(persona), new_session_id(), timeout=240)
        if isinstance(body, dict) and body.get("status") == "running":
            return "started " + body["profile"]
        return "refused: " + str(body.get("error", body))[:70] if isinstance(body, dict) else f"HTTP {code}"

    for persona, profile in (("analyst-a", "build"), ("analyst-a", "answer"), ("analyst-a", None), ("viewer-a", "answer"), ("viewer-a", "build"),
                             ("viewer-a", None), ("viewer-a", "admin"), ("norole-a", "answer"), ("norole-a", None)):
        key = f"{persona} asks {profile or 'default'}"
        table[key] = try_profile(persona, profile)
        print(f"  {key:28} -> {table[key]}")
    t = table
    say("analyst can use build and answer", t["analyst-a asks build"] == "started build" and t["analyst-a asks answer"] == "started answer")
    say("analyst's default is the first mapped profile", t["analyst-a asks default"] == "started build")
    say("viewer can use answer only", t["viewer-a asks answer"] == "started answer" and t["viewer-a asks build"].startswith("refused"))
    say("viewer's default is answer", t["viewer-a asks default"] == "started answer")
    say("an unknown profile name is refused", t["viewer-a asks admin"].startswith("refused"))
    say("a person in no group gets nothing", t["norole-a asks answer"].startswith("refused") and t["norole-a asks default"].startswith("refused"))
    save("e6", t)


# ---- E7 ------------------------------------------------------------------------------------------------------------
def cc_turn(tok, profile, text):
    sid = new_session_id()
    t0 = time.time()
    invoke(CC, {"prompt": text, "profile": profile}, tok, sid, timeout=240)
    ev = {}
    while time.time() - t0 < 420:
        time.sleep(4)
        _, ev = invoke(CC, {"action": "events"}, tok, sid)
        if isinstance(ev, dict) and ev.get("status") == "idle" and any(e["type"] == "session.status_idle" for e in ev.get("events", [])):
            break
    tools = [e["name"] for e in ev.get("events", []) if e["type"] == "agent.tool_use"]
    u = ev.get("usage", {})
    return {"seconds": round(time.time() - t0, 1), "tool_calls": len(tools), "builds": len(ev.get("builds", [])), "input_tokens": u.get("input", 0) + u.get("cacheRead", 0) + u.get("cacheWrite", 0),
            "output_tokens": u.get("output", 0), "cost_usd_reported": ev.get("costUsd"), "errors": sum(1 for e in ev.get("events", []) if e["type"] == "session.error")}


def cma_turn(profile, text):
    st = json.loads(agents.STATE.read_text())
    s = agents.new_session(st, profile)["id"]
    r = run_turn(s, text, approve=True)
    sess = cma_api.call("GET", f"/sessions/{s}")
    u = sess.get("usage") or {}
    s3 = boto3.client("s3", region_name=REGION)
    builds = s3.list_objects_v2(Bucket=OUT["sessionsBucket"], Prefix=f"outputs/{s}/builds/", Delimiter="/").get("CommonPrefixes", [])
    ok = sum(1 for p in builds if s3.list_objects_v2(Bucket=OUT["sessionsBucket"], Prefix=p["Prefix"] + "build.json").get("KeyCount"))
    return {"seconds": r["seconds"], "tool_calls": len(r["tools"]), "builds": ok, "usage": u, "errors": 0 if r["stop"] == "end_turn" else 1}


def e7():
    print("\nE7: the same requests on both harnesses (2 runs each)")
    ensure_personas()
    tok = token("analyst-a")
    out = {"claude-code": {"build": [], "answer": []}, "managed-agents": {"build": [], "answer": []}}
    for run in range(2):
        for kind, profile, text in (("build", "build", BUILD_REQ), ("answer", "answer", ANSWER_REQ)):
            out["claude-code"][kind].append(cc_turn(tok, profile, text))
            out["managed-agents"][kind].append(cma_turn(profile, text))
            print(f"run {run + 1} {kind}: cc={out['claude-code'][kind][-1]}  cma={out['managed-agents'][kind][-1]}")
    save("e7", out)


EXPERIMENTS = {"e4-cc": e4_cc, "e4-cma": e4_cma, "e4-clean": e4_clean, "e5": e5, "e6": e6, "e7": e7}

if __name__ == "__main__":
    for name in sys.argv[1:]:
        EXPERIMENTS[name]()
