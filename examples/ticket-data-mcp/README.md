# Ticket data MCP server (example)

A small MCP server over HTTP (JSON-RPC: `initialize`, `tools/list`, `tools/call`) that the Tier 2 gateway fronts as the
`tickets` target. Synthetic data only.

| Tool | What it does |
|---|---|
| `list_tickets` | The caller's organization's tickets, optional `status` filter |
| `get_ticket` | One ticket; another organization's ticket answers "not found", the same as a missing one |
| `update_ticket_status` | Moves a ticket along the allowed transitions; nothing is stored (mock) |

## Organization scoping

The API's JWT authorizer validates the access token; the handler reads the `org` claim from the validated claims and
scopes every call to it. No tool takes an organization argument, and a token without `org` gets 403.

## Data and rules

`data/tickets.json` is a copy of `examples/ticket-canvas/fixtures.json`. `data/transitions.json` is a JSON export of
`NEXT` in `examples/ticket-canvas/registry/rules.mjs`. Both are deliberate duplicates; a unit test checks the
transitions against `rules.mjs`, so update the copies when those files change.

## Test and lint (offline)

Every tool is pinned to the version these files were tested with (`requirements-dev.txt` at the repository root holds
`pytest==9.2.0`, `pyyaml==6.0.5`, `boto3==1.45.2` and `cfn-lint==1.63.0`):

```bash
uv run --with-requirements requirements-dev.txt pytest examples/ticket-data-mcp -q
uvx cfn-lint==1.63.0 examples/ticket-data-mcp/template.yaml
```

## Deploy (creates billable resources; use a development account)

```bash
examples/ticket-data-mcp/deploy.sh            # needs the artifacts and identity stacks; writes ticketMcpUrl to .deploy/outputs.json
examples/ticket-data-mcp/deploy.sh --delete   # remove it
```

The template uses the SAM transform, so the script packages it and deploys with `CAPABILITY_AUTO_EXPAND`. See `docs/deploy.md`
for the full order.
