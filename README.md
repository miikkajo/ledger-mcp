# Ledger MCP

HTTP MCP server that exposes read-only Ascender Ledger reporting data to AI agents.

## Tools

- `ledger_dashboard`
- `ledger_list_servers`
- `ledger_list_hosts`
- `ledger_list_services`
- `ledger_list_packages`
- `ledger_query_facts`
- `ledger_query_changes`
- `ledger_list_jobs`

All tools use parameterized SQL and cap result counts at 1,000 rows.

## Requirements

- Python 3.11+
- Reachable Ledger MySQL database
- A private bearer token

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
LEDGER_DB_HOST=127.0.0.1 LEDGER_DB_USER=ledger LEDGER_DB_PASSWORD=secret \
LEDGER_MCP_TOKEN=replace-me .venv/bin/ledger-mcp
```

The server listens on `0.0.0.0:8080` and MCP is mounted at `/mcp`.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `LEDGER_DB_HOST` | `db` | MySQL host |
| `LEDGER_DB_PORT` | `3306` | MySQL port |
| `LEDGER_DB_NAME` | `ledger` | Database name |
| `LEDGER_DB_USER` | `ledger` | Database user |
| `LEDGER_DB_PASSWORD` | empty | Database password |
| `LEDGER_DB_PASSWORD_FILE` | empty | Secret file for database password |
| `LEDGER_MCP_TOKEN` | empty | Static bearer token |
| `LEDGER_MCP_TOKEN_FILE` | empty | Secret file for bearer token |
| `LEDGER_MCP_ISSUER_URL` | `http://ledger-mcp:8080` | Token issuer metadata URL |
| `LEDGER_MCP_RESOURCE_URL` | `http://ledger-mcp:8080/mcp` | MCP resource URL |
| `MCP_HOST` | `0.0.0.0` | Listen host |
| `MCP_PORT` | `8080` | Listen port |

Prefer secret files in containers rather than environment values.

## OpenCode configuration

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "ledger": {
        "type": "remote",
        "url": "https://ledger.example.com/mcp",
        "oauth": false,
        "headers": {
          "Authorization": "Bearer {env:LEDGER_MCP_TOKEN}"
        }
      }
    }
  }
}
```

## Security

- This first version is read-only.
- The static token is shared infrastructure credential, not Ledger user identity.
- Ledger's database credentials have read access only; the MCP container must not receive write privileges.
- Run MCP on an internal network or protect the ingress with TLS and bearer authentication.
- Do not log MCP arguments or bearer tokens.
