# Speed dial, ringing, paging and call tools

## Speed dial

Long-press a key from 2 to 9 on the dial pad to call its slot. An empty slot offers "Assign", which saves the number
currently in the field. Manage all slots under Settings > Speed dial. Key 1 (voicemail) and 0 (+) keep their own
long-press actions.

## Number entry

The dial field formats the number as you type for the region set under ring sounds (NANP, UK, DE, FR, AU, JP, or plain
international grouping). What you see is formatted, what is dialled is the raw digits. Tap the caret to edit in the
middle, use the Paste chip for a number on the clipboard, and heed the "Call anyway / Fix" sheet when a number has a
doubled country code or looks too short.

The `abc` key switches to a text keyboard for extensions and feature codes. If you type `user@domain`, only the part
before the `@` is dialled; the domain is not used.

## Incoming calls

Settings > Ringing (per device): ring, vibrate, silent or flash; an escalating volume ramp; slide to answer; speaking
the caller's name; and an optional schedule for ringing on this device. On an incoming call, "Send to voicemail"
declines with 486 (busy), "Decline" uses 603, and "Remind me" (10/30/60 minutes) sends a push that opens the dialer
with the number filled in. Up to 20 reminders can be pending.

## Intercom and paging

- **Receive:** set a line to Intercom mode and choose who may auto-answer under Settings > Intercom. See the risks in
  [security](security.md#intercom-and-auto-answer).
- **Distinctive ring:** with the line's Alert-Info mode on, internal and external calls can get different ringtones.
- **Hide my number:** when a line has caller-ID privacy configured, the eye button next to the line chip hides your
  number for the next call only.
- **Page:** define up to 8 buttons per line (label and target such as `7000` or `*80101`) under Settings > Paging.
  Hold a button to talk; release to mute. The call ends after a short delay unless you press again. On desktop the
  space bar also works.

## In-call tools

- **Hold reminder:** a soft beep every 30 s while any call is on hold (Settings > In call, on by default).
- **Contact card:** tap the caller's name for numbers, notes and Add to contacts when the number is unknown.
- **Notes:** the "Call notes" field keeps a draft per call and is saved to call history when the call ends.
- **Minute chimes:** a tone at the minute marks you choose (for example 10 and 30), per line.
- **Hang-up guard:** optionally ask before ending a call longer than N minutes, or while another call is on hold.
- **Speaker:** pick the audio output where the browser supports `setSinkId` or `selectAudioOutput`.
- **Quality:** a MOS-like score (simplified E-model from round-trip time, jitter and loss sampled over the call).
- **Post-call sheet:** after calls longer than 10 s (setting: off or after calls longer than 10 s) rate the call 1 to 5,
  add a note, add the number to contacts or call again. The browser posts the result to `POST /api/history/annotate`
  with the time it first saw the call; the server matches your own row for the same line, direction and number suffix
  within 15 s, or keeps the annotation pending for 10 minutes until the row closes.

## Feature buttons and the forwarding guide

Settings > Feature codes lets you create up to 40 buttons per user. Each has a label, a kind and a template made of
`0-9 * # + , ;` plus the placeholders `{number}`, `{ext}` and `{slot}`:

| Kind | What it does |
|---|---|
| dial | places a call to the code (asks for placeholders first) |
| dtmf | sends the tones during a call; scope a button to a contact to get "Send PIN" only on that contact's calls |
| transfer | blind-transfers the call to the code (for example park); the PBX announces the slot, so listen for it |
| pickup | dials code plus extension (for example `**1002`) |

Buttons show as chips under the favorites on the phone screen and/or inside a call. Nothing reaches the Asterisk
config: codes are dialled through your own line like any other number. The presets (FreePBX, Asterisk defaults, 3CX,
generic) are starting points: verify each code on your PBX.

The **forwarding guide** (same page) lets you pick a preset, enter the forward-to number, and press Turn on or Turn
off, which dials the codes. Forwarding lives on the PBX; DialDeck cannot verify it, so a banner says so and the last
action is only remembered in this browser.

## Call history

- **Detail page:** Recents > Details on a call (or View all on a contact) lists every call with that number with
  duration, line, quality, notes, tags, follow-up and pin.
- **Stats:** Recents > Stats shows calls and minutes per week for the last 8 weeks, per line.
- **Export:** Stats > Export CSV downloads your own history; cells that start with `=`, `+`, `-` or `@` are prefixed
  with `'` so spreadsheets do not run them.
- **Retention:** Settings > Call history deletes your calls older than 30, 90, 180 or 365 days (pinned calls stay), once
  a day. The default is to keep everything.
- **Digest:** when you miss two or more calls while no device is online, one push ("3 missed calls") is sent after 15
  minutes of quiet instead of one per call.
