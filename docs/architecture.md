# Architecture

```
Person or their agent --(OAuth token)--> [Tier 2: AgentCore Gateway: JWT, WAF, rate limits, Cedar + Guardrails]
                                              |
                      +-----------------------+------------------------+
                      v                                                v
        Claude Code harness                                Claude Managed Agents harness
   AgentCore Runtime (one microVM per session)        Managed service runs the agent loop; tools run in a
   entrypoint -> `claude -p` (manifest profile)       per-session container on AgentCore Runtime
                      |                                                |
                      +--------------- Amazon Bedrock (Claude) --------+
                      |
          session outputs -> S3 prefix per session -> CloudFront previews
          data tools (org scoped) -> MCP server behind the gateway, called with the person's token
```

## What stays the same

The project folder: prompts, skills, tool scripts, checks, model files. `agent.yaml` is the only file added to describe it.
Inside a session the files are byte-identical to the source; `{"action": "bundle"}` returns their SHA-256 values to prove it.

## Per-session isolation

- Runtime sessions are separate microVMs. Platform version V2 binds a session to the user that created it.
- Each session writes only to `outputs/<session id>/`; the execution role names `${aws:AgentCoreRuntimeSourceSid}` in its S3 policy.
- The project folder is owned by root and the tools run as an unprivileged user, so a session cannot edit the model files.

## Profiles and roles

A profile is a named agent configuration (system prompt, tool allow and deny lists, MCP servers). `access.role_profiles`
maps the token's role claim to the profiles a caller may use. The Claude Code entrypoint enforces this per request; for
Managed Agents your backend applies the same mapping before it creates a session.

## Where to go next

`docs/deploy.md` deploys and tests each part. `infra/README.md` lists the stacks, `gateway/README.md` the gateway and its
policies, and `docs/hardening.md` what to add before production.
