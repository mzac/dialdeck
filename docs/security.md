# Security and operations

## Browser protections

Every response carries a strict Content-Security-Policy (`default-src 'self'`, scripts only from DialDeck itself,
`frame-ancestors 'none'`, WebSockets allowed for the phone), `X-Frame-Options`, `nosniff` and a referrer policy.
`Strict-Transport-Security` (1 year) is added when the request is HTTPS. Behind a reverse proxy that means the
proxy must send `X-Forwarded-Proto: https` and its IP must be in `FORWARDED_ALLOW_IPS`.

The session cookie is `HttpOnly`, `SameSite=Lax`, and `Secure` automatically on HTTPS requests. `COOKIE_SECURE=true`
forces `Secure` even when DialDeck can't tell the request was HTTPS; `false` (the default) means "automatic".

Passwords have no minimum length (by design). **Sign out other devices** (`POST /api/auth/logout-others`) invalidates
every other session and keeps the current one.

## Health checks

| Endpoint | Use | Checks |
|---|---|---|
| `GET /health` | liveness | the process answers |
| `GET /ready` | readiness, Docker `HEALTHCHECK` | SQLite `SELECT 1`; Asterisk running **and** answering an AMI request (`"disabled"` when `ASTERISK_ENABLED=false`). 200 `{"ok":true,"checks":{...}}` or 503 naming the failed check |

The image's healthcheck has a 30 s start period so Asterisk can boot. Kubernetes uses `/ready` for the readiness
probe and `/health` for liveness (a stuck Asterisk takes the pod out of rotation without restarting it).

## Backup and restore

> **The archive contains `secret.key`, the key that encrypts every saved SIP password.** Anyone holding the file
> can read all stored SIP credentials. Store it encrypted and treat it like a password vault. If you set
> `SECRET_KEY` in the environment instead, it is *not* in the archive: back that value up separately.

```bash
docker exec dialdeck python -m backend.cli backup --out /data/backup.tar.gz   # consistent even while running
docker cp dialdeck:/data/backup.tar.gz . && docker exec dialdeck rm /data/backup.tar.gz
```

The archive holds the database (made with SQLite's online backup API, not a file copy), `secret.key`,
`vapid_private.pem` (so push subscriptions keep working) and `manifest.json`. Admins can also download it from
`GET /api/admin/backup` (`dialdeck-backup-YYYYmmdd-HHMM.tar.gz`).

Restore with DialDeck **stopped** (it refuses if it seems to be running, unless `--force`):

```bash
docker compose stop dialdeck
docker compose run --rm --no-deps -v "$PWD:/backup" dialdeck python -m backend.cli restore /backup/dialdeck-backup-20260101-0300.tar.gz
docker compose start dialdeck
```

The manifest and the database's integrity are checked first, then each file is replaced atomically.

## Single sign-on

Built-in username/password login always works as a fallback; SSO is additive.

### Reverse-proxy header auth (Authelia, Authentik forward-auth, oauth2-proxy, Cloudflare Access...)

| Variable | Description |
|---|---|
| `AUTH_PROXY_HEADER` | Header carrying the username, e.g. `Remote-User`. Unset = off |
| `AUTH_PROXY_AUTOCREATE` | `true` creates a `user`-role account the first time a name is seen. Default `false`: the account must already exist |
| `AUTH_PROXY_GROUPS_HEADER` | Header with the user's groups (comma-separated), e.g. `Remote-Groups` |
| `AUTH_PROXY_ADMIN_GROUP` | Members of this group are made admins (promotion only; demote in Users) |
| `AUTH_PROXY_TRUSTED_IPS` | Direct peers allowed to set the header (IPs/CIDRs). Defaults to `FORWARDED_ALLOW_IPS` |

How it is secured: the header is honoured **only if the TCP peer that connected to DialDeck is in
`AUTH_PROXY_TRUSTED_IPS`** (default `FORWARDED_ALLOW_IPS`). uvicorn's `--proxy-headers` rewrites the client address to
the end user's, so DialDeck records the real peer before that happens. Requests from anyone else have the header
ignored. You must still make sure your proxy **strips any client-supplied copy of the header** and sets it only
after authenticating (all the forward-auth proxies above do), and that DialDeck's port 8000 isn't reachable except
through the proxy.

When it applies, `GET /api/auth/me` signs the user in and issues the normal session cookie, so the phone WebSocket
works. While the header is present it decides the identity: an older cookie for someone else is ignored. Usernames
must match the usual rules (2-32 chars of `a-z 0-9 . _ -`, lower-cased).

### OpenID Connect

Authorization code flow with PKCE, ID token validated against the provider's JWKS (signature, `iss`, `aud`, `exp`,
`nonce`). Register DialDeck as a confidential (or public + PKCE) client with redirect URI
`https://<your host>/api/auth/oidc/callback`.

| Variable | Description |
|---|---|
| `OIDC_ISSUER` | Issuer URL; `/.well-known/openid-configuration` must be under it |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | Client credentials (secret optional for public clients) |
| `OIDC_REDIRECT_URL` | Default: the request's own origin + `/api/auth/oidc/callback`. Set it if your proxy changes the host |
| `OIDC_LABEL` | Button text, e.g. `Authentik` -> "Sign in with Authentik" (default `SSO`) |
| `OIDC_ADMIN_GROUP` / `OIDC_GROUPS_CLAIM` | Members of this group (in the claim, default `groups`) become admins |
| `OIDC_AUTOCREATE` | `true` creates a `user` account on first sign-in; otherwise an admin must create it first |

The username is `preferred_username` (fallback: local part of `email`), lower-cased and validated. The first time a
subject signs in it is linked to the local account with that username and from then on matched by the stable
subject. **That makes the provider's usernames authoritative: only enable OIDC with a provider where users cannot pick
or change their own `preferred_username`.** A local account already linked to a different subject is refused.
OIDC sign-ins skip the built-in TOTP (the provider does MFA).

## Two-step sign-in (TOTP)

Optional per user, for password logins (RFC 6238: SHA-1, 6 digits, 30 s, +-1 step tolerance, a code works once).
Secrets are stored encrypted. Failed codes count toward the login throttle.

| Endpoint | |
|---|---|
| `GET /api/auth/totp` | `{enabled}` |
| `POST /api/auth/totp/setup` | `{secret, uri}`; not active yet |
| `POST /api/auth/totp/enable` `{code}` | verifies a code and turns it on |
| `POST /api/auth/totp/disable` `{password}` or `{code}` | turns it off |
| `POST /api/auth/login` `{username, password, totp?}` | `401 {"detail":"totp_required"}` until a valid `totp` is sent |

Lost authenticator: an admin can't reset it from the UI yet; delete the row (`DELETE FROM user_totp WHERE user_id=...`)
in `dialdeck.db` with the app stopped.

## Releases and scanning

| Tag | Built from |
|---|---|
| `:latest`, `:X.Y.Z`, `:X.Y` | a `v*` release tag (`:latest` skips pre-releases) |
| `:edge`, `:sha-xxxxxxx` | every push to `main` |

Run `:latest` for releases, `:edge` to follow `main`. Images are multi-arch, published with an SBOM and max-level
provenance attestation, then scanned with Trivy: a fixable CRITICAL finding fails the workflow, and HIGH/CRITICAL
results are uploaded to the repository's code-scanning alerts.
