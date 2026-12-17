# Results: Tier 1 conformance and experiments E1 to E3

Run on 2026-12-17 in a development account, us-west-2, Claude Sonnet 5.5, from commit `206326c` plus the infra and experiment
changes in the commit that adds this file. Identifiers are omitted. These are single runs, not benchmarks.

## Tier 1, Claude Code on AgentCore Runtime (`tests/conformance/tier1_claude_code.py --turn`)

| Check | Result |
|---|---|
| Request with no token | HTTP 401 |
| Owner reads own session | HTTP 200 |
| Project files inside a session against the source | 16 of 16 the same SHA-256 |
| Another user's token on the session | HTTP 403 "Access denied." (session pinning) |
| Viewer asks for the `build` profile | Refused by the entrypoint: allowed profiles `["answer"]` |
| Viewer runs an `answer` turn | Tools used: glob, grep, read, toolsearch. No bash, write, edit or skill. No build published. No error |

Finding: the answer profile read the shared `fixtures.json`, which holds every organization's tickets, and counted across both.
File-based answers are not tenant-scoped. For tenant isolation the answer profile should read data through the org-scoped
MCP tools (Tier 2), not from shared files. The example's files suit a single-tenant team.

## Claude Managed Agents (preview), one AgentCore Runtime

| Experiment | Result |
|---|---|
| E1: one runtime, several agents | Pass. Three agents (build, answer, reviewer) with the same runtime ARN ran concurrently with the build agent twice. Two build sessions reported different boot IDs. No stack update and no image build during the run. Turns took 4 to 17 s |
| E2: prompt change | Pass on the second attempt. Updating the agent created a new version; the next session followed it, 9.3 s from update call to reply. The first attempt failed because the added instruction conflicted with the existing "start with the answer itself" line, so the model kept the older instruction. Prompt wording matters more than the mechanism |
| E2: tool-policy change | Pass. Setting `bash` to `always_ask` made the next session stop with `requires_action` before running it |
| E3: skill change in S3 | Pass. An edit to `SKILL.md` in the mounted S3 folder was quoted by the next session; no image build, 8.6 s |

Both E2 changes and E3 needed no CodeBuild run and no CloudFormation update, which supports the claim that prompts, tool
policies and skills change without redeploying the runtime. E4 (what does force an image build) is not run yet; per the
documentation a change to files baked into the image does.

## Notes from deploying

- The Managed Agents account template creates its own ECR repository, and the runtime must pull from it. The deploy order is
  therefore `cma-base` (roles and repository), `image-cma`, `build-cma`, `cma-runtime`.
- Files that a read-only agent needs are copied into its working directory as session resources from `skills/project-ref/`,
  the only shared prefix the tool runner role may read. A folder name must begin with a letter or digit.
- The first Claude Code request on a new session can take over two minutes to cold start.
