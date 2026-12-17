# Claude Code harness image. Build context: the repository root, with PROJECT_DIR set to the project folder
# (default examples/ticket-canvas). Built in AWS CodeBuild (ARM), so no local Docker is needed; see infra/.
FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG NODE_MAJOR=22
ARG CLAUDE_CODE_VERSION=2.1.312
ARG PROJECT_DIR=examples/ticket-canvas

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg ripgrep git \
 && curl -fsSL https://deb.nodesource.com/setup_${NODE_MAJOR}.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
 && apt-get purge -y curl gnupg && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

COPY harnesses/claude-code/requirements.txt /opt/agent/requirements.txt
RUN pip install --no-cache-dir -r /opt/agent/requirements.txt
COPY src/agentpub /opt/agent/agentpub

# The project folder, owned by root: the agent can read it but not change it. The project's own check must pass at build time.
COPY ${PROJECT_DIR}/ /opt/project/
WORKDIR /opt/project
RUN chmod -R a+rX . && chmod 755 bin/*.sh 2>/dev/null; \
    if [ -f package.json ]; then npm ci --no-audit --no-fund; fi; \
    node scripts/check.mjs

RUN useradd -m -u 10001 agent && mkdir -p /mnt/workspace /mnt/outputs /home/agent/.claude/skills /opt/agent \
 && chown agent /mnt/workspace /mnt/outputs
COPY --chown=root:root ${PROJECT_DIR}/skills/ /home/agent/.claude/skills/
COPY harnesses/claude-code/app.py /opt/agent/app.py
# Manifest of every project file's SHA-256, so a session can prove it runs the same files (still in /opt/project).
RUN find . -type f -not -path './node_modules/*' | sort | xargs sha256sum > /opt/agent/files.sha256

ENV PYTHONPATH=/opt/agent AGENT_MANIFEST=/opt/project/agent.yaml
WORKDIR /mnt/workspace
USER agent
CMD ["python", "/opt/agent/app.py"]
