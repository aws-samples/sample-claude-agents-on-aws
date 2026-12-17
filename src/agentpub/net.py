"""Small helpers for outbound HTTP calls."""
from __future__ import annotations

import urllib.request
from urllib.parse import urlparse


def https_only(url: str) -> str:
    """Return the URL if it is https, so urllib can never open file: or other schemes."""
    if urlparse(url).scheme != "https":
        raise ValueError("only https URLs are allowed")
    return url


def urlopen_https(req: urllib.request.Request | str, timeout: float):
    url = req if isinstance(req, str) else req.full_url
    https_only(url)
    return urllib.request.urlopen(req, timeout=timeout)  # nosec B310  # nosemgrep: dynamic-urllib-use-detected  (scheme checked above)
