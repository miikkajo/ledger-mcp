#!/usr/bin/env bash
# Usage: deploy/deploy.sh compose|openshift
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

deploy_compose() {
  local engine file=secrets/$NAME.txt sql
  engine=${CONTAINER_ENGINE:-$(command -v docker || command -v podman)} || die "docker or podman is required"
  [[ -s secrets/ledger-mcp-token.txt ]] || die "secrets/ledger-mcp-token.txt is missing"
  # The container user must be able to read the file, so the directory is what restricts access.
  chmod 700 secrets
  if [[ ! -s $file ]]; then
    openssl rand -hex 32 >"$file"
    echo "Generated $file"
  fi
  chmod 644 "$file"
  sql=$(account_sql "$(<"$file")")
  "$engine" exec -i "${LEDGER_DB_CONTAINER:-ledger-db}" mysql <<<"$sql"
  "$engine" compose up -d --build --force-recreate
}

deploy_openshift() {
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
  tar -cf "$archive" --exclude=__pycache__ Dockerfile README.md pyproject.toml uv.lock src
  # Build before applying: an older image cannot serve the TLS that the manifest expects.
  [[ -n $(oc get bc ledger-mcp --ignore-not-found -o name) ]] || oc apply -f deploy/openshift.yaml
  oc start-build ledger-mcp --from-archive="$archive" --follow --wait
  oc apply -f deploy/openshift.yaml
  oc rollout status deployment/ledger-mcp --timeout=5m
}

case $TARGET in
  compose | openshift) "deploy_$TARGET" ;;
  *) die "usage: deploy/deploy.sh compose|openshift" ;;
esac
