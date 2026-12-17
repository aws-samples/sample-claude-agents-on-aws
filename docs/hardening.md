# Hardening notes and known scanner findings

This sample favors a small, readable deployment for a development account. Code scanners (ASH, Holmes with the CSR rubric)
were run on it; HIGH and MEDIUM code findings were fixed or are listed here with the reason they remain.

## Fixed

- Outbound HTTP goes through `agentpub.net.urlopen_https`, which refuses any scheme but https.
- The prompt reaches the Claude Code CLI on standard input, never as a command-line argument.
- The MCP configuration file lives in the session workspace, not `/tmp`, and holds no token.
- The sample page builds rows with `textContent`; the project check rejects `innerHTML`, `outerHTML`,
  `insertAdjacentHTML` and `document.write`.
- Experiment scripts dispatch through explicit tables, not `globals()`.
- The artifacts, sessions and site buckets are versioned and write access logs to a log bucket; CloudFront writes standard logs.
- ECR repositories use KMS encryption.
- Every bucket policy denies requests that do not use TLS (`aws:SecureTransport` set to the boolean `false`, as the
  cfn-guard rule expects).
- Container images apply Debian security updates at build time, ship no npm, corepack or pip in the runtime layer, and the
  Claude Code image installs Node from the official tarball without git. Trivy reports no finding with a fix available.
- Tool versions and base images are pinned (`requirements-dev.txt`, `harnesses/claude-code/requirements.txt`, image digests).
- Test and CLI scripts print reply metadata, not agent replies (`agentpub.redact`).

## Remaining, by design or false positive

| Finding | Where | Reason |
|---|---|---|
| Hardcoded password (B105) | `src/agentpub/claude_code.py` | The value is the name of an environment variable, not a secret |
| Secret keyword | `infra/identity.yaml` | `GenerateSecret: false` and a token validity unit; no secret is present |
| Subprocess use (B603, semgrep) | `harnesses/claude-code/app.py`, `tests/experiments/e4_e7.py` | Argument lists, no shell; the prompt goes to the CLI on standard input; the profile is checked against the token's role before the CLI starts. The experiment script runs the repository's own deploy script |
| Unfixed base-image packages (Trivy) | both container images | Debian 12 packages with no fixed version released yet; security updates that exist are applied at build time |
| S3 access logging on the log buckets (`CKV_AWS_18`, `S3_BUCKET_LOGGING_ENABLED`) | `LogBucket` in `infra/artifacts.yaml` and `infra/outputs.yaml` | A log bucket does not log to itself; every data bucket now logs to it |
| Subprocess use, tainted arguments (semgrep) | `harnesses/claude-code/app.py` | The prompt is passed on standard input, not as an argument; the remaining arguments come from the manifest and the validated profile |
| CloudFront minimum TLS version (`CKV_AWS_174`) | `infra/outputs.yaml` | The default `*.cloudfront.net` certificate cannot set it. Use your own domain and an ACM certificate with `TLSv1.2_2021` |

## Before production

Add a custom domain and certificate, AWS WAF on CloudFront, multi-factor authentication or your own identity provider,
Lambda dead-letter queues and reserved concurrency, a customer managed KMS key for build artifacts, and alarms on the
gateway's denied and throttled requests.
