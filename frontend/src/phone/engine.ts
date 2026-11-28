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
  SessionState,
  UserAgent,
  Web,
} from "sip.js";
import { create } from "zustand";
import { api, type WebRtcSession } from "../api";
import { closeCallNotifications, showCallNotification } from "../lib/push";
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
  endReason?: string;
};

export type Recent = {
  direction: "in" | "out";
  remote: string;
  remoteName: string;
  at: number;
  seconds: number;
  answered: boolean;
  profileId: number;
};

export type LogEntry = { t: number; msg: string };

type PhoneState = {
  profileId: number | null;
  reg: RegState;
  regError: string;
  call: Call | null;
  recents: Recent[];
  log: LogEntry[]; // recent phone events, shown in the diagnostics screen
};

const RECENTS_KEY = "dialdeck.recents";
const loadRecents = (): Recent[] => {
  try {
    return JSON.parse(localStorage.getItem(RECENTS_KEY) || "[]");
  } catch {
    return [];
  }
};

export const usePhone = create<PhoneState>(() => ({
  profileId: null,
  reg: "off",
  regError: "",
  call: null,
  recents: loadRecents(),
  log: [],
}));

export function logEvent(msg: string) {
  usePhone.setState((s) => ({ log: [...s.log.slice(-199), { t: Date.now(), msg }] }));
}

const set = (s: Partial<PhoneState>) => {
  const prev = usePhone.getState();
  if (s.reg && s.reg !== prev.reg) logEvent(`registration: ${prev.reg} → ${s.reg}${s.regError ? ` (${s.regError})` : ""}`);
  if (s.call && s.call.state !== prev.call?.state) logEvent(`call ${s.call.direction} ${s.call.remote}: ${s.call.state}${s.call.endReason ? ` (${s.call.endReason})` : ""}`);
  usePhone.setState(s);
};
const patchCall = (c: Partial<Call>) => {
  const call = usePhone.getState().call;
  if (call) set({ call: { ...call, ...c } });
};

const AUDIO_ONLY = { constraints: { audio: true, video: false } };

/** Strip formatting from a typed number: "(555) 123-4567" → "5551234567". */
export function cleanNumber(input: string): string {
  const s = input.trim().replace(/^sip:/i, "").split("@")[0];
  return s.replace(/[\s().\- ]/g, "").replace(/[^0-9a-zA-Z+*#]/g, "");
}

class PhoneEngine {
  private ua: UserAgent | null = null;
  private registerer: Registerer | null = null;
  private session: Session | null = null;
  private creds: WebRtcSession | null = null;
  private wanted = false;
  private reconnectTimer: number | null = null;
  private reconnectDelay = 1000;
  private audio: HTMLAudioElement;
  private lastCredsFetch = 0;

  constructor() {
    this.audio = document.createElement("audio");
    this.audio.autoplay = true;
    this.audio.setAttribute("playsinline", "");
    document.body.appendChild(this.audio);
    window.addEventListener("online", () => this.wanted && this.reconnectNow());
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible" && this.wanted && usePhone.getState().reg !== "registered") {
        this.reconnectNow();
      }
    });
  }

  // ---- registration ----------------------------------------------------------------------

  /** Register on a profile. `force` re-fetches credentials (after a 401, a server restart, or a profile save). */
  async connect(profileId: number, force = false) {
    if (!force && this.ua && usePhone.getState().profileId === profileId && usePhone.getState().reg !== "failed") return;
    if (this.session) return; // never tear down a live call
    await this.disconnect();
    this.wanted = true;
    set({ profileId, reg: "connecting", regError: "" });
    try {
      this.lastCredsFetch = Date.now();
      this.creds = await api.get<WebRtcSession>(`/api/profiles/${profileId}/webrtc`);
    } catch (e) {
      set({ reg: "failed", regError: `Couldn't start the phone: ${(e as Error).message}` });
      return;
    }
    const c = this.creds;
    const wsUrl = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${c.ws_path}`;
    const ua = new UserAgent({
      uri: UserAgent.makeURI(`sip:${c.username}@${c.domain}`),
      authorizationUsername: c.username,
      authorizationPassword: c.password,
      displayName: c.display_name,
      transportOptions: { server: wsUrl, keepAliveInterval: 25 },
      sessionDescriptionHandlerFactoryOptions: {
        iceGatheringTimeout: 1000,
        peerConnectionConfiguration: { iceServers: c.ice_servers },
      },
      logLevel: "warn",
      delegate: {
        onInvite: (inv) => this.onInvite(inv),
        onDisconnect: (err) => {
          if (!this.wanted) return;
          set({ reg: "connecting", regError: err ? "Connection lost, reconnecting…" : "" });
          this.scheduleReconnect();
        },
        onConnect: () => {
          this.reconnectDelay = 1000;
        },
      },
    });
    this.ua = ua;
    this.registerer = new Registerer(ua, { expires: 300 });
    this.registerer.stateChange.addListener((s) => {
      if (s === RegistererState.Registered) set({ reg: "registered", regError: "" });
      else if (s === RegistererState.Unregistered && this.wanted && usePhone.getState().reg === "registered")
        set({ reg: "connecting" });
    });
    try {
      await ua.start();
      await this.register();
    } catch (e) {
      set({ reg: "failed", regError: `Can't reach the phone server: ${(e as Error).message}` });
      this.scheduleReconnect();
    }
  }

  private async register() {
    await this.registerer?.register({
      requestDelegate: {
        onReject: (res) => {
          const code = res.message.statusCode;
          const pid = usePhone.getState().profileId;
          if ((code === 401 || code === 403) && pid && Date.now() - this.lastCredsFetch > 15000) {
            // Credentials changed (server restart / profile saved elsewhere): fetch fresh ones.
            logEvent(`registration ${code}: refreshing credentials`);
            void this.connect(pid, true);
            return;
          }
          set({
            reg: "failed",
            regError:
              code === 401 || code === 403
                ? "The phone server refused this browser. Reload the page."
                : `Registration failed: ${code} ${res.message.reasonPhrase}`,
          });
        },
      },
    });
  }

  private scheduleReconnect() {
    if (this.reconnectTimer !== null || !this.wanted) return;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      void this.reconnectNow();
    }, this.reconnectDelay);
    this.reconnectDelay = Math.min(this.reconnectDelay * 2, 30000);
  }

  private async reconnectNow() {
    if (!this.ua || !this.wanted) return;
    logEvent("reconnecting websocket");
    try {
      if (!this.ua.isConnected()) await this.ua.reconnect();
      await this.register();
    } catch {
      this.scheduleReconnect();
    }
  }

  async disconnect() {
    this.wanted = false;
    if (this.reconnectTimer !== null) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    this.hangup();
    try {
      await this.registerer?.unregister();
    } catch {
      /* already gone */
    }
    try {
      await this.ua?.stop();
    } catch {
      /* ignore */
    }
    this.ua = null;
    this.registerer = null;
    set({ reg: "off", profileId: null, regError: "" });
  }

  // ---- calls -------------------------------------------------------------------------------

  get wsUrl() {
    return this.creds ? `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${this.creds.ws_path}` : "";
  }

  get iceServers() {
    return this.creds?.ice_servers ?? [];
  }

  get uaConnected() {
    return this.ua?.isConnected() ?? false;
  }

  async dial(input: string) {
    unlockAudio();
    const number = cleanNumber(input);
    if (!number || !this.ua || !this.creds || this.session) return;
    const target = UserAgent.makeURI(`sip:${encodeURIComponent(number)}@${this.creds.domain}`);
    if (!target) return;
    const inviter = new Inviter(this.ua, target, { sessionDescriptionHandlerOptions: AUDIO_ONLY });
    this.track(inviter, { direction: "out", remote: number, remoteName: "", state: "dialing" });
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
          onReject: (res) => patchCall({ endReason: describe(res.message.statusCode ?? 0, res.message.reasonPhrase ?? "") }),
        },
      });
    } catch (e) {
      const msg = (e as Error).message || "";
      patchCall({
        endReason: /permission|NotAllowed/i.test(msg) ? "Microphone blocked. Allow it in your browser settings." : msg,
      });
    }
  }

  private onInvite(inv: Invitation) {
    if (this.session) {
      void inv.reject({ statusCode: 486 });
      return;
    }
    const id = inv.remoteIdentity;
    this.track(inv, {
      direction: "in",
      remote: id.uri.user ?? "",
      remoteName: id.displayName && id.displayName !== id.uri.user ? id.displayName : "",
      state: "incoming",
    });
    startRingtone();
    if (document.visibilityState !== "visible") {
      const c = usePhone.getState().call;
      void showCallNotification(c?.remoteName || c?.remote || "Incoming call", `Incoming call${c?.remoteName ? ` · ${c.remote}` : ""}. Tap to answer`);
    }
  }

  async answer() {
    unlockAudio();
    stopTones();
    const s = this.session;
    if (s instanceof Invitation && s.state === SessionState.Initial) {
      try {
        await s.accept({ sessionDescriptionHandlerOptions: AUDIO_ONLY });
      } catch (e) {
        patchCall({ endReason: `Couldn't answer: ${(e as Error).message}` });
      }
    }
  }

  hangup() {
    const s = this.session;
    if (!s) return;
    stopTones();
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

  private track(s: Session, call: Omit<Call, "startedAt" | "muted" | "held">) {
    this.session = s;
    set({ call: { ...call, startedAt: null, muted: false, held: false } });
    s.stateChange.addListener((state) => {
      if (state === SessionState.Established || state === SessionState.Terminated) void closeCallNotifications();
      if (state === SessionState.Established) {
        stopTones();
        this.attachAudio(s);
        patchCall({ state: "active", startedAt: Date.now() });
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
    pc.getReceivers().forEach((r) => r.track && stream.addTrack(r.track));
    this.audio.srcObject = stream;
    void this.audio.play().catch(() => {});
  }

  private finish() {
    const call = usePhone.getState().call;
    this.session = null;
    this.audio.srcObject = null;
    if (!call) return;
    const recent: Recent = {
      direction: call.direction,
      remote: call.remote,
      remoteName: call.remoteName,
      at: Date.now(),
      seconds: call.startedAt ? Math.round((Date.now() - call.startedAt) / 1000) : 0,
      answered: call.startedAt !== null,
      profileId: usePhone.getState().profileId ?? 0,
    };
    const recents = [recent, ...usePhone.getState().recents].slice(0, 100);
    try {
      localStorage.setItem(RECENTS_KEY, JSON.stringify(recents));
    } catch {
      /* ignore */
    }
    set({ call: { ...call, state: "ended" }, recents });
    window.setTimeout(() => {
      if (usePhone.getState().call?.state === "ended") set({ call: null });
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
      .forEach((s) => s.track && (s.track.enabled = !muted && !call.held));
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
            .forEach((x) => x.track && (x.track.enabled = !held && !call.muted));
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
(window as unknown as { dialdeck: PhoneEngine }).dialdeck = phone;
