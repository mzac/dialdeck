// The SIP.js phone. Lives outside React so page changes never drop a call.
//
// Browser ── SIP over WSS (/ws-sip, checked by the app) ──▶ Asterisk ──▶ your PBX
// The browser only ever gets short-lived credentials for its own leg.

import {
  Invitation,
  Inviter,
  Registerer,
  RegistererState,
  type Session,
  type SessionDescriptionHandlerFactory,
  SessionState,
  UserAgent,
  Web,
} from "sip.js";
import { create } from "zustand";
import { referSession, transferSession } from "../components/TransferSheet";
import { type ConferenceHandle, startConference } from "./conference";
import { api, ApiError, type WebRtcSession } from "../api";
import { getDevice, micConstraints, onDeviceChange, sinkTo } from "../lib/audioDevices";
import { displayName } from "../lib/contacts";
import { ldapLookup } from "../lib/ldapApi";
import {
  cameraConstraints,
  cameraMessage,
  canVideo,
  getCamera,
  isIOS,
  isSafari,
  listCameras,
  MAX_VIDEO_BITRATE,
  onCameraChange,
  preferH264,
  sdpHasVideo,
  setCamera,
  slimVideoSdp,
} from "../lib/videoDevices";
import { emitAuthLost } from "../lib/events";
import { closeCallNotifications, showCallNotification } from "../lib/push";
import { toast } from "../lib/toast";
import { humanSipError } from "../lib/sipErrors";
import { t } from "../lib/i18n";
import { clearMediaSession, holdWake, releaseWake, setMediaSession } from "../lib/wake";
import { uget, uset, userKey } from "../lib/storage";
import { callerMatches } from "../lib/phoneFormat";
import { useApp } from "../store";
import { PAUSE_MS, type PostDialToken, splitDialInput, stripPostDial, tokenizePostDial, modifyOpusFmtp } from "./dtmf";
import { newWatch, stepWatch, type WatchSample, type WatchState } from "./videoWatch";

import {
  allowedHeaders,
  dialInterceptors,
  dtmfHooks,
  events,
  firstVerdict,
  incomingInterceptors,
  inviteHeaders,
  mediaPrefs,
  outgoingHeaders,
  type DialInterceptor,
  type DialOpts,
  type DtmfHook,
  type IncomingInterceptor,
  type MediaPrefs,
  type OutgoingHeaders,
} from "./hooks";
import { wsUrl as wsUrlOf } from "../lib/base";
import { sleep, wantsCredRetry, WeakNetMonitor, watchLifecycle, watchNetwork, withTimeout } from "./resilience";
import { startCallWaitingTone, startRingback, startRingtone, stopTones, unlockAudio, connectTone, disconnectTone, holdTone } from "./tones";
import { bindAudio } from "../lib/audioPrefs";

export type RegState = "off" | "connecting" | "registered" | "failed";
export type CallState = "dialing" | "ringing" | "incoming" | "active" | "ended";

export type Call = {
  id: string; // stable for the life of the call
  direction: "in" | "out";
  remote: string;
  remoteName: string;
  state: CallState;
  startedAt: number | null; // when answered
  muted: boolean;
  held: boolean;
  remoteHeld?: boolean; // the other side put us on hold (their re-INVITE is sendonly/inactive)
  endHint?: string; // what to try next, shown under a failed call
  endReason?: string; // set when the call failed; the call screen stays up until dismissed
  profileId: number; // the account (line) this call is on
  line: string; // its label, e.g. "Office"
  silenced?: boolean; // ringing stopped on this device only (other devices keep ringing)
  // ---- video (all absent/false on audio-only calls) ----
  videoOffered?: boolean; // the incoming INVITE carries a live video stream
  camera?: boolean; // our camera is sending
  cameraUsed?: boolean; // our camera has been on at some point in this call (label: "Camera on" vs "Start video")
  canSendVideo?: boolean; // a video stream is negotiated in our sending direction
  remoteVideo?: boolean; // a video stream is negotiated in our receiving direction
  // none: no remote video (audio layout) · waiting: negotiated, no frames yet · flowing · stalled: frames stopped (e.g. their camera is off)
  vstate?: "none" | "waiting" | "flowing" | "stalled";
  localStream?: MediaStream | null; // self-view
  remoteStream?: MediaStream | null;
  // ---- resilience ----
  reconnecting?: boolean; // the network dropped: we are re-registering and restarting ICE
  weak?: boolean; // loss/jitter/RTT over threshold in the last seconds
  dropped?: boolean; // gave up reconnecting: the call screen offers "Call back"
  // ---- extension points / dialing actions ----
  dtmfSent?: string; // tones sent so far on this call (shown by the keypad)
  postDialWait?: string; // ";" reached: these tones wait for the user's confirmation ("Send 1234#")
  badge?: string; // set by an incoming interceptor, e.g. "Intercom"
  ringPattern?: string; // set by an incoming interceptor, for the ringtone code
};

/** For demo mode: while set, the public call actions delegate to it. */
export type Simulator = Partial<{
  dial: (number: string, profileId?: number, opts?: DialOpts) => unknown;
  answer: (id?: string, opts?: { video?: boolean; muted?: boolean }) => unknown;
  decline: (id: string, code?: 486 | 603 | 480) => unknown;
  hangup: (id?: string) => unknown;
  sendDtmf: (digits: string, opts?: { durationMs?: number; gapMs?: number; id?: string }) => unknown;
  toggleHold: (id?: string) => boolean;
  ensureHeld: (id?: string) => boolean;
  swap: () => unknown;
  endAndAnswer: (id: string) => unknown;
}>;

export type Recent = {
  direction: "in" | "out";
  remote: string;
  remoteName: string;
  at: number;
  seconds: number;
  answered: boolean;
  profileId: number;
  answeredElsewhere?: boolean; // another device on the same account picked up: not a missed call
  declined?: boolean; // we pressed Decline: not a missed call
  note?: string; // e.g. "Do not disturb", "Busy on another call"
};

export type LogEntry = { t: number; msg: string };

export type LegState = { reg: RegState; regError: string };

type PhoneState = {
  profileId: number | null; // the active (outgoing) profile
  reg: RegState; // registration of the active profile
  regError: string;
  regByProfile: Record<number, LegState>; // every enabled profile registers at once so all of them ring
  calls: Call[]; // live calls (max 2), plus a just-ended one the screen still shows
  call: Call | null; // the focused call: what the call screen shows (derived from `calls`)
  recents: Recent[];
  log: LogEntry[]; // recent phone events, shown in the diagnostics screen
  dnd: boolean; // do not disturb: reject incoming calls
  notice: string; // transient banner, e.g. a call missed while on another call
  videoByProfile: Record<number, boolean>; // profile has "Video calls" enabled (from /webrtc)
  conference: [string, string] | null; // two calls mixed locally in the browser (3-way merge)
  consult: { heldId: string; consultId: string } | null; // attended transfer: the held call and the consult call
};

// Call history is per user (see lib/storage.ts): a shared browser must not show the previous person's calls.
const recentsKey = () => {
  const id = useApp.getState().user?.id;
  return id ? userKey("recents", id) : null;
};
const loadRecents = (): Recent[] => {
  try {
    const key = recentsKey();
    const v = key ? JSON.parse(localStorage.getItem(key) || "[]") : [];
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
};
const loadDnd = () => uget("dnd") === "1"; // per-user setting: survives sign-out (lib/storage.ts)

export const usePhone = create<PhoneState>(() => ({
  profileId: null,
  reg: "off",
  regError: "",
  regByProfile: {},
  calls: [],
  call: null,
  recents: loadRecents(),
  log: [],
  dnd: loadDnd(),
  notice: "",
  videoByProfile: {},
  conference: null,
  consult: null,
}));

// Follow the signed-in user: load their history, or drop it from memory when nobody is signed in.
useApp.subscribe((s, prev) => {
  if (s.user?.id === prev.user?.id) return;
  usePhone.setState({ recents: loadRecents(), dnd: loadDnd() });
});

export function logEvent(msg: string) {
  usePhone.setState((s) => ({ log: [...s.log.slice(-199), { t: Date.now(), msg }] }));
}

let focusId: string | null = null; // which call the call screen shows
let callSeq = 0;

/** The single writer of `calls`/`call`; logs state changes. `call` is always the focused entry of `calls`. */
const setCalls = (calls: Call[]) => {
  const prev = usePhone.getState().calls;
  for (const c of calls) {
    const p = prev.find((x) => x.id === c.id);
    if (!p || p.state !== c.state) logEvent(`call ${c.direction} ${c.remote}: ${c.state}${c.endReason ? ` (${c.endReason})` : ""}`);
  }
  usePhone.setState({ calls, call: calls.find((c) => c.id === focusId) ?? null });
  for (const c of calls) {
    const p = prev.find((x) => x.id === c.id);
    if (!p) continue;
    if (p.state !== "active" && c.state === "active") events.emit("answered", c);
    if (!!p.held !== !!c.held) events.emit("held", c, !!c.held);
    if (!!p.muted !== !!c.muted) events.emit("muted", c, !!c.muted);
  }
};
/** Demo mode (phone/demo.ts): publish simulated calls and choose which one the call screen shows. No SIP session is involved. */
export function setSimulatedCalls(calls: Call[], focus: string | null) {
  focusId = focus;
  setCalls(calls);
}
const getCall = (id: string) => usePhone.getState().calls.find((c) => c.id === id);
const patchCallId = (id: string, c: Partial<Call>) => {
  if (getCall(id)) setCalls(usePhone.getState().calls.map((x) => (x.id === id ? { ...x, ...c } : x)));
};
/** Patch the focused call. */
const patchCall = (c: Partial<Call>) => {
  if (focusId) patchCallId(focusId, c);
};
const removeCall = (id: string) => setCalls(usePhone.getState().calls.filter((c) => c.id !== id));

const lineLabel = (pid: number) => useApp.getState().profiles.find((p) => p.id === pid)?.label ?? "";

/** Strip formatting from a typed or pasted number: "tel:(555) 123-4567" → "5551234567". */
export function cleanNumber(input: string): string {
  const s = input.trim().replace(/^(sip|tel):/i, "").split("@")[0];
  return s.replace(/[\s().\- ]/g, "").replace(/[^0-9a-zA-Z+*#]/g, "");
}

const noVideoNotice = () => t("call.msg.noVideoRemote");
const isRecv = (d: RTCRtpTransceiverDirection | null | undefined) => d === "sendrecv" || d === "recvonly";
const isSend = (d: RTCRtpTransceiverDirection | null | undefined) => d === "sendrecv" || d === "sendonly";

const micMessage = (e: unknown) => {
  const msg = (e as Error).message || "";
  return /permission|NotAllowed/i.test(msg) ? t("call.msg.micBlocked") : msg;
};

/** The default SIP.js media handler, with video SDPs trimmed to fit Asterisk's 4000-byte WebSocket message limit. */
// Set while an auto-answer-muted accept() is in flight: the mic track is created disabled, so no audio can leave
// between the 200 OK and the moment the engine would otherwise mute it.
let muteNextMic = false;
const mutedMediaStreamFactory = async (c: MediaStreamConstraints, sdh: Web.SessionDescriptionHandler) => {
  const st = await Web.defaultMediaStreamFactory()(c, sdh);
  if (muteNextMic) st.getAudioTracks().forEach((t) => (t.enabled = false));
  return st;
};
const slimFactory: SessionDescriptionHandlerFactory = (session, options) => {
  const sdh = Web.defaultSessionDescriptionHandlerFactory(mutedMediaStreamFactory)(session, options);
  const getDescription = sdh.getDescription.bind(sdh);
  sdh.getDescription = async (o, m) => {
    const d = await getDescription(o, m);
    const body = slimVideoSdp(d.body);
    const out = mediaPrefs.opus ? modifyOpusFmtp(body, mediaPrefs.opus) : body;
    (sdh as { sentSdp?: string }).sentSdp = out; // what we really sent, for localSdp()
    return { ...d, body: out };
  };
  return sdh;
};

/** One live call: its session, the leg (UA) it is bound to, and its own audio element. */
type Entry = {
  id: string;
  session: Session;
  profileId: number;
  audio: HTMLAudioElement;
  elsewhere: boolean; // the CANCEL said another device answered
  localEnd: boolean; // we hung up / declined ourselves
  retryAudio: { number: string; profileId: number; postDial?: string } | null; // video INVITE refused: redial audio-only
  retryCreds?: { number: string; profileId: number; postDial?: string; video: boolean; headers?: string[]; code: number; reason: string }; // INVITE challenged and refused: refresh the web credential, dial again
  postDial?: PostDialToken[]; // tones still to send after connect (#25)
  postDialRun?: number; // bumps to cancel a running post-dial sequence
  lastStats?: unknown;
  holdOp?: Promise<boolean>; // a hold/resume re-INVITE in flight
};

/** One browser registration per enabled profile. */
type Leg = {
  profileId: number;
  ua: UserAgent | null;
  registerer: Registerer | null;
  creds: WebRtcSession | null;
  timer: number | null;
  delay: number;
  lastRefresh: number; // when the web credential was last fetched (rate limit for refreshPassword)
  refreshing?: Promise<boolean>;
  rejecting?: boolean; // a REGISTER was refused and is being handled (no blind re-register meanwhile)
  reregTimer?: number;
  reregTries?: number;
  authRetries?: number; // consecutive refused REGISTERs whose credential did not change
  stopped: boolean;
  forcing?: boolean; // we are tearing the socket down on purpose: not a failure
};

// SIP INFO body that asks the far end for a keyframe; chan_pjsip turns application/media_control+xml into a video update.
const FIR_XML =
  '<?xml version="1.0" encoding="utf-8" ?><media_control><vc_primitive><to_encoder><picture_fast_update/></to_encoder></vc_primitive></media_control>';
/** The ICE-restart step of the video stall recovery is OFF by default: a far end that cleanly stops its camera looks
 * exactly like a dead stream, and an ICE restart risks an audio gap on an ordinary call. Keyframe requests always run.
 * Experiments: localStorage["dialdeck.videoRestart"]="1" (this device only, not synced) or flip the constant. */
const VIDEO_RESTART_DEFAULT = false;
const videoRestartEnabled = () => {
  try {
    return VIDEO_RESTART_DEFAULT || localStorage.getItem("dialdeck.videoRestart") === "1";
  } catch {
    return VIDEO_RESTART_DEFAULT;
  }
};
const REFRESH_MIN_MS = 5000; // at most one web-credential fetch per line per 5 s

class PhoneEngine {
  private legs = new Map<number, Leg>();
  private gens = new Map<number, number>(); // per-profile connect() generation
  private activeId: number | null = null;
  /** Every live call (max 2), keyed by call id. Each is bound to the UA of its own leg: never act on "the current leg". */
  private entries = new Map<string, Entry>();
  private noticeTimer: number | null = null;
  private watchedPcs = new WeakSet<RTCPeerConnection>();
  private seenVideo = new Set<MediaStreamTrack>();
  private ownTracks = new Map<string, Set<MediaStreamTrack>>(); // cameras we opened ourselves (SIP.js won't stop these)
  private videoTimer: number | null = null;
  private wantedVideo = false; // we offered/answered with video and expect it to be negotiated
  private videoSince = 0; // when remote video was first negotiated on this call
  private everFlowed = false;
  private lastFrames = 0;
  private lastFrameAt = 0;
  private videoWatches = new Map<string, WatchState>(); // per call: stall detector + recovery attempt counts (#83)
  private remoteStreamCache: MediaStream | null = null;
  /** Set by a notification's Answer action: answer the next call on this account that arrives before `until`. */
  autoAnswer: { profileId: number; until: number; caller?: string } | null = null;

  // ---- extension points (see hooks.ts) ----
  /** Typed event bus: incoming, answered, ended, held, muted, dtmf. Returns an unsubscribe function. */
  readonly events = events;
  private sim: Simulator | null = null;
  private remoteProcessor: ((s: MediaStream) => MediaStream | null) | null = null;
  /** Ask about every incoming INVITE before it rings. First non-void verdict wins (lower priority first). */
  addIncomingInterceptor(fn: IncomingInterceptor, priority = 0) {
    return incomingInterceptors.add(fn, priority);
  }
  /** Extra `X-DialDeck-*` headers for outgoing INVITEs (anything else is dropped). */
  addOutgoingHeaders(fn: OutgoingHeaders, priority = 0) {
    return outgoingHeaders.add(fn, priority);
  }
  /** Run before an outgoing call is placed: may cancel it or change the number. */
  addDialInterceptor(fn: DialInterceptor, priority = 0) {
    return dialInterceptors.add(fn, priority);
  }
  /** Run for every DTMF digit about to be sent; return false to swallow it. */
  addDtmfHook(fn: DtmfHook, priority = 0) {
    return dtmfHooks.add(fn, priority);
  }
  /** Audio constraints and Opus parameters used for the next calls. */
  setMediaPrefs(p: MediaPrefs) {
    mediaPrefs.audio = p.audio;
    mediaPrefs.opus = p.opus;
  }
  /** Transform each call's incoming audio stream before it is played (return null to keep the original). */
  setRemoteAudioProcessor(fn: ((s: MediaStream) => MediaStream | null) | null) {
    this.remoteProcessor = fn;
  }
  /** Demo mode: while set, dial/answer/decline/hangup/sendDtmf delegate to `sim`. */
  setSimulator(sim: Simulator | null) {
    this.sim = sim;
  }
  /** A header of the INVITE that set up this call. */
  sessionHeader(id: string, name: string): string | undefined {
    const req = (this.entries.get(id)?.session as unknown as { request?: { getHeader(n: string): string | undefined } } | undefined)?.request;
    return req?.getHeader(name) ?? undefined;
  }

  /** The focused call's live entry (undefined when none, or when the screen only shows an ended call). */
  private get focused(): Entry | undefined {
    return focusId ? this.entries.get(focusId) : undefined;
  }
  private get session(): Session | null {
    return this.focused?.session ?? null;
  }
  private get sessionLeg(): number | null {
    return this.focused?.profileId ?? null;
  }
  private legBusy(pid: number) {
    return [...this.entries.values()].some((e) => e.profileId === pid);
  }
  private entryOf(id?: string): Entry | undefined {
    return id ? this.entries.get(id) : this.focused;
  }
  private isUp(e: Entry) {
    return e.session.state === SessionState.Established;
  }

  constructor() {
    let mic = getDevice("mic");
    onDeviceChange(() => {
      this.entries.forEach((e) => void sinkTo(e.audio, getDevice("speaker")));
      // A new microphone choice (Settings or the Audio sheet) moves live calls too, not just the next call.
      const now = getDevice("mic");
      if (now !== mic) {
        mic = now;
        if (this.entries.size) void this.switchMic(now);
      }
    });
    onCameraChange(() => void this.cameraDeviceChanged());
    let debounce: number | null = null;
    const trigger = (reason: string) => {
      if (debounce !== null) clearTimeout(debounce);
      debounce = window.setTimeout(() => {
        debounce = null;
        this.recover(reason);
      }, 300);
    };
    watchNetwork((t) => {
      if (t === "offline") this.markReconnecting(); // show the overlay at once; recovery waits for the network
      trigger(t === "connection" ? "network changed" : t === "online" ? "back online" : "offline");
    });
    watchLifecycle((t) => {
      if (t === "visible") {
        this.legs.forEach((l) => {
          if (usePhone.getState().regByProfile[l.profileId]?.reg !== "registered") void this.reconnectNow(l);
        });
      } else trigger(t === "gap" ? "tab sleep" : "tab resumed");
    });
    window.setInterval(() => void this.netTick(), 2000);
  }

  // ---- network resilience (#105 #106 #139 #107) -------------------------------------------------

  private recovering = false;
  private recoverAgain = false;
  private weakMon = new Map<string, WeakNetMonitor>();
  private iceWatched = new WeakSet<RTCPeerConnection>();

  private liveEntries() {
    return [...this.entries.values()].filter((e) => this.isUp(e));
  }

  private markReconnecting() {
    for (const e of this.liveEntries()) patchCallId(e.id, { reconnecting: true });
  }

  /** Something may have broken the network path: restore registrations and any live calls. */
  recover(reason: string) {
    logEvent(`network: ${reason}`);
    if (this.liveEntries().length) {
      if (this.recovering) this.recoverAgain = true;
      else void this.recoverCalls(reason);
    } else {
      void this.reRegisterAll(reason);
    }
  }

  /** Close and reopen one leg's socket (a stale socket after a network change never reports its death). */
  private async reconnectLeg(leg: Leg, force: boolean) {
    if (!leg.ua || leg.stopped) return;
    leg.forcing = true;
    try {
      if (force && leg.ua.isConnected()) await withTimeout(leg.ua.transport.disconnect(), 2000).catch(() => {});
      if (!leg.ua.isConnected()) await withTimeout(leg.ua.reconnect(), 5000);
    } catch {
      /* the caller's retry handles it */
    } finally {
      leg.forcing = false;
    }
  }

  private async reRegisterAll(reason: string) {
    const sleepy = reason.startsWith("tab");
    if (!navigator.onLine) return; // the online event will bring us back
    for (const leg of [...this.legs.values()]) {
      if (leg.stopped || this.legBusy(leg.profileId)) continue;
      await this.reconnectLeg(leg, true);
      await this.register(leg, 5000);
      if (sleepy) logEvent(`re-registered after tab sleep${lineLabel(leg.profileId) ? ` [${lineLabel(leg.profileId)}]` : ""}`);
    }
  }

  /** Reconnect the socket(s), re-register, then an ICE-restart re-INVITE per live call. 3 tries over ~20 s, else "Call dropped". */
  private async recoverCalls(reason: string) {
    this.recovering = true;
    this.markReconnecting();
    try {
      // Wait for connectivity (up to a minute), then the 20 s clock starts.
      for (let i = 0; i < 120 && !navigator.onLine; i++) await sleep(500);
      const started = Date.now();
      for (let attempt = 1; attempt <= 3; attempt++) {
        const live = this.liveEntries();
        if (!live.length) break;
        const legIds = new Set(live.map((e) => e.profileId));
        for (const id of legIds) {
          const leg = this.legs.get(id);
          if (leg) {
            await this.reconnectLeg(leg, attempt > 1 || reason !== "ice disconnected");
            await this.register(leg, 5000);
          }
        }
        const results = await Promise.all(
          live.map(async (e) => {
            if (!this.isUp(e)) return true;
            const r = await this.sendHold(e, getCall(e.id)?.held ?? false, { iceRestart: true, timeout: 6000 });
            logEvent(`ICE restart (attempt ${attempt}): ${r}`);
            if (r === "ok") patchCallId(e.id, { reconnecting: false });
            return r === "ok";
          }),
        );
        if (results.every(Boolean)) {
          logEvent("call recovered after network change");
          return;
        }
        if (Date.now() - started > 18000 || attempt === 3) break;
        await sleep(attempt * 1500);
      }
      for (const e of this.liveEntries()) if (getCall(e.id)?.reconnecting) this.dropCall(e);
    } finally {
      this.recovering = false;
      for (const e of this.liveEntries()) if (getCall(e.id)?.reconnecting) patchCallId(e.id, { reconnecting: false });
      if (this.recoverAgain) {
        this.recoverAgain = false;
        this.recover("network changed again");
      }
    }
  }

  /** Reconnecting failed: end the call locally and offer "Call back". */
  private dropCall(e: Entry) {
    logEvent("call dropped: network did not recover");
    patchCallId(e.id, { reconnecting: false, dropped: true, endReason: t("call.dropped.reason"), endHint: t("call.dropped.hint") });
    e.localEnd = true;
    void e.session.bye().catch(() => {});
    window.setTimeout(() => {
      if (e.session.state !== SessionState.Terminated) void e.session.dispose().catch(() => {});
    }, 2500);
  }

  /** ICE going bad on its own (no network event): restart it. */
  private watchIce(e: Entry) {
    const pc = this.pcOf(e);
    if (!pc || this.iceWatched.has(pc)) return;
    this.iceWatched.add(pc);
    let t: number | null = null;
    pc.addEventListener("iceconnectionstatechange", () => {
      if (t !== null) clearTimeout(t);
      t = null;
      const s = pc.iceConnectionState;
      if (s === "failed") this.recover("ice failed");
      else if (s === "disconnected") {
        t = window.setTimeout(() => pc.iceConnectionState === "disconnected" && this.recover("ice disconnected"), 2000);
      }
    });
  }

  /** Every 2 s: the weak-connection banner from the last 6 s of media stats. */
  private async netTick() {
    for (const [id, m] of [...this.weakMon]) if (!this.entries.has(id)) this.weakMon.delete(id), m.reset();
    for (const e of this.liveEntries()) {
      const c = getCall(e.id);
      if (!c || c.reconnecting || c.held) continue;
      const s = await this.stats(e.id).catch(() => null);
      if (!s) continue;
      e.lastStats = s;
      let m = this.weakMon.get(e.id);
      if (!m) this.weakMon.set(e.id, (m = new WeakNetMonitor()));
      const weak = m.push({ t: Date.now(), packetsReceived: s.packetsReceived, packetsLost: s.packetsLost, jitterMs: s.jitterMs, rttMs: s.rttMs });
      if (!!c.weak !== weak) patchCallId(e.id, { weak });
    }
  }

  // ---- registration ----------------------------------------------------------------------

  private setLeg(pid: number, reg: RegState, regError = "") {
    const s = usePhone.getState();
    const prev = s.regByProfile[pid]?.reg ?? "off";
    if (prev !== reg) logEvent(`registration${lineLabel(pid) ? ` [${lineLabel(pid)}]` : ""}: ${prev} → ${reg}${regError ? ` (${regError})` : ""}`);
    const patch: Partial<PhoneState> = { regByProfile: { ...s.regByProfile, [pid]: { reg, regError } } };
    if (pid === this.activeId) Object.assign(patch, { reg, regError, profileId: pid });
    usePhone.setState(patch);
  }

  private mirrorActive() {
    const s = usePhone.getState();
    const a = this.activeId !== null ? s.regByProfile[this.activeId] : undefined;
    usePhone.setState({ profileId: this.activeId, reg: a?.reg ?? "off", regError: a?.regError ?? "" });
  }

  /** Make the set of registrations match the enabled profiles; `activeId` is the outgoing line. */
  sync(enabledIds: number[], activeId: number | null) {
    this.activeId = activeId;
    this.mirrorActive();
    for (const id of enabledIds) if (!this.legs.has(id)) void this.connect(id);
    for (const id of [...this.legs.keys()]) {
      if (!enabledIds.includes(id) && !this.legBusy(id)) void this.cancelLeg(id);
    }
  }

  /** (Re-)register one profile. `force` re-fetches credentials (after a 401, a server restart, or a profile save). */
  async connect(profileId: number, force = false) {
    const existing = this.legs.get(profileId);
    if (existing && !force && usePhone.getState().regByProfile[profileId]?.reg !== "failed") return;
    if (this.legBusy(profileId)) return; // never tear down a live call
    // Generation counter: concurrent connect() calls for one profile must not each create a UserAgent.
    // Only the newest call may proceed after an await; older ones bail out (and their leg is stopped).
    const gen = (this.gens.get(profileId) ?? 0) + 1;
    this.gens.set(profileId, gen);
    await this.stopLeg(profileId);
    if (this.gens.get(profileId) !== gen) return; // superseded while stopping the old leg
    const leg: Leg = { profileId, ua: null, registerer: null, creds: null, timer: null, delay: 1000, lastRefresh: Date.now(), stopped: false };
    this.legs.set(profileId, leg);
    this.setLeg(profileId, "connecting");
    try {
      leg.creds = await api.get<WebRtcSession>(`/api/profiles/${profileId}/webrtc`);
    } catch (e) {
      if (!leg.stopped) this.setLeg(profileId, "failed", t("call.reg.startFailed", { error: (e as Error).message }));
      return;
    }
    if (leg.stopped || this.gens.get(profileId) !== gen) return;
    const c = leg.creds;
    usePhone.setState((st) => ({ videoByProfile: { ...st.videoByProfile, [profileId]: !!c.video } }));
    const wsUrl = wsUrlOf("ws-sip");
    const ua = new UserAgent({
      uri: UserAgent.makeURI(`sip:${c.username}@${c.domain}`),
      authorizationUsername: c.username,
      authorizationPassword: c.password,
      displayName: c.display_name,
      transportOptions: { server: wsUrl, keepAliveInterval: 25 },
      sessionDescriptionHandlerFactory: slimFactory,
      sessionDescriptionHandlerFactoryOptions: {
        iceGatheringTimeout: 1000,
        peerConnectionConfiguration: { iceServers: c.ice_servers },
      },
      logLevel: "warn",
      delegate: {
        onInvite: (inv) => this.onInvite(inv, leg),
        onDisconnect: (err) => {
          if (leg.stopped || leg.forcing) return;
          this.setLeg(profileId, "connecting", err ? t("call.reg.lost") : "");
          if (this.legBusy(profileId)) this.recover("socket closed during a call");
          void this.retryOrLogout(leg, !!err);
        },
        onConnect: () => {
          leg.delay = 1000;
        },
      },
    });
    leg.ua = ua;
    leg.registerer = new Registerer(ua, { expires: 300 });
    leg.registerer.stateChange.addListener((s) => {
      if (leg.stopped) return;
      if (s === RegistererState.Registered) {
        leg.reregTries = 0;
        leg.authRetries = 0;
        this.setLeg(profileId, "registered");
      } else if (s === RegistererState.Unregistered) {
        if (usePhone.getState().regByProfile[profileId]?.reg === "registered") this.setLeg(profileId, "connecting");
        // SIP.js refreshes the registration on its own, without our request delegate: if the refresh is refused or
        // lost, nothing else would try again until the tab changes visibility.
        this.scheduleRereg(leg);
      }
    });
    try {
      await ua.start();
      if (leg.stopped || this.gens.get(profileId) !== gen) {
        await ua.stop().catch(() => {});
        return;
      }
      await this.register(leg);
    } catch (e) {
      if (leg.stopped) return;
      this.setLeg(profileId, "failed", t("call.reg.unreachable", { error: (e as Error).message }));
      void this.retryOrLogout(leg, true);
    }
  }

  /** Send a REGISTER. With `waitMs`, resolves once the server answered (or after the timeout). */
  private async register(leg: Leg, waitMs = 0) {
    let answered: () => void = () => {};
    const done = waitMs ? new Promise<void>((r) => ((answered = r), void setTimeout(r, waitMs))) : Promise.resolve();
    await leg.registerer?.register({
      requestDelegate: {
        onAccept: () => answered(),
        onReject: (res) => {
          answered();
          const code = res.message.statusCode;
          if (code === 401 || code === 403) {
            // The web credential was rotated (line saved, password changed, sessions revoked...): fetch the new one.
            logEvent(`registration ${code}: refreshing credentials`);
            leg.rejecting = true;
            void this.refreshPassword(leg)
              .then((changed) => {
                if (leg.stopped) return;
                if (changed) {
                  void this.register(leg);
                  return;
                }
                // Asterisk applies a rotated credential a moment after the server hands it out: a REGISTER sent right
                // away can still be refused with the right password. Try a few more times before giving up.
                const n = (leg.authRetries = (leg.authRetries ?? 0) + 1);
                if (n <= 4) {
                  logEvent(`registration refused again, retry ${n}`);
                  window.setTimeout(() => !leg.stopped && void this.register(leg), 1500 * n);
                } else this.setLeg(leg.profileId, "failed", t("call.reg.refused"));
              })
              .finally(() => (leg.rejecting = false));
            return;
          }
          this.setLeg(leg.profileId, "failed", t("call.reg.failed", { code: code ?? 0, reason: res.message.reasonPhrase ?? "" }));
        },
      },
    }).catch(() => answered());
    await done;
  }

  /** Registration lost without a refusal we handle (a refresh failed): try again after 1-3 s, at most 5 times in a row. */
  private scheduleRereg(leg: Leg) {
    if (leg.stopped || leg.forcing || leg.rejecting || leg.reregTimer !== undefined || (leg.reregTries ?? 0) >= 5) return;
    leg.reregTimer = window.setTimeout(
      () => {
        leg.reregTimer = undefined;
        const failed = usePhone.getState().regByProfile[leg.profileId]?.reg === "failed";
        if (leg.stopped || leg.forcing || leg.rejecting || failed || !leg.ua?.isConnected()) return;
        if (leg.registerer?.state !== RegistererState.Unregistered) return;
        leg.reregTries = (leg.reregTries ?? 0) + 1;
        void this.register(leg);
      },
      1000 + Math.random() * 2000,
    );
  }

  /** Fetch this line's current web credential and swap it into the live UserAgent (SIP.js reads it on every challenge, so
   * no teardown is needed, even mid-call). Resolves true when it differs from the one we had. At most one fetch per 5 s per
   * line: a second call inside the window waits for it. */
  private refreshPassword(leg: Leg): Promise<boolean> {
    if (leg.refreshing) return leg.refreshing;
    const run = async () => {
      const wait = leg.lastRefresh + REFRESH_MIN_MS - Date.now();
      if (wait > 0) await sleep(wait);
      if (leg.stopped || !leg.ua) return false;
      leg.lastRefresh = Date.now();
      try {
        const c = await api.get<WebRtcSession>(`/api/profiles/${leg.profileId}/webrtc`);
        const changed = c.password !== leg.creds?.password;
        leg.creds = c;
        leg.ua.configuration.authorizationPassword = c.password;
        usePhone.setState((st) => ({ videoByProfile: { ...st.videoByProfile, [leg.profileId]: !!c.video } }));
        return changed;
      } catch {
        return false;
      }
    };
    const p = run().finally(() => {
      if (leg.refreshing === p) leg.refreshing = undefined;
    });
    leg.refreshing = p;
    return p;
  }

  /** The server rotated this line's web credential (it was saved, or the account's password/sessions changed): pick it up
   * and re-register with it. Never tears the registration down. */
  async refreshLine(profileId: number) {
    const leg = this.legs.get(profileId);
    if (!leg) {
      void this.connect(profileId);
      return;
    }
    const changed = await this.refreshPassword(leg);
    if (changed || usePhone.getState().regByProfile[profileId]?.reg !== "registered") await this.register(leg, 5000);
  }

  /** The account's own credentials/sessions changed: refresh every line on this device. */
  async refreshAllLines() {
    await Promise.all([...this.legs.keys()].map((id) => this.refreshLine(id)));
  }

  /** The phone socket dropped. If our login session expired (the server closes with 4401), go to the Login page. */
  private async retryOrLogout(leg: Leg, check: boolean) {
    if (check) {
      try {
        await api.get("/api/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          logEvent("session expired (socket closed with 4401)");
          emitAuthLost();
          return;
        }
      }
    }
    this.scheduleReconnect(leg);
  }

  private scheduleReconnect(leg: Leg) {
    if (leg.timer !== null || leg.stopped) return;
    leg.timer = window.setTimeout(() => {
      leg.timer = null;
      void this.reconnectNow(leg);
    }, leg.delay);
    leg.delay = Math.min(leg.delay * 2, 30000);
  }

  private async reconnectNow(leg: Leg) {
    if (!leg.ua || leg.stopped || leg.forcing) return;
    logEvent("reconnecting websocket");
    try {
      if (!leg.ua.isConnected()) await leg.ua.reconnect();
      await this.register(leg);
    } catch {
      void this.retryOrLogout(leg, true);
    }
  }

  /** Stop a leg and invalidate any connect() still in flight for it. */
  private async cancelLeg(pid: number) {
    this.gens.set(pid, (this.gens.get(pid) ?? 0) + 1);
    await this.stopLeg(pid);
  }

  private async stopLeg(pid: number) {
    const leg = this.legs.get(pid);
    if (!leg) return;
    leg.stopped = true;
    if (leg.timer !== null) clearTimeout(leg.timer);
    leg.timer = null;
    this.legs.delete(pid);
    try {
      await leg.registerer?.unregister();
    } catch {
      /* already gone */
    }
    try {
      await leg.ua?.stop();
    } catch {
      /* ignore */
    }
    const by = { ...usePhone.getState().regByProfile };
    delete by[pid];
    const vp = { ...usePhone.getState().videoByProfile };
    delete vp[pid];
    usePhone.setState({ regByProfile: by, videoByProfile: vp });
    this.mirrorActive();
  }

  /** Drop every registration (sign-out). */
  async disconnect() {
    [...this.entries.keys()].forEach((id) => this.hangup(id));
    await Promise.all([...new Set([...this.legs.keys(), ...this.gens.keys()])].map((id) => this.cancelLeg(id)));
    usePhone.setState({ regByProfile: {} });
    this.mirrorActive();
  }

  // ---- calls -------------------------------------------------------------------------------

  private get activeLeg() {
    return this.activeId !== null ? this.legs.get(this.activeId) : undefined;
  }

  get wsUrl() {
    const c = this.activeLeg?.creds;
    return c ? wsUrlOf("ws-sip") : "";
  }

  get iceServers() {
    return this.activeLeg?.creds?.ice_servers ?? [];
  }

  get uaConnected() {
    return this.activeLeg?.ua?.isConnected() ?? false;
  }

  /** Blind transfer of the current call (SIP REFER). Asterisk routes it via this line's own trunk only. */
  async transfer(target: string) {
    const leg = this.sessionLeg !== null ? this.legs.get(this.sessionLeg) : this.activeLeg;
    const n = cleanNumber(target);
    if (!this.session || !leg?.creds || !n) return;
    logEvent(`transfer to ${n}`);
    await transferSession(this.session, n, leg.creds.domain);
  }

  // ---- attended transfer ---------------------------------------------------------------------

  /** Attended transfer, step 1: hold the current call and dial `target` on the same line (call B). */
  async consult(target: string) {
    const a = this.focused;
    const n = cleanNumber(target);
    if (!a || !this.isUp(a) || !n) throw new Error(t("call.err.noTransferCall"));
    if (this.conf) await this.split();
    if (!this.canAddCall()) throw new Error(t("call.err.cantAddCall"));
    await this.dial(n, a.profileId);
    const b = this.focused;
    if (!b || b.id === a.id) throw new Error(t("call.err.consultFailed"));
    usePhone.setState({ consult: { heldId: a.id, consultId: b.id } });
    logEvent(`consult call to ${n}`);
  }

  /** Why the two live calls cannot be transferred into each other (null: they can). */
  transferBlocker(): string | null {
    const ups = [...this.entries.values()].filter((e) => this.isUp(e));
    if (ups.length !== 2) return t("call.err.needTwoConnected");
    if (ups[0]!.profileId !== ups[1]!.profileId) return t("call.err.sameLine");
    return null;
  }

  /** Attended transfer, step 2: connect the two remote parties to each other (REFER with Replaces) and drop out. */
  async transferCalls(fromId: string, toId: string) {
    const a = this.entries.get(fromId);
    const b = this.entries.get(toId);
    const why = this.transferBlocker();
    if (!a || !b || why) throw new Error(why ?? t("call.err.callsNotUp"));
    if (this.conf) await this.split();
    logEvent("attended transfer");
    a.localEnd = b.localEnd = true;
    try {
      await referSession(a.session, b.session, [b.session]);
    } catch (e) {
      a.localEnd = b.localEnd = false;
      throw e; // both calls stay up
    }
    usePhone.setState({ consult: null });
  }

  /** Consult is over without a transfer: hang up the consult call and resume the held one. */
  async cancelConsult() {
    const c = usePhone.getState().consult;
    if (!c) return;
    usePhone.setState({ consult: null });
    this.hangup(c.consultId);
    const a = this.entries.get(c.heldId);
    if (!a) return;
    for (let i = 0; i < 30 && this.entries.has(c.consultId); i++) await new Promise((r) => setTimeout(r, 100));
    this.focus(a.id);
    await this.setHold(a, false); // explicit resume, never a toggle
  }

  // ---- local 3-way merge ---------------------------------------------------------------------

  private conf: { handle: ConferenceHandle; ids: [string, string] } | null = null;

  /** Two connected calls can be merged (any line: the mix happens in the browser). */
  canMerge() {
    return !this.conf && [...this.entries.values()].filter((e) => this.isUp(e)).length === 2 && !usePhone.getState().consult;
  }

  /** Mix both calls: each party hears the other party and us. Both calls are resumed. */
  async merge() {
    if (!this.canMerge()) return;
    const [a, b] = [...this.entries.values()].filter((e) => this.isUp(e)) as [Entry, Entry];
    for (const e of [a, b]) {
      if (getCall(e.id)?.camera) {
        this.stopCamerasOf(e); // video is off while merged
        patchCallId(e.id, { camera: false });
      }
      if (getCall(e.id)?.held && !(await this.setHold(e, false))) throw new Error(t("call.err.resumeBoth"));
    }
    const leg = (e: Entry) => {
      const pc = this.pcOf(e)!;
      const remote = pc.getReceivers().find((r) => r.track.kind === "audio")?.track;
      const mic = pc.getSenders().find((s) => s.track?.kind === "audio")?.track ?? null;
      if (!remote) throw new Error(t("call.err.noMix"));
      return { pc, remote, mic };
    };
    const muted = getCall(focusId ?? a.id)?.muted ?? false;
    const handle = await startConference(leg(a), leg(b), muted);
    this.conf = { handle, ids: [a.id, b.id] };
    usePhone.setState({ conference: [a.id, b.id] });
    patchCallId(a.id, { muted });
    patchCallId(b.id, { muted });
    logEvent("calls merged");
  }

  /** Leave the merge: the original microphone goes back on each call. Stays on the same call(s), un-merged. */
  private async unmerge() {
    const c = this.conf;
    if (!c) return;
    this.conf = null;
    usePhone.setState({ conference: null });
    await c.handle.stop();
    for (const id of c.ids) {
      const e = this.entries.get(id);
      if (e) this.applyHoldMedia(e, getCall(id)?.held ?? false);
    }
    logEvent("calls un-merged");
  }

  /** Split the conference: the other call goes on hold again, the focused one stays live. */
  async split() {
    const c = this.conf;
    if (!c) return;
    await this.unmerge();
    const keep = focusId && c.ids.includes(focusId) ? focusId : c.ids[0];
    const other = c.ids.find((i) => i !== keep);
    const e = other ? this.entries.get(other) : undefined;
    if (e && this.isUp(e)) await this.setHold(e, true);
  }

  /** Re-read what this line may do (e.g. after "Video calls" was switched) without re-registering. */
  async refreshCapabilities(profileId: number) {
    const leg = this.legs.get(profileId);
    if (!leg) return;
    try {
      const c = await api.get<WebRtcSession>(`/api/profiles/${profileId}/webrtc`);
      if (leg.creds) leg.creds.video = !!c.video;
      usePhone.setState((st) => ({ videoByProfile: { ...st.videoByProfile, [profileId]: !!c.video } }));
    } catch {
      /* keep what we had */
    }
  }

  /** Can this line place video calls? (profile opted in, and this browser has getUserMedia) */
  videoAvailable(profileId?: number | null) {
    const id = profileId ?? this.activeId;
    return canVideo() && id !== null && !!usePhone.getState().videoByProfile[id];
  }

  /** Open the camera briefly to find out whether it works (permission, device present); never leaves it running. */
  private async probeCamera(): Promise<string> {
    try {
      const st = await navigator.mediaDevices.getUserMedia({ video: cameraConstraints() });
      st.getTracks().forEach((t) => t.stop());
      return "";
    } catch (e) {
      return cameraMessage(e);
    }
  }

  /** `offer`: we write the offer (dial, mid-call upgrade). An answer keeps the offer's codec order: on a call from the PBX
   * that order is what the far end picked, and Asterisk relays video untouched, so both legs must use the same codec. */
  private mediaOptions(video: boolean, offer = true) {
    const base = micConstraints();
    if (mediaPrefs.audio) base.audio = { ...(typeof base.audio === "object" ? base.audio : {}), ...mediaPrefs.audio };
    return {
      constraints: { ...base, video: video ? cameraConstraints() : false },
      ...(video && offer && isSafari() ? { sessionDescriptionHandlerModifiers: [preferH264] } : {}),
    };
  }

  /** Place a call. With one established call already up, that call is put on hold first ("Add call"). Max 2 calls. */
  async dial(input: string, profileId?: number, opts?: DialOpts) {
    if (this.sim?.dial) {
      void this.sim.dial(input, profileId, opts);
      return;
    }
    unlockAudio();
    // "602,4242#": ring 602, then (once connected) pause 2 s and send 4242#. See dtmf.ts.
    const split = splitDialInput(input);
    let number = cleanNumber(split.number);
    const postDial = opts?.postDial ?? split.postDial;
    const leg = profileId !== undefined ? this.legs.get(profileId) : this.activeLeg;
    if (!number || !leg?.ua || !leg.creds) return;
    if (!this.canAddCall()) return;
    const interceptors = opts?.credRetry ? [] : dialInterceptors.all();
    if (interceptors.length) {
      for (const fn of interceptors) {
        try {
          const v = await fn(number, leg.profileId, { ...opts, postDial });
          if (v?.cancel) return;
          if (v?.number) number = cleanNumber(v.number) || number;
        } catch (err) {
          console.error("dial interceptor failed", err);
        }
      }
      if (!this.canAddCall()) return; // something else started while an interceptor was asking
    }
    const target = UserAgent.makeURI(`sip:${encodeURIComponent(number)}@${leg.creds.domain}`);
    if (!target) return;
    let video = !!opts?.video && this.videoAvailable(leg.profileId) && this.entries.size === 0;
    if (video) {
      const bad = await this.probeCamera();
      if (bad) {
        this.notify(t("call.msg.audioOnlyCall", { reason: bad }));
        video = false;
      }
      if (this.entries.size) return; // another call started while the permission prompt was open
    }
    await this.holdLive(); // the call being left is held, not dropped
    if (!this.canAddCall()) return;
    const o = this.mediaOptions(video);
    const extra = allowedHeaders([...(opts?.headers ?? []), ...outgoingHeaders.all().flatMap((fn) => fn(number, leg.profileId, { ...opts, postDial }) ?? [])]);
    const inviter = new Inviter(leg.ua, target, {
      ...(extra.length ? { extraHeaders: extra } : {}),
      sessionDescriptionHandlerOptions: o,
      ...(o.sessionDescriptionHandlerModifiers ? { sessionDescriptionHandlerModifiers: o.sessionDescriptionHandlerModifiers } : {}),
    });
    const e = this.track(inviter, { direction: "out", remote: number, remoteName: "", state: "dialing" }, leg.profileId, true);
    if (video) patchCall({ camera: true });
    if (postDial) e.postDial = tokenizePostDial(postDial);
    this.wantedVideo = video;
    let sawProgress = false;
    try {
      await inviter.invite({
        requestDelegate: {
          onProgress: (res) => {
            if (res.message.statusCode === 180 || res.message.statusCode === 183) {
              sawProgress = true;
              patchCallId(e.id, { state: "ringing" });
              if (!res.message.body) startRingback();
              else stopTones();
            }
          },
          onReject: (res) => {
            const code = res.message.statusCode ?? 0;
            if (video && (code === 488 || code === 415)) e.retryAudio = { number, profileId: leg.profileId, postDial };
            else if (wantsCredRetry(code, sawProgress, opts?.credRetry)) {
              // Our web credential was rotated since we registered: refresh it and dial once more (see finish()).
              e.retryCreds = { number, profileId: leg.profileId, postDial, video, headers: opts?.headers, code, reason: res.message.reasonPhrase ?? "" };
            } else if (code !== 487) patchCallId(e.id, describe(code, res.message.reasonPhrase ?? "", sawProgress));
          },
        },
      });
    } catch (err) {
      if (!e.localEnd) patchCallId(e.id, { endReason: micMessage(err) });
    }
  }

  /** Is there room for another outgoing call right now? (max 2, and nothing still ringing/dialing) */
  canAddCall() {
    if (this.entries.size >= 2) return false;
    return [...this.entries.values()].every((e) => this.isUp(e));
  }

  /** Put every live, un-held call on hold (invariant: at most one non-held call). */
  private async holdLive(except?: string) {
    for (const e of [...this.entries.values()]) {
      const c = getCall(e.id);
      if (e.id !== except && this.isUp(e) && c && !c.held) await this.setHold(e, true);
    }
  }

  /** Call the number of the failed call on screen again, on the same line. */
  redial() {
    const c = usePhone.getState().call;
    if (!c) return;
    this.dismissCall();
    void this.dial(c.remote, c.profileId);
  }

  /** Close the call screen that stayed up to show why a call failed. */
  dismissCall() {
    const c = usePhone.getState().call;
    if (c?.state === "ended") {
      removeCall(c.id);
      this.pickFocus();
    }
  }

  setDnd(on: boolean) {
    uset("dnd", on ? "1" : "0");
    usePhone.setState({ dnd: on });
    logEvent(`do not disturb ${on ? "on" : "off"}`);
  }

  dismissNotice() {
    usePhone.setState({ notice: "" });
  }

  private notify(text: string) {
    usePhone.setState({ notice: text });
    if (this.noticeTimer !== null) clearTimeout(this.noticeTimer);
    this.noticeTimer = window.setTimeout(() => usePhone.setState({ notice: "" }), 8000);
  }

  private addRecent(r: Omit<Recent, "at">) {
    const recents = [{ ...r, remote: stripPostDial(r.remote), at: Date.now() }, ...usePhone.getState().recents].slice(0, 100);
    try {
      const key = recentsKey();
      if (key) localStorage.setItem(key, JSON.stringify(recents));
    } catch {
      /* ignore */
    }
    usePhone.setState({ recents });
  }

  /** Answer the next call on `profileId`. With `caller` (from a notification) only a call from that number qualifies. */
  autoAnswerNext(profileId: number, timeoutMs = 10000, caller?: string) {
    if (!usePhone.getState().dnd) {
      // Already ringing here (including a call-waiting one): answer exactly that call.
      const ringing = [...this.entries.values()].find(
        (x) =>
          x.profileId === profileId &&
          x.session instanceof Invitation &&
          x.session.state === SessionState.Initial &&
          callerMatches(caller, x.session.remoteIdentity.uri.user),
      );
      if (ringing) {
        void this.answer(ringing.id);
        return;
      }
    }
    // Not ringing yet: arm for a free line only (onInvite never auto-answers a call-waiting call).
    if (this.entries.size > 0) return;
    this.autoAnswer = { profileId, until: Date.now() + timeoutMs, caller };
  }

  private onInvite(inv: Invitation, leg: Leg) {
    const id = inv.remoteIdentity;
    const remote = id.uri.user ?? "";
    const remoteName = id.displayName && id.displayName !== id.uri.user ? id.displayName : "";
    const missed = { direction: "in" as const, remote, remoteName, seconds: 0, answered: false, profileId: leg.profileId };
    const who = () => displayName(remote, remoteName) || remote || "unknown";
    if (usePhone.getState().dnd && !this.entries.size) {
      void inv.reject({ statusCode: 486 });
      this.addRecent({ ...missed, note: "Do not disturb" });
      logEvent(`do not disturb: rejected call from ${remote}`);
      return;
    }
    if (this.entries.size >= 2 || [...this.entries.values()].some((e) => !this.isUp(e))) {
      // A third call, or we're mid-dial/mid-ring: tell the caller we're busy, but don't lose track of it.
      void inv.reject({ statusCode: 486 });
      this.addRecent({ ...missed, note: "Busy on another call" });
      this.notify(t("call.msg.missedWhileBusy", { who: who() }));
      return;
    }
    if (usePhone.getState().dnd) {
      void inv.reject({ statusCode: 486 });
      this.addRecent({ ...missed, note: "Do not disturb" });
      logEvent(`do not disturb: rejected call from ${remote}`);
      return;
    }
    const waiting = this.entries.size > 0; // call waiting: the new call does not take over the screen
    let e!: Entry;
    inv.delegate = {
      onCancel: (cancel) => {
        // Asterisk adds "Reason: Q.850;cause=26;text=..." when another device on the account answered.
        const reason = cancel.request.getHeader("Reason") ?? "";
        if (/cause=26|completed elsewhere/i.test(reason)) e.elsewhere = true;
      },
    };
    e = this.track(inv, { direction: "in", remote, remoteName, state: "incoming" }, leg.profileId, !waiting);
    if (!displayName(remote, remoteName)) {
      // Last-resort name: the LDAP directory (server-cached, never blocks ringing). Unknown or LDAP off: nothing changes.
      const id = e.id;
      void ldapLookup(remote).then((n) => {
        if (n && getCall(id)) patchCallId(id, { remoteName: n });
      });
    }
    if (sdpHasVideo(inv.request.body) && this.videoAvailable(leg.profileId)) patchCallId(e.id, { videoOffered: true });
    const headers = inviteHeaders((n) => inv.request.getHeaders(n) ?? []);
    const verdict = firstVerdict(incomingInterceptors.all(), getCall(e.id)!, headers);
    if (verdict && (verdict.badge || verdict.ringPattern)) patchCallId(e.id, { badge: verdict.badge, ringPattern: verdict.ringPattern });
    events.emit("incoming", getCall(e.id)!, headers);
    const aa = this.autoAnswer;
    if (!waiting && aa && aa.profileId === leg.profileId && Date.now() < aa.until && callerMatches(aa.caller, remote)) {
      // DND and busy calls returned above, so only a free line gets here.
      this.autoAnswer = null;
      void this.answer(); // notification/keyboard answers never switch the camera on by surprise
      return;
    }
    const auto = verdict?.autoAnswer;
    if (auto && !waiting) {
      const answerIt = () => {
        if (this.entries.get(e.id) !== e || inv.state !== SessionState.Initial) return;
        // DND, quiet hours or another call may have started during the chime/delay: then it just rings
        const busy = [...this.entries.values()].some((x) => x !== e);
        if (busy || (auto.stillOk && !auto.stillOk())) {
          if (verdict?.silent) startRingtone(remote);
          return;
        }
        void this.answer(e.id, { muted: auto.muted || document.visibilityState !== "visible" });
      };
      if (auto.afterMs > 0) window.setTimeout(answerIt, auto.afterMs);
      else {
        answerIt();
        return;
      }
    }
    if (verdict?.silent) {
      /* an interceptor asked for no ringing */
    } else if (waiting) startCallWaitingTone();
    else startRingtone(remote);
    if (document.visibilityState !== "visible") {
      const c = getCall(e.id);
      const w = c ? displayName(c.remote, c.remoteName) : "";
      void showCallNotification(w || c?.remote || t("call.msg.notifyIncoming"), t("call.msg.notifyTap", { kind: waiting ? t("call.msg.notifyWaiting") : t("call.msg.notifyIncoming"), from: w && c && w !== c.remote ? ` · ${c.remote}` : "" }));
    }
  }

  /** Answer a ringing call (default: the focused one, else the first ringing). Any other live call is put on hold first. */
  async answer(id?: string, opts?: { video?: boolean; muted?: boolean }) {
    if (this.sim?.answer) {
      void this.sim.answer(id, opts);
      return;
    }
    unlockAudio();
    stopTones();
    const ringing = (x?: Entry) => !!x && x.session instanceof Invitation && x.session.state === SessionState.Initial;
    const e = id ? this.entries.get(id) : ringing(this.focused) ? this.focused : [...this.entries.values()].find((x) => ringing(x));
    if (!e || !ringing(e)) return;
    const s = e.session as Invitation;
    let video = !!opts?.video && !!getCall(e.id)?.videoOffered;
    if (video) {
      const bad = await this.probeCamera();
      if (bad) {
        this.notify(t("call.msg.audioOnlyAnswer", { reason: bad }));
        video = false;
      }
    }
    if (this.entries.get(e.id) !== e || s.state !== SessionState.Initial) return; // caller hung up during the prompt
    await this.holdLive(e.id);
    if (this.entries.get(e.id) !== e || s.state !== SessionState.Initial) return;
    this.focus(e.id);
    // iOS Safari: answering a PBX call with the camera on was hung up right after the answer, while answering without it
    // (the caller's video still shows) and turning the camera on afterwards works. So on Safari "Answer with video"
    // answers like "audio only" and then adds the camera with the mid-call upgrade.
    const upgradeAfter = video && (isSafari() || isIOS());
    if (upgradeAfter) video = false;
    try {
      const o = this.mediaOptions(video, false);
      if (video) patchCallId(e.id, { camera: true });
      this.wantedVideo = video;
      muteNextMic = !!opts?.muted;
      await s.accept({ sessionDescriptionHandlerOptions: o, ...(o.sessionDescriptionHandlerModifiers ? { sessionDescriptionHandlerModifiers: o.sessionDescriptionHandlerModifiers } : {}) });
      if (upgradeAfter && this.entries.get(e.id) === e && (s.state as SessionState) === SessionState.Established) {
        logEvent("answered without the camera; turning it on now");
        void this.upgradeWhenSettled(e);
      }
      if (opts?.muted) {
        // answered muted (intercom/auto-answer): the mic stays closed until the user unmutes
        this.pcOf(e)?.getSenders().forEach((x) => x.track && x.track.kind === "audio" && (x.track.enabled = false));
        patchCallId(e.id, { muted: true });
      }
    } catch (err) {
      patchCallId(e.id, { endReason: t("call.err.answerFailed", { reason: micMessage(err) }) });
    } finally {
      muteNextMic = false;
    }
  }

  /** Call waiting: hold the live call and answer the new one. */
  holdAndAnswer(id: string) {
    return this.answer(id);
  }

  /** Call waiting: hang up the live call(s) and answer the new one. */
  async endAndAnswer(id: string) {
    if (this.sim?.endAndAnswer) return void this.sim.endAndAnswer(id);
    for (const e of [...this.entries.values()]) if (e.id !== id) this.hangup(e.id);
    await this.answer(id);
  }

  /** Reject a ringing call with 486 Busy (call waiting banner). */
  decline(id: string, code: 486 | 603 | 480 = 486) {
    if (this.sim?.decline) {
      void this.sim.decline(id, code);
      return;
    }
    const e = this.entries.get(id);
    if (!e || !(e.session instanceof Invitation) || e.session.state !== SessionState.Initial) return;
    stopTones();
    e.localEnd = true;
    void e.session.reject({ statusCode: code });
  }

  /** Stop the ringtone, vibration and notification on this device only. The call is not rejected: other devices keep
   * ringing and it can still be answered or declined here. */
  silence() {
    const c = usePhone.getState().call;
    if (c?.state !== "incoming") return;
    stopTones();
    void closeCallNotifications();
    patchCallId(c.id, { silenced: true });
    logEvent("ringing silenced");
  }

  hangup(id?: string) {
    if (this.sim?.hangup) {
      void this.sim.hangup(id);
      return;
    }
    const e = this.entryOf(id);
    if (!e) return;
    const s = e.session;
    stopTones();
    e.localEnd = true;
    switch (s.state) {
      case SessionState.Initial:
      case SessionState.Establishing:
        if (s instanceof Inviter) void s.cancel();
        else if (s instanceof Invitation) void s.reject();
        break;
      case SessionState.Established:
        void s.bye();
        break;
    }
  }

  /** Register a new call. `focus`: show it on the call screen (a call-waiting call stays in the background). */
  private track(s: Session, call: Pick<Call, "direction" | "remote" | "remoteName" | "state">, profileId: number, focus: boolean): Entry {
    // a call that just ended (still on screen) makes way for the new one
    const old = usePhone.getState().calls.filter((c) => c.state === "ended");
    if (old.length) setCalls(usePhone.getState().calls.filter((c) => c.state !== "ended"));
    const id = String(++callSeq);
    const audio = document.createElement("audio");
    audio.autoplay = true;
    audio.setAttribute("playsinline", "");
    document.body.appendChild(audio);
    void sinkTo(audio, getDevice("speaker"));
    const e: Entry = { id, session: s, profileId, audio, elsewhere: false, localEnd: false, retryAudio: null };
    this.entries.set(id, e);
    if (focus) this.focus(id, false);
    setCalls([...usePhone.getState().calls, { ...call, id, startedAt: null, muted: false, held: false, profileId, line: lineLabel(profileId) }]);
    holdWake();
    setMediaSession(displayName(call.remote, call.remoteName) || call.remote || "DialDeck call", { hangup: () => this.hangup(), mute: () => this.toggleMute() });
    s.delegate = {
      ...s.delegate,
      onInvite: (req) => {
        // A re-INVITE from the other side: sendonly/inactive audio means they put us on hold.
        const audio = (req.body ?? "").split(/^m=/m).find((m) => m.startsWith("audio")) ?? "";
        patchCallId(id, { remoteHeld: /^a=(sendonly|inactive)\s*$/m.test(audio) });
      },
    };
    s.stateChange.addListener((state) => {
      if (state === SessionState.Established || state === SessionState.Terminated) void closeCallNotifications();
      if (state === SessionState.Established) {
        stopTones();
        this.attachAudio(e);
        patchCallId(id, { state: "active", startedAt: Date.now() });
        if (focusId === id) this.startVideoWatch(s);
        if (e.postDial?.length) void this.runPostDial(e, 800);
      } else if (state === SessionState.Terminated) {
        stopTones();
        // An INVITE refused during authentication terminates the session before the Inviter's onReject runs: give it a
        // moment so finish() knows about a credential retry (e.retryCreds). Only for an outgoing call that never rang.
        if (getCall(id)?.direction === "out" && getCall(id)?.state === "dialing") window.setTimeout(() => this.finish(e), 30);
        else this.finish(e);
      }
    });
    return e;
  }

  /** Make a live call the one the call screen shows; the video watcher follows it. */
  private focus(id: string, publish = true) {
    if (focusId === id) return;
    this.stopVideoWatch(true);
    focusId = id;
    if (publish) setCalls(usePhone.getState().calls);
    const e = this.entries.get(id);
    if (e && this.isUp(e) && !getCall(id)?.held) this.startVideoWatch(e.session);
  }

  /** After a call ended: show whichever live call is left (a held one stays held: the screen offers Resume). */
  private pickFocus() {
    if (this.focused) return;
    const next = [...this.entries.values()].find((e) => this.isUp(e)) ?? [...this.entries.values()][0];
    if (!next) {
      focusId = null;
      setCalls(usePhone.getState().calls);
      return;
    }
    this.focus(next.id);
    const c = getCall(next.id);
    if (c?.state === "incoming") {
      if (!c.silenced) startRingtone(c.remote); // the waiting call is now the only one: ring for real
    }
  }

  private attachAudio(e: Entry) {
    this.watchIce(e);
    const pc = this.pcOf(e);
    if (!pc) return;
    const stream = new MediaStream();
    pc.getReceivers().forEach((r) => r.track && r.track.kind === "audio" && stream.addTrack(r.track));
    e.audio.srcObject = (this.remoteProcessor ? this.remoteProcessor(stream) : null) ?? stream;
    void sinkTo(e.audio, getDevice("speaker"));
    void e.audio.play().catch(() => {});
  }

  private finish(e: Entry) {
    const call = getCall(e.id);
    const retry = e.retryAudio;
    const wasFocus = focusId === e.id;
    if (wasFocus) this.stopVideoWatch(); // before the session is dropped: needs its peer connection to release the camera
    else this.stopCamerasOf(e);
    if (this.conf?.ids.includes(e.id)) void this.unmerge(); // a party left: the other goes back to a normal call
    const cs = usePhone.getState().consult;
    if (cs && (cs.heldId === e.id || cs.consultId === e.id)) usePhone.setState({ consult: null });
    if (cs && cs.consultId === e.id) {
      // The consult call ended on its own (busy, declined, the other side hung up): take the held call back.
      const held = this.entries.get(cs.heldId);
      if (held && !held.localEnd && this.isUp(held)) {
        toast(t("call.msg.consultEnded"), { tone: "info" });
        this.focus(held.id);
        void this.setHold(held, false);
      }
    }
    this.entries.delete(e.id);
    this.autoAnswer = null;
    this.ownTracks.delete(e.id);
    e.audio.srcObject = null;
    e.audio.remove();
    const others = this.entries.size > 0;
    if (!others) {
      releaseWake();
      clearMediaSession();
    }
    const rc = e.retryCreds;
    if (rc) {
      removeCall(e.id);
      void this.retryWithFreshCreds(rc);
      return;
    }
    if (retry) {
      // The video INVITE was refused (488/415): try once more as a plain audio call.
      removeCall(e.id);
      this.notify(t("call.msg.videoUnavailable"));
      void this.dial(retry.number, retry.profileId, { video: false, postDial: retry.postDial });
      return;
    }
    if (!call) return;
    const answered = call.startedAt !== null;
    this.addRecent({
      direction: call.direction,
      remote: call.remote,
      remoteName: call.remoteName,
      seconds: answered ? Math.round((Date.now() - call.startedAt!) / 1000) : 0,
      answered,
      profileId: call.profileId,
      ...(e.elsewhere && !answered ? { answeredElsewhere: true } : {}),
      ...(call.direction === "in" && !answered && e.localEnd ? { declined: true } : {}),
    });
    events.emit("ended", call, {
      durationS: answered ? Math.round((Date.now() - call.startedAt!) / 1000) : 0,
      direction: call.direction,
      number: call.remote,
      profileId: call.profileId,
      failed: !answered || !!call.endReason,
      stats: e.lastStats ?? null,
    });
    if (others) {
      // Another call is still live: drop this one at once and go back to it. A failure is reported, not left on screen.
      removeCall(e.id);
      if (call.endReason) this.notify(call.endHint ? t("call.msg.callEndedHint", { who: call.remote || t("call.msg.callFallback"), reason: call.endReason, hint: call.endHint }) : t("call.msg.callEnded", { who: call.remote || t("call.msg.callFallback"), reason: call.endReason }));
      if (wasFocus) this.pickFocus();
      return;
    }
    setCalls(usePhone.getState().calls.map((c) => (c.id === e.id ? { ...c, state: "ended", camera: false, remoteVideo: false, vstate: "none", localStream: null, remoteStream: null } : c)));
    // Normal hang-ups clear themselves; a failed call stays up (with its reason) until dismissed.
    window.setTimeout(() => {
      const c = getCall(e.id);
      if (c?.state === "ended" && !c.endReason) {
        removeCall(e.id);
        if (focusId === e.id) focusId = null;
        setCalls(usePhone.getState().calls);
      }
    }, 1500);
  }

  /** An INVITE was refused with 401/403/407: refresh the line's credential, make sure the registration works with it and
   * dial once more (no questions asked again). Asterisk applies a rotated credential a moment after the server hands it
   * out, so an unchanged credential is still worth one more try after a short pause; a second refusal shows its reason. */
  private async retryWithFreshCreds(rc: NonNullable<Entry["retryCreds"]>) {
    const leg = this.legs.get(rc.profileId);
    if (!leg) return;
    logEvent(`call refused (${rc.code}): refreshing credentials and dialling again`);
    const changed = await this.refreshPassword(leg);
    if (!changed) await sleep(2500);
    if (leg.stopped) return;
    await this.register(leg, 5000);
    void this.dial(rc.number, rc.profileId, { video: rc.video, postDial: rc.postDial, headers: rc.headers, credRetry: true });
  }

  clearRecents() {
    try {
      const key = recentsKey();
      if (key) localStorage.removeItem(key);
    } catch {
      /* ignore */
    }
    usePhone.setState({ recents: [] });
  }

  // ---- in-call controls ------------------------------------------------------------------------

  private pcOf(e?: Entry): RTCPeerConnection | undefined {
    return (e?.session.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined)?.peerConnection;
  }

  private pc(id?: string): RTCPeerConnection | undefined {
    return this.pcOf(this.entryOf(id));
  }

  toggleMute() {
    const call = usePhone.getState().call;
    if (!call) return;
    const muted = !call.muted;
    if (this.conf) {
      // merged: muting silences our microphone in both mixes (not the other party's voice)
      this.conf.handle.setMuted(muted);
      for (const id of this.conf.ids) patchCallId(id, { muted });
      return;
    }
    this.pc()
      ?.getSenders()
      .forEach((s) => s.track && s.track.kind === "audio" && (s.track.enabled = !muted && !call.held));
    patchCall({ muted });
  }

  /** Enable/disable the media of a call locally (held = nothing sent, nothing played). */
  private applyHoldMedia(e: Entry, held: boolean) {
    const pc = this.pcOf(e);
    const muted = getCall(e.id)?.muted ?? false;
    pc?.getSenders().forEach((x) => x.track && (x.track.enabled = x.track.kind === "video" ? !held : !held && !muted));
    pc?.getReceivers().forEach((x) => x.track && (x.track.enabled = !held));
  }

  /** Send the hold/resume re-INVITE once; resolves "ok", "glare" (491/pending) or "fail". */
  private sendHold(e: Entry, held: boolean, opt: { iceRestart?: boolean; timeout?: number } = {}): Promise<"ok" | "glare" | "fail"> {
    const s = e.session;
    return new Promise((resolve) => {
      const prev = s.sessionDescriptionHandlerOptionsReInvite;
      let done = false;
      const end = (r: "ok" | "glare" | "fail", restore: boolean) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (restore) s.sessionDescriptionHandlerOptionsReInvite = prev; // no stale sendonly on later refresh re-INVITEs
        resolve(r);
      };
      const timer = window.setTimeout(() => end("fail", true), opt.timeout ?? 8000);
      s.sessionDescriptionHandlerOptionsReInvite = { hold: held, ...(opt.iceRestart ? { offerOptions: { iceRestart: true } } : {}) } as Web.SessionDescriptionHandlerOptions;
      s.invite({
        requestDelegate: {
          onAccept: () => {
            end("ok", false);
            // keep the hold state for later refresh re-INVITEs, but never a stale iceRestart
            if (opt.iceRestart) s.sessionDescriptionHandlerOptionsReInvite = { hold: held } as Web.SessionDescriptionHandlerOptions;
          },
          onReject: (res) => end(res.message.statusCode === 491 ? "glare" : "fail", true),
        },
      }).catch((err) => end(err?.name === "RequestPendingError" ? "glare" : "fail", true));
    });
  }

  /** Hold/resume with local-first media: a held call is silenced here at once, whatever the re-INVITE does. */
  private setHold(e: Entry, held: boolean): Promise<boolean> {
    const run = async (): Promise<boolean> => {
      if (held) {
        patchCallId(e.id, { held: true });
        this.applyHoldMedia(e, true);
      }
      let r = await this.sendHold(e, held);
      if (r === "glare" && this.entries.get(e.id) === e) {
        await new Promise((res) => setTimeout(res, 300 + Math.random() * 1200));
        if (this.entries.get(e.id) === e) r = await this.sendHold(e, held);
      }
      if (this.entries.get(e.id) !== e) return false;
      if (r !== "ok") {
        this.applyHoldMedia(e, true); // keep it muted and deaf here
        patchCallId(e.id, { held: true });
        toast(held ? t("call.msg.holdUnconfirmed") : t("call.msg.resumeFailed"), { tone: "warn" });
        return false;
      }
      this.applyHoldMedia(e, held);
      patchCallId(e.id, { held });
      if (!held && focusId === e.id) this.startVideoWatch(e.session);
      return true;
    };
    const prev = e.holdOp ?? Promise.resolve(true);
    const op = prev.then(run);
    e.holdOp = op;
    void op.finally(() => e.holdOp === op && (e.holdOp = undefined));
    return op;
  }

  /** Hold or resume a call (default: the focused one). Resuming puts any other live call on hold first. */
  async toggleHold(id?: string): Promise<boolean> {
    if (this.sim?.toggleHold) return this.sim.toggleHold(id);
    const e = this.entryOf(id);
    if (!e) return false;
    if (this.conf) await this.split(); // holding while merged: leave the conference first
    if (e.holdOp) await e.holdOp; // a hold in flight settles first, so we never double-toggle
    const call = getCall(e.id);
    if (!call || !this.isUp(e)) return false;
    const held = !call.held;
    if (!held) await this.holdLive(e.id);
    return this.setHold(e, held);
  }

  /** Make sure a call is on hold (awaits one in flight); true when the hold was confirmed by the other side. */
  async ensureHeld(id?: string): Promise<boolean> {
    if (this.sim?.ensureHeld) return this.sim.ensureHeld(id);
    const e = this.entryOf(id);
    if (!e) return false;
    if (this.conf) await this.split();
    if (e.holdOp) return e.holdOp;
    const call = getCall(e.id);
    if (!call || !this.isUp(e)) return false;
    return call.held ? true : this.setHold(e, true);
  }

  /** Place a call from a list or detail view. With a call already up, ask before putting it on hold. */
  async dialConfirm(number: string, profileId?: number, opts?: { video?: boolean }) {
    const live = [...this.entries.values()].some((e) => this.isUp(e));
    if (live) {
      const who = displayName(number) || number;
      const cur = usePhone.getState().call;
      const cw = cur ? displayName(cur.remote, cur.remoteName) || cur.remote : "the current call";
      if (!window.confirm(`Put ${cw} on hold and call ${who}?`)) return;
    }
    await this.dial(number, profileId, opts);
  }

  /** Two calls: make the held one live and hold the other. */
  async swap() {
    if (this.sim?.swap) return void this.sim.swap();
    if (this.conf) return;
    const calls = usePhone.getState().calls.filter((c) => this.entries.has(c.id) && c.state === "active");
    if (calls.length < 2) return;
    const target = calls.find((c) => c.held) ?? calls.find((c) => c.id !== focusId)!;
    this.focus(target.id);
    await this.toggleHold(target.id); // holds the other first
  }

  /** The local microphone stream of a call (default: the focused one). */
  getLocalStream(id?: string): MediaStream | null {
    const sdh = this.entryOf(id)?.session.sessionDescriptionHandler as (Web.SessionDescriptionHandler & { localMediaStream?: MediaStream }) | undefined;
    return sdh?.localMediaStream ?? null;
  }

  getPeerConnection(id?: string): RTCPeerConnection | undefined {
    return this.pc(id);
  }

  /** Move every live call to another microphone (replaceTrack, no renegotiation). "" = the system default. */
  private micSwitching = false;
  async switchMic(deviceId: string) {
    if (this.micSwitching) return; // one at a time: a second request would race the first's replaceTrack
    this.micSwitching = true;
    try {
      await this.switchMicNow(deviceId);
    } finally {
      this.micSwitching = false;
    }
  }

  private async switchMicNow(deviceId: string) {
    // Merged calls send a mix, not the raw microphone: un-merge, switch both calls, then merge again with the new mic.
    if (this.conf) {
      await this.unmerge();
      await this.switchMicNow(deviceId);
      await this.merge().catch((err: unknown) => this.notify((err as Error).message));
      return;
    }
    for (const e of this.entries.values()) {
      const sender = this.pcOf(e)?.getSenders().find((x) => x.track?.kind === "audio");
      if (!sender) continue;
      try {
        // "" = system default. Keep the echo/noise/gain choices (K2) on the new track.
        const st = await navigator.mediaDevices.getUserMedia({ audio: { ...(deviceId ? { deviceId: { exact: deviceId } } : {}), ...mediaPrefs.audio } });
        const t = st.getAudioTracks()[0]!;
        const c = getCall(e.id);
        t.enabled = !(c?.muted || c?.held);
        sender.track?.stop();
        await sender.replaceTrack(t);
      } catch (err) {
        this.notify(micMessage(err));
        return;
      }
    }
  }

  /** Re-apply the echo/noise/gain constraints (mediaPrefs.audio) to the live microphone tracks. */
  async applyAudioConstraints() {
    const want = mediaPrefs.audio;
    if (!want) return;
    let stuck = false;
    for (const e of this.entries.values()) {
      const t = this.pcOf(e)?.getSenders().find((x) => x.track?.kind === "audio")?.track;
      if (!t) continue;
      await t.applyConstraints(want).catch(() => {});
      // Chrome often ignores echo/noise/gain changes on a live track: if the settings did not follow, re-acquire the mic.
      const got = t.getSettings();
      // Only compare what the browser reports: some omit a key, and undefined !== true would re-acquire every time.
      for (const k of ["echoCancellation", "noiseSuppression", "autoGainControl"] as const) {
        if (got[k] !== undefined && want[k] !== undefined && got[k] !== want[k]) stuck = true;
      }
    }
    if (stuck) await this.switchMic(getDevice("mic"));
  }

  /** Cap (or, with undefined, uncap) what we send on every call's audio sender, live. */
  applySendBitrate(bps: number | undefined) {
    for (const e of this.entries.values()) {
      const sender = this.pcOf(e)?.getSenders().find((x) => x.track?.kind === "audio");
      if (!sender) continue;
      const params = sender.getParameters();
      const enc = params.encodings?.[0];
      if (!enc || enc.maxBitrate === bps) continue;
      if (bps === undefined) delete enc.maxBitrate;
      else enc.maxBitrate = bps;
      void sender.setParameters(params).catch(() => {});
    }
  }

  /** Attach every call's audio again (the remote processor may now build, or drop, its graph). */
  refreshRemoteAudio() {
    for (const e of this.entries.values()) this.attachAudio(e);
  }

  /** The SDP this browser last sent for a call (the focused one by default); "" if none. */
  localSdp(id?: string): string {
    return ((this.entryOf(id)?.session.sessionDescriptionHandler as { sentSdp?: string } | undefined)?.sentSdp) ?? "";
  }

  /** Send tones on the focused call (or `opts.id`). Hooks may swallow a digit; every sent digit fires a `dtmf` event. */
  sendDtmf(digits: string, opts: { durationMs?: number; gapMs?: number; id?: string } = {}) {
    if (this.sim?.sendDtmf) {
      void this.sim.sendDtmf(digits, opts);
      return;
    }
    const e = this.entryOf(opts.id);
    const sdh = e?.session.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined;
    if (!e || !sdh) return;
    let sent = "";
    for (const ch of digits) {
      let ok = true;
      for (const hook of dtmfHooks.all()) {
        try {
          if (hook(ch, e.id) === false) ok = false;
        } catch (err) {
          console.error("dtmf hook failed", err);
        }
      }
      if (ok) sent += ch;
    }
    if (!sent) return;
    sdh.sendDtmf(sent, { duration: opts.durationMs ?? 120, interToneGap: opts.gapMs ?? 70 });
    patchCallId(e.id, { dtmfSent: (getCall(e.id)?.dtmfSent ?? "") + sent });
    for (const ch of sent) events.emit("dtmf", ch, e.id);
  }

  /** #25: send the queued post-dial tones: pauses wait 2 s, a ";" stops until the user confirms (`confirmPostDial`). */
  private async runPostDial(e: Entry, delayMs = 0) {
    const run = (e.postDialRun = (e.postDialRun ?? 0) + 1);
    const alive = () => e.postDialRun === run && this.entries.get(e.id) === e && this.isUp(e);
    if (delayMs) await sleep(delayMs); // let the far end finish bridging before the first tone
    while (e.postDial?.length && alive()) {
      const tok = e.postDial.shift()!;
      if (tok.t === "pause") await sleep(PAUSE_MS);
      else if (tok.t === "digits") this.sendDtmf(tok.v, { id: e.id });
      else {
        const next = e.postDial[0];
        if (next?.t !== "digits") continue;
        e.postDial.shift();
        patchCallId(e.id, { postDialWait: next.v });
        return;
      }
    }
  }

  /** #25: the user confirmed a ";" wait: send the held-back tones, then carry on with the rest. */
  confirmPostDial(id?: string) {
    const e = this.entryOf(id);
    const wait = e && getCall(e.id)?.postDialWait;
    if (!e || !wait) return;
    patchCallId(e.id, { postDialWait: undefined });
    this.sendDtmf(wait, { id: e.id });
    void this.runPostDial(e);
  }

  // ---- video ----------------------------------------------------------------------------------

  /** The negotiated video m-line of the live call (not a refused/stopped one). */
  private videoTransceiver(): RTCRtpTransceiver | undefined {
    return this.pc()
      ?.getTransceivers()
      .find((t) => t.receiver.track.kind === "video" && t.mid !== null && !!t.currentDirection && (t.currentDirection as string) !== "stopped");
  }

  /** Re-read the call's video state from the peer connection into the store. Cheap; called on events and every second. */
  private refreshVideo() {
    const call = usePhone.getState().call;
    if (!this.pc() || !call || call.state !== "active") return;
    const vt = this.videoTransceiver();
    const dir = vt?.currentDirection;
    const remoteVideo = isRecv(dir);
    const canSendVideo = isSend(dir);
    if (this.wantedVideo && !vt) {
      // We offered video and the answer refused it (port 0): release the camera and say so, keep the audio call.
      this.wantedVideo = false;
      this.stopCameras();
      this.notify(noVideoNotice());
    }
    let remoteStream: MediaStream | null = null;
    if (remoteVideo && vt) {
      const t = vt.receiver.track;
      if (!this.remoteStreamCache || this.remoteStreamCache.getVideoTracks()[0]?.id !== t.id) this.remoteStreamCache = new MediaStream([t]);
      remoteStream = this.remoteStreamCache;
      if (!this.videoSince) this.videoSince = Date.now();
    } else {
      this.remoteStreamCache = null;
      this.videoSince = 0;
      this.everFlowed = false;
    }
    const track = canSendVideo ? vt?.sender.track : null;
    const camera = !!track && track.readyState === "live";
    let localStream = call.localStream ?? null;
    if (!camera) localStream = null;
    else if (localStream?.getVideoTracks()[0]?.id !== track!.id) localStream = new MediaStream([track!]);
    const patch: Partial<Call> = {};
    if (!!call.remoteVideo !== remoteVideo) patch.remoteVideo = remoteVideo;
    if (!!call.canSendVideo !== canSendVideo) patch.canSendVideo = canSendVideo;
    if (!!call.camera !== camera) patch.camera = camera;
    if (camera && !call.cameraUsed) patch.cameraUsed = true;
    if ((call.remoteStream ?? null) !== remoteStream) patch.remoteStream = remoteStream;
    if ((call.localStream ?? null) !== localStream) patch.localStream = localStream;
    if (!remoteVideo && call.vstate !== "none") patch.vstate = "none";
    if (Object.keys(patch).length) patchCall(patch);
  }

  private startVideoWatch(s: Session) {
    if (this.videoTimer !== null) clearInterval(this.videoTimer);
    const pc = (s.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined)?.peerConnection;
    if (!pc) return;
    const refresh = () => this.refreshVideo();
    if (!this.watchedPcs.has(pc)) {
      this.watchedPcs.add(pc);
      pc.addEventListener("track", () => this.pc() === pc && refresh());
      pc.addEventListener("signalingstatechange", () => pc.signalingState === "stable" && this.pc() === pc && refresh());
    }
    refresh();
    this.applyVideoParams();
    this.videoTimer = window.setInterval(() => void this.videoTick(), 1000);
  }

  private stopVideoWatch(keepCameras = false) {
    if (this.videoTimer !== null) clearInterval(this.videoTimer);
    this.videoTimer = null;
    if (!keepCameras) this.stopCameras();
    this.wantedVideo = false;
    this.remoteStreamCache = null;
    this.videoSince = 0;
    this.everFlowed = false;
    this.lastFrames = 0;
    this.lastFrameAt = 0;
  }

  /** A background call ended: release the camera tracks of its own peer connection. */
  private stopCamerasOf(e: Entry) {
    const pc = this.pcOf(e);
    pc?.getSenders().forEach((x) => x.track?.kind === "video" && (this.seenVideo.add(x.track), x.track.stop()));
    this.ownTracks.get(e.id)?.forEach((t) => (this.seenVideo.add(t), t.stop()));
    this.ownTracks.delete(e.id);
  }

  /** Stop every camera track this call opened, so the camera light goes off. */
  private stopCameras() {
    const stop = (t?: MediaStreamTrack | null) => {
      if (t && t.kind === "video") {
        this.seenVideo.add(t);
        t.stop();
      }
    };
    const fe = this.focused;
    if (fe) {
      this.ownTracks.get(fe.id)?.forEach(stop);
      this.ownTracks.delete(fe.id);
    }
    const pc = this.pc();
    // every transceiver, including stopped/rejected ones, and the stream SIP.js captured for the call
    pc?.getTransceivers().forEach((x) => stop(x.sender.track));
    pc?.getSenders().forEach((x) => stop(x.track));
    const sdh = this.session?.sessionDescriptionHandler as (Web.SessionDescriptionHandler & { localMediaStream?: MediaStream }) | undefined;
    sdh?.localMediaStream?.getVideoTracks().forEach(stop);
  }

  /** Debug/E2E: camera tracks this engine has seen that are still live (should be 0 outside a video call). */
  liveVideoTracks(): number {
    for (const t of [...this.seenVideo]) if (t.readyState === "ended") this.seenVideo.delete(t);
    return this.seenVideo.size;
  }

  private async videoTick() {
    this.refreshVideo();
    const call = usePhone.getState().call;
    const vt = this.videoTransceiver();
    if (!call || call.state !== "active") return;
    if (!call.remoteVideo || !vt) {
      // no remote video expected: keep the stall watch disarmed so a later resume starts from a clean baseline
      const w = this.videoWatches.get(call.id);
      if (w) stepWatch(w, { now: Date.now(), videoBytes: w.videoBytes, audioBytes: w.audioBytes, expected: false });
      return;
    }
    let frames = 0;
    let videoBytes = 0;
    let audioBytes = 0;
    try {
      const rep = await this.pc()!.getStats();
      rep.forEach((r) => {
        if (r.type !== "inbound-rtp") return;
        if (r.kind === "video") {
          frames += r.framesDecoded ?? 0;
          videoBytes += r.bytesReceived ?? 0;
        } else if (r.kind === "audio") audioBytes += r.bytesReceived ?? 0;
      });
    } catch {
      return;
    }
    const now = Date.now();
    this.watchVideo(call.id, vt, { now, videoBytes, audioBytes, expected: !call.held });
    if (frames > this.lastFrames) {
      this.lastFrames = frames;
      this.lastFrameAt = now;
      this.everFlowed = true;
    }
    const v: Call["vstate"] = this.everFlowed
      ? now - this.lastFrameAt < 2500
        ? "flowing"
        : "stalled"
      : now - this.videoSince < 6000
        ? "waiting"
        : "none";
    const cur = usePhone.getState().call;
    if (cur && cur.vstate !== v) {
      patchCall({ vstate: v });
      if (v === "none" && cur.camera) this.notify(t("call.msg.noVideoStay"));
    }
  }

  /** Stall self-recovery (#83): inbound video bytes stopped while audio flows. See videoWatch.ts for the policy.
   * Step 1 asks the far end for a keyframe; step 2 renegotiates with an ICE restart. Audio is never touched. */
  private watchVideo(id: string, vt: RTCRtpTransceiver, sample: WatchSample) {
    const e = this.entries.get(id);
    if (!e || e.session.state !== SessionState.Established) return;
    let w = this.videoWatches.get(id);
    if (!w) {
      w = newWatch(sample.now);
      this.videoWatches.set(id, w);
      for (const k of [...this.videoWatches.keys()].slice(0, -10)) this.videoWatches.delete(k); // keep the last 10 calls
    }
    const act = stepWatch(w, { ...sample, restart: videoRestartEnabled() });
    if (!act) return;
    const secs = Math.round((sample.now - w.videoGrewAt) / 1000);
    if (act === "keyframe") {
      logEvent(`video stalled ${secs} s while audio flows: requesting a keyframe (attempt ${w.keyframes})`);
      // chan_pjsip turns a SIP INFO picture_fast_update into a video update toward the other leg (RTCP FIR/PLI), the
      // same relay the browser's own PLI takes; generateKeyFrame() refreshes OUR outgoing stream for the far end.
      void e.session
        .info({ requestOptions: { body: { contentDisposition: "render", contentType: "application/media_control+xml", content: FIR_XML } } })
        .catch(() => {});
      const snd = vt.sender as RTCRtpSender & { generateKeyFrame?: () => Promise<void> };
      if (snd.track && typeof snd.generateKeyFrame === "function") void snd.generateKeyFrame().catch(() => {});
      return;
    }
    if (this.recovering || e.holdOp || getCall(id)?.held) {
      w.restarts--; // a hold/ICE operation is already renegotiating this call: not an attempt of ours
      w.restartAt = -Infinity;
      return;
    }
    logEvent(`video still stalled: renegotiating (ICE restart, attempt ${w.restarts})`);
    const op = Promise.resolve(true).then(async () => {
      const r = await this.sendHold(e, false, { iceRestart: true, timeout: 6000 });
      logEvent(`video recovery ICE restart: ${r}`);
      return r === "ok";
    });
    e.holdOp = op; // later hold/resume requests queue behind it
    void op.finally(() => e.holdOp === op && (e.holdOp = undefined));
  }

  /** Debug/E2E: recovery attempts per call id (keyframe requests and renegotiations). */
  videoRecoveries(): Record<string, { keyframes: number; restarts: number }> {
    return Object.fromEntries([...this.videoWatches].map(([id, w]) => [id, { keyframes: w.keyframes, restarts: w.restarts }]));
  }

  /** Cap the video bitrate (kbps budget for a phone on cellular; Asterisk relays this as-is). */
  private applyVideoParams() {
    this.pc()
      ?.getSenders()
      .forEach((snd) => {
        if (snd.track?.kind !== "video") return;
        try {
          const p = snd.getParameters();
          if (!p.encodings?.length) p.encodings = [{}];
          p.encodings[0]!.maxBitrate = MAX_VIDEO_BITRATE;
          void snd.setParameters(p).catch(() => {});
        } catch {
          /* not supported */
        }
      });
  }

  /** Camera button: stop sending (camera light off), start again, or, on an audio call, upgrade it to video. */
  async toggleCamera() {
    if (this.conf) return; // video is off while calls are merged
    const call = usePhone.getState().call;
    const vt = this.videoTransceiver();
    if (!call || call.state !== "active") return;
    if (call.camera && vt) {
      vt.sender.track?.stop();
      await vt.sender.replaceTrack(null).catch(() => {});
      this.refreshVideo();
      return;
    }
    if (!call.canSendVideo || !vt) {
      await this.startVideo();
      return;
    }
    await this.replaceCamera(cameraConstraints());
  }

  /** Put a freshly opened camera into the existing video sender (no renegotiation). */
  private async replaceCamera(constraints: MediaTrackConstraints) {
    const vt = this.videoTransceiver();
    if (!vt) return;
    vt.sender.track?.stop(); // mobile browsers open only one camera at a time
    try {
      const st = await navigator.mediaDevices.getUserMedia({ video: constraints });
      const t = st.getVideoTracks()[0]!;
      if (focusId) (this.ownTracks.get(focusId) ?? this.ownTracks.set(focusId, new Set()).get(focusId)!).add(t);
      this.seenVideo.add(t);
      t.enabled = !usePhone.getState().call?.held;
      await vt.sender.replaceTrack(t);
      this.applyVideoParams();
    } catch (e) {
      this.notify(cameraMessage(e));
    }
    this.refreshVideo();
  }

  /** Front/back camera on phones (facingMode); with several cameras on a laptop, the next one. */
  async flipCamera() {
    const track = this.videoTransceiver()?.sender.track;
    if (!track) return;
    const cur = track.getSettings();
    if (cur.facingMode) {
      const next = cur.facingMode === "user" ? "environment" : "user";
      await this.replaceCamera({ facingMode: { ideal: next }, width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 24 } });
      return;
    }
    const cams = await listCameras();
    if (cams.length < 2) return;
    const i = cams.findIndex((c) => c.deviceId === cur.deviceId);
    const next = cams[(i + 1) % cams.length]!.deviceId;
    setCamera(next); // remembered; cameraDeviceChanged() sees the track already uses it
    await this.replaceCamera(cameraConstraints({ deviceId: { exact: next } }));
  }

  /** The camera picker changed: move a live camera over to the chosen device. */
  private async cameraDeviceChanged() {
    const call = usePhone.getState().call;
    const track = this.videoTransceiver()?.sender.track;
    if (!call?.camera || !track) return;
    const want = getCamera();
    if (want && track.getSettings().deviceId === want) return;
    await this.replaceCamera(cameraConstraints());
  }

  /** "Answer with video" on Safari: turn the camera on once the answered call has settled (media connected, no offer in
   * flight), exactly like the camera button: the answer already negotiated video both ways, so this is normally a
   * replaceTrack with no renegotiation (a re-INVITE would add a second video m-line, which Asterisk refuses). */
  private async upgradeWhenSettled(e: Entry) {
    for (let i = 0; i < 40; i++) {
      await sleep(250);
      if (this.focused !== e || !this.isUp(e)) return;
      const pc = this.pcOf(e);
      const ice = pc?.iceConnectionState;
      if (pc?.signalingState === "stable" && (ice === "connected" || ice === "completed")) break;
    }
    await sleep(500);
    const call = usePhone.getState().call;
    if (this.focused === e && this.isUp(e) && call && !call.held && !call.camera) await this.toggleCamera();
  }

  /** Mid-call upgrade: add video to an audio call with a re-INVITE. Falls back to audio if the other side can't. */
  async startVideo() {
    if (this.conf) return;
    const s = this.session;
    const call = usePhone.getState().call;
    if (!s || !call || s.state !== SessionState.Established || call.held) return;
    if (!this.videoAvailable(this.sessionLeg)) {
      this.notify(t("call.msg.videoOff"));
      return;
    }
    const bad = await this.probeCamera();
    if (bad) {
      this.notify(bad);
      return;
    }
    this.wantedVideo = true;
    const dropVideo = () => {
      this.wantedVideo = false;
      this.stopCameras();
      this.notify(noVideoNotice());
      this.refreshVideo();
    };
    try {
      const o = this.mediaOptions(true);
      await s.invite({
        sessionDescriptionHandlerOptions: o,
        ...(o.sessionDescriptionHandlerModifiers ? { sessionDescriptionHandlerModifiers: o.sessionDescriptionHandlerModifiers } : {}),
        requestDelegate: {
          onAccept: () =>
            window.setTimeout(() => {
              this.refreshVideo();
              if (!usePhone.getState().call?.canSendVideo) dropVideo();
              else this.applyVideoParams();
            }, 0),
          onReject: () => dropVideo(), // 488 / 415 / anything else: keep the audio call
        },
      });
    } catch (e) {
      this.wantedVideo = false;
      this.stopCameras();
      this.notify(cameraMessage(e));
    }
  }

  /** Used by the end-to-end test and handy for debugging: media stats for the live call. */
  async stats(id?: string) {
    const pc = this.pc(id);
    if (!pc) return null;
    const out = {
      bytesSent: 0,
      bytesReceived: 0,
      packetsReceived: 0,
      packetsLost: 0,
      jitterMs: 0,
      rttMs: 0,
      codec: "",
      localCandidate: "",
      remoteCandidate: "",
      video: { bytesSent: 0, bytesReceived: 0, framesDecoded: 0, framesSent: 0, frameWidth: 0, codec: "", keyFrames: 0, pliSent: 0, firSent: 0, packetsLost: 0, pliReceived: 0, firReceived: 0, keyFramesEncoded: 0 },
    };
    const report = await pc.getStats();
    report.forEach((r) => {
      if (r.type === "outbound-rtp" && r.kind === "audio") out.bytesSent += r.bytesSent ?? 0;
      if (r.type === "inbound-rtp" && r.kind === "audio") {
        out.bytesReceived += r.bytesReceived ?? 0;
        out.packetsReceived += r.packetsReceived ?? 0;
        out.packetsLost += r.packetsLost ?? 0;
        out.jitterMs = Math.round((r.jitter ?? 0) * 1000);
        const codec = r.codecId ? report.get(r.codecId) : null;
        if (codec) out.codec = `${codec.mimeType} ${codec.clockRate / 1000} kHz`;
      }
      if (r.type === "outbound-rtp" && r.kind === "video") {
        out.video.bytesSent += r.bytesSent ?? 0;
        out.video.framesSent += r.framesSent ?? 0;
        out.video.pliReceived += r.pliCount ?? 0;
        out.video.firReceived += r.firCount ?? 0; // Asterisk relays a receiver's PLI to the sender as an RTCP FIR
        out.video.keyFramesEncoded += r.keyFramesEncoded ?? 0;
      }
      if (r.type === "inbound-rtp" && r.kind === "video") {
        out.video.bytesReceived += r.bytesReceived ?? 0;
        out.video.framesDecoded += r.framesDecoded ?? 0;
        out.video.keyFrames += r.keyFramesDecoded ?? 0; // diagnostics for the e2e video checks (keyframe requests through Asterisk)
        out.video.pliSent += r.pliCount ?? 0;
        out.video.firSent += r.firCount ?? 0;
        out.video.packetsLost += r.packetsLost ?? 0;
        out.video.frameWidth = r.frameWidth ?? out.video.frameWidth;
        const vc = r.codecId ? report.get(r.codecId) : null;
        if (vc) out.video.codec = vc.mimeType;
      }
      if (r.type === "candidate-pair" && r.nominated && r.state === "succeeded") {
        out.rttMs = r.currentRoundTripTime === undefined ? 0 : Math.max(1, Math.round(r.currentRoundTripTime * 1000)); // 0 means unknown; a sub-millisecond loopback path counts as 1
        const l = report.get(r.localCandidateId);
        const rem = report.get(r.remoteCandidateId);
        if (l) out.localCandidate = `${l.candidateType} ${l.address ?? ""}:${l.port}`;
        if (rem) out.remoteCandidate = `${rem.candidateType} ${rem.address ?? ""}:${rem.port}`;
      }
    });
    return out;
  }
}

/** Short title for the status line; the longer "what to do" hint goes in endHint. */
function describe(code: number, reason: string, ringing = false): { endReason: string; endHint?: string } {
  const e = humanSipError(code, reason, ringing);
  return { endReason: e.title, endHint: e.fix };
}

export const phone = new PhoneEngine();
bindAudio(
  {
    setMediaPrefs: (p) => phone.setMediaPrefs(p),
    setRemoteAudioProcessor: (fn) => phone.setRemoteAudioProcessor(fn),
    applyAudioConstraints: () => phone.applyAudioConstraints(),
    applySendBitrate: (bps) => phone.applySendBitrate(bps),
    refreshRemoteAudio: () => phone.refreshRemoteAudio(),
    onAnswered: (fn) => void events.on("answered", () => fn()),
    onHeld: (fn) => void events.on("held", (_c, h) => fn(h)),
    onEnded: (fn) => void events.on("ended", (_c, s) => fn(!s.failed || s.durationS > 0)),
    liveCalls: () => phone["entries"].size,
  },
  { connect: connectTone, disconnect: disconnectTone, hold: holdTone },
);
// merge: tones.ts already registered window.dialdeck.ringtone()
Object.assign(window as unknown as { dialdeck: PhoneEngine }, { dialdeck: Object.assign(phone, (window as unknown as { dialdeck?: object }).dialdeck ?? {}) });
