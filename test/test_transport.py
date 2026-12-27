import pytest
from starlette.testclient import TestClient

from ledger_mcp.server import mcp, tls_options, transport_security

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Host": "ledger-mcp:8080"}, 200),
        ({"Host": "localhost:8080"}, 200),
        ({"Host": "extra.example"}, 200),
        ({"Host": "evil.example"}, 421),
        ({"Host": "localhost:8080", "Origin": "http://evil.example"}, 403),
    ],
)
def test_host_and_origin_are_checked(monkeypatch, headers, status):
    monkeypatch.delenv("LEDGER_MCP_TOKEN_FILE", raising=False)
    monkeypatch.setenv("LEDGER_MCP_TOKEN", "test-token")
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "extra.example")
    app = mcp.streamable_http_app(host="0.0.0.0", transport_security=transport_security())
    headers = {"Authorization": "Bearer test-token", "Accept": "application/json, text/event-stream", **headers}
    with TestClient(app) as client:
        assert client.post("/mcp", headers=headers, json=INITIALIZE).status_code == status


def test_tls_requires_certificate_and_key(monkeypatch):
    monkeypatch.setenv("MCP_TLS_CERT_FILE", "tls.crt")
    monkeypatch.delenv("MCP_TLS_KEY_FILE", raising=False)
    with pytest.raises(ValueError):
        tls_options()
