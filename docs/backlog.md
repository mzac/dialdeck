# DialDeck idea backlog (round 3)

This is a backlog of ideas, not a commitment: nothing here is promised or scheduled.

Format: `N. Title: what/why [effort] [impact]`. "(scope)" marks PBX-adjacent items needing a deliberate decision; "(Chromium)" or "(Android)" marks browser-limited APIs. Not checked against in-flight branches, so some may overlap work already started.

## A. Contacts and address book
1. Contacts tab: full address book (name, several numbers, labels) replacing favorites-only; favorites become a starred flag. [L] [H]
2. vCard import: upload `.vcf` from iOS/Google export; preview, de-duplicate, then import. [M] [H]
3. CSV import with column mapping: for PBX extension lists and spreadsheets. [M] [M]
4. Contact Picker import (Android Chrome): pull selected phone contacts via `navigator.contacts.select`. [S] [M]
5. CardDAV sync: read-only sync from Nextcloud/Radicale/Baïkal, a natural homelab fit. [L] [H]
6. LDAP directory lookup: server-side search for small-office directories; results cached, never bulk-exported to browser. [L] [M]
7. Shared household directory: admin-maintained contacts visible to all users (plumber, school, extensions). [M] [H]
8. Auto-directory of DialDeck users: list other users' extensions as contacts, opt-in per account. [S] [M]
9. Contact detail page: numbers, recent calls with them, notes, call/favorite/share buttons. [M] [H]
10. Multiple numbers with labels: mobile/work/home; long-press call shows the chooser. [S] [M]
11. Preferred line per contact: always call Grandma from the home line, not the work one. [S] [M]
12. Contact photos or colour avatars: stable colour derived from name; optional uploaded photo. [S] [M]
13. A–Z index scrubber: side-rail fast scroll like iOS Contacts. [S] [L]
14. Duplicate merge: detect same number under two names, offer merge. [M] [L]
15. Export contacts: vCard/CSV download so data is never trapped. [S] [M]
16. "Add to contacts" from anywhere: recents row, post-call screen, dialer with typed number. [S] [H]
17. Per-contact ringtone: pick from the ringtone set per person. [S] [M]
18. Emergency-bypass contacts: chosen contacts ring through DND. [S] [M]
19. Block list: silently reject or drop-to-log chosen numbers; block from recents row. [M] [H]
20. Anonymous-call policy: option to silence or reject callers with withheld ID. [S] [M]

## B. Dialer and number entry
21. T9 search-as-you-type: digits match contact names and recents under the number field, like Google Phone. [M] [H]
22. Live number formatting: display `+1 (555) 123-4567` as typed using region rules; dial raw digits. [M] [M]
23. Recognised-number hint: show contact name beneath the number once it matches. [S] [M]
24. Cursor editing: tap inside the number to insert/delete mid-string, not only at the end. [S] [L]
25. Pause and wait digits: `,` and `;` send DTMF after connect, for conference PINs. [M] [M]
26. Saved DTMF sequences per contact: "Send PIN" button in-call for bridges and door openers. [M] [M]
27. Long-press 1 for voicemail: classic handset habit, uses the configured voicemail number. [S] [M]
28. Speed-dial digits: long-press 2–9 calls an assigned contact. [S] [M]
29. Outgoing-line chip: replace the `<select>` with a coloured chip showing line name; tap to switch. [S] [M]
30. Per-call line override: long-press the call button to pick the line for this call only. [S] [M]
31. Hide-caller-ID toggle: per-call anonymous option (Privacy header or provider prefix such as `*67`). [M] [M]
32. Paste button: explicit "Paste" appears when the clipboard holds a number-like string. [S] [L]
33. SIP URI dialing: accept `name@domain` with a text-keyboard toggle for alphanumeric targets. [S] [L]
34. Emergency-number warning: confirm sheet for 911/112/999 explaining location is not sent. [S] [H]
35. International sanity check: flag numbers that look incomplete or contain a doubled country code before dialing. [M] [L]
36. Smart call-back suggestion: empty dialer shows "Call back Bob (missed 5 min ago)" chip. [S] [M]

## C. Incoming-call experience
37. Called-line banner: "for Home line" with the line colour on the incoming screen. [S] [H]
38. Slide-to-answer option: prevents pocket answers on touch screens; buttons remain for desktop. [M] [M]
39. Quick-reject with message: decline and send a canned SIP MESSAGE, where the PBX supports it (scope). [M] [L]
40. "Remind me" on decline: schedules a local notification to call back in 10/30/60 minutes. [M] [M]
41. Decline-to-voicemail: reject with 486/603 chosen so the PBX voicemail picks up immediately. [S] [M]
42. Ring escalation: start quiet, ramp volume over six seconds. [S] [L]
43. Vibrate-only and flash modes: per-device ring style, including a silent screen flash for desks. [S] [M]
44. Caller history snippet: "Last call: yesterday, 4 min" under the caller name. [S] [M]
45. Compact incoming banner on desktop: non-modal toast with Answer/Decline while you work in another page. [M] [M]
46. Call-waiting banner: second call shows as a top banner with Hold-and-answer, End-and-answer, Decline. [L] [H]
47. Auto-answer for chosen contacts: intercom mode with a beep, off by default. [M] [L]
48. Intercom/paging header support: honour `Alert-Info`/`Call-Info` auto-answer from the PBX (scope). [M] [L]
49. Distinctive ring from `Alert-Info`: map PBX internal/external ring hints to different tones. [M] [L]
50. Answer on headset button: map WebHID/Media Session headset hook to answer where supported. [M] [M]
51. Ring-on-this-device toggle: quick switch on each device ("ring phone only after 6 pm"). [S] [M]
52. Scheduled quiet hours: DND follows a per-user weekly schedule. [M] [H]

## D. In-call controls and multiple calls
53. Two-call management: hold one, place or answer another, Swap button; the base for everything below. [L] [H]
54. Attended transfer: call the target, talk, then Complete transfer (REFER with Replaces). [L] [H]
55. Local three-way merge: mix two sessions in the browser with WebAudio; no PBX conference needed. [L] [H]
56. Add-call button: in-call "Add call" opens dialer/contacts while the first call holds. [M] [H]
57. Call-park buttons: one-tap Park using configurable feature code; shows the returned slot (PBX codes, scope). [M] [M]
58. Pickup button: dial configured group/directed pickup code from the dialer (PBX codes, scope). [S] [M]
59. Feature-code shortcuts page: user-defined buttons for `*72` forward, `*78` DND and similar. [M] [M]
60. Call forwarding setup: guided UI that dials the provider's forward codes; states clearly it is PBX-side. [M] [M]
61. Call recording, local: record the mixed call in the browser to a downloadable file, with consent beep (scope, legal). [L] [M]
62. Mute reminder: "You're muted" hint when the mic detects speech while muted. [M] [H]
63. Hold reminder: soft beep every 30 seconds while a call is held. [S] [M]
64. Push-to-talk: hold Space to unmute temporarily while muted. [S] [M]
65. In-call contact card: tap the name for notes and other numbers without leaving the call. [S] [L]
66. Notes during call: text field saved to the history entry. [M] [M]
67. DTMF history and long-press tones: show sent digits; holding a key sends a long tone. [S] [L]
68. Call timer warnings: optional chime at chosen minute marks for metered lines. [S] [L]
69. Hand off to another device: "Move call to my laptop" via a self-transfer to your own registration. [L] [M]
70. Floating mini-call window: Document Picture-in-Picture panel with mute/hang-up over other apps (Chromium). [M] [H]
71. Minimised call bar with controls: the green return bar gains mute and hang-up buttons. [S] [H]
72. Post-call sheet: duration, quality rating, Add contact, Add note, Call again. [M] [M]
73. Accidental hang-up guard: optional confirm for calls longer than a set duration or on hold. [S] [L]
74. Earpiece/speaker toggle where selectable: use `selectAudioOutput`/`setSinkId` on supporting mobile browsers; hide otherwise. [M] [M]

## E. History and search
75. Global search: one box across contacts, recents, favorites and notes. [M] [H]
76. Filter chips: All / Missed / Outgoing / Incoming / per line. [S] [H]
77. Date section headers: Today, Yesterday, weekday, then dates. [S] [M]
78. Call detail view: every call with that number, durations, line used, quality, notes. [M] [M]
79. Tags on calls: "work", "follow-up"; filterable. [M] [L]
80. Follow-up flag: mark a call "needs callback"; shows in a short to-do list. [S] [M]
81. Swipe actions: swipe left delete, swipe right call, on recents and contacts. [M] [M]
82. Bulk select: multi-select rows to delete or export. [S] [L]
83. Export history CSV: per user, date-ranged. [S] [L]
84. Retention setting: auto-delete history older than N days, per user. [S] [M]
85. Missed-call digest: one notification summarising calls missed while away. [M] [M]
86. Mark all missed as seen: explicit control plus auto-clear on view. [S] [L]
87. Statistics card: calls and minutes per week per line, computed locally from history. [M] [L]
88. Infinite scroll with virtualisation: keep long histories smooth on old phones. [M] [M]
89. Unknown-number helper: one-tap copy and "search the web" link (opens browser; no automatic lookup). [S] [L]
90. Pin a recents entry: keep an important call at the top until unpinned. [S] [L]

## F. Voicemail, messaging and presence
91. Voicemail number auto-fill: suggest common codes per provider preset. [S] [L]
92. Visual voicemail via IMAP: list and play messages from a PBX mailbox mail folder (scope, optional). [L] [M]
93. Voicemail count on the app icon: Badging API shows waiting messages plus missed calls. [S] [M]
94. SIP MESSAGE chat: simple text threads with contacts on PBXes that support it (scope). [L] [M]
95. SMS via provider API: pluggable sender for ITSPs offering SMS; clearly optional (scope). [L] [M]
96. Message notifications and unread badges: only if 94 or 95 is adopted. [M] [L]
97. BLF dots on favorites: subscribe to dialog/presence for starred extensions; green/red/ringing (scope, PBX-dependent). [L] [H]
98. BLF pickup: tap a ringing favorite to pick up its call (PBX codes, scope). [M] [M]
99. Own presence status: Available/Busy/Away shown to other DialDeck users of the same instance. [M] [M]
100. Household "who's on a call": small indicator of which lines are busy, opt-in. [M] [M]
101. Shared-line appearance hint: show when a shared account is in use on another device. [M] [M]
102. Internal quick-call between DialDeck users: tap a user to ring them, where their extension is known. [S] [M]
103. Call-me-back note: leave a text for another DialDeck user after an unanswered internal call. [M] [L]
104. Away auto-DND: optionally set DND when a calendar-free "Focus" toggle is on, cleared automatically. [S] [L]

## G. Audio quality, network and devices
105. Reconnecting overlay: on network loss show "Reconnecting…" and ICE-restart instead of dropping. [L] [H]
106. Wi-Fi to cellular handover: detect `online`/connection change mid-call and renegotiate automatically. [L] [H]
107. Poor-network banner: plain-language "Your connection is weak" based on loss/jitter thresholds. [S] [H]
108. Live mic level in call: tiny meter so users know they are being heard. [S] [M]
109. Audio-processing toggles: echo cancellation, noise suppression, auto gain; per device. [S] [M]
110. Music mode: disable processing for hold music or instruments. [S] [L]
111. Low-bandwidth mode: cap Opus bitrate and enable FEC/DTX on metered connections. [M] [M]
112. Output volume and boost: in-call slider with a WebAudio gain stage for quiet callers. [S] [M]
113. Ringtone volume separate from call volume. [S] [M]
114. Hot-plug handling: headset plugged in mid-call switches automatically, with a toast and undo. [M] [H]
115. Remember device per context: headset for calls, speakers for ringing, per browser. [S] [M]
116. Bluetooth caveat hints: explain low-quality hands-free mode when a Bluetooth mic is selected. [S] [L]
117. WebHID headset buttons: mute/hook sync for Jabra/Poly/Yealink headsets (Chromium). [L] [M]
118. Mute state sync with OS: reflect hardware mute and Media Session microphone action. [M] [M]
119. Pre-call network test: one-tap check of UDP reachability, TURN need and round trip. [M] [M]
120. Quality history: per-call MOS-like score stored with history, to spot a bad provider or Wi-Fi. [M] [M]
121. Comfort tones: short connect/disconnect/hold sounds so state changes are audible without looking. [S] [M]
122. Sidetone-free test recording: record five seconds and play back in Diagnostics. [S] [M]

## H. Notifications, lock screen and OS integration
123. Manifest shortcuts: long-press the icon for Dialpad, Recents, Favorites, Voicemail. [S] [M]
124. App badge: missed-call count on the home-screen icon via `setAppBadge`. [S] [H]
125. Share target: share a number or contact from another app into the DialDeck dialer. [S] [M]
126. `.vcf` file handler: opening a vCard offers import (desktop PWA). [S] [L]
127. Text-selection bookmarklet / small browser extension: highlight a number on any page, click to call. [M] [M]
128. Siri Shortcuts and Android assistant recipes: documented `/?dial=` URLs for "call Mum on DialDeck". [S] [M]
129. Home Assistant hooks: optional local webhook on ring/answer/hang-up for automations (no cloud). [M] [M]
130. Lock-screen privacy: option to hide caller name/number in notifications. [S] [M]
131. Notification grouping: missed calls from one caller collapse into a single entry. [S] [L]
132. Per-line notification preferences: push for home line, none for work line after hours. [M] [M]
133. Push health indicator: show last successful push and warn when a device subscription expired. [M] [H]
134. iOS reliability guidance: in-app explanation of what iOS allows (no CallKit) and best settings. [S] [H]
135. Launch-on-login guidance for desktop PWA: prompt to enable "start at login" so it always rings. [S] [M]
136. Window Controls Overlay: compact title bar for the installed desktop app. [M] [L]
137. Always-on-top compact mode: small dialer window size preset for desktop. [S] [L]
138. Favicon and title call state: icon changes colour for ringing/in-call/missed. [S] [M]
139. Idle-tab keep-alive: detect browser tab freezing and re-register immediately on resume, with a note. [M] [H]
140. Screenshots and richer manifest: `screenshots`, `id`, `categories` for a proper install dialog. [S] [L]

## I. Look, feel and motion
141. Accent colour picker: a handful of accents; persisted per user. [S] [M]
142. Per-line colours: each account gets a colour used on chips, recents and incoming screen. [S] [H]
143. AMOLED black theme. [S] [L]
144. Page and sheet transitions: short slide/fade between tabs and for the in-call screen. [M] [M]
145. Call-connect animation: ringing pulse that resolves into the timer on answer. [S] [L]
146. Haptic feedback: light vibration on keypad, answer, hang-up (Android). [S] [M]
147. Keypad press feedback tuning: stronger visual press state; optional tone off. [S] [L]
148. Pull-to-refresh on Recents and Contacts. [S] [L]
149. Bottom sheets instead of full pages: account switcher, transfer, device picker share one sheet component. [M] [M]
150. Toast system: one consistent place for "Copied", "Saved", "Favorite added", with undo. [S] [H]
151. Undo for destructive actions: delete contact/recents entry shows a five-second undo. [S] [M]
152. Skeleton loaders: replace "Loading…" text with placeholders. [S] [L]
153. Landscape and short-screen layouts: dialpad scales on small phones and split-screen. [M] [M]
154. Tablet layout: three-pane (contacts, detail, dialer) at iPad widths. [M] [M]
155. Density setting: compact rows for desktop power users. [S] [L]
156. Customisable tab bar: choose which tab opens first (Dialpad, Favorites, Recents). [S] [M]

## J. Onboarding, empty states and error copy
157. QR provisioning: admin shows a QR; scanning signs a new device in with a one-time link. [M] [H]
158. Invite links: one-time, expiring setup link for a new user instead of sharing a password. [M] [H]
159. Guided permission screens: explain microphone and notifications before the browser prompt appears. [S] [H]
160. Install coach: device-specific "Add to Home Screen" walkthrough with pictures. [S] [M]
161. Demo mode: built-in fake calls so a new user can explore the UI before adding an account. [M] [L]
162. Empty states with actions: each empty tab says what it is for and offers the next step. [S] [M]
163. Human SIP errors: map every common code (403, 408, 480, 484, 488, 503) to cause and fix. [S] [H]
164. "Why didn't it ring?" explainer: per-device checklist showing registration, push, DND, quiet hours. [M] [H]
165. Account troubleshooting wizard: stepwise tests (DNS, reachability, auth, codec) with plain results. [L] [M]
166. Contextual help links: small "?" beside technical fields opening a short explanation. [S] [M]
167. What's-new sheet: brief changelog after an update. [S] [L]
168. Tips rotation: occasional one-line hints (long-press 0, diagnostics code, shortcuts). [S] [L]
169. Keyboard-shortcut cheat sheet: `?` opens the list on desktop. [S] [M]
170. Feedback/report bundle: one button builds a redacted diagnostics file for a GitHub issue. [M] [M]

## K. Accessibility and internationalisation
171. RTL layout: mirror navigation and lists for Arabic/Hebrew while keeping the keypad LTR. [M] [M]
172. Locale-aware number and duration formats: `Intl` for times, durations and relative dates. [S] [M]
173. 24-hour and first-day-of-week respect in schedules and history. [S] [L]
174. Language picker per user: independent of browser language. [S] [M]
175. Large-text mode: respects OS text scaling; layouts tested at 200%. [M] [M]
176. High-contrast theme: meets WCAG AAA for key screens. [M] [M]
177. Simple mode: giant buttons, favorites-only home, minimal chrome; for children and older relatives. [M] [H]
178. Spoken caller announcement: optional speech synthesis reads the caller's name while ringing. [S] [M]
179. Real-time text (RFC 4103) exploration: accessibility calling where the PBX supports it (scope). [L] [L]
180. Hearing-aid friendly options: mono audio and left/right balance. [S] [M]
181. Visual ring alert: full-screen flash option for deaf or hard-of-hearing users. [S] [M]
182. Voice Control labels: unique, speakable names on every control. [S] [M]
183. Switch/keyboard-only flow audit: full call lifecycle without touch or mouse, tested in CI. [M] [M]
184. Colour-blind-safe status palette: shapes and labels alongside colours everywhere. [S] [M]

## L. Household, admin UX and privacy
185. Child profile restrictions: allow-list of numbers a user may dial; emergency numbers always allowed. [M] [H]
186. Outbound limits per user: block international or premium prefixes unless enabled (toll-fraud guard). [M] [H]
187. Shared lines: one SIP account assigned to several users, without duplicating credentials. [M] [H]
188. Device list per user: named devices with last seen, push status, and remote sign-out. [M] [H]
189. Admin live board: who is registered, on a call, in DND; no call content. [M] [M]
190. User self-service profile: display name, avatar, default line, language in one place. [S] [M]
191. Settings sync: theme, ring region, shortcuts stored server-side and applied on new devices. [M] [M]
192. Import/export user settings and contacts as one file for migration between instances. [M] [L]
193. Admin announcements: a one-line banner to all users ("PBX maintenance tonight"). [S] [L]
194. Account templates: admin defines a provider template; adding a user's line needs only extension and password. [M] [M]
195. App lock: optional PIN or WebAuthn biometric to reopen the PWA on shared tablets. [M] [M]
196. Passkeys sign-in: WebAuthn alongside passwords for quick phone login. [M] [M]
197. Privacy controls: per-user choice whether admins can see their call history metadata. [S] [M]
198. Sign-in alerts: notify other devices when a new device signs in. [S] [M]
199. Kiosk mode: locked-down wall-tablet view with favorites and intercom only. [M] [M]
200. Guest access: time-limited user with one line and no settings, for visitors. [M] [L]

## Top 25 for native-app parity
- **53**: every native SIP app handles two calls; it unlocks 46, 54, 55, 56.
- **46**: call waiting is the most visible gap versus a real phone.
- **54**: attended transfer is the standard softphone feature after blind transfer.
- **55**: local three-way merge without PBX help, as Groundwire and Bria do.
- **1**: a real contacts list is the centre of every phone app.
- **2**: vCard import makes the address book useful in minutes.
- **5**: CardDAV keeps contacts in sync with what homelab users already run.
- **21**: T9 name search on the dialer is how people actually dial.
- **75**: global search is expected once contacts and history exist.
- **19**: blocking is a core feature of the iOS and Google phone apps.
- **105**: calls surviving a network blip is where native apps feel solid.
- **106**: Wi-Fi to cellular handover matters for a phone carried around.
- **114**: headset hot-plug must just work.
- **62**: "You're muted" prevents the most common call mistake.
- **70**: a floating call window gives desktop parity with Teams/Zoiper.
- **71**: controls on the return bar remove a navigation step during calls.
- **124**: an icon badge is how phone users notice missed calls.
- **133**: push health shows when a device silently stopped being reachable.
- **139**: re-registering after tab freeze is essential for "it always rings".
- **164**: "Why didn't it ring?" answers the top support question in-app.
- **163**: human error copy replaces SIP codes users cannot interpret.
- **52**: scheduled quiet hours match iOS Focus and Android DND schedules.
- **97**: BLF for favorites is the signature desk-phone and Bria feature (PBX-dependent).
- **142**: per-line colours make multi-account use understandable at a glance.
- **157**: QR provisioning gives the fast device setup that Acrobits and Linphone offer.
