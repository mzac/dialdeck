# Contributing

DialDeck takes changes through pull requests against `main`.

1. Fork or branch, make the change, and keep it focused (one feature or fix per PR).
2. Run the checks locally (see [CLAUDE.md](CLAUDE.md) for the exact commands): `pytest`, `black`, and in `frontend/`
   `npm run build`, `npm test`, `npm run lint`, `npm run i18n:check`. For anything touching calls, run `tools/e2e.sh`.
3. Open the PR. CI runs on every pull request:
   - **backend**: black, pytest, and pytest under `BASE_PATH=/dd`
   - **frontend**: lint, unit tests, translation-key check, typecheck and build
   - **chart**: `helm lint --strict` and kubeconform on the defaults and every platform example, plus the kustomize manifests
   - **image**: the Docker image builds and has no fixable CRITICAL vulnerability (Trivy)
   - **dependency-review**: new dependencies with known high-severity vulnerabilities are rejected
   - **e2e**: the full stack with the demo PBX and two headless browser phones placing real calls
4. Merging to `main` publishes `ghcr.io/mzac/dialdeck:edge` and an edge Helm chart. Releases are `v*` tags.

Rules that reviews check (from CLAUDE.md): the browser never sees upstream SIP passwords, one dialplan context pair per
line with no shared contexts, every value that reaches Asterisk config is validated and escaped, users only see their
own lines (404 for others'), server-side outbound connections only via `backend/netguard.py`, pinned dependency
versions, mobile first, and all user-visible strings through `t()`.

Security issues: please don't open a public issue; see [SECURITY.md](SECURITY.md).
