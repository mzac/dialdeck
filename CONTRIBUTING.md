# Contributing

Every change goes through an issue and a pull request. Nothing is pushed straight to `main` or a release branch.

## Branches and milestones

| Branch | Milestone | What goes there |
|---|---|---|
| `release/X.Y.Z` (patch, for example `release/1.0.1`) | `X.Y.Z` | Bug fixes, security fixes and docs for the current release |
| `release/X.Y.0` (next minor, for example `release/1.1.0`) | `X.Y.0` | New features |
| `main` | | The latest release. It only receives release merges |

1. **Open an issue** (or pick one) and put it in the milestone it's for.
2. **Branch from that milestone's release branch** (`fix/...`, `feat/...`, `docs/...`), make the change, and keep it focused
   (one feature or fix per PR).
3. **Run the checks locally** (see [CLAUDE.md](CLAUDE.md) for the exact commands): `pytest`, `black`, and in `frontend/`
   `npm run build`, `npm test`, `npm run lint`, `npm run i18n:check`. For anything touching calls, run `tools/e2e.sh`.
4. **Open the PR against the release branch**, with `Fixes #<issue>` in the description and the same milestone. CI runs on
   every pull request: backend, frontend, chart, image (build + Trivy), dependency-review and the full-stack e2e.
   [docs/testing.md](docs/testing.md) explains each job, what a failure means and how to run it locally.
5. **Carry fixes forward:** after a fix lands in the patch branch, merge the patch branch into the next minor branch
   (for example `release/1.0.1` into `release/1.1.0`) so the fix isn't lost.

## Releasing

When a milestone is done, merge its release branch into `main` with a PR, then tag `vX.Y.Z` on `main`. Merging to `main`
publishes `ghcr.io/mzac/dialdeck:edge` and an edge Helm chart; the tag publishes `X.Y.Z`, `X.Y` and `latest` plus the
`X.Y.Z` chart. Then create the next patch branch and milestone from the tag. `Fixes #N` only closes issues when the PR
reaches `main`, so close a milestone's issues when its release merges.

Rules that reviews check (from CLAUDE.md): the browser never sees upstream SIP passwords, one dialplan context pair per
line with no shared contexts, every value that reaches Asterisk config is validated and escaped, users only see their
own lines (404 for others'), server-side outbound connections only via `backend/netguard.py`, pinned dependency
versions, mobile first, and all user-visible strings through `t()`.

Security issues: please don't open a public issue; see [SECURITY.md](SECURITY.md).
