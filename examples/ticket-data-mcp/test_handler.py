"""Offline tests: no AWS. Run: uv run --with pytest pytest examples/ticket-data-mcp -q"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import handler  # noqa: E402


def event(method, params=None, org="org-a", token=True, body=None, role="analyst"):
    claims = {"sub": "user-1", **({"org": org} if org else {}), **({"role": role} if role else {})}
    ev = {"headers": {"authorization": "Bearer x"},
          "body": body if body is not None else json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})}
    if token:
        ev["requestContext"] = {"authorizer": {"jwt": {"claims": claims}}}
    return ev


def call(tool, args=None, **kw):
    r = handler.handler(event("tools/call", {"name": tool, "arguments": args or {}}, **kw), None)
    assert r["statusCode"] == 200
    res = json.loads(r["body"])["result"]
    return res["isError"], json.loads(res["content"][0]["text"])


def test_tools_list():
    r = json.loads(handler.handler(event("tools/list"), None)["body"])
    assert [t["name"] for t in r["result"]["tools"]] == ["list_tickets", "get_ticket", "update_ticket_status"]


def test_list_is_scoped_to_org():
    for org in ("org-a", "org-b"):
        err, out = call("list_tickets", org=org)
        assert not err and out["tickets"] and {t["org"] for t in out["tickets"]} == {org}


def test_org_argument_is_ignored():
    err, out = call("list_tickets", {"org": "org-b"}, org="org-a")
    assert {t["org"] for t in out["tickets"]} == {"org-a"}


def test_other_org_ticket_is_not_found():
    other = next(t for t in handler.TICKETS if t["org"] == "org-b")["id"]
    err, out = call("get_ticket", {"ticket_id": other}, org="org-a")
    assert err and "not found" in out["error"]
    err, _ = call("update_ticket_status", {"ticket_id": other, "status": "TRIAGED"}, org="org-a")
    assert err


def test_missing_token_or_org_claim():
    assert handler.handler(event("tools/list", token=False), None)["statusCode"] == 403
    assert handler.handler(event("tools/list", org=None), None)["statusCode"] == 403


def test_viewer_reads_but_cannot_change_a_ticket():
    t = next(t for t in handler.TICKETS if t["org"] == "org-a" and t["status"] == "NEW")
    err, out = call("list_tickets", role="viewer")
    assert not err and out["tickets"]
    err, out = call("update_ticket_status", {"ticket_id": t["id"], "status": "TRIAGED"}, role="viewer")
    assert err and "may not call" in out["error"]
    err, out = call("update_ticket_status", {"ticket_id": t["id"], "status": "TRIAGED"}, role="agent")
    assert not err and out["status"] == "TRIAGED"


def test_token_without_a_known_role_is_refused():
    assert handler.handler(event("tools/list", role=None), None)["statusCode"] == 403
    assert handler.handler(event("tools/list", role="owner"), None)["statusCode"] == 403


def test_valid_transition_and_bad_transition():
    t = next(t for t in handler.TICKETS if t["org"] == "org-a" and t["status"] == "NEW")
    err, out = call("update_ticket_status", {"ticket_id": t["id"], "status": "TRIAGED"})
    assert not err and out["status"] == "TRIAGED" and out["stored"] is False
    err, out = call("update_ticket_status", {"ticket_id": t["id"], "status": "CLOSED"})
    assert err and out["allowed"] == ["TRIAGED"]


def test_invalid_json_and_unknown_method():
    assert handler.handler(event("x", body="{"), None)["statusCode"] == 400
    assert "error" in json.loads(handler.handler(event("nope"), None)["body"])


def test_transitions_match_rules_mjs():
    src = (pathlib.Path(__file__).parents[1] / "ticket-canvas/registry/rules.mjs").read_text()
    for status, nxt in handler.TRANSITIONS.items():
        line = next(l for l in src.splitlines() if l.strip().startswith(f"{status}:"))
        assert all(f'"{n}"' in line for n in nxt) and line.count('"') == 2 * len(nxt)
