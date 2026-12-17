# Infrastructure

**Not yet ported.** Planned CloudFormation stacks, all parameterized by `AWS_REGION` and a name prefix:

| Stack | Purpose |
|---|---|
| `artifacts` | Source and build artifact bucket |
| `identity` | Cognito user pool with `org` and `role` claims in the access token (stands in for your identity provider) |
| `image-build` | CodeBuild project and ECR repository, builds the ARM image without local Docker |
| `claude-code-runtime` | AgentCore Runtime with JWT authorizer, `Authorization` header allowlist, platform version V2, per-session S3 scoping |
| `cma-runtime` | Tool runner runtime and session role for Managed Agents (from the AWS account template) |
| `outputs` | Sessions bucket, CloudFront distribution and a function that sets content types |
| `data-mcp` | Example organization-scoped MCP server (Lambda and API Gateway) |

Create the image repository outside the runtime stack: the runtime needs an image when it is created.
