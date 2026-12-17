from agentpub import redact


def test_summary_hides_text(monkeypatch):
    monkeypatch.delenv("AGENTPUB_SHOW_REPLIES", raising=False)
    out = redact.summary("ticket A-101 belongs to someone\nsecond line")
    assert "A-101" not in out and "2 lines" in out


def test_summary_shows_text_when_asked(monkeypatch):
    monkeypatch.setenv("AGENTPUB_SHOW_REPLIES", "1")
    assert "A-101" in redact.summary("ticket A-101")
