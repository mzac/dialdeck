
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
