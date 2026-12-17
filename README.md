# Claude agents on AWS: from a project folder to a service

You built a use case with Claude Code: a system prompt, skills, tool scripts, MCP servers, an output canvas. It works on
your laptop. This sample shows how to run that same folder, unchanged, for your team and then for customers, on Amazon
Bedrock AgentCore, with two harnesses side by side.

> **Status: early.** Tiers 1 and 2 have each been deployed and tested once in a development account (Claude Code harness through
> the gateway, 41 conformance checks passing; Managed Agents experiments E1 to E3 passing). Results are in `docs/results/`.
> The Managed Agents harness has not been run through the gateway yet, and experiments E4 to E7 are not run (`docs/experiments.md`).
> Not for production use.

## The idea

One `agent.yaml` describes the project. Two adapters turn it into a running service.

| | Claude Code on AgentCore Runtime | Claude Managed Agents (preview) |
|---|---|---|
| Agent loop | The Claude Code CLI, as on your laptop, in a per-session microVM | Run by the service; tools run in a per-session AgentCore container |
| You write | A small entrypoint (provided, manifest-driven) | An agent definition per profile (generated from the manifest) |
| Changing prompt or tool policy | New image, new sessions | Agent update, no image (to be measured, see experiments E1 to E3) |
| Caller | Application or agent with the user's token | Backend with IAM role credentials |
| End-user identity | Session pinned to the token's user | Session role; on-behalf-of is in private preview |
| Status | Generally available | Preview |

Two publish tiers, same project folder:

- **Tier 1, share with a team:** runtime with a JWT authorizer, one isolated session per person, previews on S3 and CloudFront.
- **Tier 2, customer-facing:** adds AgentCore Gateway with AWS WAF, per-user and per-organization rate limits, Cedar policies by
  role with Amazon Bedrock Guardrails checks, and organization-scoped data tools.

## Layout

```
agent.yaml schema         schema/agent.schema.json
src/agentpub/             manifest loader, Claude Code command builder, CMA agent builder
harnesses/claude-code/    Dockerfile and entrypoint for AgentCore Runtime
harnesses/cma/            tool runner Dockerfile, SigV4 client, agent setup and ask CLI
examples/ticket-canvas/   a neutral example project (support-ticket screens, synthetic data)
infra/  gateway/          infrastructure and gateway scripts (being ported, see each README)
tests/unit/               offline tests; tests/conformance/ runs against a deployment
skills/publish-to-aws/    draft Claude Code skill that prepares a project for publishing
docs/                     plan, architecture, experiments, porting checklist
```

## Try it locally

```bash
cd examples/ticket-canvas
node scripts/check.mjs                      # the project's own check
OUTPUTS_DIR=/tmp/out bash bin/publish.sh     # check, build and write a static preview
cd ../.. && uv run --with pytest --with pyyaml pytest   # unit tests
```

## Configuration

Copy `.env.example` to `.env.local` (git-ignored) and fill in your account and Region. Tracked files use placeholders such
as `<AWS_ACCOUNT_ID>` and `<AWS_REGION>` only. Run `scripts/scan-sensitive.sh` before every commit.

## Costs and clean up

Running this in your account creates billable resources (runtimes, gateway, AWS WAF, CloudFront, Secrets Manager, ECR,
CloudWatch Logs). `docs/cleanup.md` lists the order for deleting them. Use a development account.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications). This sample is released under the MIT-0 License.
