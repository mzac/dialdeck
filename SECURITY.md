# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub: **Security → Report a vulnerability** on
[mzac/dialdeck](https://github.com/mzac/dialdeck/security/advisories/new). Don't open a public issue.

Include what you found, how to reproduce it, and the version (`/api/version` or the image tag). You'll get an
acknowledgement, and a fix is released as soon as it's ready, with credit if you want it.

## Supported versions

The latest release and `:edge` (main) get security fixes. Older releases don't.

## Scope notes

DialDeck is self-hosted and makes no outbound connections of its own (see [PRIVACY.md](PRIVACY.md)). Things that are
by design rather than vulnerabilities:

- Admins can see and change everything on their own instance.
- Caller ID from your PBX or provider is not authenticated; features that trust it (screening, intercom allow-lists)
  can be fooled by whoever can spoof it upstream.
- A sub-path (`BASE_PATH`) is not a security boundary: other apps on the same origin can script DialDeck. Use a
  dedicated hostname if that matters.
- Without a trusted HTTPS certificate, browsers disable push notifications and the service worker.
