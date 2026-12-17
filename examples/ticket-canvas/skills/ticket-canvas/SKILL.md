---
name: ticket-canvas
description: Build, check and publish one support-ticket screen from the model files. Use when a person asks for a screen, dashboard or view of tickets.
---

0. If your working directory has no `CLAUDE.md`, run `bash /opt/project/bin/init-workspace.sh` and work in `/mnt/workspace/project`.
1. Read `CLAUDE.md`, `schema.graphql` and the notes in `intent/`.
2. Name the decision the screen serves. If the request does not say, pick the most likely one and state it.
3. Write `src/<name>.html` that imports `../registry/rules.mjs`, loads `../fixtures.json`, shows the Simulation badge,
   and carries `<meta name="decision" content="...">`. Add `{"name": "<name>", "title": "..."}` to `src/pages.json`.
4. Run `node scripts/check.mjs`. Fix every message, then run it again until it passes.
5. Run `bash bin/publish.sh`. Reply with the build path and one sentence on the decision.
