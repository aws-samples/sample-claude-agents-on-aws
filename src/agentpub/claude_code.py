"""Turn a manifest profile into a Claude Code command line (the same CLI a person runs on a laptop)."""
from __future__ import annotations

import json
import os

from .manifest import Manifest

def upstreams(manifest: Manifest, profile_name: str, environ: dict[str, str] | None = None) -> dict[str, str]:
    """The profile's MCP servers that have a URL in the environment: server name -> URL."""
    env = os.environ if environ is None else environ
    return {n: env[manifest.mcp_server(n).url_env] for n in manifest.profile(profile_name).mcp
            if env.get(manifest.mcp_server(n).url_env)}


def mcp_config(urls: dict[str, str]) -> dict:
    """Claude Code ``--mcp-config`` content. ``urls`` are the local proxy's URLs (agentpub.mcp_proxy). The configuration
    holds no token, no header and no environment reference: the proxy adds the person's token outside the agent."""
    return {"mcpServers": {name: {"type": "http", "url": url} for name, url in urls.items()}}


def active_mcp(manifest: Manifest, profile_name: str, environ: dict[str, str] | None = None) -> list[str]:
    env = os.environ if environ is None else environ
    return list(upstreams(manifest, profile_name, env))


def build_command(manifest: Manifest, profile_name: str, system_text: str, conversation_id: str, *,
                  first_turn: bool, model: str | None = None, mcp_config_path: str | None = None,
                  environ: dict[str, str] | None = None) -> list[str]:
    # The prompt is never an argument: it is written to the CLI's standard input, so text that starts with a dash
    # cannot be read as an option.
    p = manifest.profile(profile_name)
    mcp = [f"mcp__{n}" for n in active_mcp(manifest, profile_name, environ)]
    cmd = ["claude", "-p", "--model", model or manifest.model, "--append-system-prompt", system_text,
           "--output-format", "stream-json", "--verbose", "--permission-mode", p.permission,
           "--allowedTools", *p.tools, *mcp]  # one argument per entry: a command pattern may contain spaces
    if p.deny:
        cmd += ["--disallowedTools", *p.deny]
    if mcp and mcp_config_path:
        cmd += ["--mcp-config", mcp_config_path]
    cmd += ["--session-id", conversation_id] if first_turn else ["--resume", conversation_id]
    return cmd


def command_env(base: dict[str, str]) -> dict[str, str]:
    """The environment of the Claude Code process and of every command it runs. It never holds the person's token."""
    return {**base, "CLAUDE_CODE_USE_BEDROCK": "1", "DISABLE_AUTOUPDATER": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


def write_mcp_config(path: str, urls: dict[str, str]) -> None:
    with open(path, "w") as f:
        json.dump(mcp_config(urls), f)
