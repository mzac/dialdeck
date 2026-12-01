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
| End-to-end with real calls | The whole stack works: browsers, DialDeck, Asterisk, a demo PBX, real audio and video, CardDAV and LDAP | `e2e` job, four parallel shards | every PR and push to `main` |
| Browser smokes | Safari engine (WebKit) smoke; the app under `BASE_PATH=/dd` in a real browser | `smoke-webkit`, `smoke-basepath` jobs | every PR and push to `main` |
| Kubernetes install | The Helm chart installs into a kind cluster, the pod gets Ready, `/ready` and `/api/version` answer | `kind` job | every PR and push to `main` |
| Publish | Scanned image gets its public tags; Helm chart is pushed | `docker-publish.yml` | push to `main`; `v*` tags; manual dispatch |

Two workflows exist. `ci.yml` runs on every pull request and every push to `main`. `docker-publish.yml` runs on
pushes to `main`, on `v*` tags and by hand (`workflow_dispatch`). A new push to a pull request cancels that PR's
older, still-running CI run; runs on `main` always finish.

```mermaid
flowchart LR
  subgraph CI["ci.yml: every PR and every push to main or release/* (jobs run in parallel)"]
    backend["backend x3 shards<br/>black, pytest"]
    bpath["backend-basepath<br/>pytest BASE_PATH=/dd"]
    frontend["frontend<br/>lint, vitest, i18n:check, build"]
    chart["chart<br/>helm lint + kubeconform, kustomize"]
    e2e["e2e x4 shards<br/>demo stack + browser phones"]
    smoke["smoke-webkit, smoke-basepath"]
    kind["kind<br/>helm install into a cluster"]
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

Every job starts at once and the long ones are split into parallel shards (`strategy.matrix`, `fail-fast: false`),
so the run takes about as long as its slowest shard. Image builds use the GitHub Actions layer cache
(`docker/build-push-action` with `cache-from: type=gha`). Before sharding, `backend` took about 9 minutes
(pytest alone 7.5) and `e2e` about 11; see the PR that introduced the shards for the measured numbers.

### backend and backend-basepath

```
pip install --require-hashes -r requirements-dev.txt
black --check backend tests                          # shard 1 only
pytest -q --durations=15 $(python tools/pytest_shard.py <1|2|3> 3)
BASE_PATH=/dd pytest -q tests/test_base_path.py tests/test_screening.py tests/test_contacts.py tests/test_policy.py   # backend-basepath job
```

`tools/pytest_shard.py` splits `tests/` into three groups balanced by number of test functions (a new test file lands in a
group automatically; weight a slow file in `WEIGHT` after reading the `--durations` list in the log). Python 3.15. A `black` failure means unformatted code (line length 120; run `black backend tests`). A pytest
failure is a real regression: see section 4 for what the tests cover. The last command re-runs the sub-path,
screening, contacts and policy tests with the app mounted under `/dd`, to prove hosting under a URL prefix works.
No Asterisk is needed: tests set `ASTERISK_ENABLED=false`.

Backend shard 1 also runs the licence gate: `python tools/licenses.py check --requirements requirements.txt --lock frontend/package-lock.json`. It fails on a Python or web-app dependency with an unknown licence or one that isn't on the allowlist; the image build runs the same script (`build` mode) over the installed Alpine packages too, where problems are only warnings so a security rebuild can't break. To fix a failure, set the licence in `OVERRIDES` in `tools/licenses.py`, or extend the allowlist in the same change. `tools/license-texts/` holds the bundled SPDX licence texts used for OS packages (Alpine ships none).

### frontend

```
npm ci
npm run lint        # oxlint --max-warnings 38
npm test            # vitest run
npm run i18n:check  # node scripts/check-i18n.mjs
npm run build       # tsc --noEmit && vite build
```

Node 26. Lint fails on any error and also when warnings exceed the cap of 38 (a ratchet: new code must not add
warnings; lower the number when you remove some). The build step includes the TypeScript typecheck.

### chart

Installs Helm v4.3.2 and kubeconform v0.8.0, then:

- `helm lint --strict deploy/helm/dialdeck` and `helm template` piped into `kubeconform -strict -kubernetes-version 1.27.0`, once with the default values and once for every file in `deploy/helm/dialdeck/examples/*.yaml` (aks, eks, gke, hostnetwork, k3s, nodeport, talos-metallb);
- `kubectl kustomize` of `deploy/kubernetes` and `deploy/kubernetes-loadbalancer` piped into kubeconform.

A failure means the chart (or its `values.schema.json`) no longer produces valid Kubernetes objects for a
platform example. This validates the manifests statically; the `kind` job below installs it for real.

### image (pull requests only)

`docker build --build-arg VERSION=pr-<number> -t dialdeck:pr .`, then a Trivy scan with `severity: CRITICAL`,
`ignore-unfixed: true`, `exit-code: 1`. It fails if the image does not build or contains a CRITICAL vulnerability
that has a fix available. On `main` the same gate runs inside the publish pipeline instead.

### dependency-review (pull requests only)

`actions/dependency-review-action` with `fail-on-severity: high`: a PR that adds or bumps a dependency to a version
with a known high or critical advisory fails.

### e2e (four shards)

Each of the four matrix jobs builds the images through `.github/actions/stack` (buildx with the Actions layer cache;
`tools/docker-compose.ci.yml` makes compose use those images), starts its own stack with the fixtures overlay and runs

```
E2E_SHARD=<i>/4 tools/e2e.sh
```

`E2E_SHARD=i/n` makes `tools/e2e.py` always run the setup that creates alice and bob (about 100 s), then only the
sections assigned to shard i. Assignment is the `ASSIGN` dict in `tools/e2e.py` (module or inline-section name to shard
number); a module not listed lands on a shard by a stable hash, so a new module runs somewhere without any edit. Every
section prints `TIME  <name>  <seconds>`, and the end of the log has a sorted timing table: use it to rebalance
`ASSIGN`. Each shard exits non-zero on any FAIL, repeats the failures at the end and prints `shard i/n: X/Y checks
passed`. Without `E2E_SHARD` the whole suite runs in the original order. Screenshots and console logs are uploaded as
`e2e-shard-<i>`; on failure the compose logs are printed. The shard split trades one setup per shard for wall-clock
time: run it locally with the same variable to reproduce a shard.

### smoke-webkit and smoke-basepath

Both bring up a stack, run `tools/smoke_setup.py` (stdlib HTTP: first-run password change and the 1001 line), then
`E2E_WEBKIT=1 tools/e2e.sh` (`tools/e2e_webkit.py`). `smoke-webkit` uses Playwright WebKit at the root; its echo call
stays a SKIP when WebKit has no fake microphone. `smoke-basepath` starts the stack with `BASE_PATH=/dd`
(`tools/docker-compose.basepath.yml`) and runs the same smoke in Chromium with a fake microphone
(`SMOKE_BROWSER=chromium`), so sign-in, every tab, WebSocket registration and an echo call (a hard check there) all
go through the `/dd` prefix.

### kind

Builds the image, creates a kind cluster (kind and kubectl pinned and checksum-verified, node image pinned by digest),
loads the image and `helm install`s the chart with `networking.mode=nodePort`, an RTP range inside 30000-32767 and a
secret key. It waits for the pod to be Ready, then checks `/ready` and `/api/version` through `kubectl port-forward`.
A second release uses `networking.mode=loadBalancer` with `autoDiscoverExternalIP=true`; kind has no load balancer
controller, so the job patches the media Service status with an address and checks that the init container writes
`EXTERNAL_IP=<that address>` and the pod becomes Ready. Pod logs and `describe` are printed on failure.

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
- **Test runner**: `tools/e2e.sh` (with `E2E_SHARD=i/n` for one shard) builds `tools/Dockerfile.e2e` (Playwright 1.65.2 image), mounts the Docker socket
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

Media and stats checks never rely on a fixed sleep: `wait_media`, `grows` and `wait_until` in `tools/e2e.py` poll with
generous deadlines (counter must really grow, frames must really decode). Negative checks (frames stop when the camera
is off, a blocked call never rings) keep a fixed window but a tolerant one. Expect timeouts are at least 15 s because
the CI runners have two vCPUs. The in-app stats (`window.dialdeck.stats()`) include video keyframe, PLI/FIR and loss
counters that the video module prints when a stream stalls. Note that Asterisk forwards a receiver's PLI to the sender as
an RTCP FIR, so on the sending side look at `firReceived`, not `pliReceived`.

`tools/e2e_video_repeat.sh [N]` runs `E2E_ONLY=e2e_video` N times (default 10) against a running stack and tallies pass/fail with the "video diag" lines of failures (for the intermittent video stall, #83). The engine's stall recovery always sends keyframe requests, but its ICE-restart step is off by default; to A/B it, set `localStorage["dialdeck.videoRestart"] = "1"` in the browsers (e.g. via a Playwright init script) and compare repeat-script tallies.
`E2E_ONLY=e2e_video,e2e_lateoffer tools/e2e.sh` runs the setup plus just those sections (handy for a quick local
check); `E2E_CAMERA_FPS` sets the fake camera's frame rate (default 30).

### Order of the run

On a full run, `e2e.py` first covers first-run login, adding the account, upstream registration, the echo call, DTMF, a second
user, settings and ringtones, then calls the modules below in a fixed order (alice and bob are shared; carol is created by whichever call
module runs first, so modules also work in a shard), then the remaining screens and a desktop-size page. `e2e_i18n` runs last because it switches bob to a
pseudo-RTL locale and back.

### Modules

**Core flow (in `e2e.py` itself):** first-run login and forced password change; browser leg and PBX leg register;
the Audio devices sheet opens from the Phone screen before dialling; echo call with two-way audio; switching the microphone mid-call from the in-call Audio sheet (the live sender moves to the chosen fake device and keeps sending); Opus on the browser leg and G.711 on the PBX leg; DialDeck's own echo test (`*7979`);
dial rules (`+1600` reaches the PBX as `600`); DTMF to the PBX; admin settings; ringtones (choose, upload, delete);
alice calls bob with caller ID and ringtone; hold and resume; same account on a second device (both ring, either
can answer); callee offline (keeps ringing until the phone comes online); inbound call from the PBX; server-side
call history; tabs in the URL (reload and back); remaining screens.

| Area | Module | What it proves |
|---|---|---|
| Calls and audio | `e2e_calls` | Call waiting banner, Hold and answer, End and answer, Swap; a third phone, carol (1003). Media must be growing after each action. |
| | `e2e_audio` | Mic level meter, "you are muted" reminder, push-to-talk (Space), analyser cleanup. `checks_k2`: Low bandwidth puts `useinbandfec=1`, `usedtx=1` and `maxaveragebitrate=16000` in the SDP alice sends (`window.dialdeck.localSdp()`) and caps the sender's `maxBitrate` at 16000; Call volume 200 % in the in-call Audio sheet gives a running WebAudio graph with output level > 0 (`window.dialdeck.remoteAudioLevel()`); the echo-cancellation constraint survives a mic switch. |
| | `e2e_dialing` | Pause and wait digits (`602,4242#`, `;`), sent-tones display, long-press tones, long-press 1 dials voicemail, line chosen for one call. |
| | `e2e_ring` | The "Why didn't it ring?" checklist (registration, Do Not Disturb and its fix action) and the network test ("Paths found:"). |
| | `e2e_network` | Going offline mid-call: "Reconnecting" overlay, ICE restart on the same call with no extra Asterisk channels (or an accepted "Call back" fallback); tab freeze and resume re-registers. |
| Transfer and conference | `e2e_calls2` | Attended transfer (alice and carol connected with audio, bob freed), cancelling a consult call, local 3-way merge (including switching the microphone while merged, which keeps the conference), and the `/ws-sip` Replaces guard. |
| Video | `e2e_video` | Per-account video toggle, Asterisk allows video on all legs, video call with pictures both ways, a forced receiver stall (frames dropped for 3 s) recovers through a PLI → FIR → keyframe round trip across both Asterisks and the PBX, no Asterisk `rtp_timeout` on video browser legs, codec recorded, camera off/on, `window.dialdeck.videoRecoveries()` exists (engine self-recovery from a dead video stream, #83; policy unit-tested in `frontend/src/phone/videoWatch.test.ts`), answer audio-only then upgrade mid-call, video call to an audio-only target stays audio. |
| Late offer | `e2e_lateoffer` | `tools/sip_lateoffer.py` (run in the PBX container's network namespace) calls bob with an INVITE without SDP and answers in the ACK: audio-only answer, answer with video, answer with video under an iPhone Safari user agent (camera turned on after the answer), and a camera that fails on answer (answered audio only); the call must stay up in every case. |
| Contacts and directories | `e2e_contacts` | Contacts CRUD, search by name and number, call button, incoming call shows the contact name. |
| | `e2e_contacts2` | vCard import (folded and quoted-printable cards), duplicate detection, export, per-contact ringtone. |
| | `e2e_search` | Dialer T9 suggestions, global search, "Call back" chip after a missed call. |
| | `e2e_directory` | Household directory (admin writes, read-only for users; the admin page's Back returns to the Admin group of Settings), opt-in user directory, quick-call, duplicate merge. |
| | `e2e_carddav` | CardDAV sync from the fixtures container; password never returned by the API; synced contact shown on the incoming call. **Needs fixtures.** |
| | `e2e_ldap` | LDAP settings, test connection, search for a name, wildcard cannot dump the directory, non-admin gets 403. **Needs fixtures.** |
| Call policy | `e2e_screening` | Call screening enforced in the callee's own dialplan context (browser never rings). |
| | `e2e_policy` | Admin allow-list for bob: disallowed number refused with a message, allowed number rings; policy reset afterwards. |
| Accounts, settings, admin | `e2e_lines` | Several accounts per user, distinct auto colours, line chip and sheet, `#more` redirect to `#settings`. |
| | `e2e_devices` | New sign-in banner, device and session list, revoking a session (401, back to login). |
| | `e2e_provision` | Sign-in link (QR), single use, invites for new users, revoked links, non-admins do not see invites. |
| | `e2e_logs` | Admin Asterisk log viewer with live stream; non-admin gets 403/404; no digest nonces in the viewer. |
| | `e2e_ux` | Recents: date headers, filters, delete with Undo, no horizontal overflow. |
| | `e2e_appearance` | AMOLED makes the body background `rgb(0, 0, 0)`, accent Violet persists across reload, at 844×390 landscape all 12 dial pad keys are on screen with no document scroll, and in high contrast the Phone page text reaches 7:1 (computed colours). |
| | `e2e_motion` | Transfer sheet: Esc closes it and focus returns to the trigger; first tab = Recents opens at `/` with no hash (then restored to Phone); an empty Contacts list shows the Import action. |
| | `e2e_onboarding` | A fresh user with no account taps Try demo: the Demo mode banner shows, "Demo caller" rings within 8 s, answering starts the timer, Exit demo removes the banner and leaves no Recents row; `?` opens Keyboard shortcuts (Esc closes it); the Help: Transport tip opens and closes. Creates and deletes its own user "dana". |
| | `e2e_diag2` | Diagnostics network test (ICE gathering plus a 10 s `*7979` echo call): the result status shows and the Direct UDP row reads OK; the 5 s test recording lasts more than 4 s and gives a playable recording. WebHID pairing needs hardware and has no e2e. |
| | (all Settings modules) | Settings is a menu of groups (Account and security, Calls and audio, Ringing and notifications, Contacts and directory, Appearance and layout, Help and about, Admin); each group is one sub-page at `#settings/<group>`. Modules open a group with `open_settings(page, GROUP)` from `tools/settings_nav.py` (the constants hold the English group titles; language-switching tests use the hash). |
| | `e2e_account` | Settings sync: a theme set in one browser reaches bob's second browser; bob's export has no secret fields; importing it into carol shows the counts first and adds bob's contacts only after carol confirms. |
| | `e2e_shares` | Shared lines: admin shares alice's line with carol; bob calls 1001 and both alice and carol ring; carol answers and alice stops ringing; unshare drops carol's line and its registration; sharing and unsharing without re-authentication are refused. |
| | `e2e_admin2` | Admin live board shows "On a call" during a call to 600 and hides it when the user hides their activity; an announcement banner shows as plain text and can be dismissed; an account created from a template registers (and is removed afterwards). |
| | `e2e_passkeys` | Chromium's virtual authenticator (CDP `WebAuthn`, user verification on): bob adds a passkey on the Account page, signs out and signs back in with it. |
| | `e2e_modes` | Kiosk home with no tab bar; a kiosk account's favorites and profiles POST get 403; the app lock screen, a wrong PIN, answering a call while locked, then unlocking. |
| | `e2e_recents2` | Recents power features: a pinned call stays first after reload, tag a call and filter by the tag, select two rows then Delete then Undo restores them. (The windowing itself is covered by the `VirtualList` Vitest tests; there is no way to seed hundreds of rows in e2e.) |
| | `e2e_about` | Settings > About shows the running version (Copy button), the admin-only server panel (403 for bob), Help opens, the admin support contact and its dial button; Sign out from the top row at 390 px returns to login, and during a call it asks first ("Signing out ends your call.", Stay signed in keeps the call). Runs last because it signs bob out. |
| | `e2e_remember` | Login "Keep me signed in for N days": checkbox shown (unticked on desktop) and hidden when the admin turns `REMEMBER_ME_ENABLED` off; the session cookie's expiry (`context.cookies()`) is about 7 days unticked and about 30 days ticked; a forged `remember` is ignored when off. Runs just before `e2e_about` (which signs bob out). |
| | `e2e_acctmenu` | Desktop (>= md) header account menu: `role="menu"` with Your account / Settings / Sign out, Esc closes and returns focus; Account page "Two-factor sign-in and password" link opens Settings at the 2FA section (focused). Not wired into `e2e.py` yet. |
| | `e2e_alertinfo` | Alert-Info: an intercom call (1998) from a listed number is answered by itself, starts muted with the Intercom banner, Talk unmutes and End hangs up; a number not on the allow list or a busy phone rings normally; line set to "off" rings normally; the distinctive-ring call (1999) still rings; "Hide my number" sends a Privacy header for one call only. |
| | `e2e_dialer` | Number entry: formatting while typing with raw digits dialed, keypad and backspace at the caret, the "+11" doubled-country-code warning and its Fix, text keyboard, Paste chip, speed dial (long-press a digit calls it or offers Assign; bob does not see alice's slots). |
| | `e2e_incoming` | Incoming calls: "Vibrate only" ring style, "Send to voicemail" (the caller hears busy, 486), "Remind me" lists a reminder, slide-to-answer works from the keyboard. |
| | `e2e_intercom` | The Page button (to extension 7000): hold to talk shows the talking and closing states, the PBX has the paging call up, pressing again within the delay resumes the same call, release ends it after the delay. |
| | `e2e_rotation` | Credential rotation: saving a line on one device rotates its `pN-web` password; a second open device re-fetches it without a reload (REGISTER refresh, a call out with INVITE retried, and an incoming call) and keeps audio. |
| PWA and OS integration | `e2e_pwa` | Manifest shortcuts and share target, `?share=` prefill, tab title during ringing and calls, return bar Mute and Hang up. |
| In-call and history | `e2e_incall` | Note and rating through the post-call sheet land on the newest history row (note, rating, MOS), the hang-up guard asks for confirmation. |
| | `e2e_features` | Feature buttons: a dial button from the phone strip, a dtmf button during a call (digits seen in the PBX log). |
| i18n | `e2e_i18n` | Pseudo-RTL locale (hidden from the picker in a production build: the module sets the `dialdeck.pseudo` session flag first, as `?pseudo` does): `dir="rtl"`, mirrored tab bar, keypad stays left-to-right, language persists, date formats change. Uses roles, ids and geometry, not labels. |
| i18n (Arabic) | `e2e_i18n` (`ar` block) | A real RTL locale: `dir=rtl` and `lang=ar`, mirrored tab bar, keypad left-to-right with Latin digits (`.dialpad-key`), a call to the echo test (600) connects (Enter in the number field) and Esc hangs up. Structure only (roles, ids, geometry), so it does not depend on the wording; the `ar` catalog is complete. |
| Keyboard only | `e2e_keyboard` | #183: a fresh admin session driven with Tab/Shift+Tab/Enter/Space/Esc: sign in, dial 600, Space on Mute/Unmute/Hold/Resume, Enter on Hang up, Recents row fills the dialer and Enter on Call calls back, an incoming call from bob is answered with Enter and a second one declined with Esc. Every step is its own check (a failure never aborts the shard). |
| WebKit | `e2e_webkit` | Standalone Safari-engine smoke: see below. Not part of `e2e.py`. |

### Fixtures, WebKit and sub-path

| Extra | In CI? | Detail |
|---|---|---|
| Fixtures (`e2e_carddav`, `e2e_ldap`) | Yes | Every e2e shard starts the `fixtures` profile with `tools/docker-compose.fixtures.yml` and sets `FIXTURES_CONTAINER`; the two modules run on shard 1. Locally they are skipped unless you do the same. |
| WebKit smoke | Yes (`smoke-webkit`) | Signs in at 390 px, checks "Ready", every tab opens without console errors, and tries an echo call to `*7979`, reporting SKIP (not FAIL) when WebKit has no fake microphone. |
| Sub-path hosting (`BASE_PATH=/dd`) | Yes | pytest in `backend-basepath`, and `smoke-basepath` for the browser (the smoke in Chromium with a fake mic). The full Chromium suite itself uses absolute `/api` paths and is not run under a prefix. |
| Isolated stack (`tools/docker-compose.e2e.yml`) | Yes | CI uses this overlay too (port 18080, RTP 11000-11099, project `dialdeck-e2e`), the same as a developer machine that already has a demo stack. |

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
| Pool safety | `test_pool_deadlock.py` | A burst of 20 parallel requests on a brand-new session with a 2-connection pool all succeed (session validation uses the request's own DB session, never a second pooled one), and concurrent lookups of one session id share a single read (#88). |
| WebSocket and push | `test_ws_guard.py`, `test_push.py`, `test_push_i18n.py` | A browser may only name SIP dialogs it has seen (Replaces guard); Web Push encryption (RFC 8291) decrypts with the receiver's keys; subscriptions are per user. `test_push_i18n.py`: push text is localized by the recipient's `user_prefs.language` (`backend/i18n.py`): language resolution, English fallback for empty stub catalogs, literal `{param}` substitution, plural categories (Arabic's six) for the missed-call digest, and the worker string table. |
| Other backend rounds | `test_round2_backend.py` | Push clearing, per-profile settings, voicemail, setup checks. |
| About, Help and licences | `test_about.py`, `test_licenses_tool.py` | `/api/about/*`: build info for any signed-in user, 403 on `/server` for non-admins, support contact (env wins), component list 404 then served (login required, never under `static/`); support settings validation. The licence tool: SPDX expressions (AND/OR/WITH), the allowlist gate (server/web fail, OS warns), the requirements parser, licence-text lookup, and that the repo's own requirements and lockfile pass. |
| Account, sync, export | `test_account_io.py` | Account page and avatar (magic-byte check, no SVG, 256 KB cap while reading, removed with the user); UI-prefs sync stamped by the server with a `base` check (409 on a stale write), the server deny list (device, audio, app-lock, intercom keys); export has no secret columns (grep of every encrypted column name); import preview then apply, merge without overwrite, per-section atomicity, 5 MB cap before parsing, ids/roles in the file ignored, cross-user isolation. |
| Shared lines | `test_shares.py`, `test_shares_fixes.py` | Sharing and unsharing need an admin and re-authentication; a non-member gets 404 on profiles, `/webrtc`, settings, history, push decline, page buttons and the WebSocket proxy; a member sees label, colour and registration only and can't edit, delete, or read the owner's SIP username (directory listing needs an explicit extension); unshare rotates the `pN-web` password, closes the member's sockets and clears their references; history and push fan out per person and skip disabled users; sharing with a stricter outbound policy needs an explicit override; the proxy refuses wildcard REGISTER and more than 2 Contact URIs per socket; a member's page buttons don't use the owner's quota; deleting a line or its owner clears every user's references; rendered Asterisk config is identical before and after sharing; a grep test fails on a raw profile `owner_id` check anywhere in `backend/` without an `# owner-only: reason` marker on the same line. |
| Passkeys | `test_passkeys.py`, `test_cbor.py` | WebAuthn registration, sign-in and admin re-auth with a software authenticator (ES256, Ed25519, RS256); replayed challenge, wrong origin/RP ID, missing user verification, counter regression, forged signature refused; another user's credential 404; the fresh-passkey mark is bound to the session; adding a passkey on a 2FA account needs the code; admin two-step reset removes passkeys; challenge-table flood can't evict signed-in challenges; IP-literal hosts refused; strict CBOR decoder corpus. |
| Admin board, announcements, templates, notes | `test_admin_board.py`, `test_templates.py`, `test_notes.py` | The board carries no numbers or secrets and honours hide-activity server-side; shared-line devices and call copies are not attributed to the owner; history metadata is 404 without the user's consent; templates validated like profiles (400), non-admin 403; notes only to directory-listed users, rate-limited. |
| Leftovers | `test_default_line.py`, `test_answered_elsewhere.py`, `test_updatecheck.py` | One server-side default line per owner (404 for others and shared lines); the `X-DialDeck-Uid` dialplan header, answer detection in the proxy (2xx then ACK, Asterisk-originated only, retract on early BYE) and "answered elsewhere" rows for shared-line members; `UPDATE_CHECK` off by default makes no request, admin only, 24 h cache, fixed `api.github.com` allowlist, no identifying headers, junk answers ignored. |
| Modes and app lock | `test_modes.py`, `test_modes_review.py`, `test_applock.py` | Kiosk and guest write limits and refused reads; guest expiry (also when a WebSocket or the proxy-header path notices first, clean-up survives cancellation, the sweeper finishes it); expiry time zone round-trip; forced password change allowed for a guest; admins never restricted; no self-escalation; kiosk and app-lock keys never sync; PIN hashing, back-off and session revocation, parallel guesses counted per session. Vitest `lib/modes.test.ts`, `lib/appLock.test.ts`. |
| Recents | `test_history_k1.py` | `pinned` and tag filters, bulk tag then delete, other users' ids are ignored. |

### Frontend (Vitest, `frontend/src/**/*.test.ts`)

Run in a plain Node environment (`vitest.config.ts`), with no browser. They cover the logic that does not need a
DOM: DTMF and tone generation (`phone/dtmf`, `phone/tones`), the call hook logic (`phone/hooks`), dial strings and
rules (`dialParam`, `dialRules`), T9 matching, contact helpers, SIP error mapping, number formatting, push helpers,
QR encoding, the sub-path helper (`base`), the i18n runtime (`lib/i18n.test.ts`: ICU-lite plurals incl. Arabic, language resolution and the `AUTO_LOCALES` gate, `dir`/`lang`, Latin digits in `ar`, the beta picker names; `lib/i18nParity.test.ts`: every locale has the same catalog files as `en`, no keys that `en` lacks, identical placeholders; `lib/platform.test.ts`: translated list proxies),  audio processing prefs (per-mic constraints, Opus fmtp incl. stereo, Low bandwidth suggestion, Bluetooth hint: `audioPrefs`), the Recents windowing maths (`VirtualList`), the WebHID telephony report parser on Jabra- and Poly-style fixture bytes (`hidTelephony`), the network verdict (`netVerdict`), WCAG contrast of every accent and the high-contrast tokens (`theme`, which parses `index.css`), tab-bar preferences (`tabs`), the tip rotation and `whatsnew.json` lookup (`Tips`), Settings sync of per-user keys (`settingsSync`), the WebAuthn base64url helpers and cancel detection (`webauthn`), the lock screen's passkey wiring (`unlock`), the app-lock timing (`appLock`), simple/kiosk/guest page rules (`modes`), Alert-Info and ring style helpers (`alertInfo`, `ringStyle`), the incall and dial preference helpers (`incallPrefs`, `featurePresets`), per-user storage keys (`storage`), and the About page's component search, CycloneDX export and diagnostics redaction (`components/help/sbom`, `errors`). UI behavior is covered by the e2e suite instead.

### Static checks

| Check | Command | Notes |
|---|---|---|
| black | `black --check backend tests` | Line length 120. |
| oxlint | `npm run lint` (`oxlint --max-warnings 38`) | Warnings are capped, not tolerated forever. |
| TypeScript | `npm run build` (`tsc --noEmit && vite build`) | Typecheck is part of the build. |
| i18n keys | `npm run i18n:check` | `scripts/check-i18n.mjs` collects every key used in `src/` (the first argument of `t()`/`tRich()` and namespaced string literals) and compares with `src/i18n/en/*.json`. Undefined keys fail (keys in `whatsnew.json` and run-time built prefixes such as `err.sip.` are included; `sipErrors.test.ts` checks the run-time built ones resolve). For the other languages, keys that `en` lacks and placeholder mismatches fail, while missing keys are only counted as a warning (they fall back to English); unused keys are warnings (`--strict` makes them fail, CI does not use it). |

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
- **One shard locally:** `E2E_SHARD=2/4 tools/e2e.sh` (needs a fresh stack, like a full run).
- **WebKit or sub-path smoke:** on a fresh stack run `python3 tools/smoke_setup.py` (creates the user and the 1001 line;
  it needs `BASE_URL`), then `E2E_WEBKIT=1 tools/e2e.sh`. For the sub-path, add `-f tools/docker-compose.basepath.yml`,
  use `BASE_URL=http://localhost:18080/dd` and `SMOKE_BROWSER=chromium`.
- **Helm install in kind:** the steps of the `kind` job in `.github/workflows/ci.yml` work on any machine with Docker.
- **Debugging:** `LOG_LEVEL=DEBUG docker compose -f docker-compose.demo.yml up -d` shows Asterisk call steps;
  `docker exec dialdeck-demo-dialdeck-1 ast -rx "pjsip show registrations"`. Screenshots and per-page browser
  console logs are in `tools/out/`.
- **README and docs screenshots:** `tools/screenshots.py` regenerates `docs/images/*.png` (390x844 phone, dark; a few light;
  one desktop). It signs in to a **fresh throwaway stack** as `admin / admin`, creates made-up users (alice 1001, bob 1002,
  carol), contacts, favorites, speed dials and feature buttons, places real calls through the demo PBX, and captures.
  Never point it at a stack with real data. Use a separate compose project and port so a running demo is untouched:
  ```bash
  docker compose -p dialdeck-shots -f docker-compose.demo.yml -f tools/docker-compose.e2e.yml up -d --build --wait
  docker build -q -t dialdeck-e2e -f tools/Dockerfile.e2e tools
  docker run --rm --network host --ipc=host -e BASE_URL=http://localhost:18080 \
    -v "$PWD/tools":/tools -v "$PWD/docs/images":/out -w /tools dialdeck-e2e python screenshots.py /out
  docker compose -p dialdeck-shots down -v
  ```
  `SCALE=2` (default) sets the device scale factor and `ONLY=06-dialer,11-incoming` captures just those files. Each PNG
  should stay under about 250 KB (run `pngquant` or `oxipng` over them if a change makes them larger). Look at every image
  before committing: no real names, numbers or addresses.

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
6. Register it in `tools/e2e.py` `main()`: wrap the import and call in `if begin("e2e_<area>"):` at the right place in
   the order, add the name to `ASSIGN` (pick the lightest shard in the last timing table; an unlisted module still runs,
   on a hash-chosen shard), and if it needs the fixtures container guard it with `FIXTURES_CONTAINER` like
   `e2e_carddav`. A module must work when run without the modules before it (create what it needs, undo what it changed).

**A new pytest file** (`tests/test_<area>.py`): use the `app` and client fixtures from `tests/conftest.py`
(temporary database, Asterisk disabled). Test ownership (another user's ID returns 404), validation, and for
anything that reaches Asterisk config, escaping and that it renders only inside the profile's own contexts.

**Frontend:** put pure logic in `src/lib` or `src/phone` with a `*.test.ts` next to it. Every user-visible string
goes through `t()` with its key added to `src/i18n/en/*.json`; keep `npm run i18n:check` green, and do not let
`npm run lint` exceed its warning cap.

**CI or test changes:** update this page (a rule in `CLAUDE.md`).

## Known gaps

- The WebKit smoke's media check is soft (no fake microphone in Playwright's WebKit).
- The full Chromium suite is not run under `BASE_PATH`; only the smoke is.
- The kind job covers the NodePort install and the `autoDiscoverExternalIP` init container (with a patched Service
  status); it does not carry media, and the LoadBalancer path is not exercised against a real load balancer.
- Only Chromium is used for call tests; Firefox is not tested.
