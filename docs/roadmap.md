# Roadmap

Ideas that are planned or worth exploring. Not promises.

## Video calls (exploring)

Asterisk can carry video between the browser (WebRTC: DTLS-SRTP, ICE) and a SIP endpoint (plain RTP/SRTP).
It handles the media-security side the same way it does for audio. The catch: **Asterisk passes video through
but does not transcode it**, so both ends must agree on a codec.

| Path | Likely codec | Feasibility |
|---|---|---|
| Browser ↔ browser (two DialDeck users) | VP8 / H.264 | Good |
| Browser ↔ SIP video phone / softphone | H.264 | Good if the device offers H.264 (most do) |
| Browser ↔ PBX video conferencing | H.264 / VP8 | Depends on the PBX |
| Browser ↔ audio-only PBX/provider | none | Falls back to audio |

Work involved:
- Per-profile "video" option; allow `h264,vp8` (and `vp9`) on the browser and upstream endpoints, with `max_video_streams`.
- Camera permission and device picker, self-view, flip camera, video on/off mid-call (re-INVITE), picture-in-picture.
- Bandwidth limits (REMB/TMMBR), and graceful audio-only fallback when the other side has no video.
- Test matrix: Chrome / Safari (iOS H.264) / Firefox against a SIP video phone and browser↔browser.

## Next up

The current list of planned UX, ops and platform improvements is tracked in the project issues and the
"round 2" plan: back button/URLs (done), push notification hygiene, built-in echo test, setup checks,
schema migrations, provider presets, dialing rules, accessibility, translations, and more.

## After 1.0: contact-center use

[roadmap-callcenter.md](roadmap-callcenter.md) collects 47 ideas for running DialDeck in a call or contact center
(agent states and queue login via the customer's PBX, wrap-up and dispositions, supervisor role and wallboard,
ghost-agent guard, org webhooks and API, agent reports). Queues, recording and routing stay in the PBX.

## Trunk mode (considered, not planned yet)

Idea: one SIP trunk to a provider or PBX, with DialDeck users as local extensions (DID → user routing, internal
user-to-user calls, per-user outbound caller ID). It would remove per-user SIP accounts for people who only have a
provider account and no PBX. But it turns DialDeck into a small PBX (numbering plan, DID routing, and the follow-on
expectations of voicemail, ring groups and hunt lists) and duplicates an existing PBX where there is one. Shared
lines and account templates (round 4) cover much of the same need. Revisit after round 4 as a deliberately limited
mode: one trunk, one DID per user, internal calls, no voicemail or queues.
