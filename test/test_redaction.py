from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from ledger_mcp import server
from ledger_mcp.database import SENSITIVE_FACT, WITHHELD, LedgerRepository


def repository(monkeypatch, rows):
    repo = LedgerRepository()
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    cursor.fetchall.return_value = rows
    connection = MagicMock()
    connection.cursor.return_value = cursor

    @contextmanager
    def connect():
        yield connection

    monkeypatch.setattr(repo, "connection", connect)
    return repo, cursor


@pytest.mark.parametrize("fact", ["ansible_env.HOME", "env", "ansible_local.app", "db_password", "API_KEY", "app.auth_token"])
def test_sensitive_facts_match(fact):
    assert SENSITIVE_FACT.search(fact)


@pytest.mark.parametrize("fact", ["ansible_hostname", "ansible_environment_type", "ansible_locale", "ansible_ssh_host_key_rsa_public"])
def test_ordinary_facts_do_not_match(fact):
    assert not SENSITIVE_FACT.search(fact)


def test_query_facts_withholds_sensitive_values(monkeypatch):
    repo, _ = repository(monkeypatch, [{"fact": "db_password", "data": "x"}, {"fact": "ansible_hostname", "data": "web1"}])
    assert [row["data"] for row in repo.query_facts()] == [WITHHELD, "web1"]


@pytest.mark.parametrize(("setting", "included"), [("", False), ("false", False), ("true", True)])
def test_results_are_opt_in(monkeypatch, setting, included):
    repo, cursor = repository(monkeypatch, [])
    monkeypatch.setattr(server, "repo", repo)
    monkeypatch.setenv("LEDGER_MCP_INCLUDE_RESULTS", setting)
    server.ledger_query_changes()
    assert ("c.res" in cursor.execute.call_args.args[0]) is included
