"""Keep agent output out of logs. Test and CLI scripts print metadata about a reply, not the reply itself."""
from __future__ import annotations

import os


def summary(text: str) -> str:
    """Length and line count only. Set AGENTPUB_SHOW_REPLIES=1 to print the text (synthetic data only)."""
    if os.environ.get("AGENTPUB_SHOW_REPLIES") == "1":
        return text[:300].replace("\n", " ")
    return f"<reply: {len(text)} chars, {text.count(chr(10)) + 1} lines; set AGENTPUB_SHOW_REPLIES=1 to show>"
