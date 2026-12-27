#!/usr/bin/env bash
# Usage: deploy/deploy.sh podman|openshift
set -euo pipefail
cd "$(dirname "$0")/.."

NAME=ledger-mcp-db-password
TARGET=${1:-}

die() { echo "error: $*" >&2; exit 1; }

# Passwords go through stdin or shell builtins only, so they never show up in process listings.
account_sql() {
  [[ $1 =~ ^[A-Za-z0-9_-]{32,}$ ]] || die "the stored $NAME must be 32+ letters, digits, '-' or '_'"
  local sql
  sql=$(<deploy/create-db-user.sql)
  printf '%s\n' "${sql//@PASSWORD@/$1}"
}

deploy_podman() {
  local db=${LEDGER_DB_CONTAINER:-ledger-db} units=${XDG_CONFIG_HOME:-$HOME/.config}/containers/systemd
  local network password sql status
  [[ -n $(podman info --format '{{.Host.NetworkBackendInfo.DNS.Path}}') ]] || die "aardvark-dns is not installed; containers cannot resolve the database name"
  podman secret exists ledger-mcp-token || die "podman secret ledger-mcp-token is missing"
  network=$(podman inspect --type container --format '{{range $name, $_ := .NetworkSettings.Networks}}{{println $name}}{{end}}' "$db" | head -n 1)
  [[ -n $network ]] || die "container $db is not on a named network"
  if ! podman secret exists "$NAME"; then
    openssl rand -hex 32 | tr -d '\n' | podman secret create "$NAME" - >/dev/null
    echo "Generated podman secret $NAME"
  fi
  password=$(podman secret inspect --showsecret --format '{{.SecretData}}' "$NAME")
  sql=$(account_sql "$password")
  podman exec -i "$db" mysql <<<"$sql"

  podman build -t localhost/ledger-mcp:latest .
  mkdir -p "$units/ledger-mcp.container.d"
  cp deploy/quadlet/ledger-mcp.container "$units/"
  printf '[Container]\nNetwork=%s\n' "$network" >"$units/ledger-mcp.container.d/network.conf"
  systemctl --user daemon-reload
  systemctl --user restart ledger-mcp.service
  # Without a token, a healthy server answers 401.
  status=$(curl -s -o /dev/null -w '%{http_code}' --retry 15 --retry-delay 1 --retry-all-errors http://127.0.0.1:8080/mcp) || true
  [[ $status == 401 ]] || die "server is not responding; see: journalctl --user -u ledger-mcp"
  echo "ledger-mcp is running on http://127.0.0.1:8080/mcp"
}

manifest() {
  sed "s/ledger-mcp\.apps\.example\.com/$LEDGER_MCP_HOSTNAME/g" deploy/openshift.yaml
}

deploy_openshift() {
  [[ ${LEDGER_MCP_HOSTNAME:-} =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || die "set LEDGER_MCP_HOSTNAME to the public hostname of the Route"
  local password sql archive
  echo "Deploying to project $(oc project -q) on $(oc whoami --show-server)"
  oc get secret ledger-mcp-token -o name >/dev/null || die "secret ledger-mcp-token is missing"
  if [[ -z $(oc get secret "$NAME" --ignore-not-found -o name) ]]; then
    password=$(openssl rand -hex 32)
    printf %s "$password" | oc create secret generic "$NAME" --from-file="$NAME=/dev/stdin"
  else
    password=$(oc get secret "$NAME" -o "go-template={{index .data \"$NAME\" | base64decode}}")
  fi
  sql=$(account_sql "$password")
  oc exec -i "${LEDGER_DB_TARGET:-svc/db}" -- mysql <<<"$sql"

  # Upload only what the image needs, so local secrets stay out of the build.
  archive=$(mktemp --suffix=.tar)
  trap 'rm -f "$archive"' RETURN
  tar -cf "$archive" --exclude=__pycache__ Containerfile README.md pyproject.toml uv.lock src
  # Build before applying: an older image cannot serve the TLS that the manifest expects.
  [[ -n $(oc get bc ledger-mcp --ignore-not-found -o name) ]] || manifest | oc apply -f -
  oc start-build ledger-mcp --from-archive="$archive" --follow --wait
  manifest | oc apply -f -
  oc rollout status deployment/ledger-mcp --timeout=5m
}

case $TARGET in
  podman | openshift) "deploy_$TARGET" ;;
  *) die "usage: deploy/deploy.sh podman|openshift" ;;
esac
