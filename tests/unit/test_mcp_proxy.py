import http.client
import io
import urllib.error
import uuid

import pytest

from agentpub import mcp_proxy
from agentpub.mcp_proxy import TokenProxy

BEARER = uuid.uuid4().hex  # a random stand-in for the signed-in person's credential


class FakeResponse(io.BytesIO):
    status = 200

    def __init__(self, body: bytes):
        super().__init__(body)
        self.headers = {"content-type": "text/event-stream", "mcp-session-id": "s1", "set-cookie": "x=1"}

    def read1(self, n=-1):
        return self.read(n)


@pytest.fixture
def proxy(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen.update(url=req.full_url, method=req.get_method(), body=req.data, headers={k.lower(): v for k, v in req.header_items()})
        return FakeResponse(b"data: {}\n\n")

    monkeypatch.setattr(mcp_proxy, "urlopen_https", fake_urlopen)
    p = TokenProxy({"tickets": "https://gateway.example/tickets/mcp"}, BEARER)
    urls = p.start()
    yield urls, seen
    p.stop()


def _post(url, body=b"{}", headers=None):
    host, path = url.removeprefix("http://").split("/", 1)
    c = http.client.HTTPConnection(host, timeout=5)
    c.request("POST", "/" + path, body=body, headers=headers or {})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def test_urls_and_config_do_not_carry_the_credential(proxy):
    urls, _ = proxy
    assert BEARER not in urls["tickets"] and urls["tickets"].startswith("http://127.0.0.1:")


def test_proxy_adds_the_token_and_streams_the_reply(proxy):
    urls, seen = proxy
    status, headers, body = _post(urls["tickets"], b'{"id":1}', {"Content-Type": "application/json", "Authorization": "Bearer attacker"})
    assert status == 200 and body == b"data: {}\n\n"
    assert seen["url"] == "https://gateway.example/tickets/mcp" and seen["body"] == b'{"id":1}'
    assert seen["headers"]["authorization"] == f"Bearer {BEARER}"  # the caller's own header is not forwarded
    assert headers["mcp-session-id"] == "s1" and "set-cookie" not in {k.lower() for k in headers}


def test_wrong_path_is_refused_without_calling_upstream(proxy):
    urls, seen = proxy
    base = urls["tickets"].rsplit("/", 2)[0]
    assert _post(base + "/guess/tickets")[0] == 404
    assert _post(urls["tickets"] + "x")[0] == 404
    assert not seen


def test_upstream_error_status_is_passed_on(monkeypatch):
    def fail(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b"denied"))

    monkeypatch.setattr(mcp_proxy, "urlopen_https", fail)
    p = TokenProxy({"t": "https://gateway.example/mcp"}, BEARER)
    try:
        status, _, body = _post(p.start()["t"])
    finally:
        p.stop()
    assert status == 403 and body == b"denied"
