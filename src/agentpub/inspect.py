"""Inspect a Claude Code project folder before publishing it, and propose an ``agent.yaml``.

Read-only: nothing here changes the project. Findings name a file and a line, never the matched text, so a secret
found in a file is not echoed.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "outputs", "dist", ".venv", "__pycache__", ".deploy", ".pytest_cache"}
MAX_BYTES = 512 * 1024
READ_ONLY_HINT = {"prompts", "skills", "bin", "scripts", "docs", "intent", "registry", "tests", ".claude", ".github"}

ABSOLUTE_PATH = re.compile(r"(?<![\w.])(/Users/|/home/)[\w.-]+/|\b[A-Za-z]:\\\\?[\w.-]+\\")
SECRET_PATTERNS = (
    re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)\b(api[_-]?key|secret|password|token)\b\s*[:=]\s*[\"'][^\"'\s$<{]{16,}[\"']"),
)
DEV_SERVER = re.compile(r"\b(vite(?!\s+build)|next\s+dev|webpack(-dev-server|\s+serve)|http\.server|live-server|nodemon|"
                        r"flask\s+run|uvicorn|streamlit\s+run)\b")
WEB_TOOLS = re.compile(r"\b(WebFetch|WebSearch)\b")


@dataclass
class Finding:
    id: str
    status: str  # ok | warn | fail
    message: str
    where: list[str] = field(default_factory=list)


@dataclass
class Report:
    root: Path
    findings: list[Finding]
    discovered: dict

    @property
    def failed(self) -> bool:
        return any(f.status == "fail" for f in self.findings)

    def as_dict(self) -> dict:
        return {"project": str(self.root), "ready": not self.failed,
                "findings": [f.__dict__ for f in self.findings], "discovered": self.discovered}


def _files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and not (SKIP_DIRS & set(p.relative_to(root).parts)):
            yield p


def _text(p: Path) -> str | None:
    try:
        if p.stat().st_size > MAX_BYTES:
            return None
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _json(p: Path) -> dict:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _first(root: Path, *candidates: str) -> str | None:
    for c in candidates:
        if (root / c).is_file():
            return c
    return None


def _scan_lines(root: Path, pattern_list, skip_names=()) -> list[str]:
    hits = []
    for p in _files(root):
        if p.name in skip_names:
            continue
        text = _text(p)
        if text is None:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if any(rx.search(line) for rx in pattern_list):
                hits.append(f"{p.relative_to(root).as_posix()}:{n}")
                break  # one line per file is enough to point at it
    return hits


def inspect(project: str | Path) -> Report:
    root = Path(project).resolve()
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    f: list[Finding] = []
    d: dict = {"name": re.sub(r"[^a-z0-9-]+", "-", root.name.lower()).strip("-") or "project"}

    # Instructions, prompts, skills
    d["instructions"] = [c for c in ("CLAUDE.md", "AGENTS.md") if (root / c).is_file()]
    d["system_prompt"] = _first(root, "prompts/system.md", "system-prompt.md", "prompts/system-prompt.md")
    d["answer_prompt"] = _first(root, "prompts/answer.md")
    if d["system_prompt"]:
        f.append(Finding("system-prompt", "ok", f"System prompt: {d['system_prompt']}"))
    else:
        f.append(Finding("system-prompt", "fail", "No system prompt file. Create prompts/system.md: who the agent is and what "
                         "it must refuse. CLAUDE.md stays as the project's working instructions."))
    d["skills_dir"] = next((c for c in ("skills", ".claude/skills") if any((root / c).glob("*/SKILL.md"))), None)
    f.append(Finding("skills", "ok", f"Skills folder: {d['skills_dir']}" if d["skills_dir"] else "No skills folder (none is required)"))

    # Static output, not a dev server
    pkg = _json(root / "package.json")
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    d["publish_script"] = _first(root, "bin/publish.sh", "scripts/publish.sh", "publish.sh")
    if d["publish_script"]:
        f.append(Finding("static-output", "ok", f"Publish script: {d['publish_script']} (it must write to $OUTPUTS_DIR)"))
    else:
        f.append(Finding("static-output", "fail", "No publish script. A session has no dev server you can reach: add a script "
                         "(for example bin/publish.sh) that writes the result as static files under $OUTPUTS_DIR."))
    dev = sorted(k for k, v in scripts.items() if isinstance(v, str) and DEV_SERVER.search(v))
    if dev:
        f.append(Finding("dev-server", "warn", "package.json scripts start a local server; they will not be reachable in a "
                         "session. Keep them for local work and publish static output instead.", [f"package.json: {k}" for k in dev]))

    # A check that fails loudly
    check = _first(root, "scripts/check.mjs", "scripts/check.js", "scripts/check.py", "scripts/check.sh")
    cmd = None
    if check:
        cmd = {"mjs": "node", "js": "node", "py": "python", "sh": "bash"}[check.rsplit(".", 1)[1]] + " " + check
    elif "check" in scripts:
        cmd = "npm run --silent check"
    elif "test" in scripts:
        cmd = "npm test --silent"
    d["checks"] = [cmd] if cmd else []
    f.append(Finding("check", "ok", f"Check command: {cmd}") if cmd else
             Finding("check", "warn", "No check found. Add one that fails when the agent's output breaks the project's rules; "
                     "it runs at image build and before each publish."))

    # Absolute paths and secrets (file and line only)
    hits = _scan_lines(root, (ABSOLUTE_PATH,))
    f.append(Finding("absolute-paths", "fail", "Absolute local paths found. Use paths relative to the project.", hits) if hits else
             Finding("absolute-paths", "ok", "No absolute local paths"))
    env_files = [p.relative_to(root).as_posix() for p in _files(root)
                 if p.name.startswith(".env") and p.name not in (".env.example", ".env.sample")]
    hits = env_files + _scan_lines(root, SECRET_PATTERNS, skip_names=tuple(Path(e).name for e in env_files))
    f.append(Finding("secrets", "fail", "Possible secrets in the folder. Remove them: credentials come from the caller's token "
                     "or the execution role. Rotate any real secret that was committed.", hits) if hits else
             Finding("secrets", "ok", "No secrets detected (pattern scan, not a guarantee)"))

    # MCP servers
    http, stdio = [], []
    for cfg in (".mcp.json", ".claude/settings.json", ".claude/settings.local.json"):
        servers = _json(root / cfg).get("mcpServers")
        for name, spec in (servers.items() if isinstance(servers, dict) else ()):
            if isinstance(spec, dict) and spec.get("url"):
                http.append({"name": name, "source": cfg})
            else:
                stdio.append(f"{cfg}: {name}")
    d["mcp"] = http
    if stdio:
        f.append(Finding("mcp", "fail", "Local (stdio) MCP servers cannot run for other users. Host each one as an HTTP MCP "
                         "server, behind an AgentCore Gateway for customers.", stdio))
    elif http:
        f.append(Finding("mcp", "ok", "HTTP MCP servers: " + ", ".join(s["name"] for s in http) +
                         ". Each must scope data by the caller's token, never by a request field."))
    else:
        f.append(Finding("mcp", "ok", "No MCP servers configured"))

    # Web access
    hits = _scan_lines(root, (WEB_TOOLS,), skip_names=("agent.yaml",))
    if hits:
        f.append(Finding("web-tools", "warn", "The project mentions WebFetch or WebSearch. Claude Managed Agents does not offer "
                         "them in preview, and the sample denies them by default.", hits))

    # What the agent may write
    top = sorted(p.name for p in root.iterdir() if p.is_dir() and p.name not in SKIP_DIRS and p.name not in READ_ONLY_HINT)
    d["writable_candidates"] = top
    f.append(Finding("writable", "warn", "Decide which top-level folders the agent may write (the `writable` list in agent.yaml). "
                     "Everything else is read-only in a session. Candidates: " + (", ".join(top) or "none found")))

    d["has_manifest"] = (root / "agent.yaml").is_file()
    return Report(root, f, d)


def propose_manifest(report: Report, model: str = "us.anthropic.claude-sonnet-5-5") -> str:
    """A starting agent.yaml as text. It validates once every file it names exists."""
    d = report.discovered
    lines = ["version: 1", f"name: {d['name']}", f"model: {model}"]
    if d["instructions"]:
        lines.append("instructions: [" + ", ".join(d["instructions"]) + "]")
    if d["skills_dir"]:
        lines.append(f"skills_dir: {d['skills_dir']}")
    lines.append("checks: [" + ", ".join(json.dumps(c) for c in d["checks"]) + "]" +
                 ("" if d["checks"] else "            # add the command that verifies the agent's output"))
    lines += ["outputs:", "  dir: outputs",
              f"  publish_script: {d['publish_script'] or 'bin/publish.sh   # create this script; it must write to $OUTPUTS_DIR'}",
              "", "# Top-level folders the agent may change. Everything else is read-only in a session.",
              "writable: [" + ", ".join(c for c in d["writable_candidates"] if c == "src") + "]"]
    mcp_names = [re.sub(r"\W+", "_", s["name"]) for s in d["mcp"]]
    if mcp_names:
        lines += ["", "# The URL comes from an environment variable at run time; the signed-in person's token is forwarded.",
                  "mcp_servers:"]
        for n in mcp_names:
            lines += [f"  - name: {n}", f"    url_env: {n.upper()}_MCP_URL", "    auth: user_token"]
    mcp = ("    mcp: [" + ", ".join(mcp_names) + "]") if mcp_names else None
    system = d["system_prompt"] or "prompts/system.md"
    # Bash is limited to the commands the project needs. An unrestricted shell lets one injected instruction run anything.
    bash = [json.dumps(f"Bash({c})") for c in d["checks"]]
    bash.append(json.dumps(f"Bash(bash {d['publish_script'] or 'bin/publish.sh'})"))
    lines += ["", "profiles:", "  build:", "    description: Does the project's work and publishes the result",
              f"    system_prompt: {system}" + ("" if d["system_prompt"] else "      # create this file"),
              "    tools: [" + ", ".join([*bash, "Read", "Write", "Edit", "Glob", "Grep", "Skill"]) + "]",
              "    deny: [WebFetch, WebSearch]",
              "    permission: acceptEdits"] + ([mcp] if mcp else [])
    answer = ["  answer:", "    description: Answers in text; cannot write or run anything",
              f"    system_prompt: {d['answer_prompt'] or 'prompts/answer.md'}", "    tools: [Read, Glob, Grep]",
              "    deny: [Bash, Write, Edit, MultiEdit, NotebookEdit, Skill, WebFetch, WebSearch, Task]"] + ([mcp] if mcp else [])
    if d["answer_prompt"]:
        lines += answer
    else:
        lines += ["  # A read-only profile. Create prompts/answer.md, then uncomment:"] + ["  # " + a[2:] for a in answer]
    lines += ["", "# For customers: map the token's role claim to the profiles each role may use.",
              "# A role that is not listed gets nothing. Without this block every signed-in user may use every profile.",
              "# access:", "#   claims: {org: org, role: role}", "#   role_profiles:", "#     analyst: [build]", ""]
    return "\n".join(lines)
