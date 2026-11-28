# Round 4 plan: everything else in the backlog

Goal: finish `docs/backlog.md`. Round 4 starts **after round 3 (waves C, D, E, F) is merged and green**, so it branches
from that integrated result. Anything round 3 owns isn't re-planned here. Backlog numbers (#N) refer to `docs/backlog.md`.
Round-3 file names this plan relies on: `InCall.tsx`, `CallList.tsx`, `conference.ts`, `Screening.tsx`, `resilience.ts`,
`SearchSheet.tsx`, `DialSuggestions.tsx`, `t9.ts`, `search.ts`, `muteReminder.ts`, `hotplug.ts`, `MicLevel.tsx`,
`Devices.tsx`, `models_sessions.py`, `badge.ts`, `MiniCallWindow.tsx`, `RingCheck.tsx`, `platform.ts`,
`api/reachability.py`, `Provision.tsx`, `api/policy.py`.

## Coverage map (every backlog item round 3 doesn't cover)

Round 3 covers 66 items: 1–4, 9–12, 15–21, 23, 29, 34, 36, 37, 46, 52–56, 62, 64, 70, 71, 75–77, 81, 86, 93 (E2 badge),
105–108, 113, 114, 118, 123–126, 133, 134, 138–140 (E2 manifest), 142, 146, 150, 151, 157–160 (E3 install coach), 163,
164, 185, 186, 188, 198. #119 was only "lite" in E3, so round 4 finishes it.
**That leaves 134 items. Round 4 plans 132 of them (#39, #94, #96 optional, in the last wave). Excluded: #61 (recording, waiting on the user's decision) and #95 (SMS through a third-party provider API).**

| # | Item | Batch | | # | Item | Batch |
|---|---|---|---|---|---|---|
| 5 | CardDAV sync (read-only) | H1 | | 101 | Shared-line in-use hint | L1 |
| 6 | LDAP lookup | H2 | | 102 | Internal quick-call | H3 |
| 7 | Shared household directory | H3 | | 103 | Call-me-back note | M2 |
| 8 | Auto-directory of users | H3 | | 104 | Focus → auto-DND | L1 |
| 13 | A–Z scrubber | H3 | | 109 | Audio-processing toggles | K2 |
| 14 | Duplicate merge | H3 | | 110 | Music mode | K2 |
| 22 | Live number formatting | I1 | | 111 | Low-bandwidth mode | K2 |
| 24 | Cursor editing | I1 | | 112 | Output volume + boost | K2 |
| 25 | Pause/wait digits | G3 | | 115 | Device per context | K2 |
| 26 | Saved DTMF per contact | J2 | | 116 | Bluetooth hints | K2 |
| 27 | Long-press 1 voicemail | G3 | | 117 | WebHID headsets | K3 |
| 28 | Speed-dial 2–9 | I1 | | 119 | Full network test | K3 |
| 30 | Per-call line override | G3 | | 120 | Quality history | J1 (+J3 storage) |
| 31 | Hide caller ID | I3 | | 121 | Comfort tones | K2 |
| 32 | Paste button | I1 | | 122 | Test recording | K3 |
| 33 | SIP URI dialing | I1 | | 127 | Bookmarklet / extension | O1 |
| 35 | International sanity check | I1 | | 128 | Assistant recipes | O1 |
| 38 | Slide to answer | I2 | | 129 | Home Assistant webhooks | O3 |
| 39 | Reject with message *(optional)* | R1 | | 130 | Lock-screen privacy | O1 |
| 40 | Remind me on decline | I2 | | 131 | Notification grouping | O1 |
| 41 | Decline to voicemail | I2 | | 132 | Per-line notification prefs | O1 |
| 42 | Ring escalation | I2 | | 135 | Launch-on-login guidance | O1 |
| 43 | Vibrate-only / flash | I2 | | 136 | Window Controls Overlay | O1 |
| 44 | Caller history snippet | I2 | | 137 | Compact window | O1 |
| 45 | Compact desktop incoming | I2 | | 141 | Accent picker | N1 |
| 47 | Auto-answer contacts | I3 | | 143 | AMOLED theme | N1 |
| 48 | Intercom header | I3 | | 144 | Transitions | N2 |
| 49 | Distinctive ring (Alert-Info) | I3 | | 145 | Connect animation | N2 |
| 50 | Answer on headset | K3 | | 147 | Keypad feedback tuning | N2 |
| 51 | Ring-on-this-device | I2 | | 148 | Pull to refresh | N2 |
| 57 | Park button | J2 | | 149 | Shared bottom sheet | N2 |
| 58 | Pickup button | J2 | | 152 | Skeleton loaders | N2 |
| 59 | Feature-code buttons | J2 | | 153 | Landscape / short screens | N1 |
| 60 | Call-forwarding guide | J2 | | 154 | Tablet three-pane | N1 |
| 63 | Hold reminder | J1 | | 155 | Density | N1 |
| 65 | In-call contact card | J1 | | 156 | First tab / tab bar | N2 |
| 66 | Notes during call | J1 (+J3) | | 161 | Demo mode | N3 |
| 67 | DTMF history, long tones | G3 | | 162 | Empty states | N2 |
| 68 | Timer warnings | J1 | | 165 | Troubleshooting wizard | O3 |
| 69 | Device hand-off | L3 | | 166 | Contextual help | N3 |
| 72 | Post-call sheet | J1 | | 167 | What's new | N3 |
| 73 | Hang-up guard | J1 | | 168 | Tips | N3 |
| 74 | Earpiece/speaker | J1 | | 169 | Shortcut cheat sheet | N3 |
| 78 | Call detail view | J3 | | 170 | Feedback bundle | O3 |
| 79 | Tags on calls | K1 (+J3 API) | | 171 | RTL | G2 infra, Q1–Q3 finish |
| 80 | Follow-up flag | K1 (+J3 API) | | 172 | Intl formats | G2 |
| 82 | Bulk select | K1 | | 173 | 24 h / week start | G2 |
| 83 | Export history CSV | J3 | | 174 | Language picker | G2 |
| 84 | Retention | J3 | | 175 | Large text | N1 |
| 85 | Missed-call digest | J3 | | 176 | High contrast | N1 |
| 87 | Statistics card | J3 | | 177 | Simple mode | M3 |
| 88 | Virtualised lists | K1 | | 178 | Spoken caller name | I2 |
| 89 | Unknown-number helper | K1 | | 179 | RTT exploration (spike) | P3 |
| 90 | Pin recents entry | K1 (+J3 API) | | 180 | Mono / balance | K2 |
| 91 | Voicemail number auto-fill | O2 | | 181 | Visual ring flash | I2 |
| 92 | Visual voicemail (IMAP) | O2 | | 182 | Voice Control labels | Q1–Q3 |
| 94 | SIP MESSAGE chat *(optional)* | R1 | | 183 | Keyboard-only audit in CI | Q3 |
| 96 | Message badges *(optional)* | R1 | | 184 | Colour-blind-safe status | N1 |
| 97 | BLF dots | L1 (local) + L2 (upstream) | | 187 | Shared lines *(decision)* | P2 |
| 98 | BLF pickup | L2 | | 189 | Admin live board | M2 |
| 99 | Own presence status | L1 | | 190 | Self-service profile | P1 |
| 100 | Household "who's on a call" | L1 | | 191 | Settings sync | P1 |
| 192 | Import/export everything | P1 | | 193 | Admin announcements | M2 |
| 194 | Account templates | M2 | | 195 | App lock | M3 |
| 196 | Passkeys | M1 | | 197 | Privacy controls | M2 |
| 199 | Kiosk mode | M3 | | 200 | Guest access | M3 |
| 61 | Call recording | **excluded** | | 95 | SMS via provider | **excluded** |

Non-backlog work, also in round 4: sub-path hosting `BASE_PATH`, Vitest, ESLint + jsx-a11y, a WebKit Playwright
pass, engine extension points (all G), and the netguard SSRF layer (H1).

## Waves at a glance

| Wave | Theme | Batches | E2E stack extras |
|---|---|---|---|
| G | Foundations | G1 platform · G2 i18n core · G3 engine hooks + dialing | WebKit smoke |
| H | Directories | H1 netguard + CardDAV · H2 LDAP · H3 household directory | `fixtures` container |
| I | Dialer + ringing | I1 number entry · I2 incoming UX · I3 Alert-Info/intercom/hide-CID | demo PBX Alert-Info exten |
| J | In-call + history | J1 in-call · J2 feature buttons · J3 history backend | — |
| K | Recents, audio, devices | K1 Recents UI · K2 audio processing · K3 WebHID + diagnostics | — |
| L | Presence + hand-off | L1 local presence · L2 upstream BLF · L3 hand-off | demo PBX TCP + hints |
| M | Accounts + household admin | M1 passkeys · M2 admin board/templates · M3 modes/app lock | CDP virtual authenticator |
| N | Look, feel, onboarding | N1 appearance · N2 motion/layout · N3 onboarding/help | — |
| O | OS integration + voicemail | O1 OS/notifications · O2 IMAP voicemail · O3 webhooks/troubleshoot | `fixtures` (imap, webhook) |
| P | Account sync + shared lines | P1 profile/sync/export · P2 shared lines · P3 RTT spike | — |
| Q | i18n sweep + a11y hardening | Q1 call UI · Q2 settings/admin · Q3 rest + CI audit | WebKit pass, `fr`/`ar` |
| R *(optional)* | Text messaging | R1 SIP MESSAGE chat | demo PBX MESSAGE |

That's 34 batches in total: 33 in waves G–Q, plus R1 (optional).

---

## 0. Ground rules (round-3 rules still apply, plus these)

**Host budget (4 GB RAM).** At most **3 Sonnet agents per wave**, each in its own worktree on branch `r4/<id>-<slug>`.
Agents run only `pytest` (in the `dialdeck-dev` image) and `npm run build` / `npx vitest run` / `npm run lint`. **No
`docker compose`, no E2E stacks, no Asterisk.** To save RAM and disk, worktrees symlink `frontend/node_modules` from
the main checkout. Only G1 runs `npm ci`, because it changes the dependencies. The integrator runs **one** full stack
per wave: `docker compose -f docker-compose.demo.yml up -d --build --wait`, then `tools/e2e.sh`, then `down -v`
before the next wave. Size each batch for 15–25 minutes. If an agent runs out of time, it ships the core of the batch
behind a feature flag and reports what's left.

**Integrator-only files** (no batch edits these unless its ownership list names them): `backend/main.py`,
`backend/migrations/__init__.py`, `frontend/src/store.ts`, `frontend/src/App.tsx`, `frontend/src/api.ts` (except G1),
`frontend/src/pages/More.tsx` (**new**: no batch owns it in round 4. New settings UI goes in
`frontend/src/components/settings/<Name>Section.tsx` and the integrator mounts it), `tools/e2e.py`,
`docker-compose*.yml`, `README.md`, `CLAUDE.md`, existing `docs/*`. `package.json`, the lockfile and
`requirements*.txt` belong to G1 only.

**Settings keys.** G1 adds `settings.register(group: tuple[str,str], specs: dict[str, Spec])`, which raises on a
duplicate key. Feature batches put their `Spec`s in their own module (e.g. `backend/carddav.py: SETTINGS`), and the
integrator adds the `register(...)` call to `main.py`. Tests that need the keys register them in a fixture.
`AdminSettings.tsx` is schema-driven, so new groups show up there without UI work.

**Data model.** New tables go in a new `backend/models_<feature>.py`. New columns on existing tables use
`backend/migrations/<batch>.py: m_<batch>_<what>(conn)` with `add_column`, and the integrator appends them in merge
order. Every per-user row has `owner_id` and every query filters on it. Other users' ids get **404**.

**i18n from wave G on.** All new user-visible strings go through `t("<ns>.<key>")`. Each batch owns
`frontend/src/i18n/{en,fr,ar}/<batch-ns>.json` and writes all three: `en` by hand, `fr`/`ar` machine-drafted (marked
for native review). Use logical Tailwind classes (`ms-*`, `pe-*`, `start-*`, `text-start`) and never `ml/mr/left/right`
in new code. Number fields and the keypad stay `dir="ltr"`.

**Outbound network.** After H1, every server-side outbound connection to a host chosen by a user or admin (CardDAV,
IMAP, webhooks, LDAP) goes through `backend/netguard.py`. No `urllib`/`http.client` calls anywhere else.

**Hand-over contract** (unchanged): every batch report ends with `INTEGRATION`: snippets for integrator-only files,
migration names, the `register()` call, its E2E module, and call sites in other batches' files.
**E2E modules:** `tools/e2e_<area>.py` exposing `checks(browser, alice, bob, mod)` (`mod.check`, `mod.shot`, `mod.ast`).
Selectors use aria-labels/roles only. Users: alice 1001, bob 1002, carol 1003 (from round 3).

**Same-wave contracts.** When two batches in a wave depend on each other (J1→J3, K1→J3 API, L2→L1 hub, M3→M1), the
exact contract is written below. The consumer codes against it and the integrator reconciles the two at merge time.

---

## Wave G: Foundations

### G1: Platform: BASE_PATH, Vitest, ESLint + jsx-a11y, WebKit, CI
**Owns:** `frontend/package.json` + lockfile, `frontend/vite.config.ts`, `frontend/vitest.config.ts` (new),
`frontend/eslint.config.js` (new), `frontend/src/api.ts`, `frontend/src/lib/base.ts` (new), `frontend/index.html`,
`frontend/public/manifest.webmanifest`, `frontend/public/sw.js`, `backend/main.py` (this wave only),
`backend/config.py`, `backend/settings.py`, `backend/auth.py` + `backend/api/auth.py` (cookie path only),
`backend/sso.py` (redirect default), `tests/test_base_path.py` (new), `tools/e2e_webkit.py` (new), `tools/e2e.sh`,
`.github/workflows/ci.yml`.
- **BASE_PATH** is env-only (`/` default, validated `^(/[A-Za-z0-9._-]+)*$`). `main.py` builds an outer Starlette app
  that mounts the existing app at `BASE_PATH` (HTTP and WebSocket, including `/ws-sip`) and redirects `/` to
  `BASE_PATH/`. `index.html` is served with `<base href="{BASE_PATH}/">` injected. Vite `base: "./"`. `lib/base.ts`
  exports `apiUrl(path)` and `wsUrl("ws-sip")`, both derived from `document.baseURI`. The session cookie `path` is
  BASE_PATH. The OIDC redirect default and the Asterisk-facing push/notification click URLs are relative. The SW is
  registered with scope `./`, and the manifest uses relative `start_url`/`scope`/`id`.
- New GUI setting **`PUBLIC_URL`** (`https://host[:port]/base`). It's used by passkeys (M1), QR/bookmarklet links (O1)
  and webhook payloads. When empty, those features show an "admin: set Public URL" hint.
- `settings.register()` (see §0).
- **Vitest** (node environment, no jsdom): `npm test` = `vitest run`. Write seed tests for `lib/dialParam.ts`,
  `lib/dialRules.ts`, `lib/vcard.ts`, `lib/sipErrors.ts`.
- **Lint:** ESLint 9 flat config with `typescript-eslint` (parser only, no type-aware rules),
  `eslint-plugin-jsx-a11y` (recommended), `eslint-plugin-react-hooks`. Rules existing code fails are set to **warn**
  (`--max-warnings` = today's count, recorded in `package.json`). Q3 flips them to error. **Fallback if
  `typescript-eslint` won't parse with TypeScript 7:** use `oxlint` (pinned; built-in jsx-a11y and react-hooks rules, no
  TS API dependency) and record that in the report.
- **WebKit:** the Playwright image ships WebKit. `tools/e2e_webkit.py` (`E2E_WEBKIT=1 tools/e2e.sh`): 390 px
  viewport, alice logs in, visits every tab, no console errors, opens Contacts and Settings, and makes a **soft** echo
  call to `*7979` (reported as SKIP rather than FAIL if fake capture isn't available in WebKit).
- CI: add `npm run lint`, `npm test`, and a `BASE_PATH=/dd` pytest variant.
**Dependencies added (dev only, exact pins):** vitest, eslint, @eslint/js, typescript-eslint, eslint-plugin-jsx-a11y,
eslint-plugin-react-hooks, globals. Justification: the user asked for them, and none ship in the bundle.
**Hand-off:** the engine's WS URL becomes `wsUrl("ws-sip")` (one line). In `docker-compose.e2e.yml`, a second app
service with `BASE_PATH=/dd` is optional; the integrator runs it once by hand.
**Tests:** pytest covers a BASE_PATH mount (`/dd/api/auth/me` works, `/api/...` is 404, the WS route is reachable
under the prefix, the cookie path is right, the `<base>` tag is injected). E2E: the full suite with `BASE_PATH=/dd`
once in this wave, plus the WebKit smoke. **Risks:** a missed absolute URL (grep for `"/api` and `'/` in `src`, and
`fetch("/`), and SW scope migration (the old `/sw.js` registration is unregistered when the scope changes).

### G2: i18n core, locale formats, language picker, RTL infra (#171 infra, #172, #173, #174)
**Owns:** `frontend/src/lib/i18n.ts` (new), `frontend/src/i18n/{en,fr,ar}/core.json` (new),
`frontend/src/lib/format.ts` (new), `frontend/src/components/settings/LanguageSection.tsx` (new),
`frontend/src/components/Ltr.tsx` (new), `backend/models_prefs.py`, `backend/api/prefs.py`,
`backend/migrations/locale.py` (new), `tests/test_prefs_locale.py` (new), `frontend/src/lib/*.test.ts` for its libs.
- `t(key, vars?)` with `{name}` interpolation and plurals through `Intl.PluralRules` (`key.one/.other/.few…`, Arabic
  has six forms). `useT()` re-renders on language change. Locales are lazy-loaded with `import.meta.glob`, so each
  language is its own chunk. Missing keys fall back to `en` and log once in dev. A pseudo-locale `en-XA` (accented,
  30 % longer) exists in dev builds only, to spot unextracted strings and overflow.
- Language resolution: user pref → `navigator.languages` → `en`. Sets `<html lang dir>` (`ar`/`he`/`fa`/`ur` → `rtl`).
  `<Ltr>` wraps phone numbers, the keypad and SIP URIs.
- `format.ts`: `formatDuration`, `formatTime`, `formatDate`, `relativeDay` (Today/Yesterday/weekday) and
  `formatNumberDisplay` passthrough, all `Intl`-based and honouring `hourCycle` (`h12|h23|auto`) and `weekStart`
  (0–6 or auto via `Intl.Locale.weekInfo` where it exists). The integrator swaps round-3 ad-hoc date code (Recents
  headers, history times) over to it.
- Data: `user_prefs.language VARCHAR(16) ''`, `hour_cycle VARCHAR(4) ''`, `week_start INT -1` (migration
  `m_g2_prefs_locale`). `PUT /api/me/prefs` validates language against a server allowlist
  (`en, fr, ar, en-XA(dev)`), `hour_cycle ∈ {"",h12,h23}`, `week_start ∈ -1..6`.
- `LanguageSection`: language select (each language in its own name), 12/24 h, first day of week.
**E2E** (`e2e_i18n.py`): bob picks Français, reloads, and the Phone tab button reads its fr label. He picks العربية:
`html[dir=rtl]` and `Dialpad` keeps `dir=ltr`. Then he resets to English. **Risks:** bundle growth (lazy chunks
mitigate it); strings in non-React code (sw.js, push payloads) are handled by Q3.

### G3: Engine extension points + dialing actions (#25, #27, #30, #67)
**Owns:** `frontend/src/phone/engine.ts`, `frontend/src/phone/hooks.ts` (new), `frontend/src/phone/dtmf.ts` (new),
`frontend/src/lib/dialer.ts`, `frontend/src/components/Dialpad.tsx`, `frontend/src/components/InCall.tsx`,
`frontend/src/pages/Phone.tsx`, `frontend/src/phone/*.test.ts`.
**Extension points.** Later waves use these instead of editing the engine, so keep the signatures:
`phone.events.on(type, fn) → off` with `incoming(call, headers)`, `answered(call)`, `ended(call, summary{durationS,
direction, number, profileId, failed, stats})`, `held`, `muted`, `dtmf(digit)`;
`phone.addIncomingInterceptor(fn(call, headers) → {autoAnswer?: {afterMs, muted}, silent?, ringPattern?, badge?} | void)`
(first non-void wins, ordered by priority); `phone.addOutgoingHeaders(fn(number, profileId, opts) → string[])`
(only `X-DialDeck-*` names are allowed); `phone.setMediaPrefs({audio?: MediaTrackConstraints, opus?: {maxAvgBitrate,
fec, dtx}})` (SDP fmtp modifier); `phone.setRemoteAudioProcessor(fn(stream) → MediaStream | null)`;
`phone.sendDtmf(digits, {durationMs=100, gapMs=70, id?})`; `phone.decline(id, code: 486|603|480)`;
`phone.answer(id, {muted?})`; `phone.dial(number, profileId?, {video?, postDial?, headers?})`;
`phone.sessionHeader(id, name)`; `phone.setSimulator(sim | null)` (for N3's demo mode: while it's set, public actions
delegate to `sim`).
- #25: the number accepts `,` (2 s pause) and `;` (wait). `dial()` splits off `postDial`. After `answered`, it sends
  the digits with pauses. On `;`, InCall shows `Send 1234#` (`aria-label="Send tones <digits>"`).
- #27: long-press `1` dials the line's voicemail number (`profile_settings.voicemail_number`). The long-press
  infrastructure in Dialpad is shared with `0` (+) and with I1's speed-dial.
- #30: long-press (or right-click) on the Call button opens a line chooser "Call with…" (`aria-label="Choose line for
  this call"`) that applies to this call only.
- #67: InCall's keypad shows the sent digits (`aria-label="Sent tones"`). Holding a key sends a long tone (duration =
  press length, 100–2000 ms, RFC 4733).
**Tests:** vitest for the postDial parser, the SDP fmtp modifier, and interceptor ordering. E2E (`e2e_dialing.py`):
alice dials `602,4242#`, and after connect the PBX log shows the digits 4242 (reusing the existing DTMF check).
Long-press `1` with voicemail `600` set starts a call to 600. **Risks:** this is the engine-wide refactor. The round-3
E2E suite must stay green and no behaviour may change when no hooks are registered.

**Wave G integrator:** merge G1→G2→G3. Wire `wsUrl`, register nothing yet, mount `LanguageSection`. Run E2E twice
(normal plus `BASE_PATH=/dd`) and the WebKit smoke. Update CLAUDE.md commands (`npm test`, `npm run lint`) and add a
rule: "UI strings go through t(); logical CSS classes only."

---

## Wave H: Directories

### H1: netguard + CardDAV read-only sync (#5)
**Owns:** `backend/netguard.py` (new), `backend/carddav.py` (new), `backend/models_carddav.py` (new),
`backend/api/carddav.py` (new), `frontend/src/components/settings/AddressBooksSection.tsx` (new),
`frontend/src/lib/carddavApi.ts` (new), `demo/fixtures/carddav.py` (new), `tests/test_netguard.py`,
`tests/test_carddav.py` (new).
**netguard** (the SSRF layer every later outbound feature uses):
- `async fetch(url, *, method, headers, body, max_bytes, timeout=15, purpose, ca_pem=None) → Response`, plus
  `check_host(host, port, purpose) → list[ip]` for non-HTTP protocols.
- The host must match `OUTBOUND_ALLOWED_HOSTS` (admin, comma list: exact names or `*.suffix`, optional `:port`). An
  empty list means the feature is unusable, with a clear error. HTTPS is required unless the entry is written as
  `http://host`.
- DNS is resolved once (in a thread). Every address is checked: **loopback, link-local (169.254/16, fe80::/10, which
  includes cloud metadata), unspecified, multicast, reserved and IPv4-mapped loopback are always refused** (Asterisk
  HTTP/AMI live on 127.0.0.1). RFC 1918, ULA and CGNAT addresses are refused unless `OUTBOUND_ALLOW_PRIVATE=true`
  (sensitive setting, off by default, typical for homelab Nextcloud).
- It connects to the **vetted IP** (pinned, so DNS rebinding can't swap it), with SNI and Host set to the name and TLS
  verified (default trust store, or an optional `ca_pem` per integration).
- Redirects: at most 3 hops followed by hand. Each one is re-validated. Cross-origin redirects and https→http
  downgrades are refused, so credentials never leave the origin.
- Connect timeout 5 s, total timeout 15 s. The body is capped (stream-read, then 413-equivalent error). No
  `Accept-Encoding` (no decompression bombs). Proxy env vars are ignored. At most 64 headers.
- Audit log line per request (`purpose`, host, status), never the credentials.
**CardDAV:**
- `carddav_accounts(id, owner_id, label, url, username, secret_ciphertext, sync_token, ctag, last_sync_at,
  last_error, card_count, enabled)` and `carddav_cards(id, account_id FK cascade, owner_id idx, href, etag, name,
  company, numbers_json, digits_idx)`. Limits: 3 accounts per user, 5000 cards per account, 256 KB per card, 10 MB per
  response.
- Discovery: a collection URL is used directly. Otherwise `/.well-known/carddav` → `current-user-principal` →
  `addressbook-home-set` → the first addressbook collection, in at most 4 requests.
- Sync: `sync-collection` (RFC 6578) with the stored token, falling back to `getctag` plus `addressbook-query` (etag
  diff) and `addressbook-multiget` for changed hrefs. vCards are parsed with the existing `backend/contacts_io.py`.
- XML: refuse any body containing `<!DOCTYPE`/`<!ENTITY` before parsing, parse with `xml.etree` after the size cap,
  and use namespace-qualified finds only.
- The background loop (lifespan hook) runs every `CARDDAV_SYNC_MINUTES` (default 60, minimum 15) with jitter, one
  account at a time.
- API: `GET/POST /api/carddav/accounts`, `PUT/DELETE /{id}` (the password is write-only), `POST /{id}/sync` (one per
  minute per account), `GET /api/carddav/cards` (own cards, ETag).
- Settings group "Address books & directories": `OUTBOUND_ALLOWED_HOSTS`, `OUTBOUND_ALLOW_PRIVATE` (sensitive),
  `CARDDAV_ENABLED`, `CARDDAV_SYNC_MINUTES`.
- UI section: add account (URL, user, app password), `Sync now`, status line, delete.
  aria-labels `Add address book`, `Sync address book <label>`.
**Hand-off:** register its settings; start the sync loop in the lifespan; H3's `registerContactSource("carddav",
loadCards, {readOnly: true, badge: label})`. The integrator adds the `fixtures` container (one Python process that
serves every `demo/fixtures/*.py`) with env `OUTBOUND_ALLOWED_HOSTS=fixtures` and `OUTBOUND_ALLOW_PRIVATE=true`.
**Tests:** netguard: 127.0.0.1, `localhost`, `[::1]`, `169.254.169.254`, decimal/octal IP forms, a DNS name resolving
to loopback, a redirect to loopback, a cross-origin redirect, an https→http downgrade, oversize bodies, a non-listed
host, private refused by default. CardDAV against an in-process fake: initial sync, incremental token, deleted
hrefs, DOCTYPE refused, cross-user 404, a password never returned. E2E (`e2e_carddav.py`): bob adds
`https://fixtures:8443/dav/bob/` (fixture CA via `CARDDAV_CA_PEM` env), syncs, and "Dora CardDAV" shows in Contacts
with a read-only badge. Alice calls bob from a number in that card, and the incoming screen shows the name.
**Risks:** SSRF (covered by the test matrix above), credentials at rest (`crypto.encrypt`), and sync load (sequential,
capped).

### H2: LDAP directory lookup (#6)
**Owns:** `backend/ldapmin.py` (new), `backend/ldapdir.py` (new), `backend/api/ldap.py` (new),
`frontend/src/components/SearchSheet.tsx` (round-3 D2 file; this wave only), `frontend/src/lib/ldapApi.ts` (new),
`demo/fixtures/ldap.py` (new), `tests/test_ldapmin.py`, `tests/test_ldapdir.py` (new).
**Dependency decision: no new package.** `ldap3` is the only pure-Python option and has had no release since 2021.
`python-ldap` needs OpenLDAP C libraries in the image. The subset needed is small, so `ldapmin.py` (~400 lines)
implements LDAPv3 BER (definite lengths only) for BindRequest (simple), SearchRequest (filters: and/or/not,
equalityMatch, substrings, present), SearchResultEntry/Done (References ignored), the StartTLS extended op and Unbind,
over `socket` + `ssl`.
- The decoder is strict: max PDU 512 KB, nesting depth 8, length bytes ≤ 4, no indefinite form, and the message id
  must match.
- `ldaps://` (636) or `ldap://` + StartTLS. Plaintext requires `LDAP_ALLOW_PLAINTEXT` (sensitive). Optional
  `LDAP_CA_PEM`. Socket timeout 5 s, server-side `sizeLimit=50`, `timeLimit=5`.
- Settings: `LDAP_URL`, `LDAP_BIND_DN`, `LDAP_BIND_PASSWORD` (secret), `LDAP_BASE_DN`, `LDAP_USER_FILTER`
  (default `(objectClass=person)`), `LDAP_ATTR_NAME` (`cn`), `LDAP_ATTR_NUMBERS`
  (`telephoneNumber,mobile,homePhone,ipPhone`), `LDAP_CA_PEM`, `LDAP_ALLOW_PLAINTEXT`. Admin-configured, but the host
  still goes through `netguard.check_host` with the "always refuse loopback/link-local" rule. H2 calls it through a
  local shim until H1 is merged.
- User input is escaped per RFC 4515 (`* ( ) \ NUL`).
- API: `GET /api/directory/ldap?q=` (≥ 2 chars, ≤ 20 results, name substring or digits), `GET
  /api/directory/ldap/lookup?number=` (reverse lookup over suffix variants), `POST /api/admin/ldap/test`. Results are
  cached in memory (LRU 1000, 10 min), rate-limited 30/min per user, and **never bulk-exported** (no list-all
  endpoint).
- UI: SearchSheet gets a "Directory" group when LDAP is configured, with a `Call`/`Add to contacts` action. The
  integrator wires incoming-call name fallback (`displayName` → LDAP lookup, cached, async).
**Tests:** a BER round-trip corpus; malformed PDUs (truncated, huge length, indefinite, deep nesting) raise
`LdapError` without hanging; filter escaping; an in-process asyncio fake server over TLS (self-signed cert generated
with `cryptography` in the fixture). Admin-only test endpoint (non-admin → 403). E2E (`e2e_ldap.py`): Search for "Ed"
shows `Directory · Ed LDAP · 1004`. **Risks:** parser bugs, mitigated by limits and the corpus. Directory
over-exposure, mitigated by caps and the minimum query length.

### H3: Household directory, user directory, quick-call, A–Z, merge (#7, #8, #102, #13, #14)
**Owns:** `backend/models_directory.py` (new), `backend/api/directory.py` (new), `frontend/src/pages/Contacts.tsx`,
`frontend/src/components/ContactDetail.tsx`, `frontend/src/lib/contactsStore.ts`, `frontend/src/lib/contacts.ts`,
`frontend/src/components/AzScrubber.tsx` (new), `frontend/src/components/MergeSheet.tsx` (new),
`frontend/src/components/settings/DirectorySection.tsx` (new), `frontend/src/pages/AdminDirectory.tsx` (new),
`tests/test_directory.py` (new).
- #7: `shared_contacts(id, name, company, notes, created_by, updated_at)` and `shared_numbers(id, shared_id FK
  cascade, label, number, digits idx)`. Admins do the CRUD; every user can read. Cap 1000.
- #8: `directory_listing(user_id PK, listed bool default false, display_name, extension VARCHAR(32), profile_id NULL)`.
  Opt-in per user. The extension defaults to the chosen own profile's `username`, and only the label/extension are
  exposed, never the server or credentials.
- API: `GET /api/directory` returns `{shared:[…], users:[{user_id, name, extension}]}` (listed users only, ETag);
  `PUT /api/me/directory`; admin `POST/PUT/DELETE /api/admin/directory/shared`.
- `contactsStore.registerContactSource(id, loader, {readOnly, badge})` merges personal, shared, users, and later
  CardDAV, into matching and the Contacts list with source badges. Personal contacts win name matching. Read-only
  sources get `Copy to my contacts`.
- #102: user-directory rows have `Call` (dials the extension on the caller's default line).
- #13: A–Z rail (pointer + keyboard, `aria-label="Jump to letter"`, hidden under 30 contacts). Locale-aware
  collation via `Intl.Collator`.
- #14: duplicates (same digits on two personal contacts) show `Merge` → MergeSheet. Fields are picked per side and the
  numbers union is de-duplicated by digits, then `PUT` the survivor and delete the other (undo toast).
**Tests:** a non-admin gets 403 on shared writes; unlisted users never appear; there's no endpoint revealing another
user's profiles; the cap holds. E2E (`e2e_directory.py`): admin adds shared "Plumber 5550100" and bob sees it with the
badge. Carol opts in, bob sees "carol · 1003", taps Call, and carol rings. Bob creates two "Al" duplicates and merges
them, leaving one. **Risks:** directory leaking line details (only label/extension, opt-in).

**Wave H integrator:** build `demo/fixtures/Dockerfile` + `server.py` (it imports `carddav.py` and `ldap.py`,
generates a CA at start into a shared volume, ~30 MB RAM) and wire it into the demo compose. Register settings, start
the lifespan loop, register the CardDAV contact source. Update CLAUDE.md: "Outbound connections only via netguard."

---

## Wave I: Dialer and ringing

### I1: Number entry and speed dial (#22, #24, #28, #32, #33, #35)
**Owns:** `frontend/src/pages/Phone.tsx`, `frontend/src/components/Dialpad.tsx`, `frontend/src/lib/phoneFormat.ts`
(new), `frontend/src/lib/phoneFormat.test.ts`, `backend/models_speeddial.py` (new), `backend/api/speeddial.py`
(new), `frontend/src/components/settings/SpeedDialSection.tsx` (new), `tests/test_speeddial.py` (new).
- #22: as-you-type display formatting from a compact in-repo region table: NANP, UK, DE, FR, AU, JP, plus a generic
  E.164 grouping. The region comes from `ring_region`/locale. The display is formatted, the dialled value is raw.
  No libphonenumber (too big).
- #24: the number field is a real input with caret editing. Dialpad inserts at the caret, and backspace deletes
  before the caret.
- #32: `Paste` chip when `navigator.clipboard.readText` exists and the clipboard holds a number-like string (asked
  only after the user taps it; no polling).
- #33: `abc` keyboard toggle (`aria-label="Use text keyboard"`) for `user@domain`. Validated against the existing
  number charset, and the server's `pN-out` FILTER already allows it.
- #35: warnings before dialling: doubled country code (`+11…`, `+4444…`), too short for its country, `00` followed by
  `+`. The sheet offers `Call anyway`/`Fix`.
- #28: `speed_dials(owner_id, digit 2..9, label, number, UNIQUE(owner_id,digit))`. Long-press 2–9 dials it. Empty
  slots offer "Assign". Section to manage the slots.
**Tests:** vitest for the formatting and sanity tables; pytest for speed-dial CRUD/cap/404. E2E (`e2e_dialer.py`):
typing `5551234567` shows `(555) 123-4567` and the call goes to the raw digits (PBX log). Long-press 2 with a slot →
call. `+1 1 555…` shows the warning.

### I2: Incoming-call experience (#38, #40, #41, #42, #43, #44, #45, #51, #178, #181)
**Owns:** `frontend/src/components/IncomingCall.tsx`, `frontend/src/components/CallWaitingBanner.tsx`,
`frontend/src/components/IncomingToast.tsx` (new), `frontend/src/components/SlideToAnswer.tsx` (new),
`frontend/src/components/RingFlash.tsx` (new), `frontend/src/phone/tones.ts`, `frontend/src/lib/ringStyle.ts` (new),
`frontend/src/components/settings/RingingSection.tsx` (new), `backend/models_reminders.py` (new),
`backend/api/reminders.py` (new), `tests/test_reminders.py` (new).
- Per-device ring style (localStorage):
  - `ringMode: ring|vibrate|silent|flash` (#43).
  - `escalate` volume ramp 20 %→100 % over 6 s (#42).
  - `slideToAnswer` (#38; pointer + keyboard fallback, `aria-label="Slide to answer"`, with the buttons kept on desktop).
  - `speakCaller` through speechSynthesis (#178, in the UI language, after the first ring, once).
  - `flash` full-screen flash, reduced-motion aware (#181).
  - `ringHere` on/off with an optional schedule (#51: e.g. silent before 18:00; the incoming call still shows).
- #41: `Send to voicemail` → `decline(id, 486)`. The plain `Decline` uses 603 (consistent with the C3 decision).
- #40: `Remind me` (10/30/60 min) creates `reminders(id, owner_id, number, name, due_at, sent_at)`. A lifespan loop
  (30 s) sends a push through `push.send_to_user` with `url: "?dial=<n>"`. Cap 20 pending per user.
- #44: under the caller name: "Last call: yesterday, 4 min" (from the history cache, formatted with `format.ts`).
- #45: on desktop widths (≥ 1024 px) with the page focused on another tab, show the non-modal `IncomingToast`
  (`aria-label="Incoming call toast"`) instead of the full screen.
- Exports `setRingOverride(fn(call) → {pattern?: string, silent?: boolean})` for I3's distinctive ring.
**Tests:** reminders CRUD, cross-user 404, and the loop sends once (fake push). E2E (`e2e_incoming.py`): bob sets
`Vibrate only` and alice calls. `window.dialdeck.ringtone()` returns `"vibrate"` and the incoming screen is visible.
Bob taps `Send to voicemail`, and alice's call ends with a busy/486 reason. Bob taps `Remind me` → the API lists one
reminder.

### I3: Alert-Info distinctive ring, intercom, auto-answer, hide caller ID (#31, #47, #48, #49)
**Owns:** `backend/asterisk/render.py`, `backend/schemas.py`, `backend/profiles.py`, `backend/api/dialrules.py`,
`backend/models.py` (ProfileSettings columns), `backend/migrations/alertinfo.py` (new),
`backend/models_contactflags.py` (new), `frontend/src/lib/alertInfo.ts` (new), `frontend/src/lib/alertInfo.test.ts`,
`frontend/src/components/PrivacyToggle.tsx` (new), `frontend/src/pages/Profiles.tsx`,
`frontend/src/components/ContactSheet.tsx`, `demo/pbx/extensions.conf`, `tests/test_render.py` + snapshots,
`tests/test_alertinfo.py` (new).
- Data (`m_i3_profile_alert`): `profile_settings.alert_info VARCHAR(8) 'off'` (`off|ring|intercom`),
  `cid_privacy VARCHAR(8) 'none'` (`none|header|prefix`), `cid_prefix VARCHAR(8) ''` (validated `^[*#0-9]{1,6}$`).
  `contact_flags(contact_id PK, owner_id, auto_answer 'off'|'muted'|'open')` (#47).
- Render, inbound (only when `alert_info != off`): in `pN-in`,
  `Set(DD_AI=${FILTER(A-Za-z0-9<>:;=._/@-,${PJSIP_HEADER(read,Alert-Info)})})` and the same for
  `Call-Info` (answer-after), each truncated to 128 chars. They're added to the `pN-web` dial in the existing
  pre-dial handler (C3 added one for `X-DialDeck-Silent`: extend it, keep it local to `pN-in`, give it an exact-match
  exten, and make a direct entry into it `Hangup()`).
- Render, outbound: `cid_privacy=header` → in `pN-out`, if `${PJSIP_HEADER(read,X-DialDeck-Privacy)}`=`1` then
  `Set(CALLERID(pres)=prohib)` (the upstream endpoint sends `Privacy: id` with `trust_id_outbound=yes`, set only when
  the mode is header). `prefix` → `Set(DIALNUM=<esc(prefix)>${DIALNUM})` under the same condition. Every value goes
  through `esc()`. With everything off, the output is byte-identical to the current snapshot.
- Frontend: `alertInfo.ts` parses `<uri>;info=alert-internal|external|intercom|auto-answer`, `Call-Info:
  answer-after=N` and the Cisco/Polycom/Yealink variants, and maps them to ring patterns (internal = double ring).
  It registers an incoming interceptor:
  - intercom/auto-answer is honoured only when the line has `alert_info=intercom`: answer after a 2-tone beep, **mic
    muted by default**, `Unmute` prominent;
  - contact auto-answer (#47) uses `contact_flags`: `muted` (default when enabled) or `open` (with a warning in the
    sheet);
  - never auto-answer while another call is active.
- PrivacyToggle (`aria-label="Hide my number for this call"`) adds the outgoing header for the next call only.
- Demo PBX: `exten => 1999` dials 1002 with `PJSIP_HEADER(add,Alert-Info)=<http://x>;info=alert-internal`, and
  `1998` dials 1002 with `info=intercom` + `Call-Info: answer-after=0`.
**Tests:** render isolation: profile A's settings never appear in B; header values with `;Dial(`, newlines or `${`
are filtered; exact `h/i/t` still there; the snapshot is unchanged when off. Schemas reject a bad prefix. E2E
(`e2e_alertinfo.py`): bob sets the line to `intercom`, carol dials 1998, and bob's call becomes active by itself with
`Unmute` visible. Bob's line set to `off` → 1998 rings normally. Alice with `cid_privacy=header` and the toggle on
calls 1002, and the PBX log shows `Privacy: id`/anonymous presentation. **Risks:** auto-answer is an eavesdropping
vector (opt-in per line, mic muted by default, beep, never during a call, caller-ID spoofing documented); dialplan
correctness (run the full isolation suite).

**Wave I integrator:** mount PrivacyToggle in Phone (next to the line chip) and RingingSection/SpeedDialSection in
More. Connect `setRingOverride` ↔ `alertInfo`. Start the reminder loop. Add the demo PBX extens.

---

## Wave J: In-call and history

### J1: In-call tools and post-call sheet (#63, #65, #66, #68, #72, #73, #74, #120 capture)
**Owns:** `frontend/src/components/InCall.tsx`, `frontend/src/components/PostCallSheet.tsx` (new),
`frontend/src/components/InCallContactCard.tsx` (new), `frontend/src/lib/quality.ts` (new) + test,
`frontend/src/phone/tones.ts` (hold beep only), `frontend/src/components/settings/InCallSection.tsx` (new).
- #63 hold reminder: a soft beep every 30 s while any call is held (toggle).
- #65: tapping the name opens the contact card (numbers, notes, `Add to contacts` if unknown).
- #66: a notes field (`aria-label="Call notes"`), kept as a draft per call.
- #68: chimes at user-set minute marks (e.g. 10, 30) per line.
- #73: confirm hang-up when the call is longer than N minutes or a call is on hold (toggle).
- #74: `Speaker` button (`selectAudioOutput()`/`setSinkId` where they exist; hidden otherwise).
- #120: `quality.ts` computes a MOS-like score (simplified E-model from RTT, jitter and loss over the call) from
  stats samples. On `ended`, it gets the summary.
- #72: `PostCallSheet` (setting: off/after calls > 10 s): duration, MOS badge, 1–5 rating, note, `Add contact`,
  `Call again`. It saves through the J3 contract.
**Contract with J3:** `POST /api/history/annotate {profile_id, direction, number, started_at_ms, note?, rating?,
quality?: {mos, rtt_ms, jitter_ms, loss_pct}}` → `{id}`. The server matches the caller's own row (same
profile/direction/number suffix, start within ±15 s) or stores a pending annotation that's applied when the row closes
(10 min TTL). The browser doesn't know Asterisk's uniqueid, so it never needs it.
**E2E** (`e2e_incall.py`): alice calls 600, types a note, hangs up, and the post-call sheet shows. She rates it 4, and
`GET /api/history` shows note + rating + mos on the newest row. With hang-up guard set to 0 min, `Hang up` asks for
confirmation.

### J2: Feature-code buttons, park/pickup, forwarding guide, saved DTMF (#57, #58, #59, #60, #26)
**Owns:** `backend/models_features.py` (new), `backend/api/features.py` (new), `frontend/src/pages/FeatureButtons.tsx`
(new), `frontend/src/components/FeatureStrip.tsx` (new), `frontend/src/components/ForwardingGuide.tsx` (new),
`frontend/src/lib/featurePresets.ts` (new) + test, `tests/test_features.py` (new).
- `feature_buttons(id, owner_id, profile_id NULL, contact_id NULL, label 32, kind dial|dtmf|transfer|pickup, template
  32, position, where phone|incall|both)`. The template charset is `[0-9*#+,;]` plus placeholders `{number}`, `{ext}`,
  `{slot}`. Cap 40 per user. `profile_id`/`contact_id` must be the caller's own (404).
- Presets labelled "verify on your PBX": FreePBX (`*72{number}` forward on, `*73` off, `*78`/`*79` DND, `70` park,
  `*8` group pickup, `**{ext}` directed pickup), Asterisk defaults (`700` park, `*8`), 3CX, Generic.
- Behaviour:
  - `dial` places a call (prompting for placeholders);
  - `dtmf` sends in-call (#26: contact-scoped buttons appear only on calls with that contact, e.g. "Send PIN");
  - `transfer` = blind transfer to the code (#57 Park; the slot is announced by the PBX as audio, so the UI says
    "Listen for the slot", plus a `Retrieve` button prompting `{slot}`);
  - `pickup` dials code+ext (#58; L2 reuses it for BLF pickup).
- #60 ForwardingGuide: pick a preset, enter the number, `Turn on`/`Turn off` dial the codes. A banner says it's set
  on the PBX and DialDeck can't verify it. The last action is remembered locally.
- Nothing reaches the Asterisk config: codes are dialled through `pN-out` like any number.
**Tests:** CRUD, cap, template validation, contact/profile 404. E2E (`e2e_features.py`): alice adds a dial button
"Echo" `600`, taps it from the strip, and the call to 600 is active. A dtmf button `4242` on the 602 call → the PBX log
shows 4242.

### J3: History backend: detail, export, retention, digest, stats, annotations (#78, #83, #84, #85, #87 + APIs for #66/#79/#80/#90/#120)
**Owns:** `backend/api/history.py`, `backend/models.py` (CallRecord columns), `backend/migrations/history_meta.py`
(new), `backend/historyjobs.py` (new), `frontend/src/pages/CallDetail.tsx` (new),
`frontend/src/components/StatsCard.tsx` (new), `frontend/src/lib/historyApi.ts` (new), `tests/test_history_meta.py`
(new).
- `m_j3_history_meta` adds to `call_records`: `note VARCHAR(1000) ''`, `rating INT NULL`, `mos REAL NULL`,
  `quality_json VARCHAR(200) ''`, `tags VARCHAR(200) ''` (comma list, ≤ 5 tags of ≤ 24 chars `[\w -]`),
  `follow_up BOOL 0`, `pinned BOOL 0`.
- API (own rows only):
  - `POST /api/history/annotate` (contract above);
  - `PATCH /api/history/{id} {note?, rating?, tags?, follow_up?, pinned?}`;
  - `POST /api/history/bulk {ids, action: delete|seen|tag|untag, tag?}` (≤ 500);
  - `GET /api/history?number=&tag=&follow_up=&before=&limit=` (cursor paging for K1);
  - `GET /api/history/export.csv?from=&to=` (CSV-injection safe: prefix `'` on `=+-@`);
  - `GET /api/history/stats?weeks=8` (calls and minutes per week per line, computed in SQL);
  - `GET/PUT /api/me/history-prefs {retention_days: 0|30|90|180|365, digest: bool}` (table `history_prefs`).
- #84: a daily lifespan job deletes the user's own rows older than the retention.
- #85 digest: when a user had ≥ 2 missed calls while no device was online, one push "3 missed calls (Alice,
  Bob…)" after 15 min quiet, instead of N separate pushes. It uses the existing missed-push hook.
- #78 CallDetail page: every call with that number, durations, line, MOS, notes, tags. Opened from Recents and
  ContactDetail (integrator hooks).
- #87 StatsCard (sparkline bars, theme tokens), mounted by the integrator in Recents' header menu.
**Tests:** annotate matching (±15 s, wrong user can't match, pending TTL), CSV injection, retention job scope (own
rows only), digest batching, stats. E2E is covered by J1/K1.

**Wave J integrator:** mount FeatureStrip in Phone (above the favorites) and InCall (`where`), and PostCallSheet in
App. Add `Page "features"`, `"calldetail"`. Wire CallDetail links. Start the jobs.

---

## Wave K: Recents, audio, devices

### K1: Recents power features (#79, #80, #82, #88, #89, #90)
**Owns:** `frontend/src/pages/Recents.tsx`, `frontend/src/components/VirtualList.tsx` (new),
`frontend/src/components/TagEditor.tsx` (new), `frontend/src/components/FollowUps.tsx` (new). It uses J3's API
(merged by now).
- #88: windowed rendering (fixed-height rows, overscan, keeps the sticky date headers), plus cursor paging on scroll.
- #79: tag chips on rows and a tag filter chip.
- #80: `Follow up` toggle in the row menu and a "To call back" list at the top (`aria-label="Follow-ups"`).
- #90: `Pin` keeps a row on top.
- #82: `Select` mode with checkboxes, `Delete`, `Mark seen`, `Tag` (bulk API, undo toast for delete).
- #89: unknown numbers get `Copy` and `Search the web` (opens `https://duckduckgo.com/?q=<number>` in a new tab after
  a click; no automatic lookup).
**E2E** (`e2e_recents2.py`): pin a row and it stays first after reload; tag "work" and filter "work" shows it;
select 2 rows → Delete → Undo restores them; 300 seeded rows scroll without more than ~60 `li` in the DOM.

### K2: Audio processing and devices (#109, #110, #111, #112, #115, #116, #121, #180)
**Owns:** `frontend/src/lib/audioDevices.ts`, `frontend/src/lib/audioPrefs.ts` (new),
`frontend/src/lib/audioGraph.ts` (new), `frontend/src/phone/tones.ts`,
`frontend/src/components/settings/AudioProcessingSection.tsx` (new).
- #109: echo cancellation, noise suppression and auto gain toggles per device, applied through
  `phone.setMediaPrefs({audio})` and live `applyConstraints` on the current track.
- #110: `Music mode` (all processing off, Opus stereo/high bitrate) for the current call.
- #111: `Low bandwidth` (Opus `maxaveragebitrate=16000`, `useinbandfec=1`, `usedtx=1`). Auto-suggested when
  `navigator.connection.saveData` or the effective type is ≤ 3g.
- #112/#180: `audioGraph.ts` via `setRemoteAudioProcessor`: gain 0–200 % (`aria-label="Call volume"`), mono
  down-mix, L/R balance.
- #115: separate device choice for ringing vs calls, per browser (extends the existing ringer routing).
- #116: Bluetooth hint when the label matches `/bluetooth|airpods|hands-?free|headset \(/i` ("hands-free mode lowers
  quality").
- #121: short connect/disconnect/hold-on/off tones from engine events (toggle, default on).
**Tests:** vitest for the constraint mapping and SDP fmtp output (via G3's modifier). E2E (`e2e_audio.py`): alice
turns on Low bandwidth and calls 600; the local SDP (`window.dialdeck.localSdp()`) contains `useinbandfec=1;usedtx=1`.
Volume 200 % gives the echo call growing bytesReceived (graph didn't break playback).

### K3: WebHID headsets, headset answer, network test, test recording (#50, #117, #119, #122)
**Owns:** `frontend/src/lib/webhid.ts` (new), `frontend/src/lib/hidTelephony.ts` (new) + test,
`frontend/src/components/settings/HeadsetSection.tsx` (new), `frontend/src/components/NetworkTest.tsx` (new),
`frontend/src/components/MicTestRecorder.tsx` (new), `frontend/src/pages/Diagnostics.tsx`.
- #117: Chromium only (`'hid' in navigator`, hidden otherwise). `Pair headset` → `requestDevice` filtered on HID
  Telephony usage page 0x0B. It parses input reports for Hook Switch (0x20), Phone Mute (0x2F) and Flash, and writes
  the Off-Hook/Ring/Mute LEDs (LED page 0x08) from engine events. The device is remembered (`getDevices`). Vendor
  quirks (Jabra, Poly, Yealink) live in a table.
- #50: hook press answers a ringing call or hangs up the active one; mute is synced both ways.
- #119: full network test: ICE gathering against the `/webrtc` STUN/TURN config (host/srflx/relay found, UDP
  blocked?), the TURN-needed verdict, and RTT plus loss via a 10 s `*7979` echo call. Plain-language result.
- #122: record 5 s with MediaRecorder and play it back locally (never uploaded).
**Tests:** vitest for the HID report parser on fixture byte arrays (Jabra and Poly sample descriptors). E2E
(`e2e_diag2.py`): run Network test, and the "Direct UDP" row is green in the demo. Test recording produces a playable
blob (duration > 4 s).

**Wave K integrator:** mount sections; add `localSdp()` to `window.dialdeck`.

---

## Wave L: Presence and hand-off

### L1: Local presence, household status, own-line in-use, focus (#97 local, #99, #100, #101, #104)
**Owns:** `backend/presence.py` (new: the hub), `backend/callevents.py` (new: pub/sub), `backend/models_presence.py`
(new), `backend/api/presence.py` (new), `backend/asterisk/manager.py`, `backend/asterisk/ami.py`,
`frontend/src/lib/presenceStore.ts` (new), `frontend/src/components/PresenceDot.tsx` (new),
`frontend/src/components/FavoritesStrip.tsx`, `frontend/src/components/ContactDetail.tsx`,
`frontend/src/components/settings/PresenceSection.tsx` (new), `tests/test_presence.py` (new).
- `callevents.py`: `subscribe(fn)`, and the manager publishes typed events (`call_start`, `call_answer`, `call_end`,
  `device_state`, `contact_status`) from the existing UserEvents plus `DeviceStateChange`/`ContactStatus` for
  `PJSIP/pN-web`. O3's webhooks subscribe here too.
- Hub state per profile: `idle|ringing|busy|offline`. Per user: manual status `available|busy|away|dnd`, optional
  `until`. The hub exposes `publish_lamp(user_id, key, state)` for L2.
- `user_presence(user_id PK, status, until, share bool default false, share_activity bool default false, focus_until)`.
- Visibility: you always see your own lines (#101: "Work line in use on another device", from your own pN-web
  channels/contacts). Other users' status/activity is visible only if **they** opted in, and only as presence
  (never numbers or names of the people they're calling).
- #97 local: a favorite/contact number maps to an opted-in user's listed extension (H3 directory), giving a lamp.
- #104: `Focus` for 30/60/120 min sets DND on all your devices (the engine already honours DND; the store syncs it from
  `/api/presence/me`) and clears itself.
- Transport: SSE `GET /api/presence/stream` (cookie auth, 25 s heartbeat, at most 3 streams per user, backpressure
  drop). No new WS protocol.
**Tests:** an AMI event fixture with two users: B's state leaks to A only when B shares; no numbers in payloads; own
lines always visible; focus expiry. E2E (`e2e_presence.py`): carol shares presence, alice has favorite 1003 and sees
a green `Presence available` dot. Carol calls 600, and alice's dot becomes `Presence busy` within 3 s. Bob (sharing
off) shows no dot.

### L2: Upstream BLF, experimental and PBX-dependent (#97 upstream, #98)
**Owns:** `backend/blf/__init__.py`, `backend/blf/sipclient.py`, `backend/blf/dialoginfo.py` (new),
`backend/models_blf.py` (new), `backend/api/blf.py` (new), `frontend/src/components/settings/BlfSection.tsx` (new),
`frontend/src/lib/blfApi.ts` (new), `demo/pbx/pjsip.conf` + `demo/pbx/extensions.conf` (hints, TCP),
`tests/test_blf.py` (new).
**Why not Asterisk:** Asterisk 22 has no outbound dialog-event SUBSCRIBE. `asterisk-devicestate` publication only works
Asterisk-to-Asterisk and writes into a **global** device-state namespace, so two profiles' "1003" would collide
(breaking per-profile isolation). So DialDeck subscribes itself, app-side:
- `sipclient.py` is a minimal RFC 3265/4235 subscriber over **TCP or TLS only** (UDP is reported as unsupported in
  v1). It uses the profile's upstream credentials (decrypted in memory only, digest MD5/SHA-256) and receives
  in-dialog NOTIFYs on the same connection (`Contact` with `;transport=tcp`, `ob`).
- Re-subscribe at 80 % of Expires. At most 20 watched extensions per profile and 200 per instance.
- `dialoginfo.py` parses NOTIFY XML (DOCTYPE refused, 64 KB cap) into `idle|ringing|busy`.
- Tables: `blf_profile(profile_id PK, owner_id, enabled, status: ok|unsupported|auth_failed|error, detail)` and
  `blf_watch(id, owner_id, profile_id, ext VARCHAR(32) ^[0-9*#]{1,32}$)`.
- 489/403/405/timeout → `unsupported`. The UI then shows "Your PBX doesn't allow BLF subscriptions" and the lamps
  hide. No retry storm (backoff up to 30 min).
- States are published into the L1 hub keyed `blf:<profile>:<ext>`, visible to the owner only.
- #98: tapping a lamp that shows ringing dials the profile's pickup button template (J2 `pickup` kind, default
  `**{ext}`). If none is configured, it asks the user to configure one.
- Demo PBX: TCP transport, `exten => 1003,hint,PJSIP/1003`, `allow_subscribe=yes`, `subscribe_context`.
**Tests:** dialog-info parsing (full/partial state, malformed), digest auth vectors, a fake TCP SIP server (asyncio)
driving 200/NOTIFY/489, isolation (another user's watches are never returned or published to them). E2E
(`e2e_blf.py`, only when the demo PBX profile uses TCP; the integrator adds a TCP line for alice): alice watches 1003,
carol calls 600, and alice's lamp is busy. Carol rings bob, alice taps the ringing lamp, and alice picks up
(`**1002`, demo PBX pickup). **Risks:** a new network/parsing surface (caps, XML guard, owner-only), PBX variability
(feature marked experimental), credential use outside Asterisk (memory only, never logged). **Needs the user's go-ahead
(decision 2).** If declined, L2 is skipped and #97 is local-only.

### L3: Device hand-off (#69)
**Owns:** `backend/api/handoff.py` (new), `backend/asterisk/render.py`, `frontend/src/components/HandoffSheet.tsx`
(new), `frontend/src/lib/handoff.ts` (new), `tests/test_handoff.py` (new), `tests/test_render.py` + snapshots.
- A pull model: on device B, "Calls on your other devices" lists your own active calls
  (`GET /api/handoff/calls`: AMI `CoreShowChannels` filtered to channels named `PJSIP/pN-web-*`/`pN-up` of **your
  own** profiles), with `Take call here` (`aria-label="Take call here"`).
- `POST /api/handoff {channel}` checks ownership and creates a single-use token (60 s). AMI `Setvar
  DD_HANDOFF=<token>` on the bridged `pN-up` channel, then `Redirect` it to `pN-in,ddhandoff,1`.
- Render: exact exten `ddhandoff` in `pN-in`: `GotoIf($["${DD_HANDOFF}"=""]?deny)` (a PBX caller dialling
  "ddhandoff" gets nothing), then `Dial(${PJSIP_DIAL_CONTACTS(pN-web)},30,b(…predial…))` with the header
  `X-DialDeck-Handoff: ${DD_HANDOFF}`, and on failure `Hangup()`; `deny` → `Hangup(21)`. Same context, no
  cross-context Goto.
- The engine interceptor on B: if the header token equals the one B requested, it auto-answers silently. Other
  devices ignore handoff-tagged INVITEs (no ring) and get CANCEL when B answers. Device A's leg ends when the bridge
  breaks, and A shows "Moved to another device".
- History: the row stays one call (`DD_REC` unchanged, no second CallStart).
**Tests:** you can't hand off another user's channel (404); token single-use and expiry; render: `ddhandoff` exists
only in the owner's `pN-in` and is guarded; snapshot. E2E (`e2e_handoff.py`): bob signs in on two contexts (bob, bob2).
Alice calls 1002, bob answers, and bob2 taps `Take call here`. bob2 has an active call with growing bytes, bob has
none, and alice's call is the same session (its id didn't change, and its bytesReceived keeps growing).
**Risks:** Redirect on bridged channels (spike first; the fallback is a REFER-to-self through the `pN-web` leg,
reported); the caller hears a short silence.

**Wave L integrator:** L1 owns `manager.py`. L3 needs an AMI action helper; if L3 had to add one, the integrator moves
it into `manager.py`. Mount the presence chip in the Layout header (more state lives in the store) and HandoffSheet in
Phone. Configure the demo PBX TCP line for the L2 E2E.

---

## Wave M: Accounts and household admin

### M1: Passkeys (#196)
**Owns:** `backend/webauthn.py` (new), `backend/cbor.py` (new), `backend/models_webauthn.py` (new),
`backend/api/webauthn.py` (new), `frontend/src/pages/Login.tsx`, `frontend/src/lib/webauthn.ts` (new),
`frontend/src/components/settings/PasskeysSection.tsx` (new), `tests/test_webauthn.py`, `tests/test_cbor.py` (new).
**No new dependency:** a minimal CBOR decoder (`cbor.py`: major types 0–5 and 7, definite lengths, depth ≤ 6, max 16 KB,
duplicate map keys rejected) plus `cryptography` for the keys.
- RP ID and origin come from `PUBLIC_URL` (G1), never from the Host header. When it's unset, passkeys are disabled
  with an admin hint. Setting `PASSKEYS_ENABLED` (default true).
- Registration (signed-in user, password re-entered unless the session is < 10 min old): options with
  `pubKeyCredParams [-7 ES256, -8 EdDSA, -257 RS256]`, `residentKey: preferred`, `userVerification: required`,
  `attestation: none`, `excludeCredentials`. Finish verifies clientDataJSON (`type`, challenge = the stored
  single-use challenge, 5 min, `origin` = PUBLIC_URL origin, no `crossOrigin`), and authData (`rpIdHash`, UP+UV flags,
  AT present, credential id ≤ 1023 bytes, COSE key → a `cryptography` public key with kty/crv/alg consistency). The
  attestation statement is ignored (none model, documented).
- `webauthn_credentials(id, user_id idx, credential_id UNIQUE b64url, public_key_cose, sign_count, transports, label,
  backup_eligible, created_at, last_used_at)` and `webauthn_handles(user_id PK, handle 32 random bytes)`. The handle
  is not the integer id.
- Login (usernameless/discoverable, with conditional UI where supported): `/login/begin` is IP-rate-limited and its
  challenge is bound to an httpOnly 5-min cookie. `/login/finish` maps `userHandle` → user, verifies the signature
  over `authData || SHA256(clientDataJSON)` (ES256 DER, Ed25519, RS256 PKCS1v15-SHA256), and the counter (if both are
  non-zero and new ≤ stored → reject and log a clone warning).
- Then it issues the normal session (E1 `user_sessions`, the shared cookie helper in `backend/auth.py`). UV is
  required, so **the passkey counts as MFA and TOTP isn't asked** (decision 5). Disabled users are refused, and
  `must_change_password` still forces a change.
- Purpose `unlock` (for M3): `/login/begin?purpose=unlock` for the signed-in user returns `{ok}` without a new session.
- UI: Login `Sign in with a passkey`; PasskeysSection to add, rename and delete.
**Hand-off:** the admin's "reset 2FA" in `api/users.py` also deletes passkeys (one line).
**Tests:** official-style vectors generated in the test with `cryptography` keys (ES256, Ed25519, RS256); wrong
origin/rpId/challenge reuse/UV missing/counter regression/foreign credential all fail; CBOR malformed corpus; an
unset PUBLIC_URL disables it. E2E (`e2e_passkeys.py`): Chromium CDP `WebAuthn.enable` + `addVirtualAuthenticator
{protocol:ctap2, hasResidentKey, hasUserVerification, isUserVerified}`. Bob adds a passkey, logs out, and signs in with
`Sign in with a passkey`, landing on Phone. **Risks:** a crypto-verification bug (vectors + negative tests), origin
confusion behind proxies (PUBLIC_URL is explicit).

### M2: Admin live board, announcements, account templates, privacy, call-me-back notes (#189, #193, #194, #197, #103)
**Owns:** `backend/models_admin.py` (new), `backend/api/board.py` (new), `backend/api/announcements.py` (new),
`backend/api/templates.py` (new), `backend/api/notes.py` (new), `backend/api/profiles.py`, `backend/api/users.py`,
`frontend/src/pages/Users.tsx`, `frontend/src/pages/AdminBoard.tsx` (new),
`frontend/src/components/AnnouncementBanner.tsx` (new), `frontend/src/components/NotesInbox.tsx` (new),
`frontend/src/components/settings/PrivacySection.tsx` (new), `tests/test_admin_board.py`, `tests/test_templates.py`,
`tests/test_notes.py` (new).
- #189 `GET /api/admin/board` (admin only): per user, lines registered y/n, devices online, on-call y/n, quiet hours
  now, last seen. Taken from the L1 hub and the registration status. **No numbers, no names of the other parties.**
- #197 `privacy_prefs(user_id PK, hide_activity bool default false, admin_history_meta bool default false)`.
  `hide_activity` hides on-call/devices on the board. `admin_history_meta` (default **off**) lets admins see that
  user's history metadata (time, direction, duration, line, *no* numbers) at `GET /api/admin/users/{id}/history-meta`;
  otherwise 404.
- #193 `announcements(id, text ≤ 200, level info|warn, starts_at, ends_at, created_by)`, admin CRUD.
  `GET /api/announcements/active` for everyone. The banner is dismissible per id (localStorage). Plain text only.
- #194 `profile_templates(id, name, server_host, server_port, transport, domain, codecs, expiry, voicemail_number,
  video)`, admin CRUD, validated by the same `schemas.py` validators as profiles. `POST
  /api/profiles/from-template/{tid} {label, username, auth_username?, password, display_name?}` reuses the profile
  create path. The user never sees or edits the template's server fields (shown read-only).
- #103 `callback_notes(id, from_user, to_user, text ≤ 280, created_at, read_at)`. Only to users listed in the H3
  directory, 20 per day per sender. A push to the recipient, the NotesInbox (badge), and "Leave a note" after an
  unanswered internal call (hook into the call-ended event when the number matches a directory user).
**Tests:** board fields have no numbers, `hide_activity` is honoured, history-meta is 404 without consent, template
validation (bad host → 400), a non-admin gets 403 on admin routes, note rate limit and the recipient must be listed.
E2E (`e2e_admin2.py`): admin posts an announcement and bob sees the banner. Admin creates the template "Demo PBX",
carol adds an account from it with 1003/demo-1003, and it registers. The admin board shows carol "on call" during a
call to 600.

### M3: Simple mode, kiosk, guest access, app lock (#177, #199, #200, #195)
**Owns:** `backend/models_policy.py` (new), `backend/api/policy_user.py` (new), `backend/api/applock.py` (new),
`backend/deps.py`, `frontend/src/components/Layout.tsx`, `frontend/src/pages/SimpleHome.tsx` (new),
`frontend/src/pages/KioskHome.tsx` (new), `frontend/src/components/AppLock.tsx` (new), `frontend/src/lib/appLock.ts`
(new), `frontend/src/components/admin/UserModeEditor.tsx` (new), `frontend/src/components/settings/AppLockSection.tsx`
(new), `tests/test_policy.py`, `tests/test_applock.py` (new).
- `user_policy(user_id PK, mode normal|simple|kiosk|guest, set_by_admin bool, expires_at NULL)`. Admins set any mode
  (`PUT /api/admin/users/{id}/mode`); users can switch themselves between normal and simple unless an admin locked it.
- `deps.current_user` enforces it:
  - guest past `expires_at` → 401 and the account is disabled;
  - kiosk/guest → **non-GET requests refused (403)** except an allowlist (logout, push subscribe/decline, history
    seen, applock verify, presence status, contacts read).
  This blocks profile/settings/contacts mutations server-side, not only in the UI.
- #177 SimpleHome: giant favorite tiles (photo/initial), big dialpad, minimal chrome, no Accounts/More (Settings
  behind a long-press + app-lock PIN). Respects large-text settings.
- #199 KioskHome: favorites grid + intercom (works with I3 auto-answer). No tabs. Wake lock always on, full-screen
  button.
- #200 Guest: admin creates a user in guest mode with expiry and assigns one line (through the admin profile route).
  The guest UI has no settings, and an expiry banner shows.
- #195 App lock: a per-user PIN (`app_lock(user_id PK, pin_hash bcrypt, updated_at)`, 4–8 digits). The lock is opt-in
  **per device**, after 1/5/15 min hidden or idle.
  - `POST /api/me/applock/verify`: 5 failures → 60 s lockout (doubling); 10 → that session is revoked (E1).
  - Passkey unlock through M1 `purpose=unlock` (integrator hook if M1 merges first).
  - The overlay covers the UI, but incoming calls can still be answered or declined and an active call keeps its
    controls (decision 7).
  - It's documented as a privacy screen, not a defence against someone holding an unlocked device with devtools.
**Tests:** a kiosk/guest POST to `/api/profiles` gets 403 and the allowlist works; guest expiry → 401 + disabled;
PIN lockout/backoff/revocation; the policy can't be self-escalated (a user PUT of kiosk→normal when admin-set gets 403).
E2E (`e2e_modes.py`): admin sets carol to kiosk, and carol's page shows `Kiosk home` with no tab bar; her POST to
favorites (via `page.request`) gets 403. Bob enables app lock with PIN 2468 and `appLock.lockNow()` (debug hook) shows
the lock. A wrong PIN fails and 2468 unlocks. While locked, alice calls bob and `Answer` works.

**Wave M integrator:** mount UserModeEditor in Users and AnnouncementBanner/NotesInbox in App. Wire unlock-with-passkey.
Add `Page "board"`.

---

## Wave N: Look, feel, onboarding

### N1: Appearance (#141, #143, #153, #154, #155, #175, #176, #184)
**Owns:** `frontend/src/index.css`, `frontend/src/lib/theme.ts` (new), `frontend/src/components/DesktopPane.tsx`,
`frontend/src/components/Dialpad.tsx`, `frontend/src/components/settings/AppearanceSection.tsx` (new),
`frontend/src/components/StatusBadge.tsx` (new).
- #141: 6 accents as token sets for light and dark, each checked for contrast ≥ 4.5:1 with `accent-fg`.
- #143: AMOLED theme (`--surface: #000`).
- #176: high-contrast theme (AAA text, 2 px focus rings, borders on every control).
- #155: density compact/comfortable (CSS variable for row heights).
- #175: rem-based sizing audit; works at 200 % OS text. Fixes go in index.css; per-page overflow bugs are listed for Q.
- #153: landscape and short-screen dialpad (`@media (max-height: 600px)` grid, keys scale with `min(vw,vh)`).
- #154: tablet three-pane (contacts | detail | dialer) at ≥ 900 px in DesktopPane.
- #184: `StatusBadge` = shape + icon + label (registered ✓ / failing ✕ / ringing ◔), used by the integrator wherever
  dots show colour alone (RegBadge, presence, BLF).
- `theme.ts` replaces `applyTheme` (the integrator swaps the call in `store.ts`).
**E2E** (`e2e_appearance.py`): pick AMOLED and `getComputedStyle(body).backgroundColor` is `rgb(0, 0, 0)`; accent
"violet" persists across reload; at a 844×390 landscape viewport every Dialpad key is visible with no scroll; axe-like
contrast check on Phone in high-contrast (computed colors).

### N2: Motion, sheets, skeletons, empty states, tab bar (#144, #145, #147, #148, #149, #152, #156, #162)
**Owns:** `frontend/src/components/Layout.tsx`, `frontend/src/components/Sheet.tsx` (new),
`frontend/src/components/Skeleton.tsx` (new), `frontend/src/components/PullToRefresh.tsx` (new),
`frontend/src/components/EmptyState.tsx` (new), `frontend/src/components/TransferSheet.tsx`,
`frontend/src/components/ContactSheet.tsx`, `frontend/src/components/FavoriteSheet.tsx`,
`frontend/src/pages/Recents.tsx`, `frontend/src/pages/Contacts.tsx`, `frontend/src/pages/Phone.tsx`,
`frontend/src/components/settings/TabsSection.tsx` (new).
- #149: one `Sheet` (focus trap, Esc, drag-to-dismiss, `role="dialog"` + `aria-modal`, safe-area). The three sheets
  move onto it with no behaviour change.
- #144: page/sheet transitions with the View Transitions API where it exists, CSS fallback, off under
  `prefers-reduced-motion`.
- #145: ringing pulse → timer morph.
- #147: stronger key press state; key tones on/off.
- #148: pull-to-refresh on Recents/Contacts (touch only).
- #152: skeletons replace "Loading…".
- #162: empty states with a next action (Recents → "Make a call", Contacts → "Import", Favorites → "Add").
- #156: choose the first tab and hide or reorder the optional tabs (per user, synced in P1; localStorage now).
**E2E** (`e2e_motion.py`): the Transfer sheet opens, Esc closes it, and focus returns to the trigger. Setting the first
tab to Recents, then reloading at `/` (no hash), opens Recents. An empty Contacts for a new user shows the `Import
contacts` action.

### N3: Demo mode, contextual help, what's new, tips, shortcuts (#161, #166, #167, #168, #169)
**Owns:** `frontend/src/phone/demo.ts` (new), `frontend/src/components/HelpTip.tsx` (new),
`frontend/src/components/WhatsNew.tsx` (new), `frontend/src/whatsnew.json` (new),
`frontend/src/components/Tips.tsx` (new), `frontend/src/components/ShortcutSheet.tsx` (new),
`frontend/src/lib/keyboard.ts`, `frontend/src/pages/Profiles.tsx`, `frontend/src/pages/AdminSettings.tsx`.
- #161: `Try demo` on the empty Accounts state and the first-run checklist. `phone.setSimulator(demo)` produces fake
  outgoing calls (ringback → answered → timer) and a scripted incoming "Demo caller" after 5 s. A banner "Demo mode ·
  Exit" shows, nothing touches the network, and history isn't written.
- #166: `HelpTip` (`?` button → popover, `aria-label="Help: <field>"`) on technical fields in Profiles (transport,
  auth user, domain, codecs, expiry) and AdminSettings (STUN/TURN, EXTERNAL_IP, RTP).
- #167: after a version change, the What's new sheet shows from `whatsnew.json` (once per version).
- #168: rotating one-line tips on the Phone empty state (dismissible, at most 1 per day).
- #169: `?` on desktop opens the shortcut list (generated from the keyboard map).
**E2E** (`e2e_onboarding.py`): a fresh user taps `Try demo`, the call screen shows "Demo caller" within 8 s, and
`Exit demo` leaves no recents row. `?` opens `Keyboard shortcuts`.

**Wave N integrator:** swap `applyTheme`→`theme.ts`; mount WhatsNew/Tips; replace colour-only dots with StatusBadge.
Refresh `docs/images` screenshots at the end of this wave (the visual changes have landed).

---

## Wave O: OS integration, voicemail, webhooks

### O1: OS integration and notifications (#127, #128, #130, #131, #132, #135, #136, #137)
**Owns:** `frontend/public/sw.js`, `frontend/public/manifest.webmanifest`, `backend/push.py`, `backend/api/push.py`,
`backend/models_notify.py` (new), `frontend/src/components/Layout.tsx` (WCO title bar only),
`frontend/src/pages/Shortcuts.tsx` (new), `frontend/src/components/settings/NotificationsSection.tsx` (new),
`frontend/src/components/LaunchOnLogin.tsx` (new), `extras/click-to-call/` (new MV3 extension), `docs/integrations.md`
(new, batch-owned), `tests/test_notify_prefs.py` (new).
- #130: `push_privacy: full|name|hidden` per user (`notify_user_prefs`). push.py builds the payload to match: `hidden`
  → "Incoming call" with no name or number in the payload at all, not just hidden on screen.
- #131: notification `tag` per caller, with "3 missed calls from Alice" collapsing in sw.js.
- #132: `notify_prefs(profile_id PK, owner_id, push_incoming, push_missed, quiet_json)`, checked in push.py per line.
- #127: Shortcuts page with a drag-to-bookmarks link (`javascript:` opening `PUBLIC_URL/?dial=<selection>`) and the
  extension: context menu "Call with DialDeck", options page for the instance URL, `contextMenus` permission only.
- #128: copyable `?dial=` recipes for iOS Shortcuts and Android, also in `docs/integrations.md`.
- #135: a card for installed desktop PWAs explaining how to enable start at login, per OS.
- #136: `display_override: ["window-controls-overlay","standalone"]` with `env(titlebar-area-*)` in the Layout
  header.
- #137: `Compact window` opens a 360×640 popup window of the app (installed desktop only).
**Tests:** pytest for payload redaction per mode (`hidden` contains no number anywhere) and per-line suppression.
E2E (`e2e_os.py`): set push_privacy hidden, then `POST /api/push/test` (or a captured payload hook) has no digits.
The manifest has `display_override`. The Shortcuts page bookmarklet href contains `?dial=`.

### O2: Visual voicemail over IMAP (optional, admin-enabled) + voicemail number auto-fill (#92, #91)
**Owns:** `backend/vvm.py` (new), `backend/models_vvm.py` (new), `backend/api/vvm.py` (new),
`frontend/src/pages/Voicemail.tsx` (new), `frontend/src/components/VoicemailButton.tsx`,
`frontend/src/lib/presets.ts`, `frontend/src/pages/Profiles.tsx`, `demo/fixtures/imap.py` (new), `tests/test_vvm.py`
(new).
- Settings `VISUAL_VOICEMAIL_ENABLED` (default false) and `IMAP_ALLOW_PLAINTEXT` (sensitive, for the demo only).
- `vvm_accounts(id, owner_id UNIQUE, host, port 993, username, secret_ciphertext, folder 'INBOX', from_filter, last_error)`.
  The host goes through `netguard.check_host` (allowlist + IP rules) and the connection is to the vetted IP with
  SNI. `imaplib.IMAP4_SSL` with a 10 s timeout; one connection per request (no persistent sessions on a 4 GB host).
- List: `UID SEARCH SINCE <90 days>` (+ `FROM` filter), `FETCH BODYSTRUCTURE ENVELOPE` for the newest 100, and keep
  messages with `audio/*` parts. The caller and duration are parsed from the Asterisk/FreePBX default subject/body
  templates (regex table).
- `GET /api/vvm/messages/{uid}/audio`: `UID FETCH BODY.PEEK[part]`, cap 10 MB. Base64 → temp file in
  `ASTERISK_RUN_DIR`. GSM-in-WAV (`wav49`) and `gsm` can't be played by browsers, so they're converted through
  Asterisk's own `file convert` CLI to PCM WAV and the temp files are deleted. Served `audio/wav` with `nosniff`,
  `Cache-Control: private, no-store`.
- `POST …/{uid}/seen`, `DELETE …/{uid}` (`\Deleted` + `UID EXPUNGE`, confirm in the UI). Rate limit 20/min.
- #91: presets carry their voicemail code (FreePBX `*97`, Asterisk default `*98`, 3CX `999`, …) and the profile's
  voicemail field offers "Use *97" when empty.
- UI: VoicemailButton long-press/secondary → the Voicemail page (when enabled and configured): list, play
  (`aria-label="Play voicemail from <name>"`), mark heard, delete, call back.
**Tests:** a fake IMAP server (asyncio, LOGIN/SELECT/UID SEARCH/FETCH/STORE/EXPUNGE subset); the disabled setting
gives 404; cross-user 404; non-allowlisted host 400; oversize part refused; the password is never returned; a
subject-parse table. E2E (`e2e_vvm.py`): admin enables it, bob configures `fixtures:1143` (plaintext allowed in the
demo env), the list shows "Voicemail from 1001", and Play yields `audio.duration > 1`. **Risks:** credentials (encrypted,
write-only), SSRF (netguard), large attachments (cap), the conversion temp files (RUN_DIR, unlinked in `finally`).

### O3: Home Assistant webhooks, account troubleshooting wizard, feedback bundle (#129, #165, #170)
**Owns:** `backend/webhooks.py` (new), `backend/models_webhooks.py` (new), `backend/api/webhooks.py` (new),
`backend/api/troubleshoot.py` (new), `frontend/src/pages/Diagnostics.tsx`,
`frontend/src/components/TroubleshootWizard.tsx` (new), `frontend/src/lib/feedbackBundle.ts` (new) + test,
`frontend/src/components/settings/WebhooksSection.tsx` (new), `demo/fixtures/webhook_sink.py` (new),
`tests/test_webhooks.py`, `tests/test_troubleshoot.py` (new).
- #129: setting `WEBHOOKS_ENABLED` (default false). `webhooks(id, owner_id, url, secret_ciphertext, events
  ring|answer|hangup|missed, include_caller bool default false, enabled, last_status, fail_count)`, at most 3 per user.
  - Subscribes to L1 `callevents` for the owner's profiles only. POSTs JSON `{event, line, direction, started_at,
    caller?}` through **netguard** (allowlist; Home Assistant on the LAN needs the host listed plus
    `OUTBOUND_ALLOW_PRIVATE`).
  - Header `X-DialDeck-Signature: sha256=<hmac>` and `X-DialDeck-Timestamp`.
  - 3 s timeout, no redirects, fire-and-forget queue (bounded at 100; drops logged). Auto-disabled after 20
    consecutive failures.
  - `Send test`.
- #165: `POST /api/profiles/{id}/troubleshoot` (owner only, once per 10 s) runs:
  - DNS resolve of the profile's own server;
  - AMI `PJSIPQualify pN-up` + contact RTT/status;
  - registration state and last code (mapped through `humanSipError` on the client);
  - EXTERNAL_IP sanity (set? matches the NAT checks);
  - the codec intersection note;
  - the last 5 call failures' hangup causes.
  The wizard renders each step green/amber/red with a fix. It probes only the profile's own configured host (which
  Asterisk already contacts), so it adds no new SSRF reach.
- #170: `Report a problem` builds a redacted JSON (version, UA, platform, `/api/system/checks`, reachability, event
  log, last stats; numbers redacted to their last 2 digits, no tokens or cookies). It's previewed before download.
**Tests:** webhook HMAC vector, netguard refusal, owner-only event routing (another user's call never fires your
hook), auto-disable; troubleshoot cross-user 404 and rate limit; vitest redaction (no `+?\d{5,}` survives). E2E
(`e2e_webhooks.py`): bob adds a webhook to `http://fixtures:8088/hook` (allowlisted in the demo env) and alice calls
bob; the fixture's `GET /received` shows `ring` then `hangup` with a valid signature. The troubleshoot wizard on bob's
line shows "Registration OK".

**Wave O integrator:** register settings; add `imap.py`/`webhook_sink.py` to the fixtures server; add
`Page "voicemail"`, `"shortcuts"`; add webhooks to the lifespan.

---

## Wave P: Account sync, shared lines, RTT spike

### P1: Self-service profile, settings sync, import/export everything (#190, #191, #192)
**Owns:** `frontend/src/pages/Account.tsx` (new), `frontend/src/lib/settingsSync.ts` (new) + test,
`backend/models_uiprefs.py` (new), `backend/api/account.py` (new), `backend/accountio.py` (new),
`tests/test_account_io.py` (new).
- #190: Account page: display name (`users.display_name` is new → migration `m_p1_user_display_name`), avatar (a
  colour or ≤ 256 KB uploaded image, magic-checked, stored like ringtones), default line, language (G2), links to
  Passkeys/2FA/Devices.
- #191: `user_ui_prefs(user_id PK, json ≤ 16 KB, updated_at)`. `settingsSync.ts` keeps an explicit allowlist of
  portable localStorage keys (theme, accent, density, first tab, ring style, key tones, in-call toggles; **never**
  device IDs, app-lock enablement or audio device choices). Last-write-wins with `updated_at`, synced on sign-in and
  on change (debounced).
- #192: `GET /api/account/export` → one JSON (`dialdeck-export` v1): prefs, contacts, favorites, speed dials, feature
  buttons, screening rules, directory listing, ui prefs. **No SIP passwords, no CardDAV/IMAP/webhook secrets** (listed
  as "re-enter"). `POST /api/account/import` (≤ 5 MB): preview counts → apply, merging with de-duplication. Every
  section is validated by the same schemas as its native endpoint.
**Tests:** export contains no secrets (grep for ciphertext fields), import validates and is atomic per section,
cross-user isolation, size cap. E2E (`e2e_account.py`): bob sets accent violet on context 1, and a second context
signs in as bob and gets violet. Export → import into carol shows bob's 3 contacts in carol's list (only after
carol's own preview/confirm).

### P2: Shared lines (#187), needs the user's decision
**Owns:** `backend/models_shares.py` (new), `backend/api/shares.py` (new), `backend/profiles.py`,
`backend/api/profiles.py`, `backend/api/phone.py`, `backend/api/history.py`, `backend/asterisk/render.py`,
`backend/asterisk/manager.py`, `frontend/src/pages/Profiles.tsx`, `frontend/src/components/admin/LineSharing.tsx`
(new), `tests/test_shares.py` (new), `tests/test_render.py`.
- `profile_shares(profile_id, user_id, created_by, UNIQUE)`. Only admins share a line. The owner stays the owner.
- Members get the line in `GET /api/profiles` as `shared: true` (label, colour, registration only; server and
  credentials hidden; not editable), plus `/webrtc` creds for the **same** `pN-web` (each member's devices are more
  contacts). Unsharing rotates the `pN-web` password, which drops every device, and members re-fetch.
- One context pair per profile is kept: no new contexts, and no cross-profile reach.
- History: CallStart/End for a shared profile writes one row per member + owner. Presence/hand-off treat members as
  owners of that line.
- Every `owner_id == user.id` profile lookup is replaced by `accessible_profile(user, pid, write=False)`. A grep test
  enforces that no raw owner check is left in the profile-touching routes.
- CLAUDE.md rule "Users only ever see their own profiles" becomes "…their own or admin-shared profiles; non-members
  get 404."
**Tests:** a non-member gets 404 everywhere, a member can't edit or delete, unshare rotates creds, history fan-out,
the WS proxy accepts a member and rejects a non-member, render unchanged. E2E (`e2e_shares.py`): admin shares alice's
line with carol. Bob calls 1001, and both alice and carol ring; carol answers and alice's ringing stops. Then unshare
→ carol's line disappears and registration drops. **If the user declines**, skip P2 and mark #187 "won't do".

### P3: RTT exploration spike (#179)
**Owns:** `docs/rtt.md` (new, batch-owned), `tools/rtt_spike.py` (new, not in CI).
A research batch (≤ 15 min, so P3 also takes the integrator's backlog clean-up notes): Asterisk 22 passes `t140`/`red`
text between SIP endpoints, but browsers have no RFC 4103 and Asterisk has no WebRTC data channels. The spike
confirms this with `pjsip show endpoint` capabilities on the demo stack (the integrator runs the script) and writes up
the options: (a) a text-only side channel over the app WebSocket (not interoperable), (b) a gateway, (c) won't do. It
recommends one. No product code.

**Wave P integrator:** decision gate for P2 before spawning it. If P2 is declined, the wave runs P1 + P3 only.

---

## Wave Q: i18n sweep and accessibility hardening (#171 finish, #182, #183)

Every legacy string is moved to `t()`, `fr` and `ar` are completed, RTL is finished, and the a11y lint becomes blocking.
Partition by path so the agents never collide. At wave start the integrator runs `rg -l '>[A-Z][a-z]+'
frontend/src` and attaches the file list to each batch.

- **Q1: call UI.** Owns `frontend/src/phone/**`, `pages/Phone.tsx`, `pages/Recents.tsx`, `pages/Contacts.tsx`,
  `pages/CallDetail.tsx`, and the components InCall, IncomingCall, IncomingToast, CallList, CallWaitingBanner,
  TransferSheet, VideoStage, Dialpad, DialSuggestions, SearchSheet, MiniCallWindow, PostCallSheet, HandoffSheet,
  FeatureStrip, ContactDetail, ContactSheet, ImportContacts, FavoritesStrip, FavoriteSheet, Mute*/MicLevel.
  Namespaces `call`, `recents`, `contacts`.
- **Q2: settings and admin.** Owns `pages/{More,Profiles,AdminSettings,AdminBoard,AdminDirectory,Users,Status,
  Diagnostics,Devices,Screening,Login,ChangePassword,Provision,FeatureButtons,Voicemail,Shortcuts,Account}.tsx`,
  `components/settings/**`, `components/admin/**`, TotpSetup, FirstRunChecklist, TroubleshootWizard, RingCheck.
  Namespaces `settings`, `admin`, `auth`.
- **Q3: everything else + CI audit.** Owns every remaining `components/*.tsx` and `lib/*.ts` with user strings
  (`sipErrors.ts`, mic messages, `platform.ts` copy), `public/sw.js`, `backend/i18n.py` (new: push/notification
  strings by the recipient's `user_prefs.language`; the sw only displays what the server sends), `backend/push.py`
  (string calls only), `eslint.config.js` (a11y rules → **error**, max-warnings 0), the
  `i18n/*/core.json` parity test (vitest: every `en` key exists in `fr` and `ar`, placeholders identical), and
  `tools/e2e_keyboard.py` (#183).
- **All three:** logical CSS classes in owned files (`ml-`→`ms-` etc.). Icons that imply direction (chevrons, back
  arrows) get `rtl:-scale-x-100`. Number/URI islands go in `<Ltr>`. #182: every interactive element has a unique,
  speakable accessible name (no duplicate "Call" buttons in one view: "Call Alice mobile"). Each agent fixes the lint
  warnings in its own files.
**E2E:** `e2e_keyboard.py` (#183): with no mouse, Tab/Enter/Space drive the full lifecycle: sign in, dial 600, mute,
hold, hang up, open Recents, call back, answer an incoming call from bob with Enter, and Esc declines. Plus `e2e_i18n.py`
extended: the whole flow in `fr` shows no English strings from a sentinel list, and in `ar` `dir=rtl` with the tab bar
mirrored and the keypad unchanged. The WebKit pass runs again. **Risks:** large diffs (partitioned by path); E2E
selectors break where aria-labels get translated. **Rule: aria-labels used as E2E selectors are translated, so E2E
runs in `en`**, and `e2e_i18n` uses roles/test ids only.

**Wave Q integrator:** flip CI lint to blocking; update README (features, i18n, BASE_PATH, integrations) and docs;
final screenshots.

---

## Wave R (optional, last): text messaging (#94, #96, #39)
### R1: SIP MESSAGE chat with PBX passthrough
Run only if the user wants it and the demo PBX test passes. **Owns:** `backend/asterisk/render.py`,
`backend/models_messages.py`, `backend/api/messages.py`, `frontend/src/pages/Messages.tsx`,
`frontend/src/lib/messagesStore.ts`, `tests/test_messages.py`, `demo/pbx/*`.
- Endpoints get `message_context` = their own existing context (`pN-out` for `pN-web`, `pN-in` for `pN-up`), so no
  new contexts.
- Message channels are recognised by `${MESSAGE(to)}` being set:
  - in `pN-out`: `MessageSend(pjsip:${EXTEN}@pN-up)` (URI validated with FILTER);
  - in `pN-in`: `MessageSend(pjsip:pN-web)` to every contact.
  - Both emit `UserEvent(DialDeckMessage, …)` with the body URI-encoded and ≤ 1 KB, so the app stores the thread
    (`messages(id, owner_id, profile_id, direction, peer, body, at, read_at)`) and pushes offline recipients.
- Only enabled per profile (`SIP_MESSAGE_ENABLED` setting + profile toggle).
- #39: "Decline with message" (canned texts) sends a MESSAGE to the caller, then 603.
- #96: unread badge on the Messages tab, plus a push.
**Tests:** isolation (a message from `pN-web` can only leave via its own `pN-up`); body injection (newline, `,` in the
UserEvent) is encoded. E2E: alice → 1002 "hi" appears in bob's thread through the demo PBX. **#95 SMS stays excluded.**

---

## Data model summary

| Batch | New tables | Migrations (append in this order) |
|---|---|---|
| G2 | — | `m_g2_prefs_locale` (user_prefs.language/hour_cycle/week_start) |
| H1 | carddav_accounts, carddav_cards | — |
| H3 | shared_contacts, shared_numbers, directory_listing | — |
| I1 | speed_dials | — |
| I2 | reminders | — |
| I3 | contact_flags | `m_i3_profile_alert` (profile_settings.alert_info/cid_privacy/cid_prefix) |
| J2 | feature_buttons | — |
| J3 | history_prefs | `m_j3_history_meta` (call_records note/rating/mos/quality_json/tags/follow_up/pinned) |
| L1 | user_presence | — |
| L2 | blf_profile, blf_watch | — |
| M1 | webauthn_credentials, webauthn_handles | — |
| M2 | privacy_prefs, announcements, profile_templates, callback_notes | — |
| M3 | user_policy, app_lock | — |
| O1 | notify_user_prefs, notify_prefs | — |
| O2 | vvm_accounts | — |
| O3 | webhooks | — |
| P1 | user_ui_prefs | `m_p1_user_display_name` |
| P2 | profile_shares | — |
| R1 | messages | — |

All new tables have `owner_id`/`user_id` FKs with `ondelete=CASCADE`. `backup.py` already copies the DB, and P1's
avatar files go under `DATA_DIR/avatars/<uid>/` (the integrator adds that to the backup).

## Settings added (through `register()`)
`PUBLIC_URL` (G1); `OUTBOUND_ALLOWED_HOSTS`, `OUTBOUND_ALLOW_PRIVATE`*, `CARDDAV_ENABLED`, `CARDDAV_SYNC_MINUTES` (H1);
`LDAP_*`, `LDAP_ALLOW_PLAINTEXT`* (H2); `PASSKEYS_ENABLED` (M1); `VISUAL_VOICEMAIL_ENABLED`,
`IMAP_ALLOW_PLAINTEXT`* (O2); `WEBHOOKS_ENABLED` (O3); `SIP_MESSAGE_ENABLED` (R1). *sensitive (password re-auth).
`BASE_PATH` is env-only.

## Asterisk config changes (each with isolation tests + snapshot)
I3: Alert-Info/Call-Info passthrough in `pN-in`, privacy header/prefix in `pN-out`. L3: guarded `ddhandoff` in `pN-in`.
P2: none (shared endpoints reuse `pN-web`). R1: `message_context` + MessageSend branches. Everything else stays
app-side. One render-owning batch per wave: I3, L3, P2, R1.

## E2E per wave (integrator, ONE stack)
G: full suite + `BASE_PATH=/dd` run + `e2e_webkit`, `e2e_i18n`, `e2e_dialing`. H: + `fixtures`; `e2e_carddav`,
`e2e_ldap`, `e2e_directory`. I: `e2e_dialer`, `e2e_incoming`, `e2e_alertinfo`. J: `e2e_incall`, `e2e_features`.
K: `e2e_recents2`, `e2e_audio`, `e2e_diag2`. L: `e2e_presence`, `e2e_blf`, `e2e_handoff` (bob2 context). M:
`e2e_passkeys`, `e2e_admin2`, `e2e_modes`. N: `e2e_appearance`, `e2e_motion`, `e2e_onboarding`. O: `e2e_os`,
`e2e_vvm`, `e2e_webhooks`. P: `e2e_account`, `e2e_shares`. Q: `e2e_keyboard`, `e2e_i18n` (full), WebKit pass. Keep
the run under ~15 min. If RAM is tight, the browser contexts for bob2/carol close right after their module.

## Security review focus per wave (Opus reviewer before the next wave)
G: absolute-URL leaks under BASE_PATH, cookie path. H: the netguard matrix, the BER parser, directory exposure.
I: header filtering into dialplan, auto-answer abuse. J: annotate cross-user matching, CSV injection. K:
`localSdp` debug hook dev-only? (It ships, but it's harmless: own SDP). L: presence leakage, BLF parser + credential
handling, hand-off ownership/token. M: WebAuthn verification, policy bypass via non-GET allowlist, PIN brute force.
O: payload redaction, IMAP/webhook SSRF, temp files. P: export secrets, shared-line authorization sweep. Q: none new.
R: MESSAGE routing isolation.

## Decisions needed from the user
1. **Shared lines (#187)** change the "own profiles only" rule into "own or admin-shared". Approve P2 or mark it won't-do.
2. **Upstream BLF (L2):** DialDeck runs its own minimal SIP SUBSCRIBE client (TCP/TLS only, experimental), because
   Asterisk can't relay upstream dialog state without breaking isolation. Approve, or limit #97 to local presence.
3. **LDAP:** in-house LDAPv3 subset over `socket`+`ssl` (recommended) vs adding `ldap3` (unmaintained since 2021).
4. **Languages:** French + Arabic as the two full translations (machine-drafted, need native review). Pick others?
5. **Passkeys** require user verification and then skip TOTP (passkey = MFA). OK?
6. **Intercom/auto-answer** is off by default, enabled per line/contact, with the **mic muted on auto-answer** unless
   the user picks "open mic" per contact. OK?
7. **App lock** still lets you answer or decline incoming calls and control an active call. OK?
8. **Admin board** shows registered/on-call by default (users can hide it). History metadata for admins only with the
   user's opt-in (default off). OK?
9. **Outbound network** stays blocked until the admin allowlists hosts. Private ranges are opt-in, and loopback/link-local are always blocked.
10. **Optional wave R** (SIP MESSAGE chat): run it or skip it. #61 recording and #95 SMS remain excluded.
11. **Frontend dev dependencies** (vitest, ESLint + plugins; `oxlint` fallback if typescript-eslint doesn't support TS 7). OK?

## User decisions (2026-11-28)
1. Shared lines (#187, P2): **build it.** Rule becomes "users only see their own lines or lines an admin explicitly shared with them". Update CLAUDE.md accordingly in P2.
2. BLF (L2): **DialDeck users only.** Presence/busy between DialDeck users; no upstream PBX SUBSCRIBE client.
3. SIP MESSAGE chat (wave R1): **skip.**
4. Full translations: **French, Spanish, German** (machine-drafted, flagged for native review). Arabic is NOT a full translation; keep RTL support with a small pseudo-RTL test locale only.
5. Defaults from the planner accepted: passkey counts as MFA; intercom/auto-answer off by default and answers muted; incoming calls answerable under app lock; admin board shows registered/on-call only, history metadata only with the user's opt-in; outbound integrations blocked until the admin allowlists hosts.
6. Still excluded: call recording (#61), SMS via provider (#95).


## Added batch (user request 2026-11-28): Intercom & paging ("walkie-talkie"), #47, #48, #49 extended

Schedule it in the wave that already holds the intercom/Alert-Info items (it supersedes those items' batch scope);
if that wave has already run, add it as an extra batch in the next wave. One Sonnet agent; it depends on the D3
push-to-talk code (lib/pushToTalk.ts) and the two-call engine.

**Receive (auto-answer intercom from the PBX):**
- Detect the common auto-answer signals on incoming INVITEs: `Alert-Info` containing `auto-answer`, `info=alert-autoanswer`,
  `intercom`, `answer-after=0` (with or without a delay), and `Call-Info: …;answer-after=N`.
- Per-user settings: off by default. Options: Allow intercom (all / only these numbers or contacts / nobody), play a
  chime first, auto-answer with the mic MUTED (default), max duration.
- Never auto-answer when another call is up, DND or quiet hours are on, or the caller is blocked. Show a distinct
  "Intercom from X" banner with Talk (unmute) and End buttons.
- Map distinctive `Alert-Info` ring hints (internal/external) to different ringtones (#49).

**Send (walkie-talkie paging button):**
- Per line, users define up to 8 "Intercom / Page" buttons: label, target (a paging group number or feature code plus
  extension, e.g. `*80101`, `7000`). Admins can add household-wide buttons (shared defaults).
- A big press-and-hold button on the phone screen (and a compact one in the favorites strip). Press starts the call
  to the target, with the mic live only while held. Release mutes; the call hangs up after a short configurable delay
  (default 1.5 s) unless pressed again. Space bar works on desktop (reuse lib/pushToTalk.ts), and Media Session /
  headset button where supported.
- Visual states: connecting, talking (live mic level), released. Haptics on press and release.
- Goes through the outbound policy (F2) and history like any call. Isolation: targets dial only via the line's own pN-up.

**Not in scope:** multicast paging (browsers can't receive multicast RTP), true half-duplex floor control
(MCPTT/Zello-style), and DialDeck-internal routing between users (the PBX does the fan-out).

**Tests/E2E:** demo PBX gets a paging extension that Dial()s 1001 and 1002 with `PJSIP_HEADER(add,Alert-Info)=<…>;info=alert-autoanswer`
(e.g. `7000`), plus an `*80<ext>` intercom pattern. tools/e2e_intercom.py: bob enables intercom; alice holds the
"Page" button for 7000. Bob auto-answers muted and receives audio; release ends the call. Bob with intercom off just
rings normally. Backend tests for settings validation and the header detection parser (frontend unit test via Vitest
once wave G lands).
