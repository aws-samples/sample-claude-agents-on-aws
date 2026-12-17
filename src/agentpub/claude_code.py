"""Turn a manifest profile into a Claude Code command line (the same CLI a person runs on a laptop)."""
from __future__ import annotations

import json
import os

from .manifest import Manifest

USER_AUTH_ENV = "AGENT_USER_TOKEN"  # name of the variable that carries the signed-in person's token; never written to a file


def mcp_config(manifest: Manifest, profile_name: str, urls: dict[str, str]) -> dict:
    """Claude Code ``--mcp-config`` content. The token is referenced as ``${AGENT_USER_TOKEN}``, not embedded."""
    servers = {}
    for name in manifest.profile(profile_name).mcp:
        url = urls.get(manifest.mcp_server(name).url_env, "")
        if url:
            servers[name] = {"type": "http", "url": url, "headers": {"Authorization": f"Bearer ${{{USER_AUTH_ENV}}}"}}
    return {"mcpServers": servers}


def active_mcp(manifest: Manifest, profile_name: str, environ: dict[str, str] | None = None) -> list[str]:
    env = os.environ if environ is None else environ
    return [n for n in manifest.profile(profile_name).mcp if env.get(manifest.mcp_server(n).url_env)]


def build_command(manifest: Manifest, profile_name: str, system_text: str, conversation_id: str, *,
                  first_turn: bool, model: str | None = None, mcp_config_path: str | None = None,
                  environ: dict[str, str] | None = None) -> list[str]:
    # The prompt is never an argument: it is written to the CLI's standard input, so text that starts with a dash
    # cannot be read as an option.
    p = manifest.profile(profile_name)
    mcp = [f"mcp__{n}" for n in active_mcp(manifest, profile_name, environ)]
    cmd = ["claude", "-p", "--model", model or manifest.model, "--append-system-prompt", system_text,
           "--output-format", "stream-json", "--verbose", "--permission-mode", p.permission,
           "--allowedTools", " ".join([*p.tools, *mcp])]
    if p.deny:
        cmd += ["--disallowedTools", " ".join(p.deny)]
    if mcp and mcp_config_path:
        cmd += ["--mcp-config", mcp_config_path]
    cmd += ["--session-id", conversation_id] if first_turn else ["--resume", conversation_id]
    return cmd


def command_env(base: dict[str, str], token: str) -> dict[str, str]:
    return {**base, "CLAUDE_CODE_USE_BEDROCK": "1", "DISABLE_AUTOUPDATER": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", USER_AUTH_ENV: token}


def write_mcp_config(path: str, manifest: Manifest, profile_name: str, urls: dict[str, str]) -> None:
    with open(path, "w") as f:
        json.dump(mcp_config(manifest, profile_name, urls), f)
