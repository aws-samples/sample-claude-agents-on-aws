# Claude Managed Agents tool runner bundle

The Claude Managed Agents (CMA) harness runs its tools in a per-session container on AgentCore Runtime. The tool runner
binary and the CloudFormation account template that creates the runtime and session role come from AWS's
tool runner bundle. This repository does not redistribute the bundle. You download it and place it in a git-ignored folder.

## Download

1. Get `claude-managed-agents-tool-runner.zip` from the prerequisites of
   [Set up permissions and prerequisites for Claude Managed Agents](https://docs.aws.amazon.com/bedrock/latest/userguide/claude-managed-agents-bedrock-account-setup.html)
   in the Amazon Bedrock User Guide.
2. Unzip it so that the files sit under `harnesses/cma/bundle/tool-runner/`:

```
harnesses/cma/bundle/tool-runner/
  cma-account.yaml                    # account template, deployed by infra/deploy.sh
  bin/cma-tool-runner-linux-arm64     # tool runner binary
  image/stage-mountpoint.py           # stages mount-s3 for the image
  LICENSE, NOTICE, THIRD-PARTY-NOTICES
```

The zip unpacks into a folder named `tool-runner/`; move its contents up one level if you end up with `tool-runner/tool-runner/`.

`harnesses/cma/bundle/` is in `.gitignore`. File names follow the bundle used when this sample was written; if your bundle
differs, adjust `infra/build-image.sh` (the `cp` and `stage-mountpoint.py` lines) and the three `COPY --from=bundle` lines in
`harnesses/cma/Dockerfile`.

## Build the image

```bash
export AWS_REGION=<AWS_REGION>
infra/deploy.sh --only artifacts cma-base image-cma build-cma
```

`cma-base` deploys AWS's account template without an image, which creates the roles and the ECR repository. `image-cma`
creates a CodeBuild project that pushes to that repository, and `build-cma` stages a build context from the bundle and your
project folder and builds the image. The image URI goes to `.deploy/images.json`.

## Deploy the account template (two phases)

The template creates its own ECR repository and the runtime must pull from it. `cma-base` deploys the template with no image
(roles and repository only). `image-cma` then points CodeBuild at that repository, `build-cma` pushes the image, and
`cma-runtime` deploys the template again with the image URI, which creates the runtime.

`infra/deploy.sh --only cma-runtime` deploys `harnesses/cma/bundle/tool-runner/cma-account.yaml` as stack `<prefix>-cma-runtime`
with `CAPABILITY_IAM` and `CAPABILITY_NAMED_IAM`. It passes these parameters:

| Parameter | Value |
|---|---|
| `S3Bucket` | Sessions bucket from the `outputs` stack (`sessionsBucket` in `.deploy/outputs.json`) |
| `ImageUri` | Empty for `cma-base`; the CMA image URI from `.deploy/images.json` for `cma-runtime` |
| `GatewayArn` | `gatewayArn` from `.deploy/outputs.json`; empty when you have no gateway (Tier 1) |

Check the parameter names and the output names against your copy of `cma-account.yaml` before you deploy; this sample does not
copy or restate the template. If your template needs other parameters, edit the `cma-runtime` block in `infra/deploy.sh`.

`deploy.sh` copies two stack outputs into `.deploy/outputs.json`: the runtime ARN (`cmaRuntimeArn`, output name `RuntimeArn`)
and the session role ARN (`cmaSessionRoleArn`, output name `SessionRoleArn`). If your template names them differently, set
`CMA_RUNTIME_ARN_KEY` and `CMA_SESSION_ROLE_ARN_KEY` before running the script. Unmatched names leave the keys empty.

Run the `cma-runtime` step after the sessions bucket exists (`outputs` stack) and, if you use Tier 2, after the gateway
script has written `gatewayArn`.
