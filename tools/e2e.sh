#!/bin/sh
# Run the browser end-to-end test against a running demo stack.
set -e
cd "$(dirname "$0")/.."
docker build -q -t dialdeck-e2e -f tools/Dockerfile.e2e tools >/dev/null
exec docker run --rm --network host --ipc=host \
  -e BASE_URL -e DIALDECK_CONTAINER -e PBX_CONTAINER \
  -v /var/run/docker.sock:/var/run/docker.sock -v "$(command -v docker)":/usr/bin/docker:ro \
  -v "$PWD/tools":/tools -w /tools dialdeck-e2e python e2e.py "$@"
