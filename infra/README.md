# Infrastructure

CloudFormation stacks for the sample, deployed with `aws cloudformation deploy`. Every resource name derives from one
`Prefix` (default `agentpub`); region and account come from your CLI configuration and pseudo parameters, never from the files.

Deployed and tested once in a development account (see `docs/results/`). Validate offline with `uvx cfn-lint==1.63.0 infra/*.yaml`.
`AWS::BedrockAgentCore::Runtime` is a recent resource type; check cfn-lint output again after upgrading it.

## Stacks

Stack names are `<prefix>-<step>`.

| Step | Template | Creates |
|---|---|---|
| `artifacts` | `artifacts.yaml` | Build-context bucket (private, TLS only, contexts expire after 30 days) |
| `identity` | `identity.yaml` | Cognito user pool (Essentials tier), app client, groups `analyst`, `agent`, `viewer`, and a pre-token Lambda that copies the group to the access-token claim `role` and `custom:org` to `org`. No users or passwords |
| `outputs` | `outputs.yaml` | Sessions bucket (versioned, private, SSE, TLS only), site bucket, CloudFront with origin access control serving `/outputs/*`, and a function that sets `Content-Type` from the file extension |
| `image-claude-code`, `image-cma` | `image-build.yaml` (one stack per harness) | An ARM CodeBuild project that builds the harness Dockerfile, and for `claude-code` the ECR repository `<prefix>-claude-code` (the `cma` image goes to the repository the AWS account template creates). Parameters `Harness` (`claude-code` or `cma`) and `ProjectDir` (build argument `PROJECT_DIR`) |
| `claude-code-runtime` | `claude-code-runtime.yaml` | AgentCore Runtime (JWT authorizer, `Authorization` header allowlist, platform version V2, idle timeout 900 s) and its execution role, with S3 access limited to `outputs/${aws:AgentCoreRuntimeSourceSid}/*` |
| `cma-runtime` (steps `cma-base`, then `image-cma`, `build-cma`, `cma-runtime`) | `harnesses/cma/bundle/tool-runner/cma-account.yaml` | AWS's account template, downloaded by you. It creates its own ECR repository, so it is deployed first without an image, the `image-cma` stack then pushes into that repository, and the second deploy adds the runtime. See `docs/cma-bundle.md` |

The image repositories are separate stacks because a runtime needs an image when it is created.

## Deploy

```bash
export AWS_REGION=<AWS_REGION>        # required
export AWS_PROFILE=<PROFILE>          # optional
export PREFIX=agentpub                # optional
infra/deploy.sh                       # all Claude Code steps
```

Deploy order and steps: `artifacts`, `identity`, `outputs`, `image-claude-code`, `build-claude-code`, `claude-code-runtime`,
`cma-base`, `image-cma`, `build-cma`, `cma-runtime`. The four CMA steps run only when named with `--only`.

```bash
infra/deploy.sh --only identity outputs               # just these steps
infra/deploy.sh --skip identity                       # everything except identity
infra/deploy.sh --only claude-code-runtime --image-tag v2
infra/deploy.sh --only artifacts cma-base image-cma build-cma cma-runtime
infra/build-image.sh claude-code v3                   # build one image by hand
```

`build-*` steps zip a build context, upload it to the artifacts bucket and run CodeBuild. The image tag defaults to the short
git commit, or `--image-tag` / `IMAGE_TAG`. Other environment variables:

| Variable | Default | Used by |
|---|---|---|
| `AWS_REGION` | none, required | all scripts |
| `AWS_PROFILE` | AWS CLI default | all scripts |
| `PREFIX` | `agentpub` | all scripts |
| `PROJECT_DIR` | `examples/ticket-canvas` | image steps (Dockerfile build argument) |
| `MODEL_ID` | `us.anthropic.claude-sonnet-5-5` | `claude-code-runtime` |
| `AGENT_MCP_URL` | `gatewayUrl` plus `/tickets/mcp` when a gateway exists, else `ticketMcpUrl` | `claude-code-runtime` (env var `TICKET_MCP_URL` on the runtime) |

The scripts never print account IDs: CLI output is filtered, and full image URIs are written only to `.deploy/images.json`.

## Output file

`infra/deploy.sh` writes `.deploy/outputs.json` (the folder is git-ignored). Stacks that do not exist leave their keys as empty strings.

| Key | Source |
|---|---|
| `region`, `prefix` | `AWS_REGION`, `PREFIX` |
| `userPoolId`, `clientId`, `issuerDiscoveryUrl` | `identity` outputs |
| `sessionsBucket`, `siteUrl` | `outputs` outputs |
| `claudeCodeRuntimeArn` | `claude-code-runtime` output `RuntimeArn` |
| `cmaRuntimeArn`, `cmaSessionRoleArn` | `cma-runtime` outputs (names configurable, see `docs/cma-bundle.md`) |
| `gatewayArn`, `gatewayUrl`, `ticketMcpUrl` | Written by the gateway script and the ticket MCP example; `deploy.sh` keeps whatever is already in the file |

`.deploy/images.json` records the pushed image URI for each harness.

## Destroy

```bash
infra/destroy.sh --yes
```

Deletes the stacks in reverse order after emptying the buckets (all versions) and deleting ECR images, then removes
`.deploy/outputs.json`. Without `--yes` it does nothing. `--only` and `--skip` work as in `deploy.sh`. The gateway and the
ticket MCP stack are not touched; remove them first with their own instructions.

## Notes

- The user pool allows the password auth flow so tests can obtain tokens. Use an authorization-code flow for real users.
- The runtime role grants `bedrock:InvokeModel` on the model's inference profile in your account and on Anthropic foundation models
  (a cross-Region profile invokes the model in other Regions).
- `build-image.sh` and the build specification use `docker buildx` in CodeBuild; the `cma` build also depends on the bundle layout.
