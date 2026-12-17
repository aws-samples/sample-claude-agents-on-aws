"""Tier 1 conformance for the Claude Code harness: identity, fidelity, profile-by-role (E6 mechanism), answer turn.

  uv run --with boto3 python tests/conformance/tier1_claude_code.py [--turn]

--turn also runs one real answer-profile turn (a model call, a few cents).
"""
from __future__ import annotations

import os
import sys
import time

from common import OUT, ROOT, Report, ensure_personas, invoke, local_hashes, new_session_id, token
from agentpub import load, redact  # noqa: E402  (common puts src/ on the path)

PROJECT = ROOT / os.environ.get("PROJECT_DIR", "examples/ticket-canvas")
MANIFEST = load(PROJECT / "agent.yaml")
ARN = OUT["claudeCodeRuntimeArn"]


def main(run_turn: bool) -> int:
    r = Report("Tier 1, Claude Code harness")
    ensure_personas()
    ta, tv, tb = token("analyst-a"), token("viewer-a"), token("agent-b")

    code, _ = invoke(ARN, {"action": "events"}, None, new_session_id())
    r.check("no token is refused", code in (401, 403), f"HTTP {code}")

    sid = new_session_id()
    code, body = invoke(ARN, {"action": "bundle"}, ta, sid, timeout=180)
    r.check("owner can read the session", code == 200 and isinstance(body, dict) and "bundle" in body, f"HTTP {code}")
    if code == 200 and isinstance(body, dict) and "bundle" in body:
        remote = {k.removeprefix("/opt/project/"): v for k, v in body["bundle"].items() if k.startswith("/opt/project/")}
        local = local_hashes(PROJECT)
        diff = [k for k in local if remote.get(k) != local[k]]
        r.check("project files match the source", not diff and len(remote) >= len(local) - 1,
                f"{len(local) - len(diff)} of {len(local)} same SHA-256" + (f"; different: {diff[:3]}" if diff else ""))
    else:
        r.check("project files match the source", False, str(body)[:120])

    code, body = invoke(ARN, {"action": "events"}, tb, sid)
    r.check("another user's token on the session is refused", code == 403 or (isinstance(body, dict) and "belongs to another" in str(body)),
            f"HTTP {code} {str(body)[:80]}")

    if "build" in MANIFEST.allowed_profiles("viewer"):
        print("skip  role check: agent.yaml does not restrict the build profile for the viewer role")
        return r.summary()
    code, body = invoke(ARN, {"prompt": "hi", "profile": "build"}, tv, new_session_id())
    r.check("viewer cannot start the build profile", isinstance(body, dict) and "not available" in str(body.get("error", "")),
            f"HTTP {code} {str(body)[:100]}")

    if run_turn:
        sid2 = new_session_id()
        code, body = invoke(ARN, {"prompt": "How many P1 tickets are open for this team? Answer in one sentence.", "profile": "answer"}, tv, sid2)
        r.check("viewer starts an answer turn", code == 200 and isinstance(body, dict) and body.get("status") == "running", f"HTTP {code} {str(body)[:100]}")
        ev = {}
        for _ in range(40):
            time.sleep(5)
            _, ev = invoke(ARN, {"action": "events"}, tv, sid2)
            if isinstance(ev, dict) and ev.get("status") == "idle" and any(e["type"] == "session.status_idle" for e in ev.get("events", [])):
                break
        tools = {e["name"] for e in ev.get("events", []) if e["type"] == "agent.tool_use"} if isinstance(ev, dict) else set()
        r.check("answer turn used no write or run tool", not ({"bash", "write", "edit", "skill"} & tools), f"tools used: {sorted(tools)}")
        r.check("answer turn published no build", isinstance(ev, dict) and not ev.get("builds"))
        r.check("answer turn finished without error", isinstance(ev, dict) and not any(e["type"] == "session.error" for e in ev.get("events", [])),
                str([e.get("detail") for e in ev.get("events", []) if e["type"] == "session.error"])[:150] if isinstance(ev, dict) else "")
        if isinstance(ev, dict):
            msgs = [e["text"] for e in ev.get("events", []) if e["type"] == "agent.message"]
            print("agent said:", redact.summary(msgs[-1] if msgs else ""))
    return r.summary()


if __name__ == "__main__":
    sys.exit(main("--turn" in sys.argv))
