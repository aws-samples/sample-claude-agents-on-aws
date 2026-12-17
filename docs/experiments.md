# Experiments

These questions decide how the two harnesses compare. Each has a pass signal. Results go in `docs/results/` with account IDs
and ARNs masked. Status: E1 to E7 each run once (see `docs/results/`). E4 shows that code and data in the image still need a rebuild on both harnesses; E6 shows one Claude Code runtime can serve several profiles by role.

| ID | Question | Method | Pass signal |
|---|---|---|---|
| E1 | Does one AgentCore Runtime serve several Managed Agents? | Create three agents (build, answer, reviewer) with the same runtime ARN; run sessions concurrently | Three agents, one runtime, no stack update; each session in its own container and S3 prefix |
| E2 | Does a prompt or tool-policy change need a deploy? | Change a system prompt and a permission policy; start a new session | Effect in the next session; zero image builds; time to effect recorded |
| E3 | Does a skill change need a deploy? | Edit `SKILL.md` in the S3 mount | Same as E2 |
| E4 | What forces an image build? | Change a project file, a script and an npm dependency in each harness | Table of change type against required action, per harness |
| E5 | Is isolation real between agents on a shared runtime? | From one agent's shell, try to read another session's S3 prefix and write outside its own | Denied by `AgentCoreRuntimeSourceSid` scoping; record any gap |
| E6 | Can Claude Code on Runtime serve several profiles from one runtime? | The entrypoint selects a profile from the manifest, limited by the token's role claim | One runtime serves N profiles; a role cannot select a profile outside its mapping |
| E7 | How do the harnesses compare on the same requests? | Same request set on both; latency, tool calls, tokens, cost, check pass | One table per run |

Known limits to keep in mind (from the Claude Managed Agents documentation): tools run with the runtime's role, network and
image, so agents on one runtime share them; subagents in one session share one tool runner and run one call at a time; the
caller must be an IAM role; acting on behalf of an end user is in private preview.
