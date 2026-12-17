---
name: publish-to-aws
description: Prepare a Claude Code project folder to run as a shared or customer-facing service on AWS. Use when the user wants to share a project they built with Claude Code with a team or publish it to customers.
---

This is an outline, not a working skill yet. The steps it will follow:

1. Inspect the folder: prompts, skills, scripts, MCP configuration, output scripts.
2. Apply `docs/porting-checklist.md`; report each unchecked item with the file that causes it.
3. Propose an `agent.yaml` (profiles, tool lists, MCP servers, role mapping) and validate it with `agentpub.load`.
4. Ask which tier (team or customers) and which harness (Claude Code on Runtime, Managed Agents, or both).
5. Deploy with the stacks in `infra/` into the account and Region from `.env.local`, then run `tests/conformance`.

Never write account IDs, ARNs or tokens into tracked files; use `.env.local`.
