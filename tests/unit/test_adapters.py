from pathlib import Path

from agentpub import claude_code, cma, load

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "ticket-canvas"
M = load(EXAMPLE / "agent.yaml")
ENV = {"TICKET_MCP_URL": "https://gateway.example/tickets/mcp"}


def arg(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def args(cmd, flag):
    """The values after a multi-value flag, up to the next flag."""
    out = []
    for a in cmd[cmd.index(flag) + 1:]:
        if a.startswith("--"):
            break
        out.append(a)
    return out


def test_build_command():
    cmd = claude_code.build_command(M, "build", "SYS", "c1", first_turn=True, environ=ENV, mcp_config_path="mcp.json")
    assert cmd[:2] == ["claude", "-p"]
    assert "make a screen" not in cmd  # the prompt goes to stdin, never into the argument list
    assert arg(cmd, "--permission-mode") == "acceptEdits"
    assert args(cmd, "--allowedTools") == ["Bash(node scripts/check.mjs)", "Bash(bash bin/publish.sh)", "Read", "Write", "Edit",
                                           "Glob", "Grep", "Skill", "mcp__ticket_data"]
    assert "Bash" not in args(cmd, "--allowedTools")  # no unrestricted shell
    assert "--session-id" in cmd and "--resume" not in cmd
    assert arg(cmd, "--mcp-config") == "mcp.json"


def test_follow_up_resumes():
    cmd = claude_code.build_command(M, "build", "SYS", "c1", first_turn=False, environ={})
    assert "--resume" in cmd and "--session-id" not in cmd
    assert "--mcp-config" not in cmd  # no URL configured, so no MCP server is attached
    assert "mcp__ticket_data" not in args(cmd, "--allowedTools")


def test_answer_profile_cannot_write_or_run():
    cmd = claude_code.build_command(M, "answer", "SYS", "c1", first_turn=True, environ=ENV)
    allowed, denied = args(cmd, "--allowedTools"), args(cmd, "--disallowedTools")
    assert not {"Bash", "Write", "Edit", "Skill"} & set(allowed)
    assert {"Bash", "Write", "Edit", "Skill"} <= set(denied)


def test_mcp_config_holds_no_token_and_the_agent_environment_neither():
    up = claude_code.upstreams(M, "build", ENV)
    assert up == {"ticket_data": ENV["TICKET_MCP_URL"]}
    conf = claude_code.mcp_config({"ticket_data": "http://127.0.0.1:1/x/ticket_data"})
    assert conf == {"mcpServers": {"ticket_data": {"type": "http", "url": "http://127.0.0.1:1/x/ticket_data"}}}
    env = claude_code.command_env({"PATH": "/bin"})
    assert not any("TOKEN" in k and k != "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC" for k in env)


def test_cma_build_agent_keeps_bash_for_a_scoped_shell():
    body = cma.agent_body(M, "build", role_arn="arn:aws:iam::<AWS_ACCOUNT_ID>:role/<ROLE>", system_text="S")
    cfg = {c["name"]: c["enabled"] for c in body["tools"][0].get("configs", [])}
    assert cfg.get("bash", True) is True  # Managed Agents cannot limit commands; its tool runner holds no user token


def test_cma_answer_agent_disables_write_tools():
    body = cma.agent_body(M, "answer", role_arn="arn:aws:iam::<AWS_ACCOUNT_ID>:role/<ROLE>", system_text="S")
    cfg = {c["name"]: c["enabled"] for c in body["tools"][0]["configs"]}
    assert cfg == {"bash": False, "write": False, "edit": False}
    assert "skills" not in body


def test_cma_build_agent_mounts_skills_and_gateway():
    body = cma.agent_body(M, "build", role_arn="r", system_text="S", gateway_arn="arn:gw", skills_s3_uri="s3://b/skills/", region="us-west-2")
    assert body["skills"][0]["type"] == "s3_mount"
    assert body["mcp_servers"][0]["gateway_arn"] == "arn:gw"
    assert [t["type"] for t in body["tools"]] == ["agent_toolset_20260401", "mcp_toolset"]
    assert "configs" not in body["tools"][0]  # every built-in tool stays on


def test_cma_read_only_resources():
    res = cma.read_only_resources(M, "answer", bucket="b", region="us-west-2")
    assert len(res) == 5 and res[0]["mount_path"].endswith("/CLAUDE.md")
    assert not any("fixtures.json" in r["mount_path"] for r in res)  # shared data holds every organization's tickets
