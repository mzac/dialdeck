# Privacy

**DialDeck collects nothing. There is no telemetry, no analytics, no usage tracking, no crash reporting, no "call
home", no update check against our servers, and no account with us. We don't run a cloud service and we never see
your calls, contacts or data. It's your server and your data.**

DialDeck is software you run yourself. Everything it stores stays on the machine or cluster you run it on.

## What DialDeck stores (on your server only)

| Data | Where | Notes |
|---|---|---|
| Users, roles, password hashes (bcrypt), two-step sign-in (TOTP) secrets | SQLite in your `/data` volume | Secrets encrypted with your `SECRET_KEY` |
| SIP account settings and SIP passwords | SQLite | SIP passwords encrypted at rest (AES-256-GCM); never sent to browsers |
| Contacts, favorites, block lists, quiet hours | SQLite | Per user; other users can't see them |
| Call history (number, name, time, duration, result) | SQLite | No call audio or video is ever recorded or stored |
| Call notes, 1-5 ratings, tags and call-quality figures (MOS, round-trip time, jitter, loss) you attach to a call | SQLite | Part of that call's history row; per user. Quality figures are measured in your browser during the call and saved only when you finish it |
| Feature-code buttons (park, forward, PIN to send) | SQLite | Per user. A saved DTMF PIN is stored in the clear in your own button list, so prefer codes that are not secrets |
| Custom ringtones you upload | `/data/ringtones/` | Served only to their owner |
| Logs | Container stdout/stderr, plus an in-memory buffer for the admin log viewer | Kept by Docker/Kubernetes on your host. Passwords, tokens, cookies and SIP authentication headers (`Authorization`, digest `response`/`nonce`...) are scrubbed from every line before it is written, including Asterisk's own output. Phone numbers and caller names are **not** removed: at the default level they appear in call and registration messages, and at verbose/debug levels (`LOG_LEVEL=DEBUG`, Asterisk SIP tracing) SIP messages with the numbers, names, IP addresses and call IDs of your calls are logged. Treat container logs as personal data; they live as long as your log driver keeps them (set `max-size`/`max-file`) |
| Pre-upgrade database copies | `/data/dialdeck.db.bak-vN` | Written before a schema upgrade; only the newest two are kept (older ones are deleted automatically). They contain whatever was in the database at that time, including users deleted since |

Call audio and video flow between your browser, your DialDeck server and your PBX/provider. DialDeck relays them in
real time and never records them.

## Network connections DialDeck makes

DialDeck itself makes **no** outbound connections except the ones below, and each one exists only because you or
your admin configured or used a feature:

| Connection | When | What is sent |
|---|---|---|
| Your PBX / SIP provider | Always, for the SIP accounts you add | SIP registration and calls, exactly like a desk phone |
| DNS resolvers | When a SIP account's server host has no port set, DialDeck looks up its `_sip._udp/_tcp/_tls` SRV records (`backend/dnssrv.py`) | One DNS query per lookup for the PBX host name you typed, sent to the system resolvers in the container's `/etc/resolv.conf` (Docker's resolver, then your configured upstream/ISP DNS). No other names are looked up this way |
| Browser push service (Google FCM, Mozilla, Apple, depending on the user's browser) | Only after a user turns on notifications on a device | Incoming-call alerts, "new sign-in" alerts for the account and call-back reminders, each **end-to-end encrypted** with that device's keys (RFC 8291). The push service sees only that a message was sent to a device, not the caller or contents |
| STUN / TURN server | Only if an admin sets one (none by default) | Standard ICE connectivity checks |
| Your single sign-on provider (OIDC) | Only if an admin configures SSO | Standard OpenID Connect login and token exchange |
| CardDAV address book server (Nextcloud, Radicale, iCloud...) | Only if an admin lists the host under "Allowed outbound hosts" **and** a user adds an address book. Syncs about hourly (admin-set, 15 min minimum) and on "Sync now" | HTTPS requests (PROPFIND/REPORT) with the username and app password the user entered, to read contacts. Read-only: nothing is written back. The password is stored encrypted and never shown again. Every such request goes through one guard that refuses loopback, link-local and (unless the admin opts in) private-network addresses |
| LDAP / Active Directory server | Only if an admin configures it **and** lists the host under "Allowed outbound hosts". Queried when a user searches the directory (2+ characters) or a call rings from an unknown number; results are cached in memory for 10 minutes | LDAPS or StartTLS (plaintext only if the admin explicitly allows it). The admin's read-only bind account searches for the typed text or number. Only name and phone numbers of up to 20 matches are returned, never a full export. Same guard as above |
| IMAP voicemail servers (planned) | Only if an admin configures them and lists the host | Requests to the server you configured |

The web app loads **no** third-party resources: no external fonts, scripts, CDNs, trackers or ads. Everything is
served by your own DialDeck server, and the Content-Security-Policy enforces that (`default-src 'self'`).

## Things outside DialDeck

- **Your PBX or SIP provider** handles your calls under its own privacy policy.
- **Your browser** may sync or report things according to its own settings.
- **Pulling the Docker image** from GitHub Container Registry is a normal download from GitHub; DialDeck adds nothing to it.

## Your control

- Call history keeps itself forever by default. Under Settings > Call history you can choose to delete your calls
  automatically after 30, 90, 180 or 365 days (a daily job removes only your own rows; pinned calls stay). You can also
  export your history as a CSV file at any time.
- Users can delete their call history, contacts and ringtones in the app. Admins can delete users, which removes their
  accounts, SIP/address-book settings, contacts, call history, push subscriptions and ringtones from the live database.
  The database overwrites deleted content instead of leaving it in free pages (`secure_delete`), but **copies you made
  stay as they are**: your own backups and the automatic pre-upgrade `dialdeck.db.bak-vN` files (newest two kept)
  can still hold the deleted data until they are removed.
- Back up or delete everything by managing the `/data` volume. See [docs/deployment.md](docs/deployment.md#backup).
- Found something that contradicts this page? Please open an issue. Privacy bugs are treated as security bugs
  ([SECURITY.md](SECURITY.md) if present, otherwise a private advisory on GitHub).
