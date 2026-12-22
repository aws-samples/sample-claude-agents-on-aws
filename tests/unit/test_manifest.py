from pathlib import Path

import pytest
import yaml

from agentpub import ManifestError, load

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "ticket-canvas"


def test_example_loads():
    m = load(EXAMPLE / "agent.yaml")
    assert m.name == "ticket-canvas"
    assert list(m.profiles) == ["build", "answer"]
    assert m.profile("answer").tools == ("Read", "Glob", "Grep")


def test_bash_is_limited_to_commands_in_the_example():
    p = load(EXAMPLE / "agent.yaml").profile("build")
    assert "Bash" not in p.tools  # no unrestricted shell
    assert p.tools[:2] == ("Bash(node scripts/check.mjs)", "Bash(bash bin/publish.sh)")
    assert "Bash" in p.tool_names


def test_role_limits_profiles():
    m = load(EXAMPLE / "agent.yaml")
    assert m.allowed_profiles("analyst") == ["build", "answer"]
    assert m.allowed_profiles("viewer") == ["answer"]
    assert m.allowed_profiles("stranger") == []  # unknown role gets nothing
    assert m.allowed_profiles(None) == []


def test_no_mapping_allows_all(tmp_path):
    d = _copy(tmp_path, lambda raw: raw["access"].pop("role_profiles"))
    assert load(d / "agent.yaml").allowed_profiles(None) == ["build", "answer"]


def _copy(tmp_path, mutate):
    import shutil
    d = tmp_path / "p"
    shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns("node_modules", "outputs"))
    raw = yaml.safe_load((d / "agent.yaml").read_text())
    mutate(raw)
    (d / "agent.yaml").write_text(yaml.safe_dump(raw, sort_keys=False))
    return d


@pytest.mark.parametrize("mutate,msg", [
    (lambda r: r["profiles"]["build"]["tools"].append("Nope"), "unknown tools"),
    (lambda r: r["profiles"]["build"]["deny"].append("Bash"), "both allowed and denied"),
    (lambda r: r["profiles"]["build"].update(mcp=["missing"]), "not declared"),
    (lambda r: r["profiles"]["build"].update(system_prompt="prompts/none.md"), "not found"),
    (lambda r: r["profiles"]["build"].update(permission="bypass"), "permission"),
    (lambda r: r["access"]["role_profiles"].update(x=["ghost"]), "unknown profile"),
    (lambda r: r.update(version=2), "version"),
    (lambda r: r["mcp_servers"][0].update(auth="static_key"), "user_token"),
])
def test_invalid(tmp_path, mutate, msg):
    d = _copy(tmp_path, mutate)
    with pytest.raises(ManifestError, match=msg):
        load(d / "agent.yaml")
