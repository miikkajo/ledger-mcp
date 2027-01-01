# Ledger MCP

HTTP MCP server that exposes read-only Ascender Ledger reporting data to AI agents.

## Tools

- `ledger_dashboard`
- `ledger_list_servers`
- `ledger_list_hosts`
- `ledger_list_services`
- `ledger_list_packages`
- `ledger_system_facts`: OS, kernel, hostname, uptime and clock
- `ledger_hardware_facts`: platform, CPU, memory, disks and mounts
- `ledger_network_facts`: default route, DNS and interfaces
- `ledger_query_facts`: any other fact, one row per value
- `ledger_query_changes`

All tools use parameterized SQL and cap result counts at 1,000 rows.

The system, hardware and network tools return one nested entry per host, up to 100 hosts (default 25), and set `truncated` when more hosts matched. They keep the commonly used fields, drop the `ansible_` prefix, and skip values left over from earlier fact gatherings. `time` is when the facts were gathered. `hostname` is the name in Ledger; the name the host reports is `ansible_hostname`.

## Requirements

- Python 3.11+
- Reachable Ledger MySQL database
- A private bearer token

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
LEDGER_DB_HOST=127.0.0.1 LEDGER_DB_USER=ledger_mcp LEDGER_DB_PASSWORD=secret \
LEDGER_MCP_TOKEN=replace-me .venv/bin/ledger-mcp
```

The server listens on `0.0.0.0:8080` and MCP is mounted at `/mcp`.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `LEDGER_DB_HOST` | `db` | MySQL host |
| `LEDGER_DB_PORT` | `3306` | MySQL port |
| `LEDGER_DB_NAME` | `ledger` | Database name |
| `LEDGER_DB_USER` | `ledger_mcp` | Database user |
| `LEDGER_DB_PASSWORD` | empty | Database password |
| `LEDGER_DB_PASSWORD_FILE` | empty | Secret file for database password |
| `LEDGER_MCP_TOKEN` | empty | Static bearer token |
| `LEDGER_MCP_TOKEN_FILE` | empty | Secret file for bearer token |
| `LEDGER_MCP_INCLUDE_RESULTS` | `false` | Include raw Ansible results in `ledger_query_changes`; these can contain secrets |
| `LEDGER_MCP_ISSUER_URL` | `http://ledger-mcp:8080` | Token issuer metadata URL |
| `LEDGER_MCP_RESOURCE_URL` | `http://ledger-mcp:8080/mcp` | MCP resource URL |
| `MCP_HOST` | `0.0.0.0` | Listen host |
| `MCP_PORT` | `8080` | Listen port |
| `MCP_ALLOWED_HOSTS` | empty | Extra accepted `Host` values, comma-separated; localhost and the resource URL host are always accepted |
| `MCP_TLS_CERT_FILE` | empty | TLS certificate; set together with the key to serve HTTPS |
| `MCP_TLS_KEY_FILE` | empty | TLS private key |

Prefer secret files in containers rather than environment values.

## Deploy

Create the bearer token first. For OpenShift, use a secret named `ledger-mcp-token` with a key of the same name. For Podman:

```bash
openssl rand -hex 32 | tr -d '\n' | podman secret create ledger-mcp-token -
```

Then run:

```bash
deploy/deploy.sh podman      # rootless, requires Podman 5 and aardvark-dns
LEDGER_MCP_HOSTNAME=ledger-mcp.apps.example.com deploy/deploy.sh openshift   # uses the current oc project
```

The first run generates a random database password and stores it in the `ledger-mcp-db-password` Podman or OpenShift secret. Later runs reuse it. Each run also creates or updates the read-only `ledger_mcp` account, using the database container's local administrator login.

To change the password, delete the secret and deploy again. If the database runs elsewhere, set `LEDGER_DB_CONTAINER` (default `ledger-db`) or `LEDGER_DB_TARGET` (default `svc/db`).

## Podman deployment

The Ledger database container must run under the same user and be reachable as `db` on its network. The script installs the Quadlet unit from `deploy/quadlet/` into `~/.config/containers/systemd/` and joins the database container's network.

```bash
systemctl --user status ledger-mcp
journalctl --user -u ledger-mcp
loginctl enable-linger   # start at boot and keep running after logout
```

## OpenShift deployment

`deploy/openshift.yaml` encrypts traffic to the Route and from the router to the pod. A NetworkPolicy allows inbound traffic only from the router and host network, and outbound traffic only to DNS and port 3306 in the same namespace.

The script replaces the example hostname in the manifest with `LEDGER_MCP_HOSTNAME`, so deploy with the script instead of applying the file directly.

OpenShift issues and renews the pod certificate; restart the pod after a renewal to load it.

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
- The MCP container must use the dedicated `SELECT`-only database account, never Ledger's own credentials.
- Job records are not exposed, and the database account cannot read them. Changes still include the job number.
- Raw Ansible results are omitted by default. Fact values are withheld when the fact name looks sensitive; secrets under other names are not detected.
- Run MCP on an internal network or protect the ingress with TLS and bearer authentication.
- Do not log MCP arguments or bearer tokens.

## License

Licensed under the [Apache License 2.0](LICENSE).
