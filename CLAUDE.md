# CLAUDE.md

Guidance for AI coding agents working in this repo.

DialDeck: a SIP phone in the browser. FastAPI + React + a hidden Asterisk gateway, one container.
Read `docs/architecture.md` first.

## Commands
```bash
docker build -t dialdeck-dev -f Dockerfile.dev .                       # once: test image (Python 3.15)
docker run --rm -v $PWD:/src dialdeck-dev pytest -q                    # backend tests (no Asterisk needed)
docker run --rm -v $PWD:/src -u $(id -u) dialdeck-dev black backend tests   # format (line length 120)
cd frontend && npm ci && npm run build                                 # typecheck + build → ../static
cd frontend && npm test -- --run                                     # Vitest unit tests (src/**/*.test.ts)
cd frontend && npm run lint                                            # oxlint, --max-warnings baseline (57); don't add warnings
cd frontend && npm run i18n:check                                      # every t() key defined in src/i18n/en/*.json
E2E_WEBKIT=1 tools/e2e.sh                                              # optional Safari-engine smoke (tools/e2e_webkit.py)
docker compose -f docker-compose.demo.yml up -d --build --wait         # full stack + demo PBX on :8080
tools/e2e.sh                                                           # two browser phones place real calls
LOG_LEVEL=DEBUG docker compose -f docker-compose.demo.yml up -d        # Asterisk call steps in the logs
docker exec dialdeck-demo-dialdeck-1 ast -rx "pjsip show registrations"
```

## Rules
- The browser never gets the upstream SIP password. Only `/api/profiles/{id}/webrtc` creds for its own `pN-web` leg.
- One dialplan context pair per profile. No shared contexts, no `include`, no cross-context `Goto`. Keep the isolation tests passing.
- Every profile value that reaches an Asterisk config must be validated in `schemas.py` *and* go through `render.esc()`.
- Special extensions (`h`, `i`, `t`) need exact matches in every generated context, or the catch-all pattern re-runs `Dial()`.
- Pin `from_domain` on browser endpoints. Asterisk's default is the hostname (container ID), which SIP.js rejects when it starts with a digit.
- `BASE_PATH` (sub-path hosting): never hard-code a leading "/" in frontend URLs; use `apiUrl()` / `wsUrl()` / `absUrl()` from `lib/base.ts`. The proxy forwards the prefix unchanged.
- Server-side outbound connections (CardDAV, LDAP, anything that dials a user- or admin-supplied host) go only through `backend/netguard.py` (`fetch` / `check_host`). No `httpx`/`socket` to such hosts elsewhere.
- Asterisk listens on 127.0.0.1 only (HTTP/WS, AMI). The app is the only way in.
- Generated config with secrets lives in `ASTERISK_RUN_DIR` (/tmp), never in /data.
- Users only ever see their own or admin-shared profiles (`accessible_profile()`, never a raw `owner_id` check); non-members get 404 (not 403).
- Not a PBX: no voicemail server, queues, ring groups or recording without a deliberate decision. Video is a per-profile opt-in: Asterisk passes VP8/H.264 through and never transcodes it.
- Migrations: append a function to `MIGRATIONS` in `backend/migrations/` (use the `add_column` helper, keep it idempotent). Never edit or reorder old ones.
- Settings: runtime-configurable values live in `backend/settings.py` `SPECS`; env wins and locks the field.
- UI: mobile first. Use Tailwind theme tokens (`bg-surface-2`, `text-muted`, `accent`…) so both themes work. Test at 390px wide.
- When adding or changing tests or CI jobs, update docs/testing.md.
- Pin every dependency and image to an exact, current version. Dependabot groups updates weekly.
