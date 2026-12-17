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

```bash
uv run --with-requirements requirements-dev.txt pytest examples/ticket-data-mcp -q
uvx cfn-lint==1.63.0 examples/ticket-data-mcp/template.yaml
```

## Deploy (creates billable resources; use a development account)

The template uses the SAM transform. Package and deploy with the SAM CLI or `aws cloudformation package` /
`deploy --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND`, passing `IssuerUrl` and `ClientId` from your identity
provider. Put the `McpUrl` output in `.deploy/outputs.json` as `ticketMcpUrl`.
