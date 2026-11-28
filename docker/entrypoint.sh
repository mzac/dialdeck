#!/bin/sh
# DialDeck container entrypoint (runs under tini). The Kubernetes chart's discover-external-ip init
# container writes `export EXTERNAL_IP=...` to /run/dialdeck/env; source it when present, then run the command.
if [ -f /run/dialdeck/env ]; then
  . /run/dialdeck/env
fi
exec "$@"
