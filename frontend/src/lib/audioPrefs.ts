// Audio processing and call-audio preferences (this browser, localStorage): echo cancellation, noise suppression, auto gain,
// Low bandwidth, call tones, remote volume / mono / balance. Pure mapping functions plus a tiny store; the engine wiring
// is `bindAudio` (called once from phone/engine.ts) so this file never imports the engine.
import { useSyncExternalStore } from "react";
import type { MediaPrefs } from "../phone/hooks";
import { type RemoteSettings, remoteAudioProcessor, setRemoteSettings } from "./audioGraph";

export type AudioPrefs = {
  ec: boolean; // #109 echo cancellation
  ns: boolean; // #109 noise suppression
  agc: boolean; // #109 auto gain control
  lowBandwidth: boolean; // #111
  tones: boolean; // #121 connect / disconnect / hold tones
  volume: number; // #112 remote gain, percent 0..200
  mono: boolean; // #180 down-mix the far end to mono
  balance: number; // #180 -1 (left) .. 1 (right)
};

export const DEFAULT_AUDIO: AudioPrefs = { ec: true, ns: true, agc: true, lowBandwidth: false, tones: true, volume: 100, mono: false, balance: 0 };
const KEY = "dialdeck.audio";
const listeners = new Set<() => void>();

const clamp = (n: unknown, lo: number, hi: number, d: number) => {
  const v = Number(n);
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : d;
};

export function sanitizeAudio(raw: unknown): AudioPrefs {
  const o = (raw && typeof raw === "object" ? raw : {}) as Partial<AudioPrefs>;
  return {
    ec: o.ec !== false,
    ns: o.ns !== false,
    agc: o.agc !== false,
    lowBandwidth: o.lowBandwidth === true,
    tones: o.tones !== false,
    volume: Math.round(clamp(o.volume, 0, 200, 100)),
    mono: o.mono === true,
    balance: Math.round(clamp(o.balance, -1, 1, 0) * 100) / 100,
  };
}

let music = false; // Music mode: for the current call only, never stored
let version = 0; // snapshot for useSyncExternalStore
let cache = (() => {
  try {
    return sanitizeAudio(JSON.parse(localStorage.getItem(KEY) || "{}"));
  } catch {
    return { ...DEFAULT_AUDIO };
  }
})();

export const getAudioPrefs = () => cache;
export const getMusicMode = () => music;
const emit = () => {
  version++;
  listeners.forEach((fn) => fn());
};
const sub = (fn: () => void) => {
  listeners.add(fn);
  return () => void listeners.delete(fn);
};

export function setAudioPrefs(patch: Partial<AudioPrefs>) {
  cache = sanitizeAudio({ ...cache, ...patch });
  try {
    localStorage.setItem(KEY, JSON.stringify(cache));
  } catch {
    /* ignore */
  }
  emit();
}
export function setMusicMode(on: boolean) {
  music = on;
  emit();
}
export function useAudioPrefs(): AudioPrefs & { music: boolean } {
  useSyncExternalStore(sub, () => version);
  return { ...cache, music };
}

/** getUserMedia / applyConstraints audio constraints. Music mode turns all processing off. */
export function audioConstraints(p: Pick<AudioPrefs, "ec" | "ns" | "agc">, musicMode = false): MediaTrackConstraints {
  if (musicMode) return { echoCancellation: false, noiseSuppression: false, autoGainControl: false };
  return { echoCancellation: p.ec, noiseSuppression: p.ns, autoGainControl: p.agc };
}

/** Opus fmtp for the SDP (see modifyOpusFmtp). Music wins over Low bandwidth: it is an explicit choice for this call. */
export function opusParams(p: Pick<AudioPrefs, "lowBandwidth">, musicMode = false): MediaPrefs["opus"] {
  if (musicMode) return { maxAvgBitrate: 128000, fec: false, dtx: false };
  if (p.lowBandwidth) return { maxAvgBitrate: 16000, fec: true, dtx: true };
  return undefined;
}

export function mediaPrefsFor(p: AudioPrefs, musicMode = false): MediaPrefs {
  return { audio: audioConstraints(p, musicMode), opus: opusParams(p, musicMode) };
}

/** #111: suggest Low bandwidth when the browser asks for less data or reports a slow network. */
export function lowBandwidthSuggested(conn: { saveData?: boolean; effectiveType?: string } | undefined | null): boolean {
  if (!conn) return false;
  return conn.saveData === true || ["slow-2g", "2g", "3g"].includes(conn.effectiveType ?? "");
}
export const networkSuggestsLowBandwidth = () => lowBandwidthSuggested((navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } }).connection);

export const remoteSettings = (p: AudioPrefs): RemoteSettings => ({ gain: p.volume / 100, mono: p.mono, balance: p.balance });

/** What bindAudio needs from the engine (structural, so there is no import cycle). */
export type AudioHost = {
  setMediaPrefs(p: MediaPrefs): void;
  setRemoteAudioProcessor(fn: ((s: MediaStream) => MediaStream | null) | null): void;
  applyAudioConstraints(): Promise<void>;
  onAnswered(fn: () => void): void;
  onHeld(fn: (held: boolean) => void): void;
  onEnded(fn: (answered: boolean) => void): void;
  liveCalls(): number; // calls still up after the one that just ended
};
export type ToneSet = { connect(): void; disconnect(): void; hold(on: boolean): void };

/** Wire the preferences into the engine: media prefs for the next call, live constraints, the remote graph and the tones. */
export function bindAudio(host: AudioHost, tones: ToneSet) {
  let last = "";
  const push = () => {
    const mp = mediaPrefsFor(cache, music);
    const key = JSON.stringify(mp.audio);
    host.setMediaPrefs(mp);
    setRemoteSettings(remoteSettings(cache));
    if (key !== last) {
      last = key;
      void host.applyAudioConstraints();
    }
  };
  push();
  host.setRemoteAudioProcessor(remoteAudioProcessor);
  sub(push);
  host.onAnswered(() => cache.tones && tones.connect());
  host.onHeld((held) => cache.tones && tones.hold(held));
  host.onEnded((answered) => {
    if (host.liveCalls() === 0 && music) setMusicMode(false); // Music mode is for one call
    if (cache.tones && answered) tones.disconnect();
  });
}
