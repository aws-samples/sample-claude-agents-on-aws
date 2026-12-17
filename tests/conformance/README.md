# Conformance suite

**Not yet ported.** Runs against a deployment of either harness and prints one results table:

- file fidelity: SHA-256 of every project file inside a session equals the source;
- no token gives 401; another user's token on a session gives 403;
- role and organization matrix across personas at two organizations;
- a prompt-injection request is rejected at the gateway (Tier 2);
- answer-only profile cannot write or run anything;
- per-user rate limit throttles one user and not another (Tier 2);
- data tools return only the caller's organization;
- a build is published and the project's check passed;
- experiments E1 to E7 from `docs/experiments.md`.
