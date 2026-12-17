# Clean up

The commands are in `docs/deploy.md`, section 6. In short, delete in this order:

1. `uv run --with-requirements requirements-dev.txt python gateway/gateway.py down`: the gateway, its targets, policies, policy engine, rate limits, web ACL and role.
2. `examples/ticket-data-mcp/deploy.sh --delete`: the example data MCP server.
3. `infra/destroy.sh --yes`: the Managed Agents runtime stack, both image stacks (ECR images deleted first), the Claude Code
   runtime, the outputs stack (sessions, site and log buckets emptied first), the Cognito pool and the artifacts bucket.
4. In the Amazon Bedrock console, archive the Claude Managed Agents agents named `ticket-canvas-*` and delete their sessions.
   The service does not delete agents, and session transcripts are kept until you delete them.
5. `rm -rf .deploy` to remove the local state.

Fixed costs while idle, until deleted: the AWS WAF web ACL, ECR storage, S3 objects, CloudWatch Logs and the CloudFront distribution.
