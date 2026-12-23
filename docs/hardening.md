# Hardening notes and known scanner findings

This sample favors a small, readable deployment for a development account. Code scanners (ASH, Holmes with the CSR rubric)
were run on it; HIGH and MEDIUM code findings were fixed or are listed here with the reason they remain.

## Fixed

- Outbound HTTP goes through `agentpub.net.urlopen_https`, which refuses any scheme but https.
- The prompt reaches the Claude Code CLI on standard input, never as a command-line argument.
- The MCP configuration file lives in the session workspace, not `/tmp`, and holds no token.
- The sample page builds rows with `textContent`; the project check rejects `innerHTML`, `outerHTML`,
  `insertAdjacentHTML` and `document.write`.
- Experiment scripts dispatch through explicit tables, not `globals()`.
- The artifacts, sessions and site buckets are versioned and write access logs to a log bucket; CloudFront writes standard logs.
- ECR repositories use KMS encryption.
- Every bucket policy denies requests that do not use TLS (`aws:SecureTransport` set to the boolean `false`, as the
  cfn-guard rule expects).
- Container images apply Debian security updates at build time, ship no npm, corepack or pip in the runtime layer, and the
  Claude Code image installs Node from the official tarball without git. Trivy reports no finding with a fix available.
- Tool versions and base images are pinned (`requirements-dev.txt`, `harnesses/claude-code/requirements.txt`, image digests).
- Test and CLI scripts print reply metadata, not agent replies (`agentpub.redact`).
- The signed-in person's access token never enters the environment or the files that Claude Code and its commands can
  reach. The harness keeps it in its own memory and adds it to MCP requests through a local proxy (`src/agentpub/mcp_proxy.py`).
- The example `build` profile may run two commands, `node scripts/check.mjs` and `bash bin/publish.sh`, not any shell
  command. Claude Code enforces the patterns (the `Bash(...)` entries in `agent.yaml`).
- The ticket data server checks the caller's `role` claim itself, as well as its `org` claim, so a viewer cannot call the
  write tool even by calling the server directly.
- ECR tags are immutable. The data server's HTTP API writes an access log (token subject, path and status; no bodies or
  tokens). Lambda log groups keep 30 days. The Cognito pool requires 14-character passwords.

## Limits to know before you use this for customers

These are design limits of the sample, not scanner findings. Each says what is protected, what is not and what to add.

### 1. A prompt injection can use what the agent is allowed to use

Claude Code reads text that other people wrote (ticket text, files) and acts on it. An instruction hidden in that text can
steer the agent. What the sample does about it:

- The token is not in the agent's environment, and the `build` profile cannot run arbitrary commands, so an injected
  instruction cannot read the token or call `curl` or `node -e fetch(...)` from a shell.
- The agent can still make the MCP calls its profile allows, as the signed-in person, and read and write the files its
  profile allows. Every data call is scoped to the token's organization.
- `check.mjs` and `publish.sh` are project files. If the agent can write the folder that holds them, it can change what the
  two allowed commands do. Keep scripts in read-only folders. In the example, the session workspace
  (`bin/init-workspace.sh`) makes only `src/` writable and links everything else, scripts included, read-only. For your own
  project, the `writable` list in `agent.yaml` names the folders the agent may change.
- The `answer` profile gets ticket data from the `ticket_data` tools, not from `fixtures.json`: on Managed Agents the file
  is no longer copied into its working directory, and the prompt tells it to use the tools. On Claude Code the profile runs
  in the project folder, so it can still read `fixtures.json` by path. That file is synthetic and shared by design (the
  example pages load it). In your own project, keep per-organization data out of the project folder and serve it only
  through a scoped data tool.
- The runtime's own AWS credentials (its execution role) are reachable from commands the agent runs. They are limited to
  the Bedrock, ECR, S3 and log permissions in `infra/claude-code-runtime.yaml`.
- The runtime has public network access in this sample. For customers, run it in VPC mode without general internet egress
  and allow only the endpoints it needs (Bedrock, S3, ECR, CloudWatch Logs and your gateway). That limits what an injected
  instruction can send out. This sample does not deploy VPC mode.
- On Managed Agents the tool container holds no user token, but its Bash tool cannot be limited to commands, so the
  `build` agent there can run any command in the container, with the container's IAM role.

### 2. Previews are not authenticated

CloudFront serves `/outputs/*` without viewer authentication. Anyone who has a preview link can open it, and the link
contains the session ID. So:

- Use previews only for content that is fine to share by link. Never put real customer data in a published page. The
  example uses synthetic data; a page that needs live data should fetch it through the gateway with the viewer's token.
- Create session IDs with a cryptographically random generator, at least 128 bits (the conformance suite uses two
  `uuid.uuid4().hex` values). AgentCore only requires 33 characters, so a caller could pick a guessable ID.
- Session IDs appear in CloudFront and S3 access logs, which are kept for 30 days. Treat those logs as sensitive.
- For customer-facing previews with real data, put viewer authentication in front of CloudFront: signed URLs or cookies,
  or a Lambda@Edge function that checks the token. This sample does not do that.

### 3. Tier 2 controls can be bypassed by calling the services directly

The gateway adds WAF, rate limits, guardrail checks and Cedar role policies, and it passes the user's own token through.

- The Claude Code runtime also accepts a direct call that carries a valid user token. Restricting it to the gateway with
  `allowedWorkloadConfiguration` refused calls that pass the user's token through, so that restriction is not set.
- The ticket data API accepts any valid token from the user pool, through the gateway or not. The gateway forwards the
  same token, so the API cannot tell the two paths apart by audience or app client. The role and organization checks in
  `handler.py` apply on both paths. WAF, rate limits and guardrails apply only through the gateway.
- To close the direct path, the target needs a credential that only the gateway holds, for example an outbound
  authorization the gateway adds instead of passthrough (see the AgentCore Gateway outbound authorization documentation,
  including JWT-SVID, which is in preview), with the person's identity carried in a signed header. The sample does not do this.
- Until then, treat the guardrail and rate-limit controls as protection for callers who use the gateway, not as a boundary.

## Remaining, by design or false positive

| Finding | Where | Reason |
|---|---|---|
| Secret keyword | `infra/identity.yaml` | `GenerateSecret: false` and a token validity unit; no secret is present |
| Subprocess use (B603, semgrep) | `harnesses/claude-code/app.py`, `tests/experiments/e4_e7.py` | Argument lists, no shell; the prompt goes to the CLI on standard input; the profile is checked against the token's role before the CLI starts. The experiment script runs the repository's own deploy script |
| Unfixed base-image packages (Trivy) | both container images | Debian 12 packages with no fixed version released yet; security updates that exist are applied at build time |
| S3 access logging on the log buckets (`CKV_AWS_18`, `S3_BUCKET_LOGGING_ENABLED`) | `LogBucket` in `infra/artifacts.yaml` and `infra/outputs.yaml` | A log bucket does not log to itself; every data bucket now logs to it |
| Subprocess use, tainted arguments (semgrep) | `harnesses/claude-code/app.py` | The prompt is passed on standard input, not as an argument; the remaining arguments come from the manifest and the validated profile |
| CloudFront minimum TLS version (`CKV_AWS_174`) | `infra/outputs.yaml` | The default `*.cloudfront.net` certificate cannot set it. Use your own domain and an ACM certificate with `TLSv1.2_2021` |

### Findings from the infrastructure scan (ASH with cdk-nag and Checkov)

| Finding | Where | Disposition |
|---|---|---|
| Mutable ECR image tags (`CKV_AWS_51`) | `infra/image-build.yaml` | Fixed: tags are immutable. `infra/deploy.sh` gives a tree with uncommitted changes its own tag, and `infra/build-image.sh` reuses a tag that already exists |
| HTTP API without access logging (`CKV_AWS_95`) | `examples/ticket-data-mcp/template.yaml` | Fixed: access log to a 30-day log group |
| Cognito password policy (`AwsSolutions-COG1`) | `infra/identity.yaml` | Fixed: 14 characters with all four character classes |
| Cognito Plus plan (`AwsSolutions-COG8`) | `infra/identity.yaml` | The pool stands in for your identity provider and uses the Essentials plan. Replace the pool, or use the Plus plan (separately priced) for threat protection |
| AWS managed policy on a role (`AwsSolutions-IAM4`) | `PreTokenRole` in `infra/identity.yaml` | `AWSLambdaBasicExecutionRole` only writes logs for the function that adds claims. Replace it with a policy scoped to the log group if your rules forbid managed policies |
| Lambda runtime is not the newest (`AwsSolutions-L1`) | `infra/identity.yaml` (Python 3.12), `examples/ticket-data-mcp/template.yaml` (Python 3.13) | Both are supported Lambda runtimes. The rule checks for the newest one; move to it when you adopt either function |
| CodeBuild without a customer managed KMS key (`AwsSolutions-CB4`) | `infra/image-build.yaml` | The project builds a public sample image and stores no secrets. Logs and artifacts use AWS managed encryption. Use a customer managed key for private source |
| Log groups without a customer managed KMS key (`CKV_AWS_158`, cfn-nag `W84`) | `infra/identity.yaml`, `examples/ticket-data-mcp/template.yaml` | The log groups were added to set a 30-day retention and use CloudWatch Logs' default encryption. The functions log request metadata, not request bodies or tokens. Add a customer managed key if your rules require it |
| Dockerfile without HEALTHCHECK (`CKV_DOCKER_2`, Trivy `DS-0026`) | `harnesses/*/Dockerfile` | AgentCore Runtime checks container health through the service's own `/ping` endpoint, so a Docker HEALTHCHECK adds nothing there |
| Wildcard IAM resources (`AwsSolutions-IAM5`) | `infra/image-build.yaml` | `ecr:GetAuthorizationToken` only supports `*`. The log permission is limited by prefix to this project's CodeBuild log groups |
| Lambda not in a VPC, no dead-letter queue, no reserved concurrency (`CKV_AWS_115`, `116`, `117`) | `infra/identity.yaml`, `examples/ticket-data-mcp/template.yaml` | Small request handlers with no private resources. Add all three for production. A VPC needs endpoints or a NAT gateway for log delivery |
| CloudFront without AWS WAF (`CKV_AWS_68`) | `infra/outputs.yaml` | The distribution serves static preview pages only. Add a web ACL for customers (see "Previews are not authenticated") |
| Dynamic URL in `urllib` (semgrep) | `src/agentpub/net.py` | The function accepts only https URLs and raises for any other scheme |
| Secret keyword, high-entropy string (detect-secrets) | `infra/identity.yaml`, `harnesses/*/Dockerfile` | `GenerateSecret: false` and public image digests. No secret is present |

## Before production

Add a custom domain and certificate, AWS WAF on CloudFront, viewer authentication for previews, VPC mode for the runtime,
multi-factor authentication or your own identity provider, Lambda dead-letter queues and reserved concurrency, a customer
managed KMS key for build artifacts, and alarms on the gateway's denied and throttled requests.
