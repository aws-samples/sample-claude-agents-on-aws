"""Turn a manifest profile into a Claude Managed Agents (preview) agent definition."""
from __future__ import annotations

from .manifest import Manifest

# Claude Code tool name -> CMA built-in tool name
# Reference files live under the skills folder: the tool runner role may read that folder and no other shared prefix.
REF_PREFIX = "skills/project-ref/"
BUILTIN = {"Bash": "bash", "Read": "read", "Write": "write", "Edit": "edit", "Glob": "glob", "Grep": "grep"}


def agent_body(manifest: Manifest, profile_name: str, *, role_arn: str, system_text: str, model: str | None = None,
               gateway_arn: str | None = None, skills_s3_uri: str | None = None, region: str | None = None,
               skills_mount: str = "/mnt/skills", custom_tools: list[dict] | None = None) -> dict:
    p = manifest.profile(profile_name)
    allowed = {BUILTIN[t] for t in p.tool_names if t in BUILTIN}
    configs = [{"name": cma, "enabled": False} for cma in BUILTIN.values() if cma not in allowed]
    tools: list[dict] = [{
        "type": "agent_toolset_20260401",
        "default_config": {"permission_policy": {"type": "always_allow"}},
        **({"configs": configs} if configs else {}),
    }]
    body: dict = {
        "name": f"{manifest.name}-{profile_name}",
        "description": p.description or f"{manifest.name} ({profile_name})",
        "model": model or manifest.model,
        "system": system_text,
        "execution_identity": {"type": "aws_role", "role_arn": role_arn},
        "tools": tools,
    }
    if p.mcp and gateway_arn:
        body["mcp_servers"] = [{"type": "aws_agentcore_gateway", "name": "gateway", "gateway_arn": gateway_arn}]
        tools.append({"type": "mcp_toolset", "mcp_server_name": "gateway",
                      "default_config": {"permission_policy": {"type": "always_allow"}}})
    # Custom tools run in your backend, which calls the data service with the signed-in person's own token. This is how a
    # Managed Agents session reads tenant data as the person, because a session itself acts as its IAM role.
    if custom_tools and p.mcp:
        tools.extend(custom_tools)
    # Skills need the read tool; a profile without Skill access gets none.
    if "Skill" in p.tool_names and "read" in allowed and skills_s3_uri:
        body["skills"] = [{"type": "s3_mount", "s3_uri": skills_s3_uri, "region": region, "mount_path": skills_mount}]
    return body


def read_only_resources(manifest: Manifest, profile_name: str, *, bucket: str, region: str, prefix: str = REF_PREFIX,
                        workdir: str = "/mnt/workspace/project") -> list[dict]:
    """A profile without bash cannot run a setup script, and its read tool reaches only the working directory,
    so the project files it needs are copied into that directory as session resources (at most 20 per session)."""
    files = manifest.profile(profile_name).files
    if len(files) > 20:
        raise ValueError("a CMA session accepts at most 20 file resources; list fewer files")
    return [{"type": "s3_object", "s3_uri": f"s3://{bucket}/{prefix}{f.replace('.github/', 'github/')}", "region": region,
             "mount_path": f"{workdir}/{f}", "description": "Project file, unchanged (read only)"} for f in files]
