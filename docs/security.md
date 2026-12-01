# Security and operations

## Outbound connections

CardDAV and LDAP are the only features where the server dials a host chosen by a user or admin. They go only through `backend/netguard.py` (allowlist, vetted pinned IP, loopback/link-local always refused, bounded redirects and bodies). Details: [directories.md](directories.md).

## Browser protections

Every response carries a strict Content-Security-Policy (`default-src 'self'`, scripts only from DialDeck itself,
`frame-ancestors 'none'`, `connect-src` limited to DialDeck's own origin, including its own `ws(s)://host` for the phone), `X-Frame-Options`, `nosniff` and a referrer policy.
`Strict-Transport-Security` (1 year) is added when the request is HTTPS. Behind a reverse proxy that means the
proxy must send `X-Forwarded-Proto: https` and its IP must be in `FORWARDED_ALLOW_IPS`.

The session cookie is `HttpOnly`, `SameSite=Lax`, and `Secure` automatically on HTTPS requests. `COOKIE_SECURE=true`
forces `Secure` even when DialDeck can't tell the request was HTTPS; `false` (the default) means "automatic".

**Keep me signed in** (#91): the sign-in page offers a checkbox (`REMEMBER_ME_ENABLED`, default on; `REMEMBER_ME_DAYS`,
default 30, 1 to 365; both in Settings > Server > Sign-in, env wins and locks). Unticked, nothing changes: the session
lasts `SESSION_HOURS` (SSO: `OIDC_SESSION_HOURS`) with the usual persistent cookie, so the box only ever lengthens a
session (a remembered session is never shorter than the ordinary one). The client sends a boolean, never a duration: the
server decides the lifetime, applies it to the JWT `exp` and the cookie `max_age` alike, and ignores the flag while the
admin has the feature off. It applies to password, passkey (`remember` in the finish body) and SSO (`/oidc/start?remember=1`,
carried in the signed state cookie) sign-ins. The device session records `remembered` (shown in Devices); a re-issued
cookie for the same session (password change, sign out other devices) keeps it. Revoking a device, sign out other
devices, a password change or a disabled account end a remembered session exactly as before. The lifetime is also
enforced on the server, not just by the cookie: tokens carry `iat`, and a session older than the lifetime the settings
allow now is refused, so turning the option off or lowering `REMEMBER_ME_DAYS` cuts existing HTTP sessions at once (an open phone WebSocket is checked with `verify_exp=False`, so it only ends when it reconnects)
(an ordinary session is measured against the longer of `SESSION_HOURS` and `OIDC_SESSION_HOURS`, since the cookie does
not say whether it came from SSO; tokens from before this feature have no `iat` and just run to their `exp`). Re-issuing
a cookie for a live session (password change, sign out other devices, SSO reconfirmation) keeps its original expiry.
Session pruning and the push cut-off use the same horizon (the longest lifetime the settings can produce). Trade-off: a stolen cookie
of a remembered session stays useful up to `REMEMBER_ME_DAYS`; the box starts ticked only on phones and the installed
app, where a short session silently stops incoming calls and push. Untick it on shared computers.

Passwords have no minimum length (by design). **Sign out other devices** (`POST /api/auth/logout-others`) invalidates
every other session and keeps the current one.

`Permissions-Policy` allows only the microphone, camera and WebHID (own origin; WebHID is for headset call buttons) and denies geolocation, display capture, USB,
serial, Bluetooth, MIDI, payment, motion sensors and idle detection.

**Shared devices.** The browser keeps three kinds of things (classified in `frontend/src/lib/storage.ts`).
*Per-user settings* (intercom and Alert-Info ringing choices, Do not disturb, favourite order, the ringtone cache, the
selected line, the hidden checklist, forwarding reminders) are stored under that user's id and survive sign-out and an
expired session, so a person's choices are not lost; the next person who signs in on the device never sees or uses them.
*Private activity* (call history, `recents.<uid>`) and the tab's number hand-off and call-note drafts are removed by an
explicit **Sign out**; a lost or expired session removes nothing of the user's (they usually sign straight back in), only
leftover unowned keys. Values that older versions stored under shared keys move to the first user who signs in
afterwards. *Device-wide preferences* (theme, audio devices, ring volume...) stay for everyone. Signing out, or losing
the session, also removes this browser's push subscription, and the server drops a push subscription together with
the session it was bound to. If you need a device to hold nothing after use, clear the site data in the browser.

**`window.dialdeck`** exposes the phone engine to the page console. It exists for the end-to-end tests and is same-origin
only, but it is an attack surface: script running in the page (a future XSS) could place calls or answer through it. The
CSP (scripts only from DialDeck itself) is what keeps that script out; do not loosen `script-src`.

## Sign-in, sessions and the phone socket

- **First run:** with no `ADMIN_PASSWORD`, a random one-time admin password is generated and printed once, in a
  banner, to the container log (`docker logs dialdeck | grep -A3 "FIRST RUN"`). It must be changed at first sign-in.
  Nothing else stores it, and the login page only says that the password is in the log. (`docker-compose.demo.yml`
  sets `ADMIN_PASSWORD=admin`: demo only.)
- **`SECRET_KEY`** from the environment must be 32+ characters and not a documented example, or the app refuses to
  start. A generated `/data/secret.key` is created with mode 0600. Session cookies without a device-session id (from
  before device sessions) are no longer accepted: everybody signs in once after upgrading.
- **Re-authentication.** Actions that mint or take over access need the acting admin's own password (and a fresh
  two-step code when enabled): creating a user, changing a role, resetting someone else's password or two-step
  sign-in, invite links, and sign-in QR codes for other users (`admin_password` / `admin_totp` in the request body;
  401 `password_required` / `totp_required` otherwise). An admin changes their own password only through
  *Change password* (which asks for the current one, throttled like every other re-authentication: 10 wrong tries per
  5 minutes, then 429). Disabling a user needs none (it only removes access). **Admins without a password to type:**
  a session that signed in through OIDC less than 10 minutes ago counts as re-authentication (the provider did the
  authentication, its own second factor included), and the prompt offers *Sign in again with <provider>*
  (`GET /api/auth/oidc/reauth`, which asks the provider for a fresh login and returns to the page; the session's own
  cookie is re-issued with the new sign-in time). For header sign-in the trusted proxy is the authority: while it
  vouches for the admin (the header is present on a request from `AUTH_PROXY_TRUSTED_IPS`) no password is asked. Local
  password sessions always need the password (or a fresh passkey assertion) and, when enabled, the two-step code.
- **One-time links die with the credential.** Unused sign-in QR codes are revoked on password change, "sign out other
  devices", enabling/disabling two-step and admin resets (invites too on an admin reset).
- **Login throttling** is per IP+username (10 / 5 min) and per username (30 / 5 min). A browser that already holds a
  genuine session cookie for that user is exempt from the per-username lock, so strangers can't lock a person out of
  their own device. Unknown usernames cost the same bcrypt time as wrong passwords. TOTP codes are single-use, enforced
  with a conditional `UPDATE` (no replay race).
- **CSRF.** On `/api` unsafe methods (POST/PUT/PATCH/DELETE) need `Sec-Fetch-Site: same-origin|none`, or a matching
  `Origin` (the `Host`, `X-Forwarded-Host` from a `FORWARDED_ALLOW_IPS` peer only, or the `PUBLIC_URL` host). A request
  with neither header (curl, scripts) is allowed unless it carries the session cookie with a non-JSON body, i.e. what a
  cross-site HTML form can send. `curl -b cookies -H 'Content-Type: application/json' -d '{}' ...` works.
- **Phone socket (`/ws-sip`).** Browser-leg passwords (`pN-web`) are random per process, bound to the profile's owner
  and creation time, and rotated on every profile create/save/delete, so a reused profile id never inherits them. A
  browser whose password was rotated (another device, a password change, "sign out other devices", two-step on/off)
  gets 401/403 on its next REGISTER refresh or INVITE, fetches the new one and swaps it into the live registration
  (retrying that one call and re-registering), without a reload and without dropping a call. The proxy refuses any SIP
  frame naming a `pN-web/up/out/in` endpoint of a profile the socket's user doesn't own or isn't a member of. The socket re-checks its login
  session every 10 s and closes with 4401 when it is revoked, logged out, disabled or its password changed (the session
  cookie's absolute expiry is checked when the socket opens, not during a call: a call in progress is not cut at that
  moment, but the browser must sign in again before the next socket opens; a role change does not close it either);
  sign-out and
  "sign out other devices" close the sockets immediately. Both `/ws-sip` and the log stream authenticate with the session
  cookie; with reverse-proxy header auth `/api/auth/me` issues that cookie, so open the app once through the proxy.
- `AUTH_PROXY_ADMIN_GROUP` without `AUTH_PROXY_GROUPS_HEADER` is logged as an error and ignored (it never demotes).
- `/ready` reports only `ok`/`error` per check; details go to the log.

## Health checks

| Endpoint | Use | Checks |
|---|---|---|
| `GET /health` | liveness | the process answers |
| `GET /ready` | readiness, Docker `HEALTHCHECK` | SQLite `SELECT 1`; Asterisk running **and** answering an AMI request (`"disabled"` when `ASTERISK_ENABLED=false`). 200 `{"ok":true,"checks":{...}}` or 503 naming the failed check |

The image's healthcheck has a 30 s start period so Asterisk can boot. Kubernetes uses `/ready` for the readiness
probe and `/health` for liveness (a stuck Asterisk takes the pod out of rotation without restarting it).

## Logs

Everything DialDeck writes to stdout (the container log), the in-app log viewer and the SSE feed passes the same
scrubber (`backend/logbuffer.py`, attached to every log handler): `Authorization`/`WWW-Authenticate` and cookie headers,
digest `response`/`nonce`/`cnonce`/`opaque`, `password=`/`secret=`/`token=` values, bearer/basic credentials and JWTs
become `[scrubbed]`, also in Asterisk's relayed output and in tracebacks. What is *not* removed: phone numbers, names,
IP addresses. At `LOG_LEVEL=DEBUG` and with Asterisk SIP tracing on, full SIP messages (numbers, names, Call-IDs) are
logged, so do not run verbose levels permanently and give the log driver a size/age limit (`max-size`, `max-file`).

## Secrets at rest

SIP and address-book passwords, two-step (TOTP) seeds and secret settings are AES-256-GCM encrypted with a key derived
from `SECRET_KEY`. New values are written as `v2:` and bound (as GCM associated data) to their table, column and owner
or setting key, so a ciphertext copied into another user's row or another column does not decrypt. Older `v1:` values
still decrypt and are rewritten as `v2:` the next time they are saved.

Rotate the key (stop DialDeck, take a backup first):

```bash
docker run --rm -v dialdeck-data:/data -e OLD_SECRET_KEY='old value' -e NEW_SECRET_KEY="$(openssl rand -base64 48)" \
  ghcr.io/mzac/dialdeck:latest python -m backend.cli rekey
# then set SECRET_KEY to the new value (and remove /data/secret.key if you used that); everyone is signed out
```

Without `--new-key` it keeps the key and only upgrades every value to the `v2:` format. Wrong old key: nothing is changed.

## Database copies and deleted data

- SQLite runs with `secure_delete=ON`, so rows removed by an admin (deleted users, history) are overwritten rather than
  left readable in free pages.
- Before a schema upgrade DialDeck copies the database to `/data/dialdeck.db.bak-v<N>` (mode 0600). Only the newest two
  are kept; delete them yourself once the upgrade is confirmed good. They hold everything that was in the database then,
  including users deleted later and the (encrypted) secrets, so treat them like backups.
- Files DialDeck creates in `/data` and `/tmp` are private to its own user (`umask 077` in the entrypoint).

## Network exposure

Only the web port (behind HTTPS) should be reachable by users. SIP (`5060`) is for your PBX/provider only: restrict it
by firewall, bind it to one interface, or in Kubernetes set `networking.sipSourceRanges` (see
[deployment.md](deployment.md#restrict-sip-to-your-pbx)). The RTP range must stay open to browsers.

## Backup and restore

> **The archive contains `secret.key`, the key that encrypts every saved SIP password.** Anyone holding the file
> can read all stored SIP credentials. Store it encrypted and treat it like a password vault. If you set
> `SECRET_KEY` in the environment instead, it is *not* in the archive: back that value up separately.

```bash
docker exec -e BACKUP_PASSPHRASE='long passphrase' dialdeck python -m backend.cli backup --out /data/backup.tar.gz.enc
docker cp dialdeck:/data/backup.tar.gz.enc . && docker exec dialdeck rm /data/backup.tar.gz.enc
```

Without a passphrase the CLI writes a plain `.tar.gz`; with `--passphrase` (or `BACKUP_PASSPHRASE`) it writes an
encrypted container. The archive holds the database (made with SQLite's online backup API, not a file copy),
`secret.key`, `vapid_private.pem` (so push subscriptions keep working) and `manifest.json`.

**Backup over HTTP is off by default** because the archive contains the master secret. Set `ADMIN_BACKUP_HTTP=true`
to enable `POST /api/admin/backup` (admin only; `GET` always returns 404). The body is
`{"password": "<your password>", "totp": "<code, if you use two-step>", "passphrase": "<12+ characters>"}`: the admin's
password (and TOTP code) are re-checked and the download is always encrypted with the given passphrase
(`dialdeck-backup-YYYYmmdd-HHMM.tar.gz.enc`).

Encrypted container format (`DDBKENC1`): 8-byte magic `DDBKENC1`, 1 byte log2(N), 1 byte r, 1 byte p (scrypt, currently
15/8/1), 16-byte salt, 12-byte AES-GCM nonce, then the AES-256-GCM ciphertext and tag of the whole `.tar.gz`. The key is
`scrypt(passphrase, salt, N, r, p) -> 32 bytes`; the first 39 bytes (the header) are authenticated as associated data.

Restore with DialDeck **stopped**. The app holds a lock on the data directory while it runs and `restore` refuses
to run if it finds the lock held, the web port answering, or the database locked; there is no override, stop the
container first:

```bash
docker compose stop dialdeck
docker compose run --rm --no-deps -v "$PWD:/backup" -e BACKUP_PASSPHRASE='long passphrase' dialdeck \
  python -m backend.cli restore /backup/dialdeck-backup-20260101-0300.tar.gz.enc
docker compose start dialdeck
```

Restore only accepts the manifest and the known files as regular archive members (no links, no extra paths, 512 MB
total cap), stages every file, checks the database's integrity, then swaps the files in with the database last and
rolls back if a step fails.

## Single sign-on

Built-in username/password login always works as a fallback; SSO is additive.

### Reverse-proxy header auth (Authelia, Authentik forward-auth, oauth2-proxy, Cloudflare Access...)

| Variable | Description |
|---|---|
| `AUTH_PROXY_HEADER` | Header carrying the username, e.g. `Remote-User`. Unset = off |
| `AUTH_PROXY_AUTOCREATE` | `true` creates a `user`-role account the first time a name is seen. Default `false`: the account must already exist |
| `AUTH_PROXY_GROUPS_HEADER` | Header with the user's groups (comma-separated), e.g. `Remote-Groups` |
| `AUTH_PROXY_ADMIN_GROUP` | When set, the role follows the group on every request: members become admins, non-members are demoted (never the last active admin; that is logged) |
| `AUTH_PROXY_TRUSTED_IPS` | **Required.** Comma-separated IPs/CIDRs of the proxy that may set the header. Not inherited from `FORWARDED_ALLOW_IPS`; `*`, `0.0.0.0/0` and `::/0` are rejected |

How it is secured: the header is honoured **only if the TCP peer that connected to DialDeck is in
`AUTH_PROXY_TRUSTED_IPS`**. If `AUTH_PROXY_HEADER` is set but `AUTH_PROXY_TRUSTED_IPS` is missing, invalid or a
wildcard, DialDeck logs an error at startup and keeps header sign-in **disabled** (a wildcard would let anyone
impersonate any user). uvicorn's `--proxy-headers` rewrites the client address to
the end user's, so DialDeck records the real peer before that happens. Requests from anyone else have the header
ignored. You must still make sure your proxy **strips any client-supplied copy of the header** and sets it only
after authenticating (all the forward-auth proxies above do), and that DialDeck's port 8000 isn't reachable except
through the proxy.

When it applies, `GET /api/auth/me` signs the user in and issues the normal session cookie, so the phone WebSocket
works. While the header is present it decides the identity: an older cookie for someone else is ignored. A session
cookie minted from the header is marked as such: if a request from the trusted proxy later arrives *without* the
header (the user signed out at the proxy), that cookie is no longer accepted. Password sessions through the proxy
are unaffected. Usernames
must match the usual rules (2-32 chars of `a-z 0-9 . _ -`, lower-cased).

### OpenID Connect

Authorization code flow with PKCE, ID token validated against the provider's JWKS (signature, `iss`, `aud`, `exp`,
`nonce`). Register DialDeck as a confidential (or public + PKCE) client with redirect URI
`https://<your host>/api/auth/oidc/callback`.

| Variable | Description |
|---|---|
| `OIDC_ISSUER` | Issuer URL; `/.well-known/openid-configuration` must be under it |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | Client credentials (secret optional for public clients) |
| `OIDC_REDIRECT_URL` | **Recommended.** Default is derived from the request's Host header; a startup warning is logged when unset |
| `OIDC_LABEL` | Button text, e.g. `Authentik` -> "Sign in with Authentik" (default `SSO`) |
| `OIDC_ADMIN_GROUP` / `OIDC_GROUPS_CLAIM` | When set, the role follows the claim (default `groups`) on every sign-in: members become admins, non-members are demoted (never the last active admin; logged) |
| `OIDC_AUTOCREATE` | `true` creates a brand-new `user` account on first sign-in (a name clash with an existing local user is refused, never linked) |
| `OIDC_LINK_BY_USERNAME` | Default `false`. `true` lets a first sign-in link an existing local account with the same `preferred_username`. Never admin accounts, never an account that already has an identity, email only if `email_verified` |
| `OIDC_SESSION_HOURS` | Lifetime of sessions created by OIDC sign-in (default `24`; `SESSION_HOURS` still applies to password logins) |

**Linking rules.** An OIDC identity (issuer + stable `sub`) maps to exactly one local user. By default an identity
is **never** linked to an existing local account by username or email: on a provider where users choose their own
`preferred_username` that would let anyone claim `admin`. New links are made only

1. when `OIDC_AUTOCREATE=true` creates a new user for the identity (the username comes from `preferred_username`, or
   the local part of `email` only if `email_verified` is true; if a local user with that name exists, sign-in is
   refused with an error), or
2. by **Connect SSO**: while signed in with your password, open `GET /api/auth/oidc/connect`. The signed state cookie
   is bound to your user id, and the callback links the provider identity to *you*. From then on that identity signs
   in as your account whatever its username. An identity already linked elsewhere, or an account already connected to
   another identity, is refused.

`OIDC_LINK_BY_USERNAME=true` restores username linking; do not enable it unless users cannot pick or change their
`preferred_username` at the provider. Even then admin accounts are never linked this way. A link that points at a
deleted user is dropped and treated as a new identity; disabled users are refused.

OIDC sign-ins skip the built-in TOTP: the provider is treated as the second factor. Accounts connected through
Connect SSO did that by their own choice. The ID token must have a matching `aud`, and `azp` equal to the client id
whenever it is present or the token has several audiences; a token without `kid` is tried against each signing key
in the JWKS.

## Two-step sign-in (TOTP)

Optional per user, for password logins (RFC 6238: SHA-1, 6 digits, 30 s, +-1 step tolerance, a code works once).
Secrets are stored encrypted.

| Endpoint | |
|---|---|
| `GET /api/auth/totp` | `{enabled}` |
| `POST /api/auth/totp/setup` `{password}` | needs the current password; returns `{secret, uri}`, not active yet |
| `POST /api/auth/totp/enable` `{code}` | verifies a code and turns it on; signs out your other sessions and re-issues yours |
| `POST /api/auth/totp/disable` `{password, code}` | needs the password **and** a current code; signs out other sessions |
| `POST /api/auth/login` `{username, password, totp?}` | `401 {"detail":"totp_required"}` until a valid `totp` is sent |
| `POST /api/users/{id}/totp/reset` | admin only: removes the user's TOTP (lost authenticator) and signs them out |

Guessing budget: wrong codes have their own bucket, **5 per 15 minutes per user**, then `429` (also for the right
code) until the window passes. A correct password with *no* code does not count; a wrong code does; a success resets
it. Password re-entry for sensitive actions (TOTP setup/disable, backup) is throttled separately (10 wrong per 5 minutes).

## Intercom and auto-answer

Auto-answer lets a call connect without anyone pressing a button, so treat it as an eavesdropping risk.

- **Caller-ID spoofing.** Allow-lists ("only these numbers") match the caller number the PBX presents, which an
  unauthenticated or hostile caller can often forge. An allow-list limits accidents, it is not authentication. Only
  enable intercom on lines whose PBX you trust to set caller ID and `Alert-Info` itself.
- **Opt-in at two levels.** The line must be set to Intercom mode (Account settings) and the user must allow it
  (Settings > Intercom: all, only listed numbers/contacts, or nobody; default nobody). Per-contact auto-answer (a
  contact set to "muted" or "open") needs the same two opt-ins: the line in Intercom mode and the user's setting not
  "nobody". The caller number only selects the contact, it never replaces an opt-in (it can be spoofed).
- **Defaults are safe.** A chime plays first, the microphone starts muted (Unmute is prominent, and "open" mode shows a
  warning), and the call ends after a maximum duration (default 60 s), unless you take over with Talk/Unmute.
  An "open microphone" choice (intercom setting or per-contact) is only honoured while the app is visible; in the
  background the call is answered muted. Do Not Disturb, quiet hours and another call are checked again when the
  delayed answer fires.
- **Never** auto-answered while another call is up, with Do Not Disturb or quiet hours on, or when the caller is blocked.
  Such calls just ring (or are silenced) like any other.
- Only the `Alert-Info` and `Call-Info` values the dialplan filtered to a safe charset reach the browser, and only on
  lines whose Alert-Info mode is not off.
- **Paging buttons** place an ordinary outbound call through the line's own outbound context and the dial policy; the
  microphone is live only while the button is held.

## Releases and scanning

| Tag | Built from |
|---|---|
| `:latest`, `:X.Y.Z`, `:X.Y` | a `v*` release tag (`:latest` skips pre-releases) |
| `:edge`, `:sha-xxxxxxx` | every push to `main` |

Run `:latest` for releases, `:edge` to follow `main`. Images are multi-arch with an SBOM and max-level
BuildKit provenance. The workflow builds and pushes the image by digest only (no tag), scans that digest with Trivy
(a fixable CRITICAL finding fails the run; HIGH/CRITICAL results go to code scanning), and only then a final job
applies `:latest`, `:edge`, `:X.Y.Z` and `:sha-...` to the scanned digest. Every third-party action is pinned to a full
commit SHA (version in a trailing comment) and the jobs have only the permissions they need.

## Account export, import and settings sync

`/api/account/export` contains only the caller's own non-secret data. SIP, CardDAV, LDAP and other secrets and password hashes are never included; they are listed as "re-enter". `/api/account/import` caps the body at 5 MB before parsing, validates each section with the schema of its native endpoint, writes only under the caller's id, ignores any ids or roles in the file, creates no admin-only data, and only adds, never overwrites.

Settings sync stores one small per-user JSON document of `dialdeck.*` browser keys (at most 16 KB), stamped by the server. The server refuses device ids, audio device choices, app-lock, permission-primer and intercom (auto-answer) keys, so they can't be synced even by a modified client. When a different person signs in on the same browser, the shared device-wide keys are replaced from that person's server copy, never pushed into their account.

Avatars are magic-byte checked (no SVG), capped at 256 KB, stored under `DATA_DIR/avatars/<user id>/`, served only to their owner with `nosniff` and a sandbox CSP, and deleted with the user.

## Shared lines

An admin (with re-authentication) can share a line with other users; the owner stays the owner. A member gets the line's name, colour and registration state, and the same browser-leg credentials as the owner for `pN-web` (their devices are extra contacts on that endpoint). They never see the server, SIP username or password and cannot edit or delete the line. There is still one dialplan context pair per profile and no cross-profile reach: the WebSocket proxy lets a user speak only as the endpoints of lines they own or that are shared with them, refuses wildcard REGISTER, and allows at most 2 Contact URIs per socket so a member can't evict the owner's devices. A shared line dials under the owner's outbound policy, so sharing with a user who has a stricter policy needs an explicit admin confirmation. Unsharing (or disabling the member) rotates the line's browser-leg password, closes the member's sockets and clears their references; deleting a line or its owner clears every user's references to it. Anyone who is neither owner nor member gets 404. History, push notifications and missed-call digests are per person and skip disabled users.

## Passkeys

Verified server-side with DialDeck's own minimal CBOR decoder and `cryptography` (ES256, Ed25519, RS256; no new dependency). User verification is required, so a passkey sign-in counts as multi-factor and skips TOTP. Attestation follows the "none" model. Challenges are random, single use and expire after 5 minutes; anonymous sign-in challenges are kept apart (capped, oldest evicted) so they can't push out signed-in ones. The sign counter must increase when the authenticator uses one. A fresh passkey assertion can stand in for the admin password, once, within 2 minutes, and only in the session that made it.

Changing your password does not remove your passkeys, and neither does signing out other devices. A passkey is a separate way in that also satisfies two-step sign-in, so after a suspected compromise open Account > Passkeys and delete any passkey you do not recognise (deleting one needs your password or a fresh passkey). An administrator's "Reset two-step" also deletes all of that user's passkeys; the admin user list shows how many each user has. Adding a passkey needs a sign-in from the last ten minutes, or a full re-authentication (password plus the two-step code when it is on).

Passkeys are bound to a host name and an origin. With `PUBLIC_URL` set, its origin is used; otherwise the host the browser connected to (`X-Forwarded-Host` only from a peer in `FORWARDED_ALLOW_IPS`). A forged Host can't help an attacker, because the browser checks the RP ID against the real page origin and the signed origin must equal the one we derive. Passkeys are refused, and the UI says why, on plain http (except `localhost`), on IP-address hosts (browsers don't allow them), or when `PASSKEYS_ENABLED` is off.

## Admin visibility, announcements, templates and notes

The live board shows registration state and, unless the user hid it, on-call state, browser count and last seen. It never carries numbers, other-party names, secrets or history, and never counts a member's devices or calls on a shared line against the owner. Call history metadata (time, direction, length, line; no numbers) is readable by admins only for users who turned on "Let admins see my call history metadata" (off by default), only for calls on that user's own lines, and every read is logged; otherwise it is 404. Announcements (200 characters) and notes (280) are plain text and rendered as text. Only admins create announcements and templates; templates hold no credentials and go through the same validators as accounts. Notes go only to directory-listed users, 20 per sender per day.

## Who answered a shared line

The dialplan stamps each browser-leg INVITE with `X-DialDeck-Uid` (the call's channel id). The WebSocket proxy reads it only from Asterisk-originated INVITEs, never from a browser frame, and records which user's socket answered once Asterisk acknowledges it. This lives in memory for the call and is used only to mark other members' history rows "answered elsewhere"; no API exposes it.

## Optional update check

Off by default (`UPDATE_CHECK`, admin setting). While off, DialDeck makes no request of this kind. When an admin turns it on, the server asks `https://api.github.com/repos/mzac/dialdeck/releases/latest` at most once per 24 hours, only when an admin opens About, and shows the result to admins only. The request goes through `netguard.fetch` with a fixed allowlist of exactly `api.github.com` (private ranges stay refused), without redirects, with an 8 s timeout and a 256 KB cap, and sends no cookies, no instance or user identifier, only `Accept` and the generic `User-Agent: DialDeck`. The answer is validated (a semver tag; the link must point at github.com/mzac/dialdeck).

## Modes and app lock

Kiosk and guest accounts are enforced on the server. Every non-GET request except logout, push registration, the app-lock check, the passkey re-auth used to unlock it and (only while a password change is forced) change-password returns 403, and a few cross-user and bulk-export reads are refused. A guest is disabled at its expiry (401, sessions revoked, shared lines dropped, web passwords rotated), including when a WebSocket or the proxy-header path notices first; a background sweep handles guests who make no requests. The restrictions never apply to admin accounts. Users can switch between normal and simple only when an admin did not set the mode.

Guests dial over SIP under the line owner's dialplan and outbound policy, including PBX feature codes. The mode does not narrow what a shared line may dial, so set an allow-list policy on a guest's line.

The app lock is a client-side privacy screen for shared devices, not a security boundary: the session cookie stays valid, and someone with devtools or the cookie can still read the data. It hides the UI, sheets and search and blocks shortcuts, but ringing calls (including a call-waiting one) can be answered or declined and a live call controlled. The PIN is bcrypt-hashed; tries are counted per session before the check, 5 wrong tries lock it for 60 s (doubling) and the 10th revokes that session (a proxy-header sign-in has no session, so its tries are counted per user and decay after an hour). The lock setting and the kiosk device flag never sync between devices.

