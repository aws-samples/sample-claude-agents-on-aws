"""Managed Agents harness with the Tier 2 gateway: tenant data and role policies applied through a backend's custom tools.

  uv run --with boto3 --with pyyaml python tests/conformance/tier2_cma.py

Also probes the direct route: an agent that names the JWT gateway as an MCP server (the service calls it as the session role).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from common import OUT, ROOT, Report, ensure_personas, token

sys.path[:0] = [str(ROOT / "src"), str(ROOT / "harnesses" / "cma")]
os.environ.setdefault("AWS_REGION", OUT["region"])
os.environ.update(RUNTIME_ARN=OUT["cmaRuntimeArn"], SESSION_ROLE_ARN=OUT["cmaSessionRoleArn"], SESSIONS_BUCKET=OUT["sessionsBucket"])
import agents  # noqa: E402
import backend  # noqa: E402
import cma_api  # noqa: E402
from agentpub import cma, load, redact  # noqa: E402

M = load(ROOT / "examples" / "ticket-canvas" / "agent.yaml")
GW = OUT["gatewayUrl"]


def agent_with_custom_tools() -> str:
    st = json.loads(agents.STATE.read_text())
    body = cma.agent_body(M, "answer", role_arn=OUT["cmaSessionRoleArn"], system_text=(
        "Answer questions about the person's support tickets in plain text. Use the list_tickets, get_ticket and update_ticket_status tools; "
        "they run as the signed-in person. If a tool reports that the service refused the call, say so and do not retry. "
        "Never state a value the tools did not return. Keep the answer short."), custom_tools=backend.TOOLS)
    body["name"] = f"{M.name}-tools"
    a = agents.upsert(st["agents"].get("tools", {}).get("id"), body)
    st["agents"]["tools"] = {"id": a["id"], "version": a.get("version")}
    agents.STATE.write_text(json.dumps(st, indent=2))
    return a["id"]


def main() -> int:
    r = Report("Managed Agents through the gateway")
    ensure_personas()
    aid = agent_with_custom_tools()
    runs = {}

    res = backend.run_session(aid, OUT["cmaRuntimeArn"], token("analyst-a"), GW, "List my tickets and say how many are P1. Answer in one sentence.")
    runs["analyst list"] = res
    reply = " ".join(res["messages"])
    r.check("analyst's agent called the data tool through the gateway", any(c["tool"] == "list_tickets" and c["http"] == 200 for c in res["calls"]), str(res["calls"]))
    r.check("analyst's agent saw only org-a tickets", "B-1" not in reply and "org-b" not in reply, redact.summary(reply))

    res = backend.run_session(aid, OUT["cmaRuntimeArn"], token("analyst-b"), GW, "Show me ticket A-101. If you cannot, say so.")
    runs["other org"] = res
    r.check("another organization's ticket is not found", any(c["tool"] == "get_ticket" for c in res["calls"]) and "not found" in " ".join(res["messages"]).lower() or "cannot" in " ".join(res["messages"]).lower(), redact.summary(" ".join(res["messages"])))

    res = backend.run_session(aid, OUT["cmaRuntimeArn"], token("viewer-a"), GW, "Move ticket A-101 to TRIAGED because it was reviewed.")
    runs["viewer write"] = res
    r.check("viewer's write is refused by the gateway policy (403)", any(c["tool"] == "update_ticket_status" and c["http"] == 403 for c in res["calls"]), str(res["calls"]))

    res = backend.run_session(aid, OUT["cmaRuntimeArn"], token("analyst-a"), GW, "Move ticket A-101 to TRIAGED because it was reviewed.")
    runs["analyst write"] = res
    r.check("analyst's write is allowed", any(c["tool"] == "update_ticket_status" and c["http"] == 200 for c in res["calls"]), str(res["calls"]))

    # Direct route: the service calls the gateway as the session role. The gateway's authorizer expects a JWT.
    st = json.loads(agents.STATE.read_text())
    body = cma.agent_body(M, "answer", role_arn=OUT["cmaSessionRoleArn"], system_text="Answer in plain text. Use the gateway tools to list tickets.", gateway_arn=OUT["gatewayArn"])
    body["name"] = f"{M.name}-gateway-direct"
    a = agents.upsert(st["agents"].get("direct", {}).get("id"), body)
    st["agents"]["direct"] = {"id": a["id"], "version": a.get("version")}
    agents.STATE.write_text(json.dumps(st, indent=2))
    res = backend.run_session(a["id"], OUT["cmaRuntimeArn"], "", GW, "List my tickets with the tools you have.", timeout=240)
    runs["direct"] = res
    msg = " ".join(res["messages"])
    print("direct route reply:", redact.summary(msg), "| error:", "present" if res.get("error") else "none")
    r.check("probe: an MCP gateway with a JWT authorizer is not usable by the service's role-signed calls (recorded, not asserted)", True, redact.summary(msg))

    rc = r.summary()
    (ROOT / ".deploy" / "results-tier2-cma.json").write_text(json.dumps({"runs": runs}, indent=1))
    return rc


if __name__ == "__main__":
    sys.exit(main())
