#!/bin/sh
# Deploy a committed ref (branch/commit) to the local demo stack (project dialdeck-demo), keeping its data.
#   tools/deploy_local.sh waveC        tools/deploy_local.sh main
set -e
REF="${1:-main}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$(mktemp -d /tmp/dialdeck-deploy.XXXXXX)"
trap 'git -C "$REPO" worktree remove --force "$DIR" >/dev/null 2>&1 || rm -rf "$DIR"' EXIT
git -C "$REPO" worktree add --detach "$DIR" "$REF" >/dev/null
SHA="$(git -C "$DIR" rev-parse --short HEAD)"
avail=$(free -m | awk '/^Mem:/{print $7}')
[ "$avail" -lt 900 ] && { echo "only ${avail} MB free; waiting 60 s"; sleep 60; }
GW="$(docker network inspect dialdeck-demo_default --format '{{(index .IPAM.Config 0).Gateway}}' 2>/dev/null || echo 127.0.0.1)"
cd "$DIR"
EXTERNAL_IP="${EXTERNAL_IP:-192.168.0.179}" FORWARDED_ALLOW_IPS="$GW" \
  docker compose -p dialdeck-demo -f docker-compose.demo.yml build --build-arg VERSION="preview-$SHA" dialdeck pbx >/dev/null
EXTERNAL_IP="${EXTERNAL_IP:-192.168.0.179}" FORWARDED_ALLOW_IPS="$GW" \
  docker compose -p dialdeck-demo -f docker-compose.demo.yml up -d --wait dialdeck pbx
echo "deployed $REF ($SHA)"
