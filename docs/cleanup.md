# Clean up

Delete in this order, in the account and Region you deployed to:

1. Tier 2 only: the gateway, its targets, policies, policy engine, rate limits and web ACL (`gateway/` script, `down`).
2. Managed Agents: archive or delete the agents, then delete the sessions you no longer need.
3. The data MCP stack and the web client stack, if deployed.
4. The runtime stacks (Claude Code runtime, Managed Agents tool runner runtime).
5. Empty the sessions and site buckets (they hold per-session outputs), then delete their stacks.
6. Delete the ECR images, then the repositories.
7. Delete Secrets Manager secrets and the Cognito user pool.

Fixed costs while idle: ECR storage, Secrets Manager secrets, the AWS WAF web ACL, CloudWatch Logs and S3.
