# Results: Managed Agents through the gateway, and experiments E4 to E7

Run on 2026-12-17 in a development account, us-west-2, Claude Sonnet 5.5. Identifiers are omitted. Small samples (two runs per
cell for E7), so read them as indications, not benchmarks.

## Managed Agents through the gateway (`tests/conformance/tier2_cma.py`): 6 of 6 recorded

A Managed Agents session acts as its IAM session role, so it has no end-user token. The pattern that works is **custom tools run
by your backend** (`harnesses/cma/backend.py`): the backend holds the person's access token, calls the data service through the
gateway with it, and returns the result to the session.

| Check | Result |
|---|---|
| Analyst's agent lists tickets | The backend's call through the gateway returned HTTP 200; the reply named only org-a tickets |
| Other organization's ticket | "not found" |
| Viewer asks to change a ticket | The gateway's Cedar policy refused the backend's call (403) and the agent reported the refusal |
| Analyst asks the same change | Allowed (200) |
| Agent names the JWT gateway as an MCP server (the service calls it as the session role) | Fails: `mcp_authentication_failed_error`, "MCP server 'gateway' initialize failed". A gateway used this way needs an authorizer that accepts the session role's signed calls; not tested here |

The gateway's guardrails and per-user rate limits sit on the requests the backend makes, so they apply to the agent as to the person.
The entry point for a Managed Agents deployment is your backend, not the gateway's canvas target.

## E4: what forces an image build

| Change | Claude Code on Runtime | Managed Agents |
|---|---|---|
| System prompt, model, tool policy | Image build and runtime update (profiles are in the baked-in manifest) | Agent update, seconds, no build (E2) |
| Skill | Image build and runtime update | Edit in S3, next session (E3) |
| A project file or dependency | Image build and runtime update | Image build and runtime update |

Measured for adding one project file: Claude Code, image build 91 s plus runtime stack update 257 s, 348 s in total; Managed Agents,
image build 62 s plus runtime stack update 232 s, 293 s in total. A new session saw the file in both. A session started before
the update kept the old image in both (the Managed Agents session was still on its old container when asked again).
A cleanup rebuild afterwards took 106 s + 257 s and 62 s + 262 s. The runtime stack update dominates the time.

So "one runtime serves many agents without redeploying" holds for prompts, tool policies and skills, which is where most day-to-day
change happens. It does not hold for code and data baked into the image, on either harness.

## E5: isolation on a shared runtime

IAM policy simulation of each runtime's execution role, with `aws:AgentCoreRuntimeSourceSid` set to one session's ID:

| Action | Claude Code role | Managed Agents tool runner role |
|---|---|---|
| Write the session's own folder | allowed | allowed |
| Write or read another session's folder | denied | denied |
| Write outside `outputs/` | denied | denied |
| Write the skills folder | denied | denied |
| Read the skills folder | denied | allowed |

Inside a Managed Agents container the session saw only `/mnt/outputs`, `/mnt/skills` and its workspace. All agents on one runtime
share the role, so they have the same S3 capabilities; what differs between agents is the tool list (an agent without `bash` has
no way to use the role). This is a policy simulation plus one in-container listing, not an attempt to break out.

## E6: one Claude Code runtime, several profiles, chosen by role

All nine requests behaved as mapped: the analyst started `build` and `answer` (default `build`); the viewer started `answer`
(default) and was refused `build` and an invented `admin` profile; a person in no group was refused everything.

## E7: same requests on both harnesses (analyst, two runs each)

| Request | Harness | Seconds | Tool calls | Builds | Output tokens | Input from cache or new |
|---|---|---|---|---|---|---|
| Build an SLA screen | Claude Code | 37.7, 37.7 | 6, 6 | 1, 1 | 2,458; 2,651 | about 83,500 total |
| Build an SLA screen | Managed Agents | 67.2, 50.4 | 6, 6 | 1, 1 | 5,478; 4,545 | 14 new, 31,600 to 33,900 cache read, 9,500 to 11,300 cache write |
| List open P1 tickets | Claude Code | 10.9, 10.4 | 3, 3 | 0, 0 | 381; 457 | about 57,300 total |
| List open P1 tickets | Managed Agents | 8.6, 8.7 | 3, 3 | 0, 0 | 663; 584 | 6 new, 1,700 to 10,800 cache read, 0 to 9,100 cache write |

Claude Code reported $0.054 and $0.046 for the build runs and $0.021 and $0.010 for the answers. Managed Agents reports a `list_cost`
amount per session (9, 7, 3, 1) without a unit I could confirm, so it is not compared here. Both harnesses published a build
that passed the project's check every time. Why the Managed Agents build runs produced about twice the output tokens was not investigated.
