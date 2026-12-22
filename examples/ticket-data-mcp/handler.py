"""Example data MCP server: support tickets, scoped to the caller's organization.

Runs as an AWS Lambda behind an API Gateway HTTP API whose JWT authorizer has already validated the caller's
access token (issuer and client). The organization comes ONLY from that validated token's `org` claim; nothing in
the request body or arguments can choose or change it. Speaks MCP JSON-RPC over HTTP (stateless, JSON responses).

The role comes from the token's `role` claim as well. The gateway's Cedar policies already keep a viewer away from
update_ticket_status; this server checks the same rule itself, because the gateway passes the user's own token through
and this API accepts any valid token from the user pool, so a caller can reach it without going through the gateway.
(Closing that path needs a credential only the gateway holds; see docs/hardening.md.)

Data is a bundled synthetic copy of examples/ticket-canvas/fixtures.json (data/tickets.json). Allowed status moves are
a JSON export of `NEXT` in examples/ticket-canvas/registry/rules.mjs (data/transitions.json). That file is a
deliberate duplication: keep it in sync with rules.mjs. update_ticket_status does not persist anything; it returns
the ticket as it would look after the change.
"""
import json
import pathlib

_DATA = pathlib.Path(__file__).with_name("data")
TICKETS = json.loads((_DATA / "tickets.json").read_text())["tickets"]
TRANSITIONS = json.loads((_DATA / "transitions.json").read_text())

READ_ROLES = {"analyst", "agent", "viewer"}
WRITE_ROLES = {"analyst", "agent"}  # keep in sync with gateway/policies/tickets_write.cedar.tmpl
WRITE_TOOLS = {"update_ticket_status"}

TOOLS = [
    {"name": "list_tickets", "description": "List the caller's organization's tickets, optionally filtered by status.",
     "inputSchema": {"type": "object", "properties": {"status": {"type": "string", "enum": list(TRANSITIONS)}}}},
    {"name": "get_ticket", "description": "Get one ticket by id. Only tickets of the caller's organization are returned.",
     "inputSchema": {"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}},
    {"name": "update_ticket_status",
     "description": "Move one of the caller's organization's tickets to the next status (mock: the change is not stored).",
     "inputSchema": {"type": "object", "properties": {"ticket_id": {"type": "string"}, "status": {"type": "string"},
                                                       "reason": {"type": "string"}},
                     "required": ["ticket_id", "status"]}},
]


def _resp(status, body):
    return {"statusCode": status, "headers": {"content-type": "application/json"}, "body": json.dumps(body)}


def _rpc_error(rid, code, message):
    return _resp(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


def _text(obj, is_error=False):
    return {"content": [{"type": "text", "text": json.dumps(obj)}], "isError": is_error}


def _claims(event):
    auth = ((event.get("requestContext") or {}).get("authorizer") or {})
    return (auth.get("jwt") or {}).get("claims") or {}


def _find(org, ticket_id):
    """Same result for another organization's ticket and for a missing one: no existence leak."""
    return next((t for t in TICKETS if t["org"] == org and t["id"] == ticket_id), None)


def _not_found(ticket_id):
    return _text({"error": f"ticket {ticket_id} not found"}, is_error=True)


def _list_tickets(org, args):
    mine = [t for t in TICKETS if t["org"] == org]
    if args.get("status"):
        mine = [t for t in mine if t["status"] == args["status"]]
    return _text({"tickets": mine})


def _get_ticket(org, args):
    hit = _find(org, args.get("ticket_id"))
    return _text(hit) if hit else _not_found(args.get("ticket_id"))


def _update_ticket_status(org, args):
    hit = _find(org, args.get("ticket_id"))
    if not hit:
        return _not_found(args.get("ticket_id"))
    new = args.get("status")
    allowed = TRANSITIONS.get(hit["status"], [])
    if new not in allowed:
        return _text({"error": f"cannot move {hit['status']} to {new}", "allowed": allowed}, is_error=True)
    return _text({**hit, "status": new, "previousStatus": hit["status"], "stored": False})


CALLS = {"list_tickets": _list_tickets, "get_ticket": _get_ticket, "update_ticket_status": _update_ticket_status}


def _call_tool(org, params):
    fn = CALLS.get(params.get("name"))
    if not fn:
        return None
    return fn(org, params.get("arguments") or {})


def handler(event, _ctx):
    claims = _claims(event)
    org, role = claims.get("org"), claims.get("role")
    print(json.dumps({"audit": True, "sub": claims.get("sub"), "org": org, "role": role}))
    if not org:
        return _resp(403, {"error": "token has no org claim"})
    if role not in READ_ROLES:
        return _resp(403, {"error": "token has no known role claim"})
    try:
        req = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _resp(400, {"error": "invalid JSON"})
    rid, method, params = req.get("id"), req.get("method"), req.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                  "serverInfo": {"name": "ticket-data", "version": "0.1"}}
    elif method == "notifications/initialized":
        return {"statusCode": 202, "body": ""}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        if params.get("name") in WRITE_TOOLS and role not in WRITE_ROLES:
            print(json.dumps({"audit": True, "op": params["name"], "org": org, "role": role, "denied": "role"}))
            return _resp(200, {"jsonrpc": "2.0", "id": rid, "result": _text({"error": f"role {role} may not call {params['name']}"}, True)})
        result = _call_tool(org, params)
        if result is None:
            return _rpc_error(rid, -32602, f"unknown tool {params.get('name')}")
        print(json.dumps({"audit": True, "op": params["name"], "org": org, "error": result["isError"]}))
    else:
        return _rpc_error(rid, -32601, f"unknown method {method}")
    return _resp(200, {"jsonrpc": "2.0", "id": rid, "result": result})
