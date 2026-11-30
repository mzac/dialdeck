#!/bin/sh
# Repeat the video e2e section N times against an already-running isolated stack (issue #83: intermittent stall).
#   BASE_URL=http://localhost:18080 DIALDECK_CONTAINER=... PBX_CONTAINER=... tools/e2e_video_repeat.sh [N]
# N defaults to 10 (or $RUNS). Prints a pass/fail tally and the "video diag" lines of every failed run.
# BASE_URL, DIALDECK_CONTAINER, PBX_CONTAINER, FIXTURES_CONTAINER are passed through by tools/e2e.sh.
# Every e2e run changes the admin password during setup, so each run needs a fresh stack: set E2E_COMPOSE to the
# compose command of the isolated stack (it is reset with `down -v` + `up` before each run). Against the standard
# isolated stack (DIALDECK_CONTAINER=dialdeck-e2e-dialdeck-1) that is the default.
cd "$(dirname "$0")/.."
if [ -z "$E2E_COMPOSE" ] && [ "$DIALDECK_CONTAINER" = "dialdeck-e2e-dialdeck-1" ]; then
  E2E_COMPOSE="docker compose -p dialdeck-e2e -f docker-compose.demo.yml -f tools/docker-compose.e2e.yml"
fi
n="${1:-${RUNS:-10}}"
out="$(mktemp -d)"
pass=0
fail=0
failed=""
i=1
while [ "$i" -le "$n" ]; do
  echo "=== run $i/$n ==="
  if [ -n "$E2E_COMPOSE" ]; then
    $E2E_COMPOSE down -v >/dev/null 2>&1
    $E2E_COMPOSE up -d --wait >/dev/null 2>&1 || echo "stack failed to start"
  fi
  if E2E_ONLY=e2e_video tools/e2e.sh >"$out/run$i.log" 2>&1; then
    pass=$((pass + 1))
    echo "run $i: PASS"
  else
    fail=$((fail + 1))
    failed="$failed $i"
    echo "run $i: FAIL"
  fi
  i=$((i + 1))
done
echo
echo "=== video e2e x$n: $pass passed, $fail failed ==="
for i in $failed; do
  echo "--- run $i: failing checks and video diag ---"
  grep -E "^\s*(FAIL|video diag|video recoveries)" "$out/run$i.log"
done
echo "logs: $out"
[ "$fail" -eq 0 ]
