import shutil
import subprocess
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "ticket-canvas"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def run_check(cwd):
    return subprocess.run(["node", "scripts/check.mjs"], cwd=cwd, capture_output=True, text=True)


def project(tmp_path):
    d = tmp_path / "p"
    shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns("outputs", "node_modules"))
    return d


def test_shipped_example_passes():
    r = run_check(EXAMPLE)
    assert r.returncode == 0, r.stderr


def test_bad_page_fails_with_five_messages(tmp_path):
    d = project(tmp_path)
    (d / "src" / "bad.html").write_text(
        '<!doctype html><title>x</title>'
        '<script type="module">const SLA = { P1: 1 }; const t = { id: "A-101" }; const r = x.firstResponseHours ?? 0;</script>')
    (d / "src" / "pages.json").write_text('[{"name":"bad","title":"x"},{"name":"sla-overview","title":"s"}]')
    r = run_check(d)
    assert r.returncode == 1
    for needle in ("must import", "restates an SLA", "embeds ticket data", "defaults a missing value", "Simulation badge"):
        assert needle in r.stderr, r.stderr


def test_synthetic_flag_required(tmp_path):
    d = project(tmp_path)
    text = (d / "fixtures.json").read_text().replace('"synthetic": true', '"synthetic": false')
    (d / "fixtures.json").write_text(text)
    assert "must be marked synthetic" in run_check(d).stderr


def test_innerhtml_is_rejected(tmp_path):
    d = project(tmp_path)
    page = (d / "src" / "sla-overview.html").read_text().replace("const body = document.querySelector", 'document.body.innerHTML = "x"; const body = document.querySelector')
    (d / "src" / "sla-overview.html").write_text(page)
    assert "builds markup from data" in run_check(d).stderr
