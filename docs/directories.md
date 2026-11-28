# Address books, LDAP and the directory

Three ways to get more names into Contacts and onto the incoming-call screen. All of them are read-only copies: nothing
is ever written back to the remote server.

| Source | Who sets it up | Where it shows |
|---|---|---|
| CardDAV address book (Nextcloud, Radicale, iCloud, Synology...) | each user, Settings > Contact sync | Contacts (badge with the book's name), incoming-call names |
| LDAP / Active Directory | admin, Server settings > Directory (LDAP) | Search sheet "Directory" group, incoming-call name fallback |
| Household directory | admin, Settings > Household directory | Contacts (badge "Household"), incoming-call names |
| DialDeck users | each user opts in, Settings > Directory | Contacts (section "DialDeck users") with a Call button |

## The outbound allowlist

DialDeck never contacts a server just because a user typed its URL. An admin must first list it under **Allowed
outbound hosts** (`OUTBOUND_ALLOWED_HOSTS`): exact names, `*.suffix`, optionally `name:port`. HTTPS is required unless
the entry is written `http://name`. An entry without a port allows **any** port on that host; prefer `name:443`
(or the LDAP port). An empty list turns CardDAV and LDAP off.

Web Push is separate: endpoints must be on **Allowed push services** (`PUSH_ALLOWED_HOSTS`, defaults to the browser
vendors' push services). That list never permits private or loopback addresses and redirects are not followed.

Every outbound connection goes through `backend/netguard.py`:

- the name is resolved once and every address is checked; the connection goes to that vetted address (no DNS
  rebinding), with TLS verified against the name;
- loopback, link-local (including cloud metadata 169.254.169.254), unspecified, multicast and reserved addresses are
  always refused, because Asterisk's HTTP and AMI live on 127.0.0.1;
- private ranges (192.168/16, 10/8, 172.16/12, fc00::/7, CGNAT) are refused unless `OUTBOUND_ALLOW_PRIVATE=true`
  (needed for a Nextcloud on your LAN);
- redirects are followed by hand (3 at most), each re-validated; cross-origin redirects and https to http downgrades
  are refused so credentials never leave their origin;
- bodies are capped, no compression is requested, proxy variables are ignored, and each request leaves an audit log
  line (purpose, host, status; never credentials).

For a server with a private CA set `CARDDAV_CA_PEM` / `LDAP_CA_PEM` (PEM text; CardDAV also accepts a file path). The CA is added to the system trust store, it does not replace it: any
public CA is still trusted for that server too.

## CardDAV

Users add up to 3 address books (5000 contacts each). Give a collection URL, or just the server root and DialDeck
discovers the book (`/.well-known/carddav`, principal, home set). Use an **app password**: it is stored encrypted and
never shown again. Sync uses `sync-collection` when the server supports it, else ctag plus etag comparison, every
`CARDDAV_SYNC_MINUTES` (default 60, minimum 15) and on **Sync now** (once a minute per book). Removing a book removes
its cached contacts.

## LDAP

Settings: server, TLS mode (LDAPS, StartTLS; plaintext only with `LDAP_ALLOW_PLAINTEXT`), bind DN and password (a
read-only service account), base DN, user filter, and the attributes for name and numbers. **Test connection** uses the
saved settings. Lookups are 2+ characters, return at most 20 people, are cached 10 minutes and rate limited per user.
There is no "list everyone" endpoint. The client is an in-house LDAPv3 subset (`backend/ldapmin.py`, no new
dependency).

## Household and user directory

The household directory is admin-curated (plumber, school, shared extensions; up to 1000 entries) and read-only for
everyone else. The user directory is opt-in per user and exposes only a display name and extension, never a server,
credentials or lines. Read-only entries have **Copy to my contacts**.

## Testing it

`docker compose --profile fixtures -f docker-compose.demo.yml -f tools/docker-compose.fixtures.yml up -d --build`
adds a small `fixtures` service (CardDAV on https://fixtures:8443, LDAP on 3389/6636, certificate generated at start
into a shared volume) and the settings the app needs to reach it. `tools/e2e.sh` with `FIXTURES_CONTAINER` set runs
the `e2e_carddav`, `e2e_ldap` and `e2e_directory` checks. The overlay allows private networks: do not use it in
production.
