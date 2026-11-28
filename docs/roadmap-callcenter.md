# Roadmap: contact-center use (after 1.0)

Ideas for organizations that want to run DialDeck for a call or contact center (agents in browsers, supervisors,
inbound and outbound teams). Generated with Fable on 2026-11-28, not yet reviewed or scheduled. Nothing here is
planned before v1.0.0.

**The gap in one paragraph.** DialDeck is built for a household or small office, and its privacy defaults say so:
presence is opt-in, the admin board shows no numbers, webhooks are per user, and history belongs to the user. A contact
center needs the opposite defaults (the organization owns state and history), plus three things DialDeck has no concept
of: **agent state**, a **supervisor role**, and a **server-side link to the customer's PBX**. Almost everything below
hangs off those three.

DialDeck stays "not a PBX": queues, ACD, recording and call routing remain in the customer's PBX. DialDeck drives and
displays them.

Legend: Who = A agent, S supervisor, Ad admin. Effort S/M/L. PBX dependency = none / codes (feature codes) / API (PBX
API) / PBX-like. Priority P1 = needed for a credible pilot.

## 1. Foundations

| # | Idea | Description | Who | Effort | PBX | Pri | Fit with the design |
|---|---|---|---|---|---|---|---|
| 1 | PBX connector | Admin-configured server-side link to the customer PBX: Asterisk AMI/ARI first, then FreePBX, FreeSWITCH ESL, 3CX, plus a feature-codes-only fallback. Sections 2–4 build on it. | Ad | L | API | P1 | Through `netguard` to an allowlisted host; credentials encrypted, never in the browser. DialDeck reads and commands the PBX's queues, owns none. |
| 2 | Contact-center mode | One instance switch that flips privacy defaults: presence mandatory within a team, org-owned history agents can't delete, central retention. Agents see a permanent notice. | Ad | M | none | P1 | Deliberately overrides per-user privacy prefs, so it must be explicit and visible, never a silent default. |
| 3 | Supervisor role and teams | A role between admin and user, scoped to teams: team state and history, never line credentials or other teams. | S, Ad | M | none | P1 | Extends "404 for others" to "404 outside your team". OIDC groups can map to teams. |
| 4 | Capacity benchmark and gauge | Load-test tool and documented limits per container (concurrent calls, Opus↔G.711 CPU), plus a live gauge. | Ad | M | none | P1 | No architecture change; every pilot asks this first. |

## 2. Agent desktop

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 5 | Agent state bar | Ready / Not ready with admin-defined reason codes mapped to PBX pause reasons, with time-in-state. | A, S | M | codes/API | P1 | State lives in the PBX; DialDeck sets and shows it. Builds on feature buttons and presence. |
| 6 | Queue login/logout per queue | Toggles per allowed queue, status read back from the PBX. | A | M | codes/API | P1 | Feature codes (e.g. `*45`) or `QueueAdd`/`QueuePause`. Membership stays in the PBX. |
| 7 | Wrap-up timer | Auto-pause for N seconds after hang-up (per queue), countdown, logged "extend". | A, S | M | codes/API | P1 | Uses the PBX pause or the PBX's own wrap-up time. |
| 8 | Disposition codes | Admin-defined outcomes per team/queue, optionally required before Ready; stored on the call record. | A, S | S | none | P1 | Extends history tags/notes and the post-call sheet. |
| 9 | Call context from SIP headers | Queue name, dialled DID, wait time, IVR values on ringing and in-call screens, from PBX-set headers (`X-Queue`, `Call-Info`, `P-Asserted-Identity`). | A | M | PBX sets headers | P1 | Admin header allowlist, validated and escaped, relayed inside the profile's own context pair. |
| 10 | Screen pop | URL template (`{caller}`, `{did}`, `{queue}`, `{call_id}`) opened on ring or answer. | A | S | none | P1 | Client-side navigation only. |
| 11 | Agent workspace layout | Desktop three-pane: call controls, customer context/script, queue status; keyboard-first. | A | M | none | P2 | Extra layout; mobile-first stays. |
| 12 | Call scripts | Markdown scripts per queue/DID/campaign with variables. | A, S | M | none | P2 | App data, sanitized. |
| 13 | Transfer directory | One-tap transfer to queues, skills, supervisors with live state. | A | S | none (API for queues) | P2 | Reuses transfer buttons and presence. |
| 14 | Request-help button | Agent flags the supervisor mid-call; board highlights them and offers the spy code (#22). | A, S | S | none | P2 | Over the presence hub. |
| 15 | Team callbacks | Scheduled callbacks with owner and reassignment. | A, S | M | none | P2 | App data; agent dials on their own line. |
| 16 | Auto-answer when Ready | Queue calls connect after a zip tone. | A | S | none | P2 | Extends intercom auto-answer. |
| 17 | Missed-call auto-pause | Ring-out on a queue call sets Not ready "missed". | S | S | codes/API | P2 | Many PBXs do this (`autopause`); at least surface it. |

## 3. Queue and routing integration

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 18 | Live queue panel | Calls waiting, longest wait, agents ready, service level for the agent's queues. | A, S | M | API | P1 | Read-only via the connector. |
| 19 | Ghost-agent guard | Agent Ready in the PBX but no browser registered (frozen tab, sleeping laptop) → pause them server-side and tell the supervisor. | S, Ad | M | API (codes possible) | P1 | The classic WebRTC-agent failure. Feature-code mode needs a server-originated call in that profile's own context: a new call path, needs a deliberate decision. |
| 20 | Hot-desk shift login | Line from a pool at sign-in; sign-out unregisters and logs out of queues. | A, Ad | M | none/codes | P2 | Builds on account templates and shared lines. |

## 4. Supervisor tools

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 21 | Team wallboard | Agents by state and time-in-state, queue numbers, TV mode on a read-only kiosk URL. | S | M | none (API for queues) | P1 | Extends the admin live board and kiosk mode; needs contact-center mode for call details. |
| 22 | Listen / whisper / barge via PBX codes | Board buttons dial the PBX's ChanSpy code for that agent from the supervisor's own line. | S | S | codes | P2 | The PBX does the spying. **Native** ChanSpy in DialDeck's Asterisk would break per-line isolation by design: don't build it. |
| 23 | Force agent state | Supervisor pauses/readies/logs out an agent; audited. | S | S | codes/API | P2 | Via connector or the agent's browser. |
| 24 | Threshold alerts | Longest wait, wrap-up, call length, nobody ready; on the board and as events. | S | S | API for queues | P2 | Outbound only via org webhooks (#32). |
| 25 | Team messages | Team-targeted announcements, short agent↔supervisor text. | S, A | S | none | P3 | App data. |

## 5. Quality and compliance

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 26 | Recording controls and links | Pause/resume (card payments), recording indicator, link to the PBX recording by call ID. | A, S | M | codes/API | P1 (regulated) | Recording stays in the PBX. Native recording stays excluded (storage, consent law, retention). |
| 27 | Audit log | Sign-ins, state changes, forced actions, supervisor history views, exports; exportable. | Ad | M | none | P2 | Local table. |
| 28 | Per-agent audio quality | Per-call MOS aggregated by agent/site/network with alerts. | S, Ad | S | none | P2 | Something a browser phone measures better than the PBX. |
| 29 | Do-not-call list and calling hours | Uploaded DNC list and per-destination calling windows. | A, Ad | M | none | P2 | Checked before dialing; no external lookups. |
| 30 | Number masking | Partially masked numbers with logged click-to-reveal. | Ad | S | none | P3 | UI/API only. |
| 31 | QA scorecards | Score a call against a form, linked to record and recording. | S | M | none | P3 | App data. |

## 6. CRM and integrations

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 32 | Org-level webhooks | Instance-wide events (ring, answer, hang-up, state, disposition) with agent ID, retries and a delivery log. | Ad | M | none | P1 | Same `netguard` allowlist and HMAC signing as user webhooks. |
| 33 | REST API with scoped tokens | Click-to-call for a named agent (rings their browser, then dials), set state, read history. | Ad | M | none | P1 | Calls stay on the agent's own line and context. |
| 34 | CRM caller lookup | Server queries an allowlisted HTTP endpoint on ring; shows name, account, link. | A | M | none | P2 | Via `netguard`, cached. |
| 35 | Embeddable phone | iframe mode with a `postMessage` API for CRMs/helpdesks. | A, Ad | M | none | P2 | Admin allowlist for `frame-ancestors`, off by default. |

## 7. Reporting and operations

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 36 | Agent activity report | Per agent per day: time per state, calls, average handle time, occupancy; CSV. | S | M | none | P1 | From DialDeck's own state and call records; queue SLA reports stay in the PBX. |
| 37 | Disposition reports and scheduled export | Outcomes by queue/agent/day; nightly CSV to an allowlisted destination. | S, Ad | S | none | P2 | Extends history export. |
| 38 | Prometheus metrics | Registered agents, active calls, states, connector health. | Ad | S | none | P2 | Pull-based. |
| 39 | Bulk provisioning | CSV import of users and lines; OIDC groups → teams and roles. | Ad | M | none | P2 | Same validation and escaping. |
| 40 | Shift-start readiness check | Mic, headset and network test must pass before Ready. | A, S | S | none | P2 | Client-side. |
| 41 | Single-session policy | One active phone session per agent, explicit takeover. | Ad | S | none | P2 | Avoids double registrations in queues. |

## 8. Outbound

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 42 | Preview dialing lists | CSV campaigns: next record, details, click to dial, disposition, retry rules. | A, S | L | none | P2 | Agent-initiated calls. Automated pacing is out of scope. |
| 43 | Voicemail drop | Play a pre-recorded message into the call from the browser. | A | M | none | P3 | Client-side mixing. |

## 9. Accessibility and ergonomics

| # | Idea | Description | Who | Effort | PBX | Pri | Fit |
|---|---|---|---|---|---|---|---|
| 44 | Agent hotkeys | Configurable keys for answer, hang up, mute, hold, Ready, disposition (in-app focus only). | A | S | none | P2 | Extends shortcuts and WebHID. |
| 45 | Hearing protection | Limiter on incoming audio with a per-agent ceiling. | A | S | none | P2 | Client-side WebAudio. |
| 46 | Screen-reader agent flow | Live-region announcements for queue calls, states, wrap-up; full mouse-free shift. | A | M | none | P2 | Extends the accessibility work. |
| 47 | Idle auto-pause | No input for N minutes while Ready → Not ready. | S | S | codes/API | P3 | Client-side detection, PBX-side state. |

## Suggested first eight

1. **PBX connector (1)**: Asterisk AMI plus feature-code fallback covers FreePBX, the likeliest pilot.
2. **Agent state bar and queue login (5, 6)**: what makes it an agent phone rather than a softphone.
3. **Ghost-agent guard (19)**: stops callers queueing to a sleeping laptop.
4. **Wrap-up and dispositions (7, 8)**: cheap, asked for in every first demo.
5. **Call context and screen pop (9, 10)**: which queue rang and who is calling.
6. **Contact-center mode, supervisor role, wallboard (2, 3, 21)**: one package.
7. **Org webhooks and REST API (32, 33)**: customers wire their own CRM.
8. **Agent activity report (36)**: handle time and time-in-state per agent.

Close ninth: the capacity benchmark (4).

## Deliberately not planned

1. **Internal queueing or ACD**: the core of a PBX; the customer already has one (same reasoning as trunk mode).
2. **Native recording, and native cross-line listen/barge**: storage, consent law and retention for one; deliberately
   breaking per-line isolation for the other. Link to PBX recordings and dial PBX spy codes instead.
3. **Predictive or progressive dialer**: pacing, answer-machine detection and abandon-rate compliance are a regulated
   product of their own. Preview dialing (42) is the ceiling.

## Open decisions

- Server-originated calls from the hidden Asterisk (ghost-agent guard in feature-code mode, REST click-to-call) are a
  new call path. They stay inside one profile's context pair, but add attack surface.
- Contact-center mode contradicts the current privacy stance for whoever enables it, so it must never switch on
  silently.
