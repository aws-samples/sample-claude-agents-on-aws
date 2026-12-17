---
name: publish-to-aws
description: Prepare a Claude Code project folder to run as a multi-user service on AWS, and deploy it with the sample-claude-agents-on-aws stacks. Use when the user wants to share a project they built with Claude Code with their team, or publish it to customers.
---

# Publish a Claude Code project to AWS

You help the user take a working project folder to a deployed service. You inspect and prepare; the user decides anything
that changes their project or creates AWS resources.

## Rules

- **Ask before you change the project.** Show each proposed change first. Never rewrite prompts, skills or rule files on your own.
- **Ask before you create AWS resources.** They cost money. Show the account, Region and what will be created, and wait for a yes.
- **Never print or copy a secret.** The inspector reports a file and a line only. Do not open the line to show its value.
- **Never write account IDs, ARNs or tokens into tracked files.** They belong in `.env.local` and `.deploy/`, which are git-ignored.
- If a step fails, show the error and stop. Do not work around a failed check.

## Setup (once)

This skill lives in a clone of the sample repository and uses its tooling. `CLI` below means:

```bash
uv run --quiet --with pyyaml==6.0.5 python <this skill's folder>/scripts/agentpub_cli.py
```

Run `CLI where` to get the repository root (`REPO`). If it fails, tell the user to clone the sample and link this folder
into `~/.claude/skills/`, then stop.

## 1. Inspect

Run `CLI inspect <project>`. It is read-only. Report the result in plain words:

- **FAIL** items block publishing. For each one, name the file and say what has to change.
- **WARN** items need a decision from the user.

Typical fixes, each proposed to the user before you make it:

| Finding | What to propose |
|---|---|
| `static-output` | A `bin/publish.sh` that runs the project's check, then writes the result as static files under `$OUTPUTS_DIR` |
| `system-prompt` | A short `prompts/system.md`: who the agent is, what it may change, what it must refuse |
| `absolute-paths` | The same path relative to the project folder |
| `secrets` | Remove the value; read it from the caller's token or the environment. Tell the user to rotate anything real |
| `mcp` (stdio server) | Host it as an HTTP MCP server that takes the organization from the token. `REPO/examples/ticket-data-mcp` is a pattern |
| `check` | A script that fails when the agent's output breaks the project's rules |
| `writable` | Ask which top-level folders the agent should be able to change. Usually one, such as `src` |

Run the inspection again after the fixes, until nothing fails.

## 2. Describe the project

1. Run `CLI init <project>` and show the proposed `agent.yaml`. Explain each part in one line.
2. Settle with the user: the `writable` folders, whether they want a read-only `answer` profile (it needs
   `prompts/answer.md`), and, for customers, which role may use which profile.
3. Run `CLI init <project> --write`, then apply the agreed edits to `agent.yaml`.
4. Run `CLI validate <project>` until it passes.
5. Run the project's own check command from the project folder and show the result.

## 3. Choose where and how

Ask two questions, with these plain descriptions:

- **Who will use it?** *My team* (signed-in users, one isolated session each), or *customers* (adds a gateway with rate
  limits, role policies, content checks and per-organization data). Start with the team level; the customer level builds on it.
- **How should it run?** *Claude Code on AgentCore Runtime* (the same CLI as on the laptop; callers carry a user token;
  generally available), or *Claude Managed Agents* (preview; prompt and permission changes need no rebuild; callers are a
  backend with an IAM role). `REPO/README.md` has the comparison table.

## 4. Deploy

1. Copy the project into the repository, which the image build requires: `REPO/projects/<name>/` (git-ignored).
2. Run `aws sts get-caller-identity` and show the account and role. Ask for the Region. Confirm it is a development account.
3. Pick a short lowercase prefix for this deployment (for example the project name, at most 15 letters and digits).
4. Say what will be created (`REPO/infra/README.md` lists the stacks) and that it costs money while it exists. Wait for a yes.
5. From `REPO`, for the team level with Claude Code:

   ```bash
   AWS_REGION=<region> PREFIX=<prefix> PROJECT_DIR=projects/<name> infra/deploy.sh
   ```

   The image build runs the project's checks; a failing check stops the deploy. For the customer level and for Managed
   Agents, follow sections 3 and 4 of `REPO/docs/deploy.md` with the same three variables.

## 5. Verify

From `REPO/tests/conformance`, with the same variables:

```bash
AWS_REGION=<region> PROJECT_DIR=projects/<name> uv run --with-requirements ../../requirements-dev.txt python tier1_claude_code.py
```

It checks that a request without a token is refused, that the files inside a session have the same SHA-256 as the
project, that another user cannot reach a session, and, when roles are mapped, that a role cannot use a profile outside its
mapping. Report each line. Then tell the user how to call the service (`REPO/docs/architecture.md`) and how to remove
everything (`REPO/docs/deploy.md`, section 6).

## Limits to tell the user

- The generated workspace setup links the project read-only and copies only the `writable` folders. A project that needs more
  can ship its own `bin/init-workspace.sh`.
- On Managed Agents the agent must be told, in its prompt or skill, to run `/opt/agent/build/init-workspace.sh` (or the
  project's own script) before it works. A profile without `Bash` reads only the files listed under `files` in its profile.
- The conformance prompts for model turns are written for the example project. For another project, check a real request by hand.
