#!/bin/sh
# DialDeck container entrypoint (runs under tini). The Kubernetes chart's discover-external-ip init
# container writes `export EXTERNAL_IP=...` to /run/dialdeck/env; source it when present, then run the command.
# Files created under /data and /tmp (database, keys, generated Asterisk config with secrets) are private to this user.
umask 077
if [ -f /run/dialdeck/env ]; then
  . /run/dialdeck/env
fi
exec "$@"
