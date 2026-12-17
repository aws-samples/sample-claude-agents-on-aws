# Claude agents on AWS: from a project folder to a service

You built a use case with Claude Code: a system prompt, skills, tool scripts, MCP servers, an output canvas. It works on
your laptop. This sample shows how to run that same folder, unchanged, for your team and then for customers, on Amazon
Bedrock AgentCore, with two harnesses side by side.

> **Status: early.** Both tiers and both harnesses have been deployed and tested once in a development account, and experiments
> E1 to E7 have each run once. Results are in `docs/results/`. Small samples, single account, preview service. Not for production use.

## The idea

One `agent.yaml` describes the project. Two adapters turn it into a running service.

| | Claude Code on AgentCore Runtime | Claude Managed Agents (preview) |
|---|---|---|
| Agent loop | The Claude Code CLI, as on your laptop, in a per-session microVM | Run by the service; tools run in a per-session AgentCore container |
| You write | A small entrypoint (provided, manifest-driven) | An agent definition per profile (generated from the manifest) |
| Changing prompt, tool policy or skill | New image and runtime update (about 6 minutes, E4) | Agent update or S3 edit, next session (about 9 seconds, E2 and E3) |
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
infra/  gateway/          CloudFormation stacks, deploy and destroy scripts; gateway script and Cedar policies
examples/ticket-data-mcp/ organization-scoped example MCP server and its deploy script
tests/unit/               offline tests; tests/conformance/ runs against a deployment
skills/publish-to-aws/    draft Claude Code skill that prepares a project for publishing
docs/                     deploy guide, architecture, experiments and results, hardening, porting checklist
```

## Deploy, test and clean up

`docs/deploy.md` is the step-by-step guide: prerequisites, the local check, Tier 1, Tier 2, the Managed Agents harness, the
conformance tests with their expected results, the experiments, clean up and costs. In short:

```bash
export AWS_REGION=<AWS_REGION>
infra/deploy.sh                                           # Tier 1, Claude Code harness
examples/ticket-data-mcp/deploy.sh                        # Tier 2: data MCP server
uv run --with boto3 python gateway/gateway.py up          # Tier 2: gateway and policies
infra/deploy.sh --only claude-code-runtime                # point the runtime at the gateway
infra/deploy.sh --only cma-base image-cma build-cma cma-runtime   # Managed Agents (download the bundle first, docs/cma-bundle.md)

cd tests/conformance
uv run --with-requirements ../../requirements-dev.txt python tier1_claude_code.py --turn
uv run --with-requirements ../../requirements-dev.txt python tier2_gateway.py
uv run --with-requirements ../../requirements-dev.txt python tier2_cma.py
cd ../..

uv run --with boto3 python gateway/gateway.py down        # clean up, in this order
examples/ticket-data-mcp/deploy.sh --delete
infra/destroy.sh --yes                                    # then archive the Managed Agents agents in the console
```

Without AWS, the project's own check and the unit tests run on your laptop:

```bash
(cd examples/ticket-canvas && node scripts/check.mjs)
uv run --with-requirements requirements-dev.txt pytest
```

## Configuration

Copy `.env.example` to `.env.local` (git-ignored) and fill in your account and Region. Tracked files use placeholders such
as `<AWS_ACCOUNT_ID>` and `<AWS_REGION>` only. Run `scripts/scan-sensitive.sh` before every commit.

## Costs and clean up

Running this in your account creates billable resources (runtimes, gateway, AWS WAF, CloudFront, ECR, CloudWatch Logs, S3).
Use a development account, and clean up with the steps in `docs/deploy.md` when you are done.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications). This sample is released under the MIT-0 License.
