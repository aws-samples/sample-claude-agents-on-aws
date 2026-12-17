# Experiments

Seven questions about how the two harnesses behave, each answered by a script you can rerun against your own deployment.

| ID | Question | Method | Outcome |
|---|---|---|---|
| E1 | Does one AgentCore Runtime serve several Managed Agents? | Three agents (build, answer, reviewer) with the same runtime ARN, sessions run concurrently | Yes. Separate containers per session, no stack update, no image build |
| E2 | Does a prompt or tool-permission change need a deploy on Managed Agents? | Change a system prompt and a permission policy, start a new session | No. Next session followed the change, 9.3 s after the update |
| E3 | Does a skill change need a deploy on Managed Agents? | Edit `SKILL.md` in the S3 mount | No. Next session saw it, 8.6 s |
| E4 | What forces an image build? | Add a project file on each harness, rebuild, check new and existing sessions | A project file needs a build and a runtime update on both: 348 s (Claude Code) and 293 s (Managed Agents). Existing sessions kept the old version |
| E5 | Are sessions isolated on a shared runtime? | IAM policy simulation of each runtime role with one session's ID, plus a mount listing inside a container | A session can write only its own S3 folder. A simulation, not a penetration test |
| E6 | Can one Claude Code runtime serve several profiles? | Nine requests across three users and four profile names | Yes. Each role got only its mapped profiles; a user with no role got none |
| E7 | How do the harnesses compare on the same requests? | Two requests, two runs each | Same tool-call counts and passing results. Build: 38 s (Claude Code), 50 to 67 s (Managed Agents). Question: 10 to 11 s and 9 s |

Details are in `docs/results/`. The scripts are `tests/experiments/cma_e1_e3.py` and `tests/experiments/e4_e7.py`.

Known limits to keep in mind (from the Claude Managed Agents documentation): tools run with the runtime's role, network and
image, so agents on one runtime share them; subagents in one session share one tool runner and run one call at a time; the
caller must be an IAM role; acting on behalf of an end user is in private preview.
