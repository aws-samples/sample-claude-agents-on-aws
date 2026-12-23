# Deploy, test and clean up

This walks through the whole sample in one AWS account and Region, in the order it was tested. Every step can be run
on its own later. Use a development account: these steps create billable resources (see "Costs" at the end).

## 0. Prerequisites

- An AWS account and Region where Amazon Bedrock AgentCore and Claude models are available. For the Managed Agents harness,
  a Region where the Claude Managed Agents preview is available (the sample was tested in us-west-2).
- Model access to the Claude model in `agent.yaml` (`us.anthropic.claude-sonnet-5-5` by default).
- Credentials for a role that can create IAM roles, CloudFormation stacks, S3 buckets, CloudFront, Cognito, ECR, CodeBuild,
  Lambda, API Gateway, AWS WAF and AgentCore resources. The Managed Agents API accepts only IAM role credentials.
- AWS CLI v2, Python 3.11 or later, [uv](https://docs.astral.sh/uv/), Node.js 22, `zip` and `bash`. No local Docker:
  images are built in AWS CodeBuild.

```bash
git clone https://github.com/aws-samples/sample-claude-agents-on-aws && cd sample-claude-agents-on-aws
cp .env.example .env.local            # git-ignored; fill in your account and Region
export AWS_REGION=<AWS_REGION>
export AWS_PROFILE=<PROFILE>          # optional
aws sts get-caller-identity           # check the account before you create anything
```

Every script writes the IDs and URLs it creates to `.deploy/` (git-ignored). Nothing is written to tracked files.

## 1. Check the project on your laptop (no AWS)

```bash
cd examples/ticket-canvas
node scripts/check.mjs                         # the project's own check
OUTPUTS_DIR=/tmp/out bash bin/publish.sh        # check, build and write a static preview
cd ../..
uv run --with-requirements requirements-dev.txt pytest    # unit tests, offline
```

## 2. Tier 1: Claude Code on AgentCore Runtime

```bash
infra/deploy.sh
```

This runs, in order: `artifacts` (build bucket), `identity` (Cognito user pool with `org` and `role` claims),
`outputs` (sessions bucket, CloudFront), `image-claude-code` (ECR repository and CodeBuild project), `build-claude-code`
(builds and pushes the image, about 2 minutes) and `claude-code-runtime` (the AgentCore Runtime, about 4 minutes).
`infra/README.md` lists each stack, its parameters and outputs.

Test it:

```bash
cd tests/conformance
uv run --with-requirements ../../requirements-dev.txt python tier1_claude_code.py --turn
cd ../..
```

Expected: 9 of 9 checks pass. The script creates test users in the Cognito pool (passwords stay in `.deploy/personas.json`).
`--turn` runs one real model turn (a few cents). The first request to a new session can take about two minutes to start.

## 3. Tier 2: the gateway, the data tools and the policies

```bash
examples/ticket-data-mcp/deploy.sh                 # example MCP server; writes ticketMcpUrl
uv run --with-requirements requirements-dev.txt python gateway/gateway.py up   # gateway, targets, WAF, rate limits, Cedar policies; writes gatewayArn and gatewayUrl
infra/deploy.sh --only claude-code-runtime         # point the runtime's data tools at the gateway
```

`gateway/gateway.py up --dry-run` prints the planned API calls without making any. The gateway is created with the SDK because
CloudFormation does not yet offer a gateway with no protocol type, which a Runtime target needs.

Test it:

```bash
cd tests/conformance
uv run --with-requirements ../../requirements-dev.txt python tier2_gateway.py --skip-turns --skip-ratelimit   # no model calls, no load
uv run --with-requirements ../../requirements-dev.txt python tier2_gateway.py                                 # everything
cd ../..
```

Expected: 23 of 23 without turns and load, 32 of 32 in full. The full run starts two model turns and sends about 5 requests per
second for 45 seconds to check the per-user rate limit.

## 4. The Claude Managed Agents harness (preview)

Download the AWS tool runner bundle first (`docs/cma-bundle.md`). Then:

```bash
infra/deploy.sh --only cma-base image-cma build-cma cma-runtime
```

The account template creates its own ECR repository, so `cma-base` deploys it without an image first, the image is built
into that repository, and `cma-runtime` deploys it again with the image, which creates the runtime.

Create one agent per profile in `agent.yaml`, all on the same runtime, and run a request:

```bash
eval "$(python3 -c "import json;o=json.load(open('.deploy/outputs.json'));print(f\"export RUNTIME_ARN={o['cmaRuntimeArn']} SESSION_ROLE_ARN={o['cmaSessionRoleArn']} SESSIONS_BUCKET={o['sessionsBucket']} GATEWAY_ARN={o['gatewayArn']}\")")"
uv run --with-requirements requirements-dev.txt python harnesses/cma/agents.py setup --project examples/ticket-canvas
uv run --with-requirements requirements-dev.txt python harnesses/cma/agents.py ask --profile answer "How many P1 tickets are open?"
```

Test it with the gateway (Tier 2 must be deployed):

```bash
cd tests/conformance
uv run --with-requirements ../../requirements-dev.txt python tier2_cma.py
cd ../..
```

Expected: 6 of 6. A Managed Agents session acts as its IAM session role, so the data tools run in your backend with the
person's token (`harnesses/cma/backend.py`) and go through the gateway.

## 5. Experiments (optional)

`docs/experiments.md` describes E1 to E7. They create sessions, change agents and, for E4, rebuild images and update runtimes:

```bash
uv run --with-requirements requirements-dev.txt python tests/experiments/cma_e1_e3.py e1 e2 e3
uv run --with-requirements requirements-dev.txt python tests/experiments/e4_e7.py e5 e6 e7
uv run --with-requirements requirements-dev.txt python tests/experiments/e4_e7.py e4-cc e4-cma e4-clean   # about 20 minutes
```

Agent replies are not printed by default. Set `AGENTPUB_SHOW_REPLIES=1` to see them (synthetic data only).

## 6. Clean up

Delete in this order. Each step is safe to run again.

```bash
uv run --with-requirements requirements-dev.txt python gateway/gateway.py down     # gateway, targets, policies, policy engine, rate limits, web ACL, role
examples/ticket-data-mcp/deploy.sh --delete            # the data MCP server
infra/destroy.sh --yes                                 # runtimes, images, buckets (emptied first), Cognito pool, build bucket
```

Then, in the Amazon Bedrock console under Agent solutions, Claude Managed Agents: archive the agents this sample created (their
names start with `ticket-canvas-`). Claude Managed Agents does not delete agents; archived agents cannot start new sessions.
Delete their sessions if you do not want to keep the transcripts, which are stored until you delete them.

Check that nothing is left:

```bash
aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE \
  --query "StackSummaries[?starts_with(StackName, 'agentpub-')].StackName"
```

Finally remove the local state: `rm -rf .deploy`.

## 7. Publish your own project

The example is one project. To publish another folder:

```bash
export PYTHONPATH=src
uv run --with pyyaml==6.0.5 python -m agentpub inspect <your-project>        # fix every FAIL, decide each WARN
uv run --with pyyaml==6.0.5 python -m agentpub init <your-project> --write   # then edit agent.yaml: writable folders, profiles, roles
uv run --with pyyaml==6.0.5 python -m agentpub validate <your-project>
mkdir -p projects && cp -R <your-project> projects/<name>                    # the image build needs it inside this repository; projects/ is git-ignored
PREFIX=<prefix> PROJECT_DIR=projects/<name> infra/deploy.sh                  # a new prefix keeps it apart from the example's stacks
cd tests/conformance
PROJECT_DIR=projects/<name> uv run --with-requirements ../../requirements-dev.txt python tier1_claude_code.py
```

The image build runs the checks from your `agent.yaml` and stops if one fails. Each session gets a workspace where the
folders listed under `writable` are copies and everything else is a read-only link; a project can ship its own
`bin/init-workspace.sh` to do this differently. `.deploy/` holds the state of one deployment at a time, so the last
`infra/deploy.sh` run decides which deployment the tests and the gateway script talk to.

The inspector, the `agent.yaml` draft and the generated build files are covered by unit tests with a second small
project. Only the example project has been deployed and tested on AWS.

## Costs

There is no separate charge for Claude Managed Agents. You pay for Claude model tokens at Amazon Bedrock rates (one build turn
in the tests cost about $0.05 to $0.09), AgentCore Runtime time while sessions run (they stop after 15 minutes idle), and
the AgentCore Gateway. While idle, these keep costing until you delete them: the AWS WAF web ACL, ECR image storage, S3
objects, CloudWatch Logs and the CloudFront distribution. Cognito is on the Essentials tier for access-token customization.
