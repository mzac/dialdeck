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
import { transferSession } from "../components/TransferSheet";
import { api, ApiError, type WebRtcSession } from "../api";
import { getDevice, micConstraints, onDeviceChange, sinkTo } from "../lib/audioDevices";
import { displayName } from "../lib/contacts";
import {
  cameraConstraints,
  cameraMessage,
  canVideo,
  getCamera,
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
import { clearMediaSession, holdWake, releaseWake, setMediaSession } from "../lib/wake";
import { useApp } from "../store";
import { startRingback, startRingtone, stopTones, unlockAudio } from "./tones";

export type RegState = "off" | "connecting" | "registered" | "failed";
export type CallState = "dialing" | "ringing" | "incoming" | "active" | "ended";

export type Call = {
  direction: "in" | "out";
  remote: string;
  remoteName: string;
  state: CallState;
  startedAt: number | null; // when answered
  muted: boolean;
  held: boolean;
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
};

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
  call: Call | null;
  recents: Recent[];
  log: LogEntry[]; // recent phone events, shown in the diagnostics screen
  dnd: boolean; // do not disturb: reject incoming calls
  notice: string; // transient banner, e.g. a call missed while on another call
  videoByProfile: Record<number, boolean>; // profile has "Video calls" enabled (from /webrtc)
};

const RECENTS_KEY = "dialdeck.recents";
const DND_KEY = "dialdeck.dnd";
const loadRecents = (): Recent[] => {
  try {
    return JSON.parse(localStorage.getItem(RECENTS_KEY) || "[]");
  } catch {
    return [];
  }
};
const loadDnd = () => {
  try {
    return localStorage.getItem(DND_KEY) === "1";
  } catch {
    return false;
  }
};

export const usePhone = create<PhoneState>(() => ({
  profileId: null,
  reg: "off",
  regError: "",
  regByProfile: {},
  call: null,
  recents: loadRecents(),
  log: [],
  dnd: loadDnd(),
  notice: "",
  videoByProfile: {},
}));

export function logEvent(msg: string) {
  usePhone.setState((s) => ({ log: [...s.log.slice(-199), { t: Date.now(), msg }] }));
}

const set = (s: Partial<PhoneState>) => {
  const prev = usePhone.getState();
  if (s.call && s.call.state !== prev.call?.state) logEvent(`call ${s.call.direction} ${s.call.remote}: ${s.call.state}${s.call.endReason ? ` (${s.call.endReason})` : ""}`);
  usePhone.setState(s);
};
const patchCall = (c: Partial<Call>) => {
  const call = usePhone.getState().call;
  if (call) set({ call: { ...call, ...c } });
};

const lineLabel = (pid: number) => useApp.getState().profiles.find((p) => p.id === pid)?.label ?? "";

/** Strip formatting from a typed or pasted number: "tel:(555) 123-4567" → "5551234567". */
export function cleanNumber(input: string): string {
  const s = input.trim().replace(/^(sip|tel):/i, "").split("@")[0];
  return s.replace(/[\s().\- ]/g, "").replace(/[^0-9a-zA-Z+*#]/g, "");
}

const noVideoNotice = "The other side doesn't support video";
const isRecv = (d: RTCRtpTransceiverDirection | null | undefined) => d === "sendrecv" || d === "recvonly";
const isSend = (d: RTCRtpTransceiverDirection | null | undefined) => d === "sendrecv" || d === "sendonly";

const micMessage = (e: unknown) => {
  const msg = (e as Error).message || "";
  return /permission|NotAllowed/i.test(msg) ? "Microphone blocked. Allow it in your browser settings." : msg;
};

/** The default SIP.js media handler, with video SDPs trimmed to fit Asterisk's 4000-byte WebSocket message limit. */
const slimFactory: SessionDescriptionHandlerFactory = (session, options) => {
  const sdh = Web.defaultSessionDescriptionHandlerFactory()(session, options);
  const getDescription = sdh.getDescription.bind(sdh);
  sdh.getDescription = async (o, m) => {
    const d = await getDescription(o, m);
    return { ...d, body: slimVideoSdp(d.body) };
  };
  return sdh;
};

/** One browser registration per enabled profile. */
type Leg = {
  profileId: number;
  ua: UserAgent | null;
  registerer: Registerer | null;
  creds: WebRtcSession | null;
  timer: number | null;
  delay: number;
  lastCredsFetch: number;
  stopped: boolean;
};

class PhoneEngine {
  private legs = new Map<number, Leg>();
  private gens = new Map<number, number>(); // per-profile connect() generation
  private activeId: number | null = null;
  private session: Session | null = null;
  private sessionLeg: number | null = null;
  private audio: HTMLAudioElement;
  private elsewhere = false; // the CANCEL said another device answered
  private localEnd = false; // we hung up / declined ourselves
  private noticeTimer: number | null = null;
  private retryAudio: { number: string; profileId: number } | null = null; // video INVITE refused: redial audio-only
  private seenVideo = new Set<MediaStreamTrack>();
  private ownTracks = new Set<MediaStreamTrack>(); // cameras we opened ourselves (SIP.js won't stop these)
  private videoTimer: number | null = null;
  private wantedVideo = false; // we offered/answered with video and expect it to be negotiated
  private videoSince = 0; // when remote video was first negotiated on this call
  private everFlowed = false;
  private lastFrames = 0;
  private lastFrameAt = 0;
  private remoteStreamCache: MediaStream | null = null;
  /** Set by a notification's Answer action: answer the next call on this account that arrives before `until`. */
  autoAnswer: { profileId: number; until: number } | null = null;

  constructor() {
    this.audio = document.createElement("audio");
    this.audio.autoplay = true;
    this.audio.setAttribute("playsinline", "");
    document.body.appendChild(this.audio);
    const route = () => void sinkTo(this.audio, getDevice("speaker"));
    route();
    onDeviceChange(route);
    onCameraChange(() => void this.cameraDeviceChanged());
    window.addEventListener("online", () => this.legs.forEach((l) => void this.reconnectNow(l)));
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState !== "visible") return;
      this.legs.forEach((l) => {
        if (usePhone.getState().regByProfile[l.profileId]?.reg !== "registered") void this.reconnectNow(l);
      });
    });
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
      if (!enabledIds.includes(id) && this.sessionLeg !== id) void this.cancelLeg(id);
    }
  }

  /** (Re-)register one profile. `force` re-fetches credentials (after a 401, a server restart, or a profile save). */
  async connect(profileId: number, force = false) {
    const existing = this.legs.get(profileId);
    if (existing && !force && usePhone.getState().regByProfile[profileId]?.reg !== "failed") return;
    if (this.session && this.sessionLeg === profileId) return; // never tear down a live call
    // Generation counter: concurrent connect() calls for one profile must not each create a UserAgent.
    // Only the newest call may proceed after an await; older ones bail out (and their leg is stopped).
    const gen = (this.gens.get(profileId) ?? 0) + 1;
    this.gens.set(profileId, gen);
    await this.stopLeg(profileId);
    if (this.gens.get(profileId) !== gen) return; // superseded while stopping the old leg
    const leg: Leg = { profileId, ua: null, registerer: null, creds: null, timer: null, delay: 1000, lastCredsFetch: Date.now(), stopped: false };
    this.legs.set(profileId, leg);
    this.setLeg(profileId, "connecting");
    try {
      leg.creds = await api.get<WebRtcSession>(`/api/profiles/${profileId}/webrtc`);
    } catch (e) {
      if (!leg.stopped) this.setLeg(profileId, "failed", `Couldn't start the phone: ${(e as Error).message}`);
      return;
    }
    if (leg.stopped || this.gens.get(profileId) !== gen) return;
    const c = leg.creds;
    usePhone.setState((st) => ({ videoByProfile: { ...st.videoByProfile, [profileId]: !!c.video } }));
    const wsUrl = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${c.ws_path}`;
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
          if (leg.stopped) return;
          this.setLeg(profileId, "connecting", err ? "Connection lost, reconnecting…" : "");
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
      if (s === RegistererState.Registered) this.setLeg(profileId, "registered");
      else if (s === RegistererState.Unregistered && usePhone.getState().regByProfile[profileId]?.reg === "registered")
        this.setLeg(profileId, "connecting");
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
      this.setLeg(profileId, "failed", `Can't reach the phone server: ${(e as Error).message}`);
      void this.retryOrLogout(leg, true);
    }
  }

  private async register(leg: Leg) {
    await leg.registerer?.register({
      requestDelegate: {
        onReject: (res) => {
          const code = res.message.statusCode;
          if ((code === 401 || code === 403) && Date.now() - leg.lastCredsFetch > 15000) {
            // Credentials changed (server restart / profile saved elsewhere): fetch fresh ones.
            logEvent(`registration ${code}: refreshing credentials`);
            void this.connect(leg.profileId, true);
            return;
          }
          this.setLeg(
            leg.profileId,
            "failed",
            code === 401 || code === 403
              ? "The phone server refused this browser. Reload the page."
              : `Registration failed: ${code} ${res.message.reasonPhrase}`,
          );
        },
      },
    });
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
    if (!leg.ua || leg.stopped) return;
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
    this.hangup();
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
    return c ? `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${c.ws_path}` : "";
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

  private mediaOptions(video: boolean) {
    const base = micConstraints();
    return {
      constraints: { ...base, video: video ? cameraConstraints() : false },
      ...(video && isSafari() ? { sessionDescriptionHandlerModifiers: [preferH264] } : {}),
    };
  }

  async dial(input: string, profileId?: number, opts?: { video?: boolean }) {
    unlockAudio();
    const number = cleanNumber(input);
    const leg = profileId !== undefined ? this.legs.get(profileId) : this.activeLeg;
    if (!number || !leg?.ua || !leg.creds || this.session) return;
    const target = UserAgent.makeURI(`sip:${encodeURIComponent(number)}@${leg.creds.domain}`);
    if (!target) return;
    let video = !!opts?.video && this.videoAvailable(leg.profileId);
    if (video) {
      const bad = await this.probeCamera();
      if (bad) {
        this.notify(`${bad} Calling with audio only.`);
        video = false;
      }
      if (this.session) return; // another call started while the permission prompt was open
    }
    const o = this.mediaOptions(video);
    const inviter = new Inviter(leg.ua, target, {
      sessionDescriptionHandlerOptions: o,
      ...(o.sessionDescriptionHandlerModifiers ? { sessionDescriptionHandlerModifiers: o.sessionDescriptionHandlerModifiers } : {}),
    });
    this.track(inviter, { direction: "out", remote: number, remoteName: "", state: "dialing" }, leg.profileId);
    if (video) patchCall({ camera: true });
    this.wantedVideo = video;
    try {
      await inviter.invite({
        requestDelegate: {
          onProgress: (res) => {
            if (res.message.statusCode === 180 || res.message.statusCode === 183) {
              patchCall({ state: "ringing" });
              if (!res.message.body) startRingback();
              else stopTones();
            }
          },
          onReject: (res) => {
            const code = res.message.statusCode ?? 0;
            if (video && (code === 488 || code === 415)) this.retryAudio = { number, profileId: leg.profileId };
            else if (code !== 487) patchCall({ endReason: describe(code, res.message.reasonPhrase ?? "") });
          },
        },
      });
    } catch (e) {
      if (!this.localEnd) patchCall({ endReason: micMessage(e) });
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
    if (usePhone.getState().call?.state === "ended") set({ call: null });
  }

  setDnd(on: boolean) {
    try {
      localStorage.setItem(DND_KEY, on ? "1" : "0");
    } catch {
      /* ignore */
    }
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
    const recents = [{ ...r, at: Date.now() }, ...usePhone.getState().recents].slice(0, 100);
    try {
      localStorage.setItem(RECENTS_KEY, JSON.stringify(recents));
    } catch {
      /* ignore */
    }
    usePhone.setState({ recents });
  }

  autoAnswerNext(profileId: number, timeoutMs = 10000) {
    const c = usePhone.getState().call;
    if (c && c.state === "incoming" && c.profileId === profileId && !usePhone.getState().dnd) {
      void this.answer(); // it is already ringing here
      return;
    }
    this.autoAnswer = { profileId, until: Date.now() + timeoutMs };
  }

  private onInvite(inv: Invitation, leg: Leg) {
    const id = inv.remoteIdentity;
    const remote = id.uri.user ?? "";
    const remoteName = id.displayName && id.displayName !== id.uri.user ? id.displayName : "";
    const missed = { direction: "in" as const, remote, remoteName, seconds: 0, answered: false, profileId: leg.profileId };
    if (this.session) {
      // Only one call at a time: tell the caller we're busy, but don't lose track of it.
      void inv.reject({ statusCode: 486 });
      this.addRecent({ ...missed, note: "Busy on another call" });
      this.notify(`Missed call from ${displayName(remote, remoteName) || remote || "unknown"} while you were on a call`);
      return;
    }
    if (usePhone.getState().dnd) {
      void inv.reject({ statusCode: 486 });
      this.addRecent({ ...missed, note: "Do not disturb" });
      logEvent(`do not disturb: rejected call from ${remote}`);
      return;
    }
    inv.delegate = {
      onCancel: (cancel) => {
        // Asterisk adds "Reason: Q.850;cause=26;text=..." when another device on the account answered.
        const reason = cancel.request.getHeader("Reason") ?? "";
        if (/cause=26|completed elsewhere/i.test(reason)) this.elsewhere = true;
      },
    };
    this.track(inv, { direction: "in", remote, remoteName, state: "incoming" }, leg.profileId);
    if (sdpHasVideo(inv.request.body) && this.videoAvailable(leg.profileId)) patchCall({ videoOffered: true });
    const aa = this.autoAnswer;
    if (aa && aa.profileId === leg.profileId && Date.now() < aa.until) {
      // DND and busy calls returned above, so only a free line gets here.
      this.autoAnswer = null;
      void this.answer(); // notification/keyboard answers never switch the camera on by surprise
      return;
    }
    startRingtone(remote);
    if (document.visibilityState !== "visible") {
      const c = usePhone.getState().call;
      const who = c ? displayName(c.remote, c.remoteName) : "";
      void showCallNotification(who || c?.remote || "Incoming call", `Incoming call${who && c && who !== c.remote ? ` · ${c.remote}` : ""}. Tap to answer`);
    }
  }

  async answer(opts?: { video?: boolean }) {
    unlockAudio();
    stopTones();
    const s = this.session;
    if (s instanceof Invitation && s.state === SessionState.Initial) {
      let video = !!opts?.video && !!usePhone.getState().call?.videoOffered;
      if (video) {
        const bad = await this.probeCamera();
        if (bad) {
          this.notify(`${bad} Answering with audio only.`);
          video = false;
        }
      }
      if (this.session !== s || s.state !== SessionState.Initial) return; // caller hung up during the prompt
      try {
        const o = this.mediaOptions(video);
        if (video) patchCall({ camera: true });
        this.wantedVideo = video;
        await s.accept({ sessionDescriptionHandlerOptions: o, ...(o.sessionDescriptionHandlerModifiers ? { sessionDescriptionHandlerModifiers: o.sessionDescriptionHandlerModifiers } : {}) });
      } catch (e) {
        patchCall({ endReason: `Couldn't answer: ${micMessage(e)}` });
      }
    }
  }

  /** Stop the ringtone, vibration and notification on this device only. The call is not rejected: other devices keep
   * ringing and it can still be answered or declined here. */
  silence() {
    if (usePhone.getState().call?.state !== "incoming") return;
    stopTones();
    void closeCallNotifications();
    patchCall({ silenced: true });
    logEvent("ringing silenced");
  }

  hangup() {
    const s = this.session;
    if (!s) return;
    stopTones();
    this.localEnd = true;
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

  private track(s: Session, call: Pick<Call, "direction" | "remote" | "remoteName" | "state">, profileId: number) {
    this.session = s;
    this.sessionLeg = profileId;
    this.elsewhere = false;
    this.localEnd = false;
    set({ call: { ...call, startedAt: null, muted: false, held: false, profileId, line: lineLabel(profileId) } });
    holdWake();
    setMediaSession(displayName(call.remote, call.remoteName) || call.remote || "DialDeck call", { hangup: () => this.hangup(), mute: () => this.toggleMute() });
    s.stateChange.addListener((state) => {
      if (state === SessionState.Established || state === SessionState.Terminated) void closeCallNotifications();
      if (state === SessionState.Established) {
        stopTones();
        this.attachAudio(s);
        patchCall({ state: "active", startedAt: Date.now() });
        this.startVideoWatch(s);
      } else if (state === SessionState.Terminated) {
        stopTones();
        this.finish();
      }
    });
  }

  private attachAudio(s: Session) {
    const pc = (s.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined)?.peerConnection;
    if (!pc) return;
    const stream = new MediaStream();
    pc.getReceivers().forEach((r) => r.track && r.track.kind === "audio" && stream.addTrack(r.track));
    this.audio.srcObject = stream;
    void sinkTo(this.audio, getDevice("speaker"));
    void this.audio.play().catch(() => {});
  }

  private finish() {
    const call = usePhone.getState().call;
    const retry = this.retryAudio;
    this.retryAudio = null;
    this.stopVideoWatch(); // before the session is dropped: needs its peer connection to release the camera
    this.session = null;
    this.sessionLeg = null;
    this.audio.srcObject = null;
    releaseWake();
    clearMediaSession();
    if (retry) {
      // The video INVITE was refused (488/415): try once more as a plain audio call.
      set({ call: null });
      this.notify("Video isn't available for this call. Calling with audio only.");
      void this.dial(retry.number, retry.profileId, { video: false });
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
      ...(this.elsewhere && !answered ? { answeredElsewhere: true } : {}),
      ...(call.direction === "in" && !answered && this.localEnd ? { declined: true } : {}),
    });
    set({ call: { ...call, state: "ended", camera: false, remoteVideo: false, vstate: "none", localStream: null, remoteStream: null } });
    // Normal hang-ups clear themselves; a failed call stays up (with its reason) until dismissed.
    window.setTimeout(() => {
      const c = usePhone.getState().call;
      if (c?.state === "ended" && !c.endReason) set({ call: null });
    }, 1500);
  }

  clearRecents() {
    try {
      localStorage.removeItem(RECENTS_KEY);
    } catch {
      /* ignore */
    }
    set({ recents: [] });
  }

  // ---- in-call controls ------------------------------------------------------------------------

  private pc(): RTCPeerConnection | undefined {
    return (this.session?.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined)?.peerConnection;
  }

  toggleMute() {
    const call = usePhone.getState().call;
    if (!call) return;
    const muted = !call.muted;
    this.pc()
      ?.getSenders()
      .forEach((s) => s.track && s.track.kind === "audio" && (s.track.enabled = !muted && !call.held));
    patchCall({ muted });
  }

  async toggleHold() {
    const s = this.session;
    const call = usePhone.getState().call;
    if (!s || !call || s.state !== SessionState.Established) return;
    const held = !call.held;
    s.sessionDescriptionHandlerOptionsReInvite = { hold: held } as Web.SessionDescriptionHandlerOptions;
    await s.invite({
      requestDelegate: {
        onAccept: () => {
          this.pc()
            ?.getSenders()
            .forEach((x) => x.track && (x.track.enabled = x.track.kind === "video" ? !held : !held && !call.muted));
          this.pc()
            ?.getReceivers()
            .forEach((x) => x.track && (x.track.enabled = !held));
          patchCall({ held });
        },
      },
    });
  }

  sendDtmf(tone: string) {
    const sdh = this.session?.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined;
    sdh?.sendDtmf(tone, { duration: 120, interToneGap: 70 });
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
      this.notify(noVideoNotice);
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
    pc.addEventListener("track", refresh);
    pc.addEventListener("signalingstatechange", () => pc.signalingState === "stable" && refresh());
    refresh();
    this.applyVideoParams();
    this.videoTimer = window.setInterval(() => void this.videoTick(), 1000);
  }

  private stopVideoWatch() {
    if (this.videoTimer !== null) clearInterval(this.videoTimer);
    this.videoTimer = null;
    this.stopCameras();
    this.wantedVideo = false;
    this.remoteStreamCache = null;
    this.videoSince = 0;
    this.everFlowed = false;
    this.lastFrames = 0;
    this.lastFrameAt = 0;
  }

  /** Stop every camera track this call opened, so the camera light goes off. */
  private stopCameras() {
    const stop = (t?: MediaStreamTrack | null) => {
      if (t && t.kind === "video") {
        this.seenVideo.add(t);
        t.stop();
      }
    };
    this.ownTracks.forEach(stop);
    this.ownTracks.clear();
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
    if (!call || call.state !== "active" || !call.remoteVideo || !vt) return;
    let frames = 0;
    try {
      const rep = await this.pc()!.getStats(vt.receiver.track);
      rep.forEach((r) => {
        if (r.type === "inbound-rtp" && r.kind === "video") frames += r.framesDecoded ?? 0;
      });
    } catch {
      return;
    }
    const now = Date.now();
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
      if (v === "none" && cur.camera) this.notify("No video from the other side. Staying on audio.");
    }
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
      this.ownTracks.add(t);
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

  /** Mid-call upgrade: add video to an audio call with a re-INVITE. Falls back to audio if the other side can't. */
  async startVideo() {
    const s = this.session;
    const call = usePhone.getState().call;
    if (!s || !call || s.state !== SessionState.Established || call.held) return;
    if (!this.videoAvailable(this.sessionLeg)) {
      this.notify("Video calls are off for this account. Turn them on under Accounts.");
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
      this.notify(noVideoNotice);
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
  async stats() {
    const pc = this.pc();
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
      video: { bytesSent: 0, bytesReceived: 0, framesDecoded: 0, framesSent: 0, frameWidth: 0, codec: "" },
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
      }
      if (r.type === "inbound-rtp" && r.kind === "video") {
        out.video.bytesReceived += r.bytesReceived ?? 0;
        out.video.framesDecoded += r.framesDecoded ?? 0;
        out.video.frameWidth = r.frameWidth ?? out.video.frameWidth;
        const vc = r.codecId ? report.get(r.codecId) : null;
        if (vc) out.video.codec = vc.mimeType;
      }
      if (r.type === "candidate-pair" && r.nominated && r.state === "succeeded") {
        out.rttMs = Math.round((r.currentRoundTripTime ?? 0) * 1000);
        const l = report.get(r.localCandidateId);
        const rem = report.get(r.remoteCandidateId);
        if (l) out.localCandidate = `${l.candidateType} ${l.address ?? ""}:${l.port}`;
        if (rem) out.remoteCandidate = `${rem.candidateType} ${rem.address ?? ""}:${rem.port}`;
      }
    });
    return out;
  }
}

function describe(code: number, reason: string): string {
  const known: Record<number, string> = {
    404: "Number not found",
    480: "Unavailable",
    486: "Busy",
    487: "Cancelled",
    488: "No common audio codec",
    503: "Service unavailable",
    603: "Declined",
  };
  return known[code] ?? `${code} ${reason}`;
}

export const phone = new PhoneEngine();
// merge: tones.ts already registered window.dialdeck.ringtone()
Object.assign(window as unknown as { dialdeck: PhoneEngine }, { dialdeck: Object.assign(phone, (window as unknown as { dialdeck?: object }).dialdeck ?? {}) });
