# Round 3 plan: native-app parity overnight

Goal: by morning DialDeck should feel like a full iOS/Android SIP app: video, two calls with waiting/attended
transfer/merge, a real address book with blocking and quiet hours, calls that survive network blips, and an admin
Settings page instead of env vars. Backlog numbers (#N) refer to `docs/backlog.md`.

Baseline: `wave2` plus the in-flight branch (push, `*7979` echo test, `/api/system/checks`, MWI + VoicemailButton,
`profile_settings` + `/api/profiles/{id}/settings`, DialRulesEditor, offline shell in `sw.js`). Every wave branches from
the integrated result of the previous wave.

## 0. Ground rules for every batch

**Process.** One Sonnet agent per batch, own worktree, branch `r3/<id>-<slug>`. Three batches per wave; the integrator
(lead) merges them in id order, wires the hand-over hooks, runs `pytest -q`, `npm run build`, black, and the E2E suite,
then the Opus reviewer runs before the next wave starts. Agents don't commit to `wave2`.

**Integrator-only files** (no batch edits these unless its ownership list names them):
- `backend/main.py` (router includes, model-module imports, lifespan hooks)
- `backend/migrations/__init__.py` (the `MIGRATIONS` list)
- `frontend/src/store.ts` (`Page` union/`PAGES`), `frontend/src/App.tsx` (page switch, global mounts),
  `frontend/src/components/Layout.tsx` (tabs, return bar; wave E2 is the only batch that owns it)
- `frontend/src/api.ts` (batches put their types in their own `lib/*Api.ts`)
- `tools/e2e.py`, `README.md`, `docs/*`, `CLAUDE.md`, `package.json`/lockfile, `requirements*.txt`
  (no new dependencies tonight. Raw-body uploads, no `python-multipart`.)

**Hand-over contract.** Every batch ends its report with a section called `INTEGRATION`, holding:
(1) exact snippets for integrator-only files (router include, `import backend.models_x  # noqa: F401`, lifespan
call, `Page` entry, `<App>` mount, Layout tab, More row); (2) its migration function name; (3) an E2E snippet in
`tools/e2e.py` style using only aria-labels/roles; (4) the call sites it expects in other batches' files.

**Data model.** New tables go in a new `backend/models_<feature>.py` module on the shared `Base` (precedent:
`models_ops.py`). `create_all()` builds new tables, so they need no migration. Adding a column to an existing table:
put `def m_<batch>_<what>(conn)` that uses `add_column` in `backend/migrations/<batch>.py`. The integrator appends it
to `MIGRATIONS` in merge order and never reorders.

**Security invariants** (CLAUDE.md, restated for agents): every per-user row has `owner_id`, every query filters on
it, and other users' ids return 404. Anything reaching Asterisk config is validated in `schemas.py` and passed
through `render.esc()`. No shared dialplan contexts, no `include`, no cross-context `Goto`. Exact `h`/`i`/`t` in every
generated context. Asterisk stays on 127.0.0.1. Secrets never go to the browser or into /data.

**UI invariants.** Mobile first at 390px, theme tokens only, every new control has a stable `aria-label` (listed
per batch: these are the E2E selectors), feature-detect every non-universal API and hide the control when it's
missing (no dead buttons on iOS).

---

## Wave A: Admin Settings, Video, Ringtones (mandatory)

### A1: Admin Settings GUI (settings table + live config)

**Owns:** `backend/config.py`, `backend/settings.py` (new), `backend/models_settings.py` (new),
`backend/api/settings.py` (new), `backend/migrations/settings.py` (new), `backend/asterisk/manager.py`,
`backend/sso.py`, `backend/schemas.py`, `frontend/src/pages/AdminSettings.tsx` (new),
`frontend/src/lib/settingsApi.ts` (new), `tests/test_settings.py` (new).
**Doesn't touch:** `render.py` (A2), `api/profiles.py` (A2), `More.tsx` (A3).

**Key trick: no reader rewrites.** Remove each GUI-editable constant from `config.py` and add a PEP 562 module
`__getattr__(name)` that returns `settings.get(name)`. All existing `config.TURN_URL`, `config.OIDC_ISSUER`,
`config.SESSION_HOURS` … readers become live without editing their files. `OIDC_ENABLED` becomes computed. Fix the
one `from ..config import ASTERISK_ENABLED` (env-only, stays a constant, so it's fine) and grep for module-level
caching of any editable value.

**Classification:**

| Class | Variables |
|---|---|
| Env-only (shown read-only on the page with "environment only") | `DATA_DIR`, `STATIC_DIR`, `SECRET_KEY`, `DIALDECK_VERSION`, `ASTERISK_ENABLED`, `ASTERISK_RUN_DIR`, `ASTERISK_HTTP_PORT`, `ASTERISK_AMI_PORT`, uvicorn bind/port, `FORWARDED_ALLOW_IPS`, `ADMIN_USERNAME`/`ADMIN_PASSWORD` (bootstrap only) |
| GUI, live | `SESSION_HOURS`, `COOKIE_SECURE`, `LOG_LEVEL` (sets the root logger now; Asterisk verbosity takes effect at the next Asterisk restart), `TURN_URL`/`TURN_USERNAME`/`TURN_PASSWORD` (read on the next `/webrtc` fetch), `VAPID_SUBJECT` (`mailto:`/`https:` only), `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_REDIRECT_URL`, `OIDC_LABEL`, `OIDC_GROUPS_CLAIM`, `OIDC_AUTOCREATE`, `OIDC_SESSION_HOURS`, new `DEFAULT_RING_REGION`, new `DEFAULT_RINGTONE` |
| GUI, live, **sensitive** (PUT needs the admin's password + TOTP if enabled) | `ADMIN_BACKUP_HTTP`, `AUTH_PROXY_HEADER`, `AUTH_PROXY_TRUSTED_IPS`, `AUTH_PROXY_AUTOCREATE`, `AUTH_PROXY_GROUPS_HEADER`, `AUTH_PROXY_ADMIN_GROUP`, `OIDC_ADMIN_GROUP`, `OIDC_LINK_BY_USERNAME` |
| GUI, needs RTP reload (new calls only) | `STUN_URL`, `RTP_START`/`RTP_END` (warn: must match the published UDP ports; Docker/K8s port maps don't change by themselves) |
| GUI, needs Asterisk restart (drops calls/registrations) | `EXTERNAL_IP`, `SIP_PORT` |

**Settings service (`backend/settings.py`).** `SPECS: dict[str, Spec]`, each with `key, env, type (bool|int|str|secret|enum),
default, group, label, help, apply ("live"|"rtp_reload"|"asterisk_restart"), sensitive, validate`. In-memory cache:
`await load(db)` (integrator calls it in the lifespan right after `create_all`), then `get(key)` resolves in order:
env var non-empty → DB → default. `source(key)` returns `env|db|default`. `async put(db, changes, actor)` validates
all keys first (all-or-nothing), encrypts secrets with `crypto.encrypt`, writes, refreshes the cache, runs apply
hooks (`logging.getLogger().setLevel`, `sso._cache.clear()` when an `OIDC_*` value changes, re-run the
`sso.proxy_auth_problem()` checks and refuse a header-auth config that `validate_startup` would reject). Single
uvicorn process, so no cross-process invalidation. Env `DIALDECK_SETTINGS_LOCKED=true` makes the whole page
read-only (GitOps/K8s). Audit-log keys changed (never values) to logger `dialdeck.audit`.

**Validation in `schemas.py`** for Asterisk-bound values: `EXTERNAL_IP` is an IPv4/IPv6 literal, `STUN_URL` is
`stun:host[:port]` with a hostname charset, ports are 1024–65535, `RTP_START` < `RTP_END`, range ≤ 10000 ports and no
overlap with `SIP_PORT`. All of these still go through `esc()` in render (already the path).

**Table** `app_settings(key VARCHAR(64) PK, value_json TEXT, updated_at, updated_by INT NULL)`.
Migration `m_a1_app_settings`: `CREATE TABLE IF NOT EXISTS` (documents the schema bump; create_all also covers it).

**API** (admin only; non-admins get 403, as the other admin routes do):
- `GET /api/admin/settings` → `{locked_all, groups:[{id,label}], items:[{key,label,help,group,type,options,min,max,
  value (null for secrets), secret_set, default, source, locked, env_var, apply, sensitive}], pending: "none"|
  "rtp_reload"|"asterisk_restart", active_calls}`.
- `PUT /api/admin/settings` `{values:{key: value|null /* null = reset to default */}, password?, totp?}` → 400
  `{errors:{key:msg}}`, 409 if a locked key is included, 401 `password_required` for sensitive keys. Returns the GET
  body plus `applied`.
- `POST /api/admin/settings/asterisk` `{mode:"now"|"when_idle"}`: applies pending Asterisk changes.
- `GET /api/settings/client` (any signed-in user) → `{default_ring_region, default_ringtone}` (A3 depends on this exact
  shape).

**Applying Asterisk changes safely (`manager.py`).** `apply_runtime(kind)` under the existing `_lock`:
re-render the base files (pjsip.conf transports, rtp.conf) into `ASTERISK_RUN_DIR` atomically, keeping the old copies.
For `rtp_reload`: `module reload res_rtp_asterisk.so`, and restore the old files if it fails. For `asterisk_restart`:
reuse `stop()`'s unregister-first path, then `core stop now` (or `core stop when convenient` for `when_idle`, which
Asterisk itself defers until no channels are left). The supervisor restarts it, and `prepare()` must re-read settings
so the new values are used. Keep a `pending` flag until the restart happens. Never write secrets outside RUN_DIR.

**UI** (`AdminSettings.tsx`): schema-driven groups (Sign-in & sessions, Single sign-on, Header auth, Media & network,
Notifications, Defaults, Backups, Logging). Locked rows show the value with a lock icon and "Set by environment
(`ENV_NAME`)". Secrets show "•••• set / Replace / Clear". Save bar with a dirty count. Sensitive changes open a
password(+TOTP) prompt. A restart banner shows "N active calls · Restart now / Restart when idle". aria-labels:
`Server settings`, `Save settings`, `Restart now`, `Restart when idle`, each field `aria-label=<label>`.

**Acceptance.** pytest: env value wins and is locked (PUT gets 409), secrets are never returned (GET body and logs),
invalid EXTERNAL_IP/ports give 400, a sensitive key without a password gives 401, a non-admin gets 403,
`config.SESSION_HOURS` reflects a PUT immediately, a header-auth change with `*` trusted IPs is refused, OIDC discovery
cache is cleared on issuer change. E2E: admin opens More → Server settings, changes Session length, saves, reloads,
and the value persists. Asserts `EXTERNAL_IP` shows locked when the compose sets it (e2e compose sets it to "", which
counts as unset and so is editable: assert the unlocked state).
**Risks:** lockout through header-auth/OIDC misconfig (mitigated by the sensitive re-auth, the same refusals as at
startup, and env always winning so the operator can recover with an env var); restart drops calls (explicit button,
call count shown, when-idle default).

### A2: Video calls (VP8/H.264 pass-through)

**Owns:** `frontend/src/phone/engine.ts`, `frontend/src/pages/Phone.tsx`, `frontend/src/components/IncomingCall.tsx`,
`frontend/src/components/VideoStage.tsx` (new), `frontend/src/components/CameraPicker.tsx` (new, exported),
`frontend/src/lib/videoDevices.ts` (new), `frontend/src/pages/Profiles.tsx`, `backend/asterisk/render.py`,
`backend/asterisk/templates/modules.conf`, `backend/profiles.py`, `backend/api/dialrules.py`, `backend/api/profiles.py`,
`backend/models.py` (ProfileSettings column), `backend/migrations/video.py`, `demo/pbx/pjsip.conf`,
`tests/test_render.py` + snapshots.

**Data:** `profile_settings.video_enabled BOOLEAN NOT NULL DEFAULT 0` (migration `m_a2_profile_video`). Exposed through
the existing `GET/PUT /api/profiles/{id}/settings` as `video: bool`, and in the `/webrtc` response as `video: bool` (the
engine reads it at connect).

**Asterisk.** When `video` is on, `pN-web` gets `allow=opus,ulaw,alaw,vp8,h264` and `pN-up` gets
`allow=<codecs>,vp8,h264`, both with `max_video_streams=1`. The video codec order is the same on both legs, because
Asterisk cannot transcode video. Off: today's output byte-for-byte (snapshot unchanged). Verify that `webrtc=yes` implies
`bundle=yes`/`rtcp_mux` in Asterisk 22, and make sure `res_format_attr_vp8.so` and `res_format_attr_h264.so` are loaded.
Demo PBX: `allow = ulaw,alaw,vp8,h264` on `[ext]`.

**Frontend:**
- Dialer: a `Video call` button next to Call, only when the active line has video and `mediaDevices` exists.
  Outbound uses constraints `{audio, video:{deviceId, width:{ideal:640}, height:{ideal:480}, frameRate:{ideal:24}}}`.
  Sender `maxBitrate` is 800 kbps.
- Incoming: detect `m=video` with a non-zero port in the INVITE body. The incoming screen then shows `Answer with video`
  and `Answer audio only`. Audio-only sets the video transceiver to `recvonly`, so they still see us, if they send.
- In-call `VideoStage`: remote video full-bleed (`aria-label="Remote video"`), draggable self-view corner (mirrored,
  `aria-label="Self view"`), controls `Camera off`/`Camera on` (`track.enabled` + `replaceTrack(null)`, no
  renegotiation), `Flip camera` (when there's more than one videoinput: `facingMode` user/environment on mobile),
  `Full screen` (Fullscreen API, with an iOS fallback to CSS full-bleed), `Picture in picture` (only when
  `document.pictureInPictureEnabled`). Wire `navigator.mediaSession.setActionHandler("enterpictureinpicture")` where it
  exists, for automatic PiP in Chrome.
- Mid-call upgrade: `Start video` on an audio call sends a re-INVITE through `session.invite({sessionDescriptionHandlerOptions:
  {constraints:{audio:true, video:…}}})`. If the answer has video port 0 or a 488, show the notice "The other side
  doesn't support video" and keep audio.
- Audio fallback: an outbound video INVITE answered 488/415 automatically retries audio-only once.
- Held call: pause the local video track. Camera permission errors map to human messages (reuse `micMessage` style).
- `phone.stats()` gains `video: {bytesSent, bytesReceived, framesDecoded, framesSent, frameWidth, codec}`.
- `CameraPicker` (deviceId stored per browser like the audio devices) is exported. The integrator mounts it in More's
  Audio & video section.

**E2E** (integrator adds after the existing alice/bob calls; Chromium already runs with `--use-fake-device-for-media-stream`,
which gives a test pattern): enable video on both profiles (UI toggle `Video calls` in the account form). Alice clicks
`Video call` to 1002, and Bob clicks `Answer with video`. After 5 s, on **both** pages: `stats().video.framesDecoded > 30`,
`bytesReceived` grows between two samples 2 s apart, and `video[aria-label="Remote video"]` has `videoWidth > 0`.
Then `Camera off` on alice: bob's `framesDecoded` stops growing (or the decoded fps falls) within 3 s. Screenshot
`19-video-call`. Plus an audio-only fallback: alice calls 600 (echo, ulaw-only PBX context) with `Video call` and gets
an active call with no Remote video.
**pytest:** render snapshot with video on/off, and video codecs appear only for the opted-in profile. **Risks:** codec
mismatch across the hairpin gives black video (the E2E asserts frames); keyframe recovery depends on Asterisk FIR/PLI
relay; iOS Safari standalone PiP is limited (feature-detected). CLAUDE.md's "no video without a deliberate decision":
this batch is that decision, and the integrator updates the rule's wording.

### A3: Ringtone picker + custom uploads

**Owns:** `frontend/src/phone/tones.ts`, `frontend/src/lib/ringtones.ts` (new),
`frontend/src/components/RingtonePicker.tsx` (new, reused by C2), `frontend/src/pages/More.tsx`,
`backend/models_prefs.py` (new), `backend/api/prefs.py` (new), `backend/api/ringtones.py` (new), `backend/backup.py`,
`tests/test_ringtones.py` (new).

**Data:** `user_prefs(user_id PK FK cascade, ringtone VARCHAR(80) DEFAULT '', ring_region VARCHAR(4) DEFAULT '',
updated_at)`, a generic per-user prefs row that later batches extend in their own tables.
`user_ringtones(id, owner_id FK cascade, label VARCHAR(64), stored_name VARCHAR(64) /* uuid.ext */, mime, size,
created_at)`. Files go in `DATA_DIR/ringtones/<user_id>/<uuid>.<ext>` (0600) and are included in backups (`backup.py`).

**API:**
- `GET/PUT /api/me/prefs` `{ringtone: "builtin:<id>"|"custom:<id>"|"", ring_region: ""|na|uk|eu|au|jp}`. The id is
  validated against `index.json` ids or the user's own custom ids.
- `GET /api/ringtones` → the user's custom list.
- `POST /api/ringtones?label=` with a raw body (Content-Type `audio/mpeg|audio/mp4|audio/x-m4a|audio/wav|audio/ogg`),
  stream-read with a hard cap of 2 MB (413), at most 5 per user (409). Magic bytes are checked (ID3/MPEG frame sync,
  `ftyp`, `RIFF…WAVE`, `OggS`) and must match the declared type.
- `GET /api/ringtones/{id}/file`: owner only (404 otherwise), the stored mime, `X-Content-Type-Options: nosniff`,
  `Content-Disposition: inline`, `Cache-Control: private, max-age=86400`.
- `DELETE /api/ringtones/{id}`. Its `sweep_orphans()` removes dirs of deleted users; the integrator calls it in the
  lifespan.

**Frontend.** `tones.ts`: `startRingtone(remote?: string)` plays the chosen file through WebAudio:
fetch → `decodeAudioData` → looping `AudioBufferSourceNode` with a 1 s gap → existing `ringerNode()` (keeps the
ringer-device routing), plus the existing vibration. It caches decoded buffers and falls back to the synthesized ring
on any error/offline. **Ringback stays synthesized per region.** `setRingtoneResolver(fn: (remote) => string|undefined)`
is exported so C2 can return a per-contact ringtone (resolution order: contact → user pref → admin default → `classic`).
`lib/ringtones.ts` loads `index.json`, `/api/me/prefs`, and `/api/settings/client` (falls back if 404) at sign-in, and
mirrors them to localStorage for offline. The ring region pref syncs to the server too, and the admin
`DEFAULT_RING_REGION` applies when the user has no pref.
More → "Ringtone" section: list of the 12 built-ins + customs, radio-select with a ▶ preview (one at a time, stops on
leave), `Upload ringtone` (file input `accept="audio/*"`, size pre-check), delete custom. aria-labels: `Ringtone`,
`Preview <label>`, `Upload ringtone`, `Delete ringtone <label>`.
**Hand-over:** the integrator changes the engine's `startRingtone()` call to `startRingtone(remote)` if B1 hasn't yet.
**Acceptance.** pytest: an oversized upload gets 413, a mismatched magic gets 400, a 6th upload gets 409, another user's
file gets 404, a deleted user's files are swept, prefs validation. E2E: bob selects "Marimba" (`aria-label="Ringtone"`
radio), reloads, the selection persists. During alice→bob ringing,
`page.evaluate("window.dialdeck.ringtone()")` returns `"builtin:marimba"` (add that debug getter).
**Risks:** iOS needs the existing `unlockAudio()` gesture; background tabs may not play audio (push covers it); upload
abuse is capped by size/count/type.

---

## Wave B: Two calls, Contacts core, UX kit

### B1: Two-call engine + call waiting + Add call + Swap (#53, #46, #56)

**Owns:** `frontend/src/phone/engine.ts`, `frontend/src/pages/Phone.tsx`, `frontend/src/components/InCall.tsx` (new:
**first commit moves `InCall`/`Ctl`/`useTimer`/`useCallQuality` out of Phone.tsx unchanged**), `frontend/src/components/
IncomingCall.tsx`, `frontend/src/components/CallWaitingBanner.tsx` (new), `frontend/src/components/CallList.tsx` (new),
`frontend/src/phone/tones.ts` (only adds `startCallWaitingTone()`).

**Engine model.** `usePhone.calls: Call[]` (max 2; each `Call` gets `id`). `call` stays as a derived *focused* call, so
Layout/App/Diagnostics keep working. Internally `sessions: Map<callId, {session, profileId, elsewhere, localEnd}>`,
each with its own `<audio>` element. Invariant: at most one non-held call, unless merged (C1). The new public API is
what C1/D1/D3/E2 build on, so keep these signatures:
`answer(id?)`, `hangup(id?)`, `toggleHold(id?)`, `swap()`, `holdAndAnswer(id)`, `endAndAnswer(id)`, `decline(id)`,
`dial(number, profileId?, opts?: {video?: boolean})`, `getLocalStream(id?)`, `getPeerConnection(id?)`,
`switchMic(deviceId)` (replaceTrack on every live call), `onCallsChanged` via the zustand store.
- Incoming while a call exists: no full-screen takeover. `CallWaitingBanner` at the top (`aria-label="Call waiting"`)
  with `Hold and answer`, `End and answer`, `Decline` (486), plus the caller name/line, and a call-waiting beep
  (440 Hz, 2×200 ms every 10 s) in the active call's earpiece (not the ringer). DND still rejects. A third call is
  rejected 486 with the existing "missed while busy" recent.
- `Add call` in InCall: holds the current call and opens a dial overlay (number field + Dialpad + favorites, "On hold:
  Alice"). Same line by default, line switch allowed. Cancel resumes the held call.
- `CallList`: with 2 calls, a compact row per call (name, state "On hold"/timer, line). The `Swap` button switches which
  call is live (`aria-label="Swap calls"`). Ending the active call leaves the held one held, with a prominent `Resume`.
- Recents/history: one recent per session. Wake lock and Media Session stay held while any call is live.
- Replace the engine's `startRingtone()` call with `startRingtone(remote)`.
**Isolation:** each session is bound to the UA of its own leg; never route hold/DTMF/BYE through another leg's UA (key
everything by callId → session, never by "current leg").
**E2E** (needs a third user `carol` on 1003, created in the existing users step): alice→bob answered; carol→1002 gives
bob a `Call waiting` banner within 5 s, and bob clicks `Hold and answer`. Alice's state shows "On hold" (alice page
text) and bob's `stats()` for the focused call has growing bytesReceived. Bob clicks `Swap calls` and the focused call
is alice with growing media. Bob hangs up both. Then repeat with `End and answer`, after which alice's call has ended.
**Risks:** the biggest refactor of the night. The agent must keep every existing E2E check green (single-call path
unchanged). Each PBX must allow call waiting on the extension (the demo does).

### B2: Contacts core (#1, #9, #10, #12, partial #16)

**Owns:** `backend/models_contacts.py` (new), `backend/api/contacts.py` (new), `frontend/src/pages/Contacts.tsx`
(new), `frontend/src/components/ContactSheet.tsx` (new), `frontend/src/components/ContactDetail.tsx` (new),
`frontend/src/components/Avatar.tsx` (new), `frontend/src/lib/contactsStore.ts` (new), `frontend/src/lib/contacts.ts`,
`tests/test_contacts.py` (new).

**Data:** `contacts(id, owner_id FK cascade idx, name VARCHAR(80), company VARCHAR(80), notes VARCHAR(1000),
ringtone VARCHAR(80) DEFAULT '', preferred_profile_id INT NULL, created_at, updated_at)` and
`contact_numbers(id, contact_id FK cascade, owner_id idx, label VARCHAR(16) /* mobile|work|home|other|sip */,
number VARCHAR(64), digits VARCHAR(32) idx, position)`. C2 needs the ringtone/preferred line columns, so they exist
now and no migration is needed later. Limits: 5000 contacts and 10 numbers each per user. Number charset is
`[0-9+*#a-zA-Z@._-]` (SIP URIs allowed).
**Favorites stay as they are** (speed-dial strip, own table). Contact detail has a "Favorite" star per number that
calls the existing `/api/favorites`. (Decision: no data migration tonight.)
**API:** `GET /api/contacts` (full list, ETag), `POST`, `PUT /{id}` (numbers replaced wholesale), `DELETE /{id}`,
`POST /api/contacts/bulk-delete {ids}`. `preferred_profile_id` must be the caller's own profile (else 404). Other
users' contacts get 404.
**Frontend:** Contacts page: search box (`aria-label="Search contacts"`), A–Z sections with sticky headers, rows
with a colour avatar (stable hash of the name; initials), tap → `ContactDetail`: numbers with per-number call buttons
(`aria-label="Call <label> <number>"`), the preferred line used when set, recent calls with this contact (filtered
from `/api/history` by digits), Edit/Delete/Favorite. `+` (`aria-label="Add contact"`) opens `ContactSheet`
(name, company, numbers with label pickers, add/remove number, notes, preferred line select). `lib/contacts.ts`
`displayName()`/`matchContact()` now match contacts first, then favorites (same 7-digit suffix rule), from
`contactsStore`, which is loaded once after sign-in and on focus. Export `openAddContact(prefill?: {name, number})`
for C2/D2 hooks.
**Hand-over:** the integrator adds `Page "contacts"`, a Contacts tab (lucide `BookUser`) between Recents and Accounts,
and loads `contactsStore` in App after sign-in.
**Acceptance.** pytest: CRUD, 404 cross-user (read, update, delete, preferred_profile of another user), limits,
validation. E2E: bob adds contact "Alice Demo" 1001 and it appears in the list. Alice calls bob and bob's incoming
screen shows "Alice Demo".

### B3: UX kit: toasts/undo, haptics, human SIP errors, Recents polish (#150, #151, #146, #163, #76, #77, #81, #86)

**Owns:** `frontend/src/lib/toast.ts` (new), `frontend/src/components/Toaster.tsx` (new), `frontend/src/lib/haptics.ts`
(new), `frontend/src/lib/sipErrors.ts` (new), `frontend/src/components/SwipeRow.tsx` (new),
`frontend/src/pages/Recents.tsx`, `frontend/src/components/Dialpad.tsx`, `frontend/src/pages/Profiles.tsx`,
`frontend/src/components/FavoriteSheet.tsx`, `frontend/src/components/FavoritesStrip.tsx`.

- `toast(text, {action?: {label, run}, ms?: 4000, tone?})`: a single queue, bottom above the tab bar,
  `role="status"` `aria-live="polite"`, an action button (`aria-label` = the action label, e.g. "Undo"). The
  integrator mounts `<Toaster/>` in App.
- Undo: Recents delete/clear and favorite delete hide the row optimistically and call the API after 5 s unless undone.
- `haptic("tap"|"success"|"warning")`: `navigator.vibrate` when it exists (Android). It's a no-op on iOS, and is off
  when `prefers-reduced-motion`. Used on Dialpad keys in this batch. The integrator adds it to answer/hang-up in
  B1's components.
- `humanSipError(code, reason) → {title, detail, fix?}` covers 400, 401/407, 403, 404, 408, 480, 481, 484, 486, 487, 488,
  500, 502, 503, 600, 603, plus WS/ICE failures ("No audio path"). Used here in Profiles registration errors. C1 swaps
  the engine's `describe()` for it.
- Recents: filter chips `All / Missed / Incoming / Outgoing` + one per line when more than one line
  (`aria-label="Filter <name>"`, `aria-pressed`). Date headers: Today, Yesterday, weekday within 7 days, then
  locale date (`Intl`). `SwipeRow`: swipe left reveals Delete, swipe right calls (pointer events, 80 px threshold,
  reduced-motion aware). Every action is also reachable by a long-press/kebab menu (`aria-label="More actions for
  <name>"`) for keyboard/AT. "Mark all as seen" button.
**Acceptance.** E2E: on Recents, clicking `Filter Missed` shows only missed rows. Deleting a row shows a toast `Undo`;
clicking it restores the row. Loads without console errors at 390px. No backend changes.

---

## Wave C: Attended transfer + merge, Contacts II, Call screening

### C1: Attended transfer + local 3-way merge + Replaces guard (#54, #55, #163 wiring)

**Owns:** `frontend/src/phone/engine.ts`, `frontend/src/components/InCall.tsx`, `frontend/src/components/CallList.tsx`,
`frontend/src/components/TransferSheet.tsx`, `frontend/src/phone/conference.ts` (new), `backend/api/phone.py`,
`tests/test_ws_guard.py` (new).

- **Attended transfer:** the Transfer sheet gets two modes, `Transfer now` (existing blind) and `Consult first`. Consult
  holds A and dials the target as call B (B1 API). InCall then shows `Complete transfer` (`aria-label="Complete
  transfer"`) and `Cancel` (hang up B, resume A). Complete = `sessionA.refer(sessionB)` (SIP.js builds Refer-To with
  Replaces). Asterisk bridges the two remote parties (media hairpins through DialDeck, which is the accepted cost), and
  both browser dialogs end. Only enabled when both calls are on the **same line**; otherwise the button explains why.
  The NOTIFY sipfrag failure path shows "Transfer failed" and keeps both calls.
- **Local merge:** with 2 established calls, `Merge calls` mixes in the browser (`conference.ts`): one AudioContext;
  for each call, the outgoing track = mic + the other call's remote audio (`MediaStreamDestination`, `replaceTrack` on
  each sender); both remotes play locally; both unheld. UI "Conference · 2" with per-party `Hang up <name>` and `Split`
  (re-hold one, restore the original mic tracks). If one party leaves, revert the other to a normal call. Video is
  disabled while merged. Mute mutes the mic into both mixes.
- **Replaces guard (security):** in the `/ws-sip` proxy, track the Call-IDs of dialogs seen on *this* socket (from
  requests/responses in both directions). For browser→Asterisk messages, a `Replaces:` header or a `Refer-To` whose
  URI carries `Replaces=` (URL-decoded, case-insensitive header names) must reference a tracked Call-ID; otherwise drop
  the frame and log a warning. Each line has its own socket, so this also enforces same-line transfers, and stops one
  user (or line) from hijacking or transferring another's dialog even with a leaked Call-ID. Cap the tracked set (LRU
  500).
- Swap the engine's `describe()` for `humanSipError()` from B3.
**pytest:** proxy guard unit tests on raw SIP frames (allowed own Call-ID, foreign Call-ID dropped, encoded `Replaces%3D`,
compact headers, INVITE with Replaces). **E2E:** bob in a call with alice clicks Transfer → `Consult first` → 1003.
Carol answers, bob clicks `Complete transfer`, and bob's page has no call. Alice and carol both show active calls with
growing bytesReceived. Merge: bob with alice + carol clicks `Merge calls`. Alice's and carol's bytesReceived keep
growing and bob shows "Conference". **Risks:** call history for the transferring user (hairpinned upstream channels may
keep the record open). The agent reports what it observes, and history.py is C3's file, so the integrator fixes it.

### C2: Contacts II: import/export, per-contact ringtone, preferred line, add-from-anywhere (#2, #15, #4, #17, #11, #16, #126)

**Owns:** `frontend/src/lib/vcard.ts` (new), `frontend/src/components/ImportContacts.tsx` (new),
`frontend/src/pages/Contacts.tsx`, `frontend/src/components/ContactSheet.tsx`, `frontend/src/components/ContactDetail.tsx`,
`frontend/src/lib/contactsStore.ts`, `backend/api/contacts.py`, `tests/test_contacts_import.py` (new).
- vCard 3.0/4.0 parser (client side): line unfolding, `FN`/`N`, `TEL;TYPE=` → label, `ORG`, `NOTE`, quoted-printable
  and charset (old iOS/Android exports), multiple cards per file, max 2 MB/5000 cards. Preview screen with
  checkboxes, a duplicate badge (same digits already in contacts) defaulting to unchecked, then
  `POST /api/contacts/import {contacts:[…]}` (≤1000 per request, server re-validates, per-user cap). Also accept CSV
  with name/number columns (simple header mapping).
- `GET /api/contacts/export.vcf` (own contacts, vCard 3.0, `Content-Disposition: attachment`).
- Contact Picker (`'contacts' in navigator && 'ContactsManager' in window`, Android Chrome): `Import from phone`
  button, hidden elsewhere.
- Per-contact ringtone (RingtonePicker from A3 in ContactSheet). Calls `setRingtoneResolver` from contactsStore.
  Preferred line select. ContactDetail calls use it.
- `openAddContact` hooks: the integrator wires "Add to contacts" into the Recents row menu (B3's kebab) and InCall's
  name tap.
aria-labels: `Import contacts`, `Import selected`, `Export contacts`, `Import from phone`, `Contact ringtone`.
**Acceptance.** pytest: import validation/limits, export only contains own rows, vCard escaping. E2E: bob uploads a
fixture `tools/fixtures/contacts.vcf` (3 cards, one folded and one QP-encoded; the batch creates the fixture),
imports, and 3 contacts appear. A duplicate import shows "already in contacts".

### C3: Call screening on the server: block list, anonymous policy, quiet hours, bypass (#19, #20, #52, #18)

**Owns:** `backend/models_screening.py` (new), `backend/api/screening.py` (new), `backend/schemas.py`,
`backend/asterisk/render.py`, `backend/profiles.py`, `backend/api/history.py`, `frontend/src/pages/Screening.tsx` (new),
`frontend/src/pages/More.tsx`, `tests/test_render.py` + snapshots, `tests/test_screening.py` (new).

**Why server-side:** blocking in the browser would still ring other devices and trigger push. Rules render into the
user's own `pN-in` contexts, so every device and push wake obeys them.
**Data:** `blocked_numbers(id, owner_id idx, digits VARCHAR(32), label VARCHAR(64), created_at, UNIQUE(owner_id,
digits))`, cap 500. `screening_prefs(user_id PK, anonymous "allow"|"silence"|"reject", quiet_enabled, quiet_json
/* [{days:[0-6], start:"HH:MM", end:"HH:MM"}] ≤ 7 */, timezone VARCHAR(64), bypass_favorites bool,
bypass_contacts_json /* contact ids ≤ 50 */)`.
**Render** (per profile owned by that user, in `pN-in` before the existing ring/push logic; all labels local to the
context): `Set(SCID=${FILTER(0-9,${CALLERID(num)})})`; a bypass list (favorites'/chosen contacts' digits) first jumps
to ring; blocked entries `GotoIf($["${SCID:-<len>}" = "<digits>"]?blocked)` (suffix match when ≥7 digits, exact
otherwise); anonymous (`SCID=""` or name `anonymous|restricted|unavailable`) → `reject` = `Hangup(21)`, while `silence`
sets `__DD_SILENT=1` (the browser leg gets the header `X-DialDeck-Silent: 1` through `PJSIP_HEADER(add)` on the
pN-web dial; integrator note for D/E: the engine shows the incoming call without ringtone); quiet hours with
`GotoIfTime(<HH:MM-HH:MM>,<dow>,*,*,<tz>?quiet)` (overnight ranges split in two) → `Busy()`/486 so the PBX voicemail
answers; `blocked` → `UserEvent(DialDeckScreen,…,Reason: blocked)` then `Hangup(21)`. Digits/HH:MM/IANA tz (checked
against `zoneinfo.available_timezones()`) are validated in `schemas.py` and every value passes `esc()`. Saving
triggers `asterisk.apply_profiles(active_confs)` for that user's profiles. `history.py`: new dispositions `blocked` and
`quiet` from the UserEvent (rows appear in Recents with a shield icon, under the All chip only, never Missed).
**UI:** More → `Call screening` page: Blocked numbers list (add/remove, `aria-label="Block number"`, `Unblock <n>`),
Anonymous callers radio, Quiet hours toggle + schedule rows + timezone (default `Intl...timeZone`), Bypass favorites
toggle. The integrator adds "Block number" to the Recents row menu and ContactDetail (calls `POST /api/screening/blocked`).
**Acceptance.** pytest (isolation-critical): user A's blocked digits never appear in user B's contexts, injection
attempts (`1;Dial(...)`, newlines, `${…}`) are rejected by schemas, `h`/`i`/`t` still exact, the snapshot changes only
when rules exist, a bad timezone gives 400, the cap holds, cross-user 404. E2E: bob blocks 1001, alice calls 1002 and
alice's call ends with a failure reason within 5 s while bob's page never shows `Incoming call`, and bob's Recents
shows a "Blocked" row. Bob unblocks, and the next call rings.
**Risks:** dialplan correctness, so run the full isolation suite. 603 vs 486 for blocked (decision: 603, so the caller
gets no voicemail).

---

## Wave D: Resilience, Dialer search, Audio UX

### D1: Calls that survive networks (#105, #106, #139, #107)

**Owns:** `frontend/src/phone/engine.ts`, `frontend/src/components/InCall.tsx`, `frontend/src/phone/resilience.ts`
(new), `backend/asterisk/render.py` (only `rtp_timeout=60`/`rtp_timeout_hold=600` on pN-web, so zombie channels die),
`tests/test_render.py` + snapshots.
- Triggers: `online`, `navigator.connection` `change`, pc `iceConnectionState` `disconnected` for >2 s or `failed`, WS
  close during a call, and Page Lifecycle `resume`/`freeze` + a 5 s heartbeat that detects >20 s gaps (frozen tab).
- Recovery: reconnect the WS transport for that leg (no new UA), re-register, then a re-INVITE with
  `offerOptions:{iceRestart:true}` per live call. Up to 3 tries over 20 s. Overlay `Reconnecting…` (`role="status"`,
  `aria-label="Reconnecting"`) dims InCall controls. On final failure: "Call dropped" with `Call back`.
- After a freeze/resume with no call: force re-register at once and log "re-registered after tab sleep" in the event log
  (shown in "why didn't it ring", E3).
- Poor network banner: rolling 6 s of stats; loss >5 % or jitter >50 ms or RTT >400 ms → "Weak connection" banner
  (`aria-label="Weak connection"`), which clears after 6 s good.
**E2E:** alice in a call with 600; `page.context.set_offline(True)` for 4 s then back. Assert the `Reconnecting` overlay
appeared and, within 20 s, bytesReceived grows again on the same call (no new call). Assert a fresh Asterisk channel
count stayed at 1 per side (`core show channels count`). **Risks:** Asterisk's handling of in-dialog requests over a new
WS connection and of ICE restarts is unproven: the agent tests it first and, if Asterisk can't, falls back to fast
"Call dropped → Call back" plus the registration and freeze fixes, and reports it. That fallback is acceptable.

### D2: Dialer search: T9, global search, recognised number, call-back chip (#21, #23, #75, #36, #16 dialer)

**Owns:** `frontend/src/pages/Phone.tsx`, `frontend/src/lib/t9.ts` (new), `frontend/src/lib/search.ts` (new),
`frontend/src/components/DialSuggestions.tsx` (new), `frontend/src/components/SearchSheet.tsx` (new).
- T9: as digits are typed, match contact/favorite names via the keypad map (2=abc…, word starts and initials, e.g. 52
  → "Jane Bloggs"), plus number substring on contacts and the last 100 recents. Up to 4 suggestions under the number
  (`aria-label="Suggestion <name> <number>"`), tap to fill/call. Pure functions in `t9.ts` with tests via
  `npm run build` typecheck (no frontend test runner; keep the logic pure and document examples).
- Recognised number: the name under the field once it matches a contact (`displayName`). `Add to contacts` link when
  unknown and ≥3 digits (calls `openAddContact`).
- Global search (`aria-label="Search"` icon in the Phone header) opens `SearchSheet`: one box over contacts, favorites,
  recents (server history), voicemail number. Grouped results, keyboard navigable, `/` shortcut on desktop.
- Empty dialer: "Call back Bob · missed 5 min ago" chip (`aria-label="Call back <name>"`) for the newest unseen missed
  call under 24 h.
**E2E:** bob types `25` (keys for "AL" in "Alice Demo") and `Suggestion Alice Demo 1001` is visible. Typing `100`
shows the same suggestion.

### D3: Audio UX: muted reminder, hot-plug, mic level, push-to-talk (#62, #114, #108, #64, #118, #113)

**Owns:** `frontend/src/lib/audioDevices.ts`, `frontend/src/lib/muteReminder.ts` (new), `frontend/src/lib/hotplug.ts`
(new), `frontend/src/components/MuteReminder.tsx` (new), `frontend/src/components/MicLevel.tsx` (new),
`frontend/src/lib/keyboard.ts`, `frontend/src/pages/More.tsx`. It uses only B1's public engine API
(`getLocalStream`, `switchMic`, `toggleMute`).
- Muted reminder: when muted, analyse a `track.clone()` of the mic (enabled). RMS over the threshold for 1.5 s shows
  "You're muted" with `Unmute` (`aria-label="Unmute"` inside `aria-label="Muted reminder"`). Re-arm after 30 s. Off
  switch in More.
- Hot-plug: on `devicechange` during a call, if a new input/output appears (headset), switch to it (`switchMic`,
  `sinkTo` for the speaker where `setSinkId` exists) and toast "Switched to <label>" with `Undo`. If the in-use device
  vanishes, fall back to default with a toast. On iOS (no setSinkId) only the mic is handled, and the OS routes output.
- MicLevel: a tiny meter in InCall (integrator mounts it) and in More's device test.
- Push-to-talk: hold Space while muted to talk (desktop, not in inputs). Media Session `togglemicrophone` handler
  where supported. A separate ringtone volume slider (gain node in tones: hand-over, since tones.ts is unowned in D;
  the integrator adds a `setRingVolume` gain line).
**E2E:** alice in a call with 600 clicks Mute. Fake-device audio is a constant tone, so `Muted reminder` appears within
4 s. Clicking `Unmute` unmutes.

---

## Wave E: Reachability, OS integration, "Why didn't it ring?"

### E1: Devices, sessions, push health (#188, #133, #198)

**Owns:** `backend/models_sessions.py` (new), `backend/auth.py`, `backend/deps.py`, `backend/api/auth.py`,
`backend/push.py`, `backend/api/push.py`, `backend/api/devices.py` (new), `backend/migrations/sessions.py`,
`frontend/src/pages/Devices.tsx` (new), `frontend/src/pages/More.tsx`, `tests/test_devices.py` (new).
- `user_sessions(id uuid PK, user_id idx, created_at, last_seen_at, user_agent VARCHAR(200), label VARCHAR(64),
  revoked bool)`. The JWT gets `sid`. `current_user` rejects revoked sids (in-memory cache 30 s, so it's one DB read per
  30 s per session). `last_seen` writes at most every 5 min. Old tokens without a sid stay valid until they expire
  ("Older session"). OIDC/proxy sign-ins create sessions too.
- `push_subscriptions` gains `session_id` (nullable), `last_ok_at`, `last_error`, `fail_count` (migration
  `m_e1_push_health`). `push.py` records the result per send, and on 404/410 deletes the subscription.
- `GET /api/devices` (own sessions + their push status), `PATCH /{sid}` label, `DELETE /{sid}` = revoke + delete its
  push sub. "Sign out other devices" stays. The current device is flagged.
- Sign-in alert: a push to the user's other devices on a new session ("New sign-in: Chrome on Android").
- UI: More → Devices: name, browser/OS (parsed UA), last seen, a push badge (OK / failing since … / not subscribed),
  `Rename`, `Sign out <label>`.
**Acceptance.** pytest: revoked sid → 401, can't revoke another user's session (404), push failure bookkeeping, a
legacy token still works. E2E: bob opens Devices and sees 1 current device. A second context signs in as bob, the first
revokes it, and the second's next API call bounces it to login.

### E2: PWA & OS integration (#124, #123, #125, #70, #71, #138)

**Owns:** `frontend/public/manifest.webmanifest`, `frontend/public/sw.js`, `frontend/src/components/Layout.tsx`,
`frontend/src/components/MiniCallWindow.tsx` (new), `frontend/src/lib/badge.ts` (new), `frontend/src/lib/dialParam.ts`,
`frontend/index.html`.
- App badge: `navigator.setAppBadge(missed unseen + voicemail count)`; the sw sets it on missed-call push and clears it
  when Recents is opened. Feature-detected (iOS 16.4+ installed PWA, Chromium).
- Manifest: `id`, `shortcuts` (Dialpad `/#phone`, Recents `/#recents`, Contacts `/#contacts`), `share_target` (GET
  `/?share={text}`, then extract the first phone-like string into the dialer), `file_handlers` for `.vcf` → Contacts
  import (desktop PWA), `screenshots`, `categories`.
- Return bar (Layout): during a call on other pages, add `Mute`/`Unmute` and `Hang up` buttons (`aria-label="Mute"`,
  `"Hang up"` within `aria-label="Return to call"` bar), plus a call-waiting indicator.
- Floating window: Document Picture-in-Picture (`'documentPictureInPicture' in window`, Chromium desktop) via the
  `Pop out call` button. It renders name, timer, mute, hold, hang-up and, for video, the remote `<video>`, into the PiP
  window (copy the stylesheets). It closes when the call ends.
- Title/favicon state: "● Ringing: Alice" and a coloured favicon dot for ringing/in-call/missed.
**E2E:** during alice's call to 600, go to Recents. The return bar `Mute` toggles the mute state (InCall shows
"Unmute"), and `Hang up` ends the call. Manifest JSON has `shortcuts` and `share_target`. `/?share=call%20me%20on%20%2B15551234567`
prefills the number.

### E3: "Why didn't it ring?" + iOS guidance + permission priming (#164, #134, #159, #119-lite)

**Owns:** `frontend/src/pages/Diagnostics.tsx`, `frontend/src/components/RingCheck.tsx` (new),
`frontend/src/components/PermissionPrimer.tsx` (new), `frontend/src/lib/platform.ts` (new), `backend/api/reachability.py`
(new), `tests/test_reachability.py` (new).
- `GET /api/me/reachability` → per own profile: upstream registration, the number of browser contacts online for
  `pN-web` (AMI `PJSIPShowContacts`, filtered to the caller's own endpoints), push subscriptions OK/failing (E1 data
  if present), screening state (quiet hours active now, anonymous policy), last incoming call per profile from history
  with its disposition.
- `RingCheck` (Diagnostics top + linked from Recents empty state and from a missed call's menu, "Why didn't this ring?"):
  a checklist with green/amber/red and a fix for each item: this device registered? DND on this device? notifications
  permission? push subscribed? installed PWA on iOS (otherwise no push)? quiet hours now? number blocked? tab
  slept recently (D1 log)? other devices online?
- iOS guidance card (from `platform.ts` detection): what iOS allows (no CallKit; push only for installed PWA; keep
  the app open for reliability). Install coach for iOS/Android.
- Permission primer: an explainer sheet before the first mic/notification prompt (shown once, `aria-label="Allow
  microphone"`).
**Acceptance.** pytest: reachability only covers own profiles (an AMI fixture with another user's endpoints is
filtered). E2E: `Why didn't it ring` (button) shows "This device is registered" green for bob.

---

## Wave F (stretch: run if waves A–E are green before ~5 am)

- **F1: QR provisioning + invite links (#157, #158).** Owns `backend/api/provision.py`, `models_provision.py`,
  `frontend/src/pages/Provision.tsx`, `pages/Login.tsx`. Admin/user creates a one-time token (random 32 bytes, stored
  hashed, 10 min for QR / 7 days for invites, single use, bound to the user, revocable). The QR encodes
  `https://<origin>/#/provision/<token>`. Redeeming creates an E1 session. Invite links force setting a password on
  first use. No SIP credentials ever in the QR.
- **F2: Outbound policy (#185, #186, #34).** Owns `render.py`, `schemas.py`, `profiles.py`, `backend/api/policy.py`,
  `pages/Users.tsx`. Per-user (admin-set) allow-list mode or blocked prefixes (international `+`/`00`/`011`, premium),
  enforced in `pN-out` before `Dial`. Emergency numbers (configurable, default 911/112/999/000) are always allowed.
  The dialer shows a confirm sheet for emergency numbers ("location isn't sent").
- **F3: Per-line colours (#142, #29, #37).** Owns `profile_settings.color` (migration), `Profiles.tsx`, `Phone.tsx`,
  `IncomingCall.tsx`, `Recents.tsx`, `InCall.tsx`. Colour chip replacing the line `<select>`, "for Home line" banner
  on incoming, a coloured dot in recents/CallList.

---

## E2E additions summary (integrator)

New users: `carol` (1003) in wave B. New aria-labels to exist: `Server settings`, `Save settings`, `Video calls`,
`Video call`, `Answer with video`, `Answer audio only`, `Remote video`, `Self view`, `Camera off`, `Ringtone`,
`Upload ringtone`, `Call waiting`, `Hold and answer`, `End and answer`, `Swap calls`, `Add call`, `Search contacts`,
`Add contact`, `Filter Missed`, `Undo`, `Consult first`, `Complete transfer`, `Merge calls`, `Import contacts`,
`Block number`, `Reconnecting`, `Weak connection`, `Suggestion …`, `Muted reminder`, `Unmute`, `Return to call`,
`Pop out call`, `Why didn't it ring`. Debug hooks on `window.dialdeck`: `stats()` (+video), `ringtone()`, `calls()`.
Keep screenshots numbered after the existing 18 (19-video … 30-ringcheck) and refresh `docs/images` only at the end.

## Deferred / rejected (and why)

- **Call recording (#61):** deferred, needs the user's decision (consent/legal, varies by jurisdiction; also a CLAUDE.md
  "no recording" rule).
- **BLF/presence (#97, #98, #99–101):** deferred. Needs SUBSCRIBE relay through Asterisk to each upstream PBX
  (per-PBX hints/`device_state` config), which is PBX territory and can't be E2E-tested reliably overnight.
- **CardDAV (#5), LDAP (#6), shared directory (#7):** round 4. vCard/CSV import covers day one, and sync needs
  conflict rules plus server-side outbound HTTP to user-supplied URLs (SSRF surface).
- **SMS (#95), SIP MESSAGE chat (#94, #96), visual voicemail IMAP (#92):** third-party services or PBX-dependent, so
  rejected for now.
- **Park/pickup/feature-code pages (#57–60), Alert-Info intercom/distinctive ring (#47–49):** PBX-specific codes. Cheap
  later as user-defined buttons.
- **Hand-off to another device (#69), WebHID headsets (#117), passkeys/app lock (#195–196), RTL/i18n/language picker
  (#171–174):** big or cross-cutting string churn that would conflict with every parallel batch tonight.
- **Shared lines (#187):** changes the profile ownership model (isolation rule "users only see their own profiles"),
  so it needs a design decision.
- **Low-value polish** (#13, #14, #79, #82, #87, #90, #136, #137, #143, #155, #161, #167, #168): backlog.

## Decisions requested from the user

1. Call recording stays off. Confirm, or ask for a consent-gated local recording later.
2. Header-auth/OIDC/backup-HTTP editable in the GUI with password re-auth (env always wins;
   `DIALDECK_SETTINGS_LOCKED=true` freezes the page). OK?
3. Screening behaviour: blocked → 603 Decline (no voicemail), quiet hours → 486 Busy (PBX voicemail). OK?
4. Attended transfer bridges the two parties *through* DialDeck (uses RTP ports until they hang up) rather than
   REFERing to the PBX. OK?
5. Favorites stay a separate speed-dial list beside the new Contacts (no merge tonight).
6. Custom ringtones: 2 MB, 5 per user, stored in /data and included in backups.
7. The CLAUDE.md "no video" rule is lifted by this plan. Wording update by the integrator.

## Decisions taken (integrator, overnight; the user can revisit)
1. Call recording: off / deferred (legal implications).
2. Sensitive settings (header auth, OIDC, HTTP backup) ARE editable in the GUI, behind admin password re-entry; `DIALDECK_SETTINGS_LOCKED=true` freezes the page.
3. Blocked callers → 603 Decline; quiet hours → 486 Busy (PBX voicemail may answer).
4. Attended transfer keeps media bridged through DialDeck (holds RTP ports until hang-up).
5. Favorites remain a separate speed-dial list alongside Contacts.
6. Custom ringtones live in /data and are included in backups.
7. CLAUDE.md "no video" rule is lifted (the user asked for video).
