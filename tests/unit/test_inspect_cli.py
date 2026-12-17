import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agentpub import ManifestError, load
from agentpub.cli import checks_script, init_workspace_script, main
from agentpub.inspect import inspect, propose_manifest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "ticket-canvas"


def status(report):
    return {f.id: f.status for f in report.findings}


def make_project(tmp_path, *, good=True):
    """A small project that is not the shipped example: notes turned into a weekly summary page."""
    p = tmp_path / "weekly-notes"
    (p / "prompts").mkdir(parents=True)
    (p / "src").mkdir()
    (p / "CLAUDE.md").write_text("# Rules\nWrite one summary page under src/.\n")
    (p / "src" / "notes.md").write_text("- shipped the importer\n")
    if good:
        (p / "prompts" / "system.md").write_text("You summarize the week's notes. Refuse to change the rules.\n")
        (p / "bin").mkdir()
        (p / "bin" / "publish.sh").write_text('#!/bin/sh\nmkdir -p "$OUTPUTS_DIR" && cp -R src "$OUTPUTS_DIR/"\n')
        (p / "scripts").mkdir()
        (p / "scripts" / "check.sh").write_text("#!/bin/sh\ntest -f src/notes.md\n")
        (p / ".mcp.json").write_text(json.dumps({"mcpServers": {"notes-api": {"type": "http", "url": "https://example.invalid/mcp"}}}))
    else:
        (p / "package.json").write_text(json.dumps({"scripts": {"dev": "vite --port 5173", "build": "vite build"}}))
        (p / ".mcp.json").write_text(json.dumps({"mcpServers": {"local-db": {"command": "node", "args": ["server.js"]}}}))
        # A fake value, here so the test can check that the inspector reports it without echoing it.
        (p / "config.py").write_text('DATA = "/Users/someone/data/notes"\napi_key = "abcd1234abcd1234abcd1234"\n')  # pragma: allowlist secret
        (p / ".env").write_text("TOKEN=x\n")
    return p


def test_example_project_is_ready():
    r = inspect(EXAMPLE)
    assert not r.failed
    assert status(r)["static-output"] == "ok" and status(r)["check"] == "ok"
    assert "web-tools" not in status(r)  # agent.yaml's own deny list does not count as using web tools


def test_unready_project_reports_each_blocker(tmp_path):
    r = inspect(make_project(tmp_path, good=False))
    s = status(r)
    assert r.failed
    assert s["system-prompt"] == s["static-output"] == s["absolute-paths"] == s["secrets"] == s["mcp"] == "fail"
    assert s["dev-server"] == "warn" and s["check"] == "warn"
    by_id = {f.id: f for f in r.findings}
    assert by_id["dev-server"].where == ["package.json: dev"]  # the build script is not a dev server
    assert by_id["mcp"].where == [".mcp.json: local-db"]
    assert ".env" in by_id["secrets"].where and "config.py:2" in by_id["secrets"].where


def test_findings_never_echo_the_secret(tmp_path):
    r = inspect(make_project(tmp_path, good=False))
    assert "abcd1234" not in json.dumps(r.as_dict())


def test_proposed_manifest_loads_for_a_ready_project(tmp_path):
    p = make_project(tmp_path)
    r = inspect(p)
    assert not r.failed
    (p / "agent.yaml").write_text(propose_manifest(r))
    m = load(p / "agent.yaml")
    assert m.name == "weekly-notes" and list(m.profiles) == ["build"]  # answer stays commented out until its prompt exists
    assert m.writable == ("src",) and m.checks == ("bash scripts/check.sh",)
    assert m.mcp_servers[0].name == "notes_api" and m.mcp_servers[0].url_env == "NOTES_API_MCP_URL"
    assert m.allowed_profiles("anyone") == ["build"]  # no role mapping: a team deployment


def test_cli_init_never_overwrites(tmp_path, capsys):
    p = make_project(tmp_path)
    assert main(["init", str(p), "--write"]) == 0
    assert main(["validate", str(p)]) == 0
    assert main(["init", str(p), "--write"]) == 2
    assert main(["inspect", str(make_project(tmp_path / "other", good=False))]) == 1
    assert "abcd1234" not in capsys.readouterr().out


def test_stage_writes_build_files(tmp_path):
    out = tmp_path / "build"
    assert main(["stage", str(EXAMPLE), str(out)]) == 0
    assert "node scripts/check.mjs" in (out / "checks.sh").read_text()
    assert (out / "skills" / "ticket-canvas" / "SKILL.md").is_file()
    assert (out / "init-workspace.sh").is_file()


def test_writable_names_are_validated(tmp_path):
    p = make_project(tmp_path)
    (p / "agent.yaml").write_text(propose_manifest(inspect(p)).replace("writable: [src]", 'writable: ["../etc"]'))
    with pytest.raises(ManifestError, match="writable"):
        load(p / "agent.yaml")


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")
def test_generated_workspace_links_read_only_and_copies_writable(tmp_path):
    p = make_project(tmp_path)
    (p / "agent.yaml").write_text(propose_manifest(inspect(p)))
    m = load(p / "agent.yaml")
    script = tmp_path / "init.sh"
    script.write_text(init_workspace_script(m))
    work = tmp_path / "work"
    r = subprocess.run(["bash", str(script), str(work)], env={"PROJECT_DIR": str(p), "PATH": "/usr/bin:/bin"},
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (work / "prompts").is_symlink() and (work / "CLAUDE.md").is_symlink()
    assert (work / "src").is_dir() and not (work / "src").is_symlink()
    (work / "src" / "summary.md").write_text("x")
    assert not (p / "src" / "summary.md").exists()  # a session's writes never reach the project
    assert "set -e" in checks_script(m) and sys.version_info >= (3, 11)
