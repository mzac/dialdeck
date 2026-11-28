#!/bin/sh
# Run the browser end-to-end test against a running demo stack.
set -e
cd "$(dirname "$0")/.."
docker build -q -t dialdeck-e2e -f tools/Dockerfile.e2e tools >/dev/null
# E2E_WEBKIT=1: run the WebKit smoke (tools/e2e_webkit.py) instead of the Chromium suite.
script=e2e.py
[ -n "$E2E_WEBKIT" ] && script=e2e_webkit.py
exec docker run --rm --network host --ipc=host \
  -e BASE_URL -e DIALDECK_CONTAINER -e PBX_CONTAINER -e FIXTURES_CONTAINER -e WEBKIT_USER -e WEBKIT_PASS \
  -v /var/run/docker.sock:/var/run/docker.sock -v "$(command -v docker)":/usr/bin/docker:ro \
  -v "$PWD/tools":/tools -w /tools dialdeck-e2e python $script "$@"
