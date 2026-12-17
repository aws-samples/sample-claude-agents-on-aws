from pathlib import Path

from agentpub import claude_code, cma, load

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "ticket-canvas"
M = load(EXAMPLE / "agent.yaml")
ENV = {"TICKET_MCP_URL": "https://gateway.example/tickets/mcp"}


def arg(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def test_build_command():
    cmd = claude_code.build_command(M, "build", "SYS", "c1", first_turn=True, environ=ENV, mcp_config_path="mcp.json")
    assert cmd[:2] == ["claude", "-p"]
    assert "make a screen" not in cmd  # the prompt goes to stdin, never into the argument list
    assert arg(cmd, "--permission-mode") == "acceptEdits"
    assert arg(cmd, "--allowedTools").split() == ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Skill", "mcp__ticket_data"]
    assert "--session-id" in cmd and "--resume" not in cmd
    assert arg(cmd, "--mcp-config") == "mcp.json"


def test_follow_up_resumes():
    cmd = claude_code.build_command(M, "build", "SYS", "c1", first_turn=False, environ={})
    assert "--resume" in cmd and "--session-id" not in cmd
    assert "--mcp-config" not in cmd  # no URL configured, so no MCP server is attached
    assert "mcp__ticket_data" not in arg(cmd, "--allowedTools")


def test_answer_profile_cannot_write_or_run():
    cmd = claude_code.build_command(M, "answer", "SYS", "c1", first_turn=True, environ=ENV)
    allowed, denied = arg(cmd, "--allowedTools").split(), arg(cmd, "--disallowedTools").split()
    assert not {"Bash", "Write", "Edit", "Skill"} & set(allowed)
    assert {"Bash", "Write", "Edit", "Skill"} <= set(denied)


def test_mcp_config_never_embeds_token():
    conf = claude_code.mcp_config(M, "build", ENV)
    header = conf["mcpServers"]["ticket_data"]["headers"]["Authorization"]
    assert header == "Bearer ${AGENT_USER_TOKEN}"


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
    assert len(res) == 6 and res[0]["mount_path"].endswith("/CLAUDE.md")
