# Gateway (Tier 2)

`gateway.py up|down|status` creates, with the SDK, an AgentCore Gateway in front of the Claude Code runtime and the
ticket data MCP server (`examples/ticket-data-mcp`):

- a gateway with a JWT authorizer and no protocol type (CloudFormation accepts only MCP today, and a Runtime target needs none);
- target `canvas`: the Claude Code runtime, the caller's token passed through; target `tickets`: the data MCP server as an HTTP passthrough (OpenAPI schema as JSON);
- AWS WAF: AWS managed known-bad-inputs rules and a rate-based rule per IP;
- rate limits keyed on the token's `sub` and `org` claims;
- a Cedar policy engine in ENFORCE mode with the policies in `policies/*.cedar.tmpl` (`<gateway-arn>` is filled in).

```bash
uv run --with-requirements requirements-dev.txt python gateway/gateway.py up --dry-run   # prints the planned calls, values masked, no AWS calls
uv run --with-requirements requirements-dev.txt python gateway/gateway.py up
uv run --with-requirements requirements-dev.txt python gateway/gateway.py down            # deletes what .deploy/gateway.json records, in reverse order
```

`up` writes `gatewayArn` and `gatewayUrl` back into `.deploy/outputs.json`; `down` clears them. Configuration is `.deploy/outputs.json` (written by `infra/deploy.sh`), with `GATEWAY_<KEY>` environment overrides
(for example `GATEWAY_REGION`) and `GATEWAY_OUTPUTS_FILE` to point elsewhere. Created IDs go to `.deploy/gateway.json`.
Both files are git-ignored. `up` creates billable resources; use a development account.

## Policies by role

| Policy | Role | Allows |
|---|---|---|
| `canvas_analyst` | analyst | canvas; prompt-attack and sensitive-information (SSN, bank account) guardrails |
| `canvas_agent` | agent | canvas; prompt-attack guardrail |
| `canvas_viewer` | viewer | canvas only when the request field `profile` is `answer`; prompt-attack guardrail |
| `tickets_read` | viewer | tickets tools except `update_ticket_status` |
| `tickets_write` | analyst, agent | all tickets tools |

The viewer check reads the request payload through the OpenAPI schema `gateway.py` registers, which declares `profile`.
A viewer's request without `profile` is denied. The Claude Code entrypoint enforces the same role-to-profile mapping.
Comment lines in the templates are removed before the statements are sent.

## Known limitations

Restricting the runtime to gateway traffic with `allowedWorkloadConfiguration` refused calls that pass the user's token
through, so the runtime also accepts a direct call with a valid token.

Deployed and tested once in a development account (`docs/results/tier2-gateway.md`). The AgentCore Gateway, Policy and
rate-limit APIs are recent, so check `gateway.py` against the current API reference before you rely on it. The policy
evaluation permissions match the AgentCore Policy IAM documentation, and the rate-limit call matches the boto3 service model.
