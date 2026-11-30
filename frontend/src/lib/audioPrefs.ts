// Audio processing and call-audio preferences (this browser, localStorage): echo cancellation, noise suppression, auto gain
// (per microphone), Low bandwidth, call tones, remote volume / mono / balance. Pure mapping functions plus a tiny store;
// the engine wiring is `bindAudio` (called once from phone/engine.ts) so this file never imports the engine.
import { useSyncExternalStore } from "react";
import type { MediaPrefs } from "../phone/hooks";
import { getDevice, onDeviceChange } from "./audioDevices";
import { isDefaultRemote, primeGraphContext, type RemoteSettings, releaseRemoteGraphs, remoteAudioProcessor, setGraphReadyHandler, setRemoteSettings } from "./audioGraph";

type Processing = { ec: boolean; ns: boolean; agc: boolean };
export type AudioPrefs = Processing & {
  dev: Record<string, Processing>; // #109 per microphone (key: device id, "" = system default); ec/ns/agc above are the fallback
  lowBandwidth: boolean; // #111
  tones: boolean; // #121 connect / disconnect / hold tones
  volume: number; // #112 remote gain, percent 0..200
  mono: boolean; // #180 down-mix the far end to mono
  balance: number; // #180 -1 (left) .. 1 (right)
};

export const DEFAULT_AUDIO: AudioPrefs = { ec: true, ns: true, agc: true, dev: {}, lowBandwidth: false, tones: true, volume: 100, mono: false, balance: 0 };
const KEY = "dialdeck.audio";
const MAX_DEVICES = 24;
const listeners = new Set<() => void>();

const clamp = (n: unknown, lo: number, hi: number, d: number) => {
  const v = Number(n);
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : d;
};
const proc = (o: Partial<Processing> | undefined): Processing => ({ ec: o?.ec !== false, ns: o?.ns !== false, agc: o?.agc !== false });

export function sanitizeAudio(raw: unknown): AudioPrefs {
  const o = (raw && typeof raw === "object" ? raw : {}) as Partial<AudioPrefs>;
  const dev: Record<string, Processing> = {};
  if (o.dev && typeof o.dev === "object") {
    for (const [k, v] of Object.entries(o.dev).slice(0, MAX_DEVICES)) if (v && typeof v === "object") dev[k] = proc(v);
  }
  return {
    ...proc(o),
    dev,
    lowBandwidth: o.lowBandwidth === true,
    tones: o.tones !== false,
    volume: Math.round(clamp(o.volume, 0, 200, 100)),
    mono: o.mono === true,
    balance: Math.round(clamp(o.balance, -1, 1, 0) * 100) / 100,
  };
}

/** The processing toggles for one microphone: its own entry, else the global default. */
export const processingFor = (p: AudioPrefs, mic: string): Processing => proc(p.dev[mic] ?? p);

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
onDeviceChange(emit); // another microphone: its own toggles apply

export function setAudioPrefs(patch: Partial<Omit<AudioPrefs, "dev">>) {
  const { ec, ns, agc, ...rest } = patch;
  const next: Partial<AudioPrefs> = { ...rest };
  if (ec !== undefined || ns !== undefined || agc !== undefined) {
    const mic = getDevice("mic");
    next.dev = { ...cache.dev, [mic]: proc({ ...processingFor(cache, mic), ...(ec !== undefined && { ec }), ...(ns !== undefined && { ns }), ...(agc !== undefined && { agc }) }) };
  }
  cache = sanitizeAudio({ ...cache, ...next });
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
/** Settings for the UI: processing toggles resolved for the current microphone. */
export function useAudioPrefs(): AudioPrefs & { music: boolean } {
  useSyncExternalStore(sub, () => version);
  return { ...cache, ...processingFor(cache, getDevice("mic")), music };
}

/** getUserMedia / applyConstraints audio constraints. Music mode turns all processing off. */
export function audioConstraints(p: Processing, musicMode = false): MediaTrackConstraints {
  if (musicMode) return { echoCancellation: false, noiseSuppression: false, autoGainControl: false };
  return { echoCancellation: p.ec, noiseSuppression: p.ns, autoGainControl: p.agc };
}

/** Opus fmtp for the SDP (see modifyOpusFmtp). Music wins over Low bandwidth: it is an explicit choice for this call. */
export function opusParams(p: Pick<AudioPrefs, "lowBandwidth">, musicMode = false): MediaPrefs["opus"] {
  if (musicMode) return { maxAvgBitrate: 128000, fec: false, dtx: false, stereo: true };
  if (p.lowBandwidth) return { maxAvgBitrate: 16000, fec: true, dtx: true };
  return undefined;
}

export function mediaPrefsFor(p: AudioPrefs, musicMode = false, mic = ""): MediaPrefs {
  return { audio: audioConstraints(processingFor(p, mic), musicMode), opus: opusParams(p, musicMode) };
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
  applySendBitrate(bps: number | undefined): void;
  refreshRemoteAudio(): void;
  onAnswered(fn: () => void): void;
  onHeld(fn: (held: boolean) => void): void;
  onEnded(fn: (answered: boolean) => void): void;
  liveCalls(): number; // calls still up after the one that just ended
};
export type ToneSet = { connect(): void; disconnect(): void; hold(on: boolean): void };

/** Wire the preferences into the engine: media prefs for the next call, live constraints and bitrate, the remote graph, tones. */
export function bindAudio(host: AudioHost, tones: ToneSet) {
  let lastAudio = "";
  let lastBitrate: number | undefined | null = null;
  let lastRemote = "";
  const push = () => {
    const mp = mediaPrefsFor(cache, music, getDevice("mic"));
    host.setMediaPrefs(mp);
    const key = JSON.stringify(mp.audio);
    if (key !== lastAudio) {
      lastAudio = key;
      void host.applyAudioConstraints();
    }
    const bps = mp.opus?.maxAvgBitrate;
    if (bps !== lastBitrate) {
      lastBitrate = bps;
      host.applySendBitrate(bps);
    }
    const rs = remoteSettings(cache);
    setRemoteSettings(rs);
    const rkey = JSON.stringify(rs);
    if (rkey !== lastRemote) {
      lastRemote = rkey;
      // From the slider gesture: wake the context, then (re)attach the call audio through the graph or back to the original.
      void (isDefaultRemote(rs) ? Promise.resolve() : primeGraphContext()).then(() => host.refreshRemoteAudio());
    }
  };
  push();
  host.setRemoteAudioProcessor(remoteAudioProcessor);
  setGraphReadyHandler(() => host.refreshRemoteAudio());
  sub(push);
  host.onAnswered(() => {
    host.applySendBitrate(lastBitrate ?? undefined); // a new call's sender: apply the current cap
    if (cache.tones) tones.connect();
  });
  host.onHeld((held) => cache.tones && tones.hold(held));
  host.onEnded((answered) => {
    const live = host.liveCalls();
    if (live === 0 && music) setMusicMode(false); // Music mode is for one call
    releaseRemoteGraphs(live === 0);
    if (cache.tones && answered) tones.disconnect();
  });
}
