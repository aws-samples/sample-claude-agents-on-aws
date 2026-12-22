# Publish a Claude Code project as a multi-user service on AWS

You built something useful with Claude Code: a system prompt, skills, scripts, an MCP server. It works on your laptop.
This sample shows how to let your team use it, and then your customers, on Amazon Bedrock AgentCore, without rewriting
the project.

What you get:

- **One file describes your project.** You add `agent.yaml`; the prompts, skills and scripts stay as they are. Inside a
  running session, every project file has the same SHA-256 as the source, and the sample includes the check that proves it.
- **Two ways to run it, from the same file.** Claude Code on AgentCore Runtime (the CLI you use locally) and Claude Managed
  Agents for Amazon Bedrock (preview). The repository calls these two *harnesses*.
- **Two levels of exposure.** Share with a team (signed-in users, one isolated session each), or publish to customers
  (adds a gateway with rate limits, role policies, content checks and per-organization data).
- **Tests and measurements.** A conformance suite you can run against your own deployment, and the results of ours in
  `docs/results/`.

> **This is sample code, for non-production usage. You should work with your security and legal teams to meet your
> organizational security, regulatory and compliance requirements before deployment.**

> **Status: early.** Everything here was deployed and tested once in a single development account. Small samples, one
> Region, and a preview service for one of the two harnesses. It is a sample, not a production template.
> `docs/hardening.md` lists what it does not protect against, including unauthenticated previews and a gateway that can
> be bypassed by calling the services directly.

## Which harness to pick

| | Claude Code on AgentCore Runtime | Claude Managed Agents (preview) |
|---|---|---|
| Agent loop | The Claude Code CLI, in a per-session microVM | Run by the service; tools run in a per-session container on your runtime |
| You maintain | A container image with a small entrypoint (provided) | Agent definitions (generated from `agent.yaml`) and a tool runner image |
| Change a prompt, tool permission or skill | Rebuild the image | Update the agent or edit a file in S3; about 9 seconds to the next session in our test |
| Change a file in the project | Rebuild the image (5 to 6 minutes in our test) | Rebuild the image (5 to 6 minutes in our test) |
| Who calls it | An application or agent with the user's OAuth token | A backend with IAM role credentials |
| Who the agent acts as | The signed-in person | An IAM role; to act as the person, run data tools in your backend (`harnesses/cma/backend.py`) |
| Status | Generally available | Preview |

On the same requests both produced the same kind of result with the same number of tool calls. See
`docs/results/e4-e7-and-cma-gateway.md` for the numbers and their limits.

## What your project needs

The folder runs unchanged when it publishes static output through a script, carries its own check, holds no secrets or
absolute paths, and reaches its MCP servers over HTTP. `docs/porting-checklist.md` has the full list, and a command
checks your folder against it and drafts the `agent.yaml`:

```bash
export PYTHONPATH=src
uv run --with pyyaml==6.0.5 python -m agentpub inspect <your-project>        # read-only; lists what blocks publishing
uv run --with pyyaml==6.0.5 python -m agentpub init <your-project> --write   # drafts agent.yaml; never overwrites
uv run --with pyyaml==6.0.5 python -m agentpub validate <your-project>
```

In Claude Code, the `publish-to-aws` skill runs these steps with you and then the deploy. Link it once with
`ln -s "$PWD/skills/publish-to-aws" ~/.claude/skills/publish-to-aws`. `docs/deploy.md` (section 7) has the manual steps.

`examples/ticket-canvas/` is a small project that meets it: a person asks for a support-ticket screen in plain language,
and the agent writes one page from the project's rules, checks it and publishes a preview. All data is synthetic.

## The two levels

- **Tier 1, share with a team:** AgentCore Runtime with a JWT authorizer, one isolated session per person, previews on
  Amazon S3 and Amazon CloudFront.
- **Tier 2, publish to customers:** adds AgentCore Gateway with AWS WAF, per-user and per-organization rate limits, Cedar
  policies by role with Amazon Bedrock Guardrails checks, and an example data server that scopes every call to the
  caller's organization.

`docs/architecture.md` explains how the pieces fit and how sessions are isolated.

## Deploy, test and clean up

`docs/deploy.md` is the step-by-step guide, with prerequisites, the expected result of each test, clean up and costs.
In short:

```bash
export AWS_REGION=<AWS_REGION>
infra/deploy.sh                                           # Tier 1, Claude Code harness
examples/ticket-data-mcp/deploy.sh                        # Tier 2: data server
uv run --with-requirements requirements-dev.txt python gateway/gateway.py up   # Tier 2: gateway and policies
infra/deploy.sh --only claude-code-runtime                # point the runtime at the gateway
infra/deploy.sh --only cma-base image-cma build-cma cma-runtime   # Managed Agents (download the AWS bundle first, docs/cma-bundle.md)

cd tests/conformance
uv run --with-requirements ../../requirements-dev.txt python tier1_claude_code.py --turn
uv run --with-requirements ../../requirements-dev.txt python tier2_gateway.py
uv run --with-requirements ../../requirements-dev.txt python tier2_cma.py
cd ../..

uv run --with-requirements requirements-dev.txt python gateway/gateway.py down   # clean up, in this order
examples/ticket-data-mcp/deploy.sh --delete
infra/destroy.sh --yes                                    # then archive the Managed Agents agents in the console
```

Without AWS, the project's own check and the unit tests run on your laptop:

```bash
(cd examples/ticket-canvas && node scripts/check.mjs)
uv run --with-requirements requirements-dev.txt pytest
```

These steps create billable resources (runtimes, a gateway, an AWS WAF web ACL, CloudFront, ECR, CloudWatch Logs, S3).
Use a development account and clean up when you are done.

## Layout

```
schema/agent.schema.json  the agent.yaml format
src/agentpub/             manifest loader, project inspector and CLI; builders for the Claude Code command line and Managed Agents definitions
harnesses/claude-code/    Dockerfile and entrypoint for AgentCore Runtime
harnesses/cma/            Managed Agents: tool runner Dockerfile, API client, agent setup CLI, backend for custom tools
examples/ticket-canvas/   the example project
examples/ticket-data-mcp/ example data server (MCP) scoped by organization, and its deploy script
infra/                    CloudFormation stacks, deploy and destroy scripts
gateway/                  gateway script and Cedar policies (Tier 2)
tests/                    unit tests (offline), conformance suite and experiments (against a deployment)
docs/                     deploy guide, architecture, porting checklist, hardening notes, experiments and results
skills/publish-to-aws/    a Claude Code skill that inspects your project, drafts agent.yaml and walks through the deploy
```

## Configuration

Copy `.env.example` to `.env.local` (git-ignored) and fill in your account and Region. Tracked files use placeholders such
as `<AWS_ACCOUNT_ID>` and `<AWS_REGION>` only. Run `scripts/scan-sensitive.sh` before every commit.

## Security

`docs/hardening.md` lists what the sample does, what scanners still report and why, and what to add before production.
To report a security issue, see [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications).

## Third-party software

The Claude Code harness image installs the Claude Code CLI (`@anthropic-ai/claude-code`, version pinned in
`harnesses/claude-code/Dockerfile`) when you build it. The CLI is Anthropic's software and is covered by Anthropic's own
terms, not by this repository's license. Claude models and Claude Managed Agents are used through Amazon Bedrock under the
terms that apply to your AWS account. Review those terms before you publish a service built on them.

## License

This sample is released under the MIT-0 License. See [LICENSE](LICENSE).
