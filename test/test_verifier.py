import asyncio
import os

from ledger_mcp.server import LedgerTokenVerifier


def test_verifier_accepts_configured_token(monkeypatch):
    monkeypatch.setenv("LEDGER_MCP_TOKEN", "test-token")

    async def verify():
        verifier = LedgerTokenVerifier()
        return await verifier.verify_token("test-token")

    assert asyncio.run(verify()) is not None


def test_verifier_rejects_wrong_token(monkeypatch):
    monkeypatch.setenv("LEDGER_MCP_TOKEN", "test-token")

    async def verify():
        verifier = LedgerTokenVerifier()
        return await verifier.verify_token("wrong")

    assert asyncio.run(verify()) is None
