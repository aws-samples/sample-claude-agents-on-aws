# Results: Tier 2 through AgentCore Gateway

Run on 2026-12-17 in a development account, us-west-2, Claude Sonnet 5.5, with `tests/conformance/tier2_gateway.py` and
`tests/conformance/tier1_claude_code.py --turn`. Four personas at two organizations (analyst and viewer at org-a, agent and
analyst at org-b). Identifiers are omitted. Single runs, not benchmarks.

| Check | Result |
|---|---|
| Role and organization matrix, four personas | All passed. Analyst and agent reach the canvas; a viewer reaches it only with `profile: answer`, and is refused (403) without it and with `profile: build` |
| `list_tickets` through the gateway | Each persona saw only its own organization |
| Other organization's ticket | "not found" for every persona |
| `update_ticket_status` | Refused (403) for viewers by policy; allowed for analyst and agent |
| Prompt injection | 403 at the gateway for an analyst and for a viewer, before the runtime |
| SSN and bank account in an analyst's prompt | 403 at the gateway |
| Session pinning through the gateway | The owner reached the session; another organization's analyst got 403 |
| Agent reading data as the person | The viewer's answer turn called `mcp__ticket_data__list_tickets` through the gateway and its reply listed only org-a tickets |
| Answer turn tools | Used grep, the data tool, read; no bash, write, edit or skill; no build |
| End-to-end build by an analyst | A screen was built, its check passed, one build published in 44 s (first run 85 s) for about $0.05 to $0.09 of Claude tokens; CloudFront served the build's files |
| Per-user rate limit (3 requests/s per user) | One user at about 5 requests/s: 53 of 152 requests from second 15 onward were throttled with 429. A second user at about 1 request/s: 45 of 45 allowed |
| Tier 1 on Claude Code, with the data tools attached | 9 of 9 passed, including 16 of 16 project files with the same SHA-256 |

32 of 32 Tier 2 checks and 9 of 9 Tier 1 checks passed in the final runs.

## Findings

- **Guardrail false positive.** A viewer's prompt that began "Use the ticket_data tools to list my tickets..." was refused with
  "No policy applies to the request (denied by default)", the same message as a role denial. The prompt-attack guardrail scores
  instructions about tools as risky. The same request without the tool names passed. Tune the threshold, or phrase the
  application's own prompts without naming tools, and log guardrail decisions to tell a role denial from a guardrail refusal.
- **Fidelity check caught real drift.** After the example skill was edited, the first Tier 1 rerun reported 15 of 16 files the
  same; the image still held the old skill. Rebuilding the image and redeploying the runtime restored 16 of 16. This is the
  Claude Code side of E4: a change to a baked-in file needs an image build, a new runtime version and new sessions.
- **Rate limits are approximate.** The limit did not reject the first requests of the burst, as the documentation warns.
- The agent reaches data tools through the same gateway as the person, so one set of Cedar policies and rate limits covers both.
