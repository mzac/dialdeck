# Testing and CI

How DialDeck is tested, in plain language: what runs on every pull request, what runs on `main` and on release tags,
and how the end-to-end suite proves that real calls work. If you are evaluating DialDeck, section 3 is the one that
answers "does it really work". If you are contributing, sections 6 and 7 are the ones you need.

Everything here is read from the actual files: `.github/workflows/ci.yml`, `.github/workflows/docker-publish.yml`,
`.github/dependabot.yml`, `tools/`, `tests/`, `frontend/` and `deploy/`. Where something is not in a workflow, this
page says so.

## 1. Overview

| Layer | What it proves | Where it runs | When |
|---|---|---|---|
| Static checks | Formatting, lint, types, translation keys | `backend`, `frontend` jobs | every PR and push to `main` |
| Unit and API tests | Backend logic, config rendering, isolation, security hardening; frontend logic | `backend`, `frontend` jobs | every PR and push to `main` |
| Chart validation | The Helm chart and the Kubernetes manifests render to valid objects | `chart` job | every PR and push to `main` |
| Image build and vulnerability scan | The Docker image builds and carries no fixable CRITICAL CVE | `image` job (PRs); `build` + `scan` jobs (main, tags) | PR; push to `main`; `v*` tags |
| Dependency review | New dependencies have no high-severity advisories | `dependency-review` job | every PR |
| End-to-end with real calls | The whole stack works: browsers, DialDeck, Asterisk, a demo PBX, real audio and video | `e2e` job | every PR and push to `main` |
| Publish | Scanned image gets its public tags; Helm chart is pushed | `docker-publish.yml` | push to `main`; `v*` tags; manual dispatch |

Two workflows exist. `ci.yml` runs on every pull request and every push to `main`. `docker-publish.yml` runs on
pushes to `main`, on `v*` tags and by hand (`workflow_dispatch`). A new push to a pull request cancels that PR's
older, still-running CI run; runs on `main` always finish.

```mermaid
flowchart LR
  subgraph CI["ci.yml: every PR and every push to main (jobs run in parallel)"]
    backend["backend<br/>black, pytest, pytest BASE_PATH=/dd"]
    frontend["frontend<br/>lint, vitest, i18n:check, build"]
    chart["chart<br/>helm lint + kubeconform, kustomize"]
    e2e["e2e<br/>demo stack + browser phones"]
    image["image (PRs only)<br/>docker build + Trivy gate"]
    depr["dependency-review (PRs only)"]
  end
  subgraph PUB["docker-publish.yml: push to main, v* tags, manual"]
    build["build<br/>multi-arch image pushed by digest, no tag"] --> scan["scan<br/>Trivy SARIF to code scanning,<br/>then gate on fixable CRITICAL"]
    scan --> promote["promote<br/>tag the scanned digest"] --> hchart["chart<br/>helm package + push to ghcr.io"]
  end
```

Nothing in `ci.yml` depends on anything else (there are no `needs:`), so a failure in one job does not hide the
results of the others.

## 2. The CI jobs

Durations are not recorded in the workflow files, so none are claimed here except relative ones: `e2e` is the
longest job (it builds the whole image and then drives browsers through dozens of calls), which is why it starts
immediately instead of waiting for the others.

### backend

```
pip install --require-hashes -r requirements-dev.txt
black --check backend tests
pytest -q
BASE_PATH=/dd pytest -q tests/test_base_path.py tests/test_screening.py tests/test_contacts.py tests/test_policy.py
```

Python 3.15. A `black` failure means unformatted code (line length 120; run `black backend tests`). A pytest
failure is a real regression: see section 4 for what the tests cover. The last command re-runs the sub-path,
screening, contacts and policy tests with the app mounted under `/dd`, to prove hosting under a URL prefix works.
No Asterisk is needed: tests set `ASTERISK_ENABLED=false`.

### frontend

```
npm ci
npm run lint        # oxlint --max-warnings 54
npm test            # vitest run
npm run i18n:check  # node scripts/check-i18n.mjs
npm run build       # tsc --noEmit && vite build
```

Node 26. Lint fails on any error and also when warnings exceed the cap of 54 (a ratchet: new code must not add
warnings; lower the number when you remove some). The build step includes the TypeScript typecheck.

### chart

Installs Helm v4.3.2 and kubeconform v0.8.0, then:

- `helm lint --strict deploy/helm/dialdeck` and `helm template` piped into `kubeconform -strict -kubernetes-version 1.27.0`, once with the default values and once for every file in `deploy/helm/dialdeck/examples/*.yaml` (aks, eks, gke, hostnetwork, k3s, nodeport, talos-metallb);
- `kubectl kustomize` of `deploy/kubernetes` and `deploy/kubernetes-loadbalancer` piped into kubeconform.

A failure means the chart (or its `values.schema.json`) no longer produces valid Kubernetes objects for a
platform example. This validates the manifests statically; the workflows do not install the chart into a cluster.

### image (pull requests only)

`docker build --build-arg VERSION=pr-<number> -t dialdeck:pr .`, then a Trivy scan with `severity: CRITICAL`,
`ignore-unfixed: true`, `exit-code: 1`. It fails if the image does not build or contains a CRITICAL vulnerability
that has a fix available. On `main` the same gate runs inside the publish pipeline instead.

### dependency-review (pull requests only)

`actions/dependency-review-action` with `fail-on-severity: high`: a PR that adds or bumps a dependency to a version
with a known high or critical advisory fails.

### e2e

```
docker compose -f docker-compose.demo.yml up -d --build --wait
tools/e2e.sh
```

On failure the compose logs are printed; screenshots from `tools/out/` are always uploaded as the
`e2e-screenshots` artifact (download it from the run page to see what the browsers saw). Details in section 3.

### Publish pipeline (`docker-publish.yml`)

| Job | What it does |
|---|---|
| `build` | Builds the multi-arch image (linux/amd64 and linux/arm64) with SBOM and max-mode provenance, and pushes it **by digest only**. No tag exists yet, so nobody can pull an unscanned `:latest` or `:edge`. |
| `scan` | Trivy on that exact digest. First a HIGH+CRITICAL report (fixable only) is uploaded as SARIF to the repository's code scanning (never fails). Then the gate: fixable CRITICAL fails the run. |
| `promote` | Only if the scan passed: attaches the public tags to the scanned digest with `docker buildx imagetools create`. |
| `chart` | After promotion: `helm package` and push to `oci://ghcr.io/<owner>/charts`. |

Tags: pushes to `main` give `:edge` and `:sha-xxxxxxx`; a `v*` tag gives `:X.Y.Z`, `:X.Y` and, unless it is a
pre-release (contains `-`), `:latest`. The chart is versioned `X.Y.Z` for a tag, and `<chart version>-edge.<run>`
(appVersion `edge`) for `main`.

Hardening of the pipeline itself:

- Every job is guarded by `if: github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v')`, so a manual
  `workflow_dispatch` from another branch can never publish tags or charts.
- Checkout in jobs that hold `packages: write` uses `persist-credentials: false`.
- **Recommended tag ruleset (set in GitHub, Settings > Rules > Rulesets; it cannot be committed):** target tags `v*`,
  enforcement Active, rules *Restrict creations*, *Restrict updates* and *Restrict deletions* (bypass: the maintainers
  team only), plus *Require signed commits*. Also add a branch ruleset for `main` (require PR + the CI checks) and, under
  Settings > Environments, consider a `release` environment with required reviewers. Without this, anyone with write
  access can push a `v*` tag and publish `:latest`.
- Python dependencies are locked with hashes (`requirements.txt`, `requirements-dev.txt`, compiled from the `.in` files
  with `uv pip compile --generate-hashes`); installs use `--require-hashes`, so a tampered or substituted package fails the build.

## 3. The end-to-end suite

This is the part that shows a build really makes and receives calls. It is a Python Playwright script
(`tools/e2e.py` plus one module per area) driving real browsers against a real stack.

### How the stack is assembled

```mermaid
flowchart LR
  A["Chromium: alice<br/>(1001)"] -- "HTTPS/WebSocket + WebRTC" --> D
  B["Chromium: bob<br/>(1002)"] -- "WebRTC" --> D
  C["Chromium: carol<br/>(1003, added by the call modules)"] -.-> D
  subgraph Docker
    D["DialDeck container<br/>FastAPI + React + Asterisk"] -- "SIP + RTP" --> P["demo PBX<br/>(plain Asterisk, demo/pbx)"]
    F["fixtures (optional)<br/>CardDAV + LDAP"] -.-> D
  end
```

- **DialDeck**: the real image, built from the repo `Dockerfile` by `docker-compose.demo.yml`.
- **Demo PBX** (`demo/pbx/`): a stock Asterisk with extensions 1001 to 1004 that ring each other, plus test
  numbers: `600` echo, `601` 1 kHz tone, `602` reads DTMF digits and logs `DTMF received: <digits>`.
- **Fixtures container** (`demo/fixtures/`, compose profile `fixtures`, about 30 MB): a throwaway HTTPS CardDAV
  server and an LDAP server (StartTLS and LDAPS) with a generated CA, for the directory checks. Off by default.
- **Test runner**: `tools/e2e.sh` builds `tools/Dockerfile.e2e` (Playwright 1.65.2 image), mounts the Docker socket
  and the docker CLI so the script can `docker exec` into DialDeck and the PBX, and runs `python e2e.py` on the host
  network.
- **Browsers**: headless Chromium with a fake microphone (a continuous 440 Hz tone generated by the script) and a
  fake camera (Chromium's moving test pattern). Phones use a 390x844 viewport with touch; one desktop-size page is
  used at the end. Contexts: **alice** (1001, the admin, created through the first-run login and forced password
  change), **bob** (1002), and **carol** (1003, created by `e2e_calls`).

### How a "real call" is proven

The script never trusts the UI alone. It combines:

| Evidence | Example |
|---|---|
| WebRTC stats from the browser (`window.dialdeck.stats()`) | Echo call to 600: `bytesSent` and `bytesReceived` both above 5000; after a transfer, hold or network drop, received bytes must still be *growing* between two samples. |
| Video stats | `framesDecoded` increasing (and bytes received increasing) on both sides; frames stop when the camera is turned off and resume after. |
| Asterisk state inside the DialDeck container (`ast -rx ...`) | `pjsip show registrations` says Registered; `core show channels` lists the expected legs; codec check (browser leg Opus, PBX leg G.711); no extra channels created after a network recovery. |
| The PBX's log | Alice types `4242#` on the keypad to extension 602; the PBX log must contain `DTMF received: 4242` (proves RFC 4733 DTMF arrives upstream). |
| PBX-originated calls | The script tells the PBX to originate a call to 1001 and checks the browser rings and receives audio. |
| UI roles and labels | Incoming dialog with caller ID, Hang up button, banners, badges. |
| Server API | The same calls the UI makes, for setup (users, policy) and for authorization checks (403/404 for non-admins and other users). |

Each assertion is recorded as `PASS`/`FAIL` with detail, screenshots go to `tools/out/`, and the process exits
non-zero if any check failed.

### Order of the run

`e2e.py` first covers first-run login, adding the account, upstream registration, the echo call, DTMF, a second
user, settings and ringtones, then calls the modules below in a fixed order (they share state: alice, bob and
carol), then the remaining screens and a desktop-size page. `e2e_i18n` runs last because it switches bob to a
pseudo-RTL locale and back.

### Modules

**Core flow (in `e2e.py` itself):** first-run login and forced password change; browser leg and PBX leg register;
echo call with two-way audio; Opus on the browser leg and G.711 on the PBX leg; DialDeck's own echo test (`*7979`);
dial rules (`+1600` reaches the PBX as `600`); DTMF to the PBX; admin settings; ringtones (choose, upload, delete);
alice calls bob with caller ID and ringtone; hold and resume; same account on a second device (both ring, either
can answer); callee offline (keeps ringing until the phone comes online); inbound call from the PBX; server-side
call history; tabs in the URL (reload and back); remaining screens.

| Area | Module | What it proves |
|---|---|---|
| Calls and audio | `e2e_calls` | Call waiting banner, Hold and answer, End and answer, Swap; a third phone, carol (1003). Media must be growing after each action. |
| | `e2e_audio` | Mic level meter, "you are muted" reminder, push-to-talk (Space), analyser cleanup. |
| | `e2e_dialing` | Pause and wait digits (`602,4242#`, `;`), sent-tones display, long-press tones, long-press 1 dials voicemail, line chosen for one call. |
| | `e2e_ring` | The "Why didn't it ring?" checklist (registration, Do Not Disturb and its fix action) and the network test. |
| | `e2e_network` | Going offline mid-call: "Reconnecting" overlay, ICE restart on the same call with no extra Asterisk channels (or an accepted "Call back" fallback); tab freeze and resume re-registers. |
| Transfer and conference | `e2e_calls2` | Attended transfer (alice and carol connected with audio, bob freed), cancelling a consult call, local 3-way merge, and the `/ws-sip` Replaces guard. |
| Video | `e2e_video` | Per-account video toggle, Asterisk allows video on all legs, video call with pictures both ways, codec recorded, camera off/on, answer audio-only then upgrade mid-call, video call to an audio-only target stays audio. |
| Contacts and directories | `e2e_contacts` | Contacts CRUD, search by name and number, call button, incoming call shows the contact name. |
| | `e2e_contacts2` | vCard import (folded and quoted-printable cards), duplicate detection, export, per-contact ringtone. |
| | `e2e_search` | Dialer T9 suggestions, global search, "Call back" chip after a missed call. |
| | `e2e_directory` | Household directory (admin writes, read-only for users), opt-in user directory, quick-call, duplicate merge. |
| | `e2e_carddav` | CardDAV sync from the fixtures container; password never returned by the API; synced contact shown on the incoming call. **Needs fixtures.** |
| | `e2e_ldap` | LDAP settings, test connection, search for a name, wildcard cannot dump the directory, non-admin gets 403. **Needs fixtures.** |
| Call policy | `e2e_screening` | Call screening enforced in the callee's own dialplan context (browser never rings). |
| | `e2e_policy` | Admin allow-list for bob: disallowed number refused with a message, allowed number rings; policy reset afterwards. |
| Accounts, settings, admin | `e2e_lines` | Several accounts per user, distinct auto colours, line chip and sheet, `#more` redirect to `#settings`. |
| | `e2e_devices` | New sign-in banner, device and session list, revoking a session (401, back to login). |
| | `e2e_provision` | Sign-in link (QR), single use, invites for new users, revoked links, non-admins do not see invites. |
| | `e2e_logs` | Admin Asterisk log viewer with live stream; non-admin gets 403/404; no digest nonces in the viewer. |
| | `e2e_ux` | Recents: date headers, filters, delete with Undo, no horizontal overflow. |
| PWA and OS integration | `e2e_pwa` | Manifest shortcuts and share target, `?share=` prefill, tab title during ringing and calls, return bar Mute and Hang up. |
| i18n | `e2e_i18n` | Pseudo-RTL locale: `dir="rtl"`, mirrored tab bar, keypad stays left-to-right, language persists, date formats change. Uses roles, ids and geometry, not labels. |
| WebKit | `e2e_webkit` | Standalone Safari-engine smoke: see below. Not part of `e2e.py`. |

### Fixtures, WebKit and sub-path: what runs in CI and what does not

| Extra | In CI? | Detail |
|---|---|---|
| Fixtures (`e2e_carddav`, `e2e_ldap`) | **No** | The CI `e2e` job starts only the plain demo stack, `FIXTURES_CONTAINER` is unset, and `e2e.py` prints `SKIP e2e_carddav / e2e_ldap`. The server-side parts are covered by pytest (fake CardDAV server, in-process LDAP codec and fixture), but the browser flow against a real CardDAV/LDAP server runs only locally. |
| WebKit smoke (`E2E_WEBKIT=1 tools/e2e.sh`) | **No** | Local only. Signs in at 390 px, checks "Ready", every tab opens without console errors, and tries an echo call to `*7979`, reporting SKIP (not FAIL) when WebKit has no fake microphone. Needs the Chromium run first (it creates the user). |
| Sub-path hosting (`BASE_PATH=/dd`) | **Backend only** | CI runs four pytest files under `BASE_PATH=/dd`. There is no browser run against a sub-path in the workflow; `e2e_webkit.py` accepts a `BASE_URL` with a prefix, so a manual browser check is possible, but nothing automates it. |
| Isolated stack (`tools/docker-compose.e2e.yml`) | Not needed | CI uses the plain demo compose on port 8080. The overlay (port 18080, RTP 11000-11099, project `dialdeck-e2e`) is for running e2e on a machine that already has a demo stack. |

## 4. Unit and API tests

### Backend (pytest, `tests/`)

Tests run without Asterisk, with a temporary database per test. They exercise the FastAPI app in-process (httpx
`ASGITransport`) and the pure functions that generate Asterisk config.

| Category | Files | What they check |
|---|---|---|
| Config rendering and dialplan isolation | `test_render.py` (with `snapshots/pjsip_profile_1.conf`), `test_policy.py`, `test_screening.py`, `test_video.py` | Profile A cannot reach profile B's trunk; outbound `Dial()` uses only the filtered number; special extensions (`h`, `i`, `t`) never dial; upstream password appears only in the upstream auth section; escaping of `;` and newlines; dial rules, policy and screening render only inside the profile's own contexts; video codecs only for opted-in profiles; a snapshot of a full rendered profile. |
| API, auth and ownership | `test_api.py`, `test_contacts.py`, `test_directory.py`, `test_history.py`, `test_line_color.py`, `test_devices.py`, `test_provision.py`, `test_ringtones.py`, `test_prefs_locale.py`, `test_logs.py` | Login, sessions, throttling, per-user data, 404 for other users' IDs, validation and limits. |
| Hardened network clients | `test_netguard.py`, `test_carddav.py`, `test_ldapmin.py`, `test_ldapdir.py` | See section 5. |
| Settings, ops and migrations | `test_settings.py`, `test_ops.py`, `test_migrations.py`, `test_asterisk_log_soften.py`, `test_dnssrv.py`, `test_sipsrv.py` | Runtime settings and env locking; backup, OIDC and operations; a fresh database is stamped without running migrations, an old one is upgraded, backed up once and idempotently; `add_column` is safe when a column or table is missing; DNS SRV (crafted responses: compression, loops, truncation, NXDOMAIN), RFC 2782 target choice, `outbound_proxy` rendered only when SRV is used. |
| Sub-path hosting | `test_base_path.py`, `test_base_path_cookies.py` | HTTP and WebSocket under `BASE_PATH`, default `/` unchanged, stale cookie cleanup, OIDC redirect default. Run twice in CI. |
| WebSocket and push | `test_ws_guard.py`, `test_push.py` | A browser may only name SIP dialogs it has seen (Replaces guard); Web Push encryption (RFC 8291) decrypts with the receiver's keys; subscriptions are per user. |
| Other backend rounds | `test_round2_backend.py` | Push clearing, per-profile settings, voicemail, setup checks. |

### Frontend (Vitest, `frontend/src/**/*.test.ts`)

Run in a plain Node environment (`vitest.config.ts`), with no browser. They cover the logic that does not need a
DOM: DTMF and tone generation (`phone/dtmf`, `phone/tones`), the call hook logic (`phone/hooks`), dial strings and
rules (`dialParam`, `dialRules`), T9 matching, contact helpers, SIP error mapping, number formatting, push helpers,
QR encoding, the sub-path helper (`base`) and the i18n runtime. UI behavior is covered by the e2e suite instead.

### Static checks

| Check | Command | Notes |
|---|---|---|
| black | `black --check backend tests` | Line length 120. |
| oxlint | `npm run lint` (`oxlint --max-warnings 54`) | Warnings are capped, not tolerated forever. |
| TypeScript | `npm run build` (`tsc --noEmit && vite build`) | Typecheck is part of the build. |
| i18n keys | `npm run i18n:check` | `scripts/check-i18n.mjs` collects every key used in `src/` (the first argument of `t()`/`tRich()` and namespaced string literals) and compares with `src/i18n/en/*.json`. Undefined keys and placeholder mismatches fail; unused keys are warnings (`--strict` makes them fail, CI does not use it). |

## 5. Security-related checks

| Check | Where | What it does |
|---|---|---|
| Trivy gate | `image` job (PRs); `scan` job (main, tags) | Fixable CRITICAL vulnerabilities fail. Unfixed ones are ignored. |
| Code scanning report | `scan` job | HIGH+CRITICAL fixable findings are uploaded as SARIF (category `trivy-image`) to the Security tab; never fails the run. |
| Scan before tag | `docker-publish.yml` | The image is pushed by digest, scanned, and only then tagged. |
| Dependency review | `dependency-review` job | PRs that add dependencies with high-severity advisories fail. |
| Pinned actions | all workflows | Every `uses:` is pinned to a commit SHA with the version in a comment. Pinned dependency and image versions are a project rule (CLAUDE.md). |
| Least privilege | workflows | `contents: read` by default; `packages: write` and `security-events: write` only on the jobs that need them. |
| Dependabot | `.github/dependabot.yml` | Weekly, one grouped PR per ecosystem: pip (`/`), npm (`/frontend`), GitHub Actions (`/`), Docker (`/`, `/demo/pbx`, `/tools`). Each PR runs the full CI above. |
| netguard (SSRF) | `tests/test_netguard.py` | Allowlist required (empty means off); loopback, link-local and private ranges blocked unless opted in; the vetted IP is pinned and the second DNS lookup never happens (rebinding); redirects re-vetted, cross-origin and https-to-http refused; size, time and 1xx/303 caps; URL credentials. |
| CardDAV XML hardening | `tests/test_carddav.py` | XML with a DOCTYPE or entity declarations (including UTF-16 encoded) is rejected. |
| LDAP parser | `tests/test_ldapmin.py`, `tests/test_ldapdir.py` | The hand-written BER codec is fed a list of malformed PDUs (truncated, bad lengths) and malformed RFC 4515 filters that must raise, plus StartTLS and bind logic; the directory layer checks settings validation, cache, rate limit and that wildcard queries cannot dump the directory. |
| Isolation | `tests/test_render.py` and others | The rules in CLAUDE.md: no shared contexts, escaping, 404 for foreign IDs. |

## 6. Running everything locally

From the repo root (these are the commands in `CLAUDE.md`):

```bash
docker build -t dialdeck-dev -f Dockerfile.dev .                       # once: test image (Python 3.15)
docker run --rm -v $PWD:/src dialdeck-dev pytest -q                    # backend tests
docker run --rm -v $PWD:/src -u $(id -u) dialdeck-dev black backend tests   # format

cd frontend && npm ci
npm run lint && npm test && npm run i18n:check && npm run build       # build writes ../static

docker compose -f docker-compose.demo.yml up -d --build --wait         # full stack + demo PBX on :8080
tools/e2e.sh                                                           # browser phones place real calls
```

Notes:

- **Vitest needs Node 21 or newer** (CI uses Node 26). On an older host run the frontend checks in a container, for
  example `docker run --rm -v $PWD/frontend:/app -w /app node:26.13.1-alpine3.24 sh -c "npm ci && npm test"`.
- **Run only one e2e stack per machine.** The demo stack publishes fixed ports (8080, 5060, UDP 10000-10099), and
  the suite drives containers by name. If a demo stack is already up, use the isolated overlay instead:
  ```bash
  docker compose -p dialdeck-e2e -f docker-compose.demo.yml -f tools/docker-compose.e2e.yml up -d --build --wait
  BASE_URL=http://localhost:18080 DIALDECK_CONTAINER=dialdeck-e2e-dialdeck-1 PBX_CONTAINER=dialdeck-e2e-pbx-1 tools/e2e.sh
  ```
- **Start from a clean stack** (`docker compose -f docker-compose.demo.yml down -v`) when you re-run: the suite
  expects the first-run admin login.
- **Directory fixtures:** add `--profile fixtures` and `-f tools/docker-compose.fixtures.yml` to the compose command
  (see the header of that file) and set `FIXTURES_CONTAINER=dialdeck-e2e-fixtures-1`. That overlay allows private
  network targets: never use it for a real deployment.
- **WebKit smoke:** run the Chromium suite first, then `E2E_WEBKIT=1 tools/e2e.sh`.
- **Debugging:** `LOG_LEVEL=DEBUG docker compose -f docker-compose.demo.yml up -d` shows Asterisk call steps;
  `docker exec dialdeck-demo-dialdeck-1 ast -rx "pjsip show registrations"`. Screenshots and per-page browser
  console logs are in `tools/out/`.

## 7. Adding a test

**A new e2e module** (`tools/e2e_<area>.py`):

1. Expose `def checks(browser, alice, bob, mod) -> None`. `mod` is the `e2e` module: use `mod.check(name, ok, detail)`,
   `mod.stats(page)`, `mod.api(page, method, path, body)`, `mod.ast(cmd)`, `mod.new_page`, `mod.login`,
   `mod.wait_ready`, `mod.shot` so results land in one list.
2. Assume alice (1001, admin) and bob (1002) are signed in and idle on the dialer, and leave them that way.
3. Select by role, `aria-label` or id (`get_by_role`, `get_by_label`), not by visible English text where an
   accessible name exists; the UI is translated, and `e2e_i18n` switches locales.
4. Prove calls with evidence: growing media stats, Asterisk channel or registration state, PBX log, not just a visible
   button. Poll with a timeout rather than a fixed sleep where you can.
5. Undo what you changed (policy, settings, users, extra pages) in a `finally` block so later modules start clean.
6. Register it in `tools/e2e.py` `main()`: import and call it at the right place in the order, and if it needs the
   fixtures container guard it with `FIXTURES_CONTAINER` like `e2e_carddav`.

**A new pytest file** (`tests/test_<area>.py`): use the `app` and client fixtures from `tests/conftest.py`
(temporary database, Asterisk disabled). Test ownership (another user's ID returns 404), validation, and for
anything that reaches Asterisk config, escaping and that it renders only inside the profile's own contexts.

**Frontend:** put pure logic in `src/lib` or `src/phone` with a `*.test.ts` next to it. Every user-visible string
goes through `t()` with its key added to `src/i18n/en/*.json`; keep `npm run i18n:check` green, and do not let
`npm run lint` exceed its warning cap.

**CI or test changes:** update this page (a rule in `CLAUDE.md`).

## Known gaps

- The browser flows against real CardDAV and LDAP servers (`e2e_carddav`, `e2e_ldap`) are not run in CI.
- The WebKit smoke is local only, and its media check is soft.
- No browser run under `BASE_PATH`; only the backend is tested with a prefix.
- The Helm chart is validated statically (lint, schema, kubeconform) but is not installed into a cluster in CI.
- Only Chromium is used for call tests; Firefox is not tested.
- `README.md` says e2e "runs in CI on every push"; it also runs on every pull request, and the fixture modules are skipped there.
