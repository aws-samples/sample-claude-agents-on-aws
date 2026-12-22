"""Load and validate an ``agent.yaml`` manifest.

One manifest describes a project folder built with Claude Code: its prompts, skills, tools, MCP servers,
checks, outputs, and named agent *profiles* (for example ``build`` and ``answer``). Both harness adapters
(Claude Code on AgentCore Runtime, Claude Managed Agents) read it, so a project is described once.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

CLAUDE_TOOLS = {"Bash", "Read", "Write", "Edit", "Glob", "Grep", "Skill"}
PERMISSIONS = {"default", "acceptEdits"}


class ManifestError(ValueError):
    """The manifest is missing something or names something unknown."""


@dataclass(frozen=True)
class McpServer:
    name: str
    url_env: str  # environment variable that holds the server URL at run time (never a literal URL)
    auth: str = "user_token"  # the signed-in person's token is forwarded; nothing is stored in a file


def base_tool(entry: str) -> str:
    """``Bash(node scripts/check.mjs)`` -> ``Bash``. Claude Code enforces the pattern; other harnesses see the tool name."""
    return entry.split("(", 1)[0]


@dataclass(frozen=True)
class Profile:
    name: str
    description: str
    system_prompt: str  # path relative to the project directory
    tools: tuple[str, ...]
    deny: tuple[str, ...] = ()
    permission: str = "default"
    mcp: tuple[str, ...] = ()
    files: tuple[str, ...] = ()  # project files a read-only profile needs copied into its working directory (CMA)

    @property
    def tool_names(self) -> frozenset[str]:
        """Allowed tools without any command pattern: ``Bash(node scripts/check.mjs)`` counts as ``Bash``."""
        return frozenset(base_tool(t) for t in self.tools)


@dataclass(frozen=True)
class Manifest:
    name: str
    root: Path
    model: str
    skills_dir: str | None
    instructions: tuple[str, ...]
    checks: tuple[str, ...]
    outputs_dir: str
    publish_script: str | None
    mcp_servers: tuple[McpServer, ...]
    profiles: dict[str, Profile]
    claim_org: str
    claim_role: str
    role_profiles: dict[str, tuple[str, ...]] = field(default_factory=dict)
    writable: tuple[str, ...] = ()  # top-level folders a session may change; the rest is linked read-only

    def profile(self, name: str) -> Profile:
        try:
            return self.profiles[name]
        except KeyError:
            raise ManifestError(f"unknown profile {name!r}; known: {sorted(self.profiles)}") from None

    def default_profile(self) -> str:
        return next(iter(self.profiles))

    def allowed_profiles(self, role: str | None) -> list[str]:
        """Profiles a caller may use. With no role mapping every profile is allowed (a team deployment).
        With a mapping, an unknown or missing role gets nothing: the caller never picks outside its role."""
        if not self.role_profiles:
            return list(self.profiles)
        return list(self.role_profiles.get(role or "", ()))

    def path(self, rel: str) -> Path:
        return self.root / rel

    def mcp_server(self, name: str) -> McpServer:
        for s in self.mcp_servers:
            if s.name == name:
                return s
        raise ManifestError(f"unknown mcp server {name!r}")


def _req(d: dict, key: str, where: str):
    if key not in d or d[key] in (None, ""):
        raise ManifestError(f"{where}: missing {key!r}")
    return d[key]


def load(path: str | Path) -> Manifest:
    p = Path(path)
    raw = yaml.safe_load(p.read_text())
    if not isinstance(raw, dict):
        raise ManifestError("manifest must be a mapping")
    if raw.get("version") != 1:
        raise ManifestError("manifest version must be 1")
    root = p.parent

    servers = tuple(
        McpServer(_req(s, "name", "mcp_servers[]"), _req(s, "url_env", "mcp_servers[]"), s.get("auth", "user_token"))
        for s in raw.get("mcp_servers") or []
    )
    server_names = {s.name for s in servers}
    for s in servers:
        if s.auth != "user_token":
            raise ManifestError(f"mcp server {s.name!r}: only auth 'user_token' is supported")

    profiles: dict[str, Profile] = {}
    for name, d in (_req(raw, "profiles", "manifest")).items():
        where = f"profiles.{name}"
        tools = tuple(_req(d, "tools", where))
        deny = tuple(d.get("deny") or ())
        unknown = {base_tool(t) for t in (*tools, *deny)} - CLAUDE_TOOLS - {"WebFetch", "WebSearch", "MultiEdit", "NotebookEdit", "Task"}
        if unknown:
            raise ManifestError(f"{where}: unknown tools {sorted(unknown)}")
        both = {base_tool(t) for t in tools} & {base_tool(t) for t in deny}
        if both:
            raise ManifestError(f"{where}: a tool cannot be both allowed and denied: {sorted(both)}")
        perm = d.get("permission", "default")
        if perm not in PERMISSIONS:
            raise ManifestError(f"{where}: permission must be one of {sorted(PERMISSIONS)}")
        mcp = tuple(d.get("mcp") or ())
        for m in mcp:
            if m not in server_names:
                raise ManifestError(f"{where}: mcp server {m!r} is not declared in mcp_servers")
        sp = _req(d, "system_prompt", where)
        if not (root / sp).is_file():
            raise ManifestError(f"{where}: system_prompt file not found: {sp}")
        profiles[name] = Profile(name, d.get("description", ""), sp, tools, deny, perm, mcp, tuple(d.get("files") or ()))

    access = raw.get("access") or {}
    claims = access.get("claims") or {}
    role_profiles = {r: tuple(ps) for r, ps in (access.get("role_profiles") or {}).items()}
    for r, ps in role_profiles.items():
        for pn in ps:
            if pn not in profiles:
                raise ManifestError(f"access.role_profiles.{r}: unknown profile {pn!r}")

    writable = tuple(raw.get("writable") or ())
    for w in writable:
        if not isinstance(w, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", w):
            raise ManifestError(f"writable: {w!r} must be a top-level folder name (letters, digits, dot, dash, underscore)")

    outputs = raw.get("outputs") or {}
    return Manifest(
        name=_req(raw, "name", "manifest"),
        root=root,
        model=raw.get("model", "us.anthropic.claude-sonnet-5-5"),
        skills_dir=raw.get("skills_dir"),
        instructions=tuple(raw.get("instructions") or ()),
        checks=tuple(raw.get("checks") or ()),
        outputs_dir=outputs.get("dir", "outputs"),
        publish_script=outputs.get("publish_script"),
        mcp_servers=servers,
        profiles=profiles,
        claim_org=claims.get("org", "org"),
        claim_role=claims.get("role", "role"),
        writable=writable,
        role_profiles=role_profiles,
    )
