# Conformance suite

Runs against a deployment and prints one results table. Needs `.deploy/outputs.json` (from `infra/deploy.sh` and `gateway/gateway.py up`)
and creates five test users in the Cognito pool (two organizations, three roles, and one user with no role) (passwords stay in the git-ignored `.deploy/personas.json`).

```bash
export AWS_REGION=<AWS_REGION>
cd tests/conformance
uv run --with-requirements ../../requirements-dev.txt python tier1_claude_code.py --turn     # Tier 1: identity, file fidelity, profile by role, an answer turn
uv run --with-requirements ../../requirements-dev.txt python tier2_gateway.py               # Tier 2: roles, tenants, guardrails, pinning, data tools, a build, rate limit
```

`tier2_gateway.py --skip-turns --skip-ratelimit` runs the checks that make no model call and no load. The turns cost a few
cents each; the rate-limit check sends about 5 requests per second for 45 s.

Expected: 9 of 9 for Tier 1 and 32 of 32 for Tier 2. `tier2_cma.py` (expected 6 of 6) runs the Managed Agents harness against the gateway through a backend's custom tools (`harnesses/cma/backend.py`).
Experiments are in `tests/experiments/` (`cma_e1_e3.py`, `e4_e7.py`). Results from the first run are in `docs/results/`.
