# Gateway (Tier 2)

**Not yet ported.** A script (`gateway.py up|down`) will create, with the SDK:

- a gateway with a JWT authorizer and no protocol type (CloudFormation accepts only MCP today, and a Runtime target needs no protocol type);
- a `canvas` Runtime target and an HTTP passthrough target for the data MCP server (give the schema as JSON OpenAPI);
- AWS WAF (managed known-bad-inputs rules and a rate-based rule per IP);
- rate limits keyed on the token's `sub` and `org`;
- a Cedar policy engine in enforce mode, with a role check and a Guardrails check on prompts.

Known limitation: restricting the runtime to gateway traffic with `allowedWorkloadConfiguration` refused calls that pass the
user's token through, so the runtime also accepts a direct call with a valid token.
