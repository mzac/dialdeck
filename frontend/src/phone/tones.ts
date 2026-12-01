// Ringtone, ringback and keypad beeps synthesised with WebAudio (no audio files).
import { apiUrl } from "../lib/base";
import { effectiveMode, ESCALATE_MS, escalationGain, getRingStyle, parsePattern, type RingCall, ringOverrideFor } from "../lib/ringStyle";
import { formatLocale, t } from "../lib/i18n";
import { primeGraphContext } from "../lib/audioGraph";
import { canPickOutput, getDevice, onDeviceChange, sinkTo } from "../lib/audioDevices";

let ctx: AudioContext | null = null;
const audio = () => (ctx ??= new AudioContext());

/** Call from a user gesture once so iOS lets us play sound later. */
export function unlockAudio() {
  void primeGraphContext(); // the remote-audio graph's context must also start inside a gesture
  const c = audio();
  if (c.state === "suspended") void c.resume();
}

const DTMF: Record<string, [number, number]> = {
  "1": [697, 1209], "2": [697, 1336], "3": [697, 1477],
  "4": [770, 1209], "5": [770, 1336], "6": [770, 1477],
  "7": [852, 1209], "8": [852, 1336], "9": [852, 1477],
  "*": [941, 1209], "0": [941, 1336], "#": [941, 1477],
};

// When a ringer output device is chosen, ring/ringback go through a MediaStream into an <audio>
// element that setSinkId() can point at that device. Falls back to the default destination.
type Route = { dest: MediaStreamAudioDestinationNode | null; el: HTMLAudioElement | null; id: string };
const routes: Record<"ringer" | "speaker", Route> = { ringer: { dest: null, el: null, id: "" }, speaker: { dest: null, el: null, id: "" } };

function routedNode(c: AudioContext, kind: "ringer" | "speaker" = "ringer"): AudioNode {
  const id = getDevice(kind);
  if (!id || !canPickOutput() || !c.createMediaStreamDestination) return c.destination;
  const r = routes[kind];
  if (!r.dest || r.id !== id) {
    r.dest ??= c.createMediaStreamDestination();
    if (!r.el) {
      r.el = document.createElement("audio");
      r.el.setAttribute("playsinline", "");
      r.el.srcObject = r.dest.stream;
      document.body.appendChild(r.el);
    }
    r.id = id;
    const el = r.el;
    void sinkTo(el, id).then(() => el.play().catch(() => {}));
  } else if (r.el?.paused) {
    void r.el.play().catch(() => {});
  }
  return r.dest;
}
const ringerNode = (c: AudioContext) => routedNode(c, "ringer");

onDeviceChange(() => {
  routes.ringer.id = routes.speaker.id = ""; // re-route on next sound
});

function play(freqs: number[], seconds: number, gain = 0.08, at = 0, ring: boolean | "speaker" = false) {
  const c = audio();
  const g = c.createGain();
  g.gain.value = gain;
  g.connect(ring === "speaker" ? routedNode(c, "speaker") : ring ? ringerNode(c) : c.destination);
  const t = c.currentTime + at;
  for (const f of freqs) {
    const o = c.createOscillator();
    o.frequency.value = f;
    o.connect(g);
    o.start(t);
    o.stop(t + seconds);
  }
}

export function keyBeep(key: string) {
  unlockAudio();
  const f = DTMF[key];
  if (f) play(f, 0.12, 0.05);
}

export type Region = "na" | "uk" | "eu" | "au" | "jp";

/** Ringback (what the caller hears) per region: frequencies and on/off cadence in seconds. */
export const REGIONS: Record<Region, { label: string; freqs: number[]; cadence: number[] }> = {
  na: { get label() { return t("call.region.na"); }, freqs: [440, 480], cadence: [2, 4] },
  uk: { get label() { return t("call.region.uk"); }, freqs: [400, 450], cadence: [0.4, 0.2, 0.4, 2] },
  eu: { get label() { return t("call.region.eu"); }, freqs: [425], cadence: [1, 4] },
  au: { get label() { return t("call.region.au"); }, freqs: [400, 425], cadence: [0.4, 0.2, 0.4, 2] },
  jp: { get label() { return t("call.region.jp"); }, freqs: [400], cadence: [1, 2] },
};

export function guessRegion(): Region {
  const lang = (navigator.language || "").toLowerCase();
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  if (/-(gb|ie)$/.test(lang) || tz === "Europe/London" || tz === "Europe/Dublin") return "uk";
  if (/-(au|nz)$/.test(lang) || tz.startsWith("Australia/") || tz === "Pacific/Auckland") return "au";
  if (lang.startsWith("ja") || tz === "Asia/Tokyo") return "jp";
  if (tz.startsWith("Europe/")) return "eu";
  return "na";
}

let region: Region = (() => {
  try {
    return (localStorage.getItem("dialdeck.region") as Region) || guessRegion();
  } catch {
    return guessRegion();
  }
})();

export const getRegion = () => region;
export function setRegion(r: Region) {
  region = r;
  try {
    localStorage.setItem("dialdeck.region", r);
  } catch {
    /* ignore */
  }
}

/** Play one cycle of a region's cadence; returns its length in ms. */
function playCadence(r: Region, gain: number) {
  const { freqs, cadence } = REGIONS[r];
  let t = 0;
  cadence.forEach((d, i) => {
    if (i % 2 === 0) play(freqs, d, gain, t, true);
    t += d;
  });
  return t * 1000;
}

/** Preview a region's ringback (settings screen). */
export function previewRingback(r: Region) {
  stopTones();
  playCadence(r, 0.06);
}

let loop: number | null = null;

function startLoop(fn: () => void, everyMs: number) {
  stopTones();
  fn();
  loop = window.setInterval(fn, everyMs);
}

// ---- ringtone files ------------------------------------------------------------------------

const RING_VOL_KEY = "dialdeck.ringvol";
let ringVolume = (() => {
  try {
    const v = parseFloat(localStorage.getItem(RING_VOL_KEY) ?? "");
    return v >= 0.1 && v <= 1 ? v : 1;
  } catch {
    return 1;
  }
})();
export const getRingVolume = () => ringVolume;
/** Ring volume (0.1 to 1), separate from call volume. Saved on this device. */
export function setRingVolume(v: number) {
  ringVolume = Math.min(1, Math.max(0.1, v));
  try {
    localStorage.setItem(RING_VOL_KEY, String(ringVolume));
  } catch {
    /* ignore */
  }
  if (ringGain) ringGain.gain.value = ringVolume;
}

let defaultRingtone = "builtin:classic";
let resolver: ((remote: string) => string | undefined) | null = null;
/** The user's choice (or the admin default): "builtin:<id>" or "custom:<id>". Set by lib/ringtones. */
export function setDefaultRingtone(id: string) {
  defaultRingtone = id || "builtin:classic";
}
/** Per-contact ringtones (contacts batch): return "builtin:<id>"/"custom:<id>" for a remote number, or undefined. */
export function setRingtoneResolver(fn: ((remote: string) => string | undefined) | null) {
  resolver = fn;
}
export function resolveRingtone(remote?: string): string {
  let id: string | undefined;
  try {
    id = remote && resolver ? resolver(remote) : undefined;
  } catch {
    /* ignore */
  }
  return id || defaultRingtone;
}

export function ringtoneUrl(id: string): string | undefined {
  const m = /^(builtin|custom):([\w-]+)$/.exec(id);
  if (!m) return undefined;
  return m[1] === "builtin" ? apiUrl(`/ringtones/${m[2]}.mp3`) : apiUrl(`/api/ringtones/${m[2]}/file`);
}

const buffers = new Map<string, AudioBuffer>();
async function loadBuffer(id: string): Promise<AudioBuffer> {
  const url = ringtoneUrl(id);
  if (!url) throw new Error("bad ringtone id");
  const hit = buffers.get(url);
  if (hit) return hit;
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) throw new Error(`ringtone ${res.status}`);
  const buf = await audio().decodeAudioData(await res.arrayBuffer());
  buffers.set(url, buf);
  return buf;
}
/** Forget a decoded custom tone (after delete). */
export function forgetRingtone(id: string) {
  const url = ringtoneUrl(id);
  if (url) buffers.delete(url);
}

async function runningContext(): Promise<AudioContext> {
  const c = audio();
  if (c.state !== "running") {
    await Promise.race([c.resume().catch(() => {}), new Promise((r) => setTimeout(r, 400))]);
    if ((c.state as string) !== "running") throw new Error("audio blocked");
  }
  return c;
}

let ringGain: GainNode | null = null;
let ringSrc: AudioBufferSourceNode | null = null;
let ringGen = 0;
let lastRingId = "";

function playBuffer(c: AudioContext, buf: AudioBuffer, onEnd?: () => void, escalateSince = 0): AudioBufferSourceNode {
  const g = c.createGain();
  if (escalateSince) {
    // #42: ramp from 20 % to full volume over 6 s after the call started ringing
    const done = Date.now() - escalateSince;
    g.gain.setValueAtTime(ringVolume * escalationGain(done), c.currentTime);
    if (done < ESCALATE_MS) g.gain.linearRampToValueAtTime(ringVolume, c.currentTime + (ESCALATE_MS - done) / 1000);
  } else g.gain.value = ringVolume;
  g.connect(ringerNode(c));
  const src = c.createBufferSource();
  src.buffer = buf;
  src.connect(g);
  src.onended = () => {
    src.disconnect();
    g.disconnect();
    if (ringGain === g) ringGain = null;
    onEnd?.();
  };
  ringGain = g;
  src.start();
  return src;
}

const DEFAULT_VIBRATE = [400, 200, 400];

/** Ring for real: synthesized cadence (ring mode only) with the vibration pattern, volume escalating if asked. */
function startSynthRing(vibrate: number[], escalate: boolean, since: number, audible = true) {
  const ms = REGIONS[region].cadence.reduce((a, b) => a + b, 0) * 1000;
  startLoop(() => {
    if (audible) playCadence(region, 0.12 * ringVolume * (escalate ? escalationGain(Date.now() - since) : 1));
    navigator.vibrate?.(vibrate);
  }, Math.max(ms, 2500));
}

function speak(text: string, gen: number) {
  try {
    if (!text || gen !== ringGen || typeof speechSynthesis === "undefined") return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = formatLocale();
    u.volume = 0.8;
    speechSynthesis.cancel();
    speechSynthesis.speak(u);
  } catch {
    /* ignore */
  }
}

/** The engine's call for this remote (loaded lazily: engine.ts imports this file). */
async function callFor(remote?: string): Promise<RingCall | undefined> {
  try {
    const { usePhone } = await import("./engine");
    const calls = usePhone.getState().calls as unknown as RingCall[];
    return calls.find((c) => c.remote === remote && (c as { state?: string }).state === "incoming") ?? undefined;
  } catch {
    return undefined;
  }
}

const displayLabel = (c: RingCall) => c.remoteName || c.remote.split("").join(" ");

/**
 * Incoming call. What happens depends on this device's ring style (lib/ringStyle) and the ring override (I3):
 * ring = the chosen ringtone file looped with a 1 s gap (the synthesized ring if it can't play) plus vibration;
 * vibrate = vibration only; flash / silent = nothing audible (the flash itself is components/RingFlash).
 * `window.dialdeck.ringtone()` returns the tone id, or "vibrate" / "flash" / "silent".
 */
export function startRingtone(remote?: string) {
  stopTones();
  stopPreview();
  const gen = ++ringGen;
  void (async () => {
    const call = await callFor(remote);
    if (gen !== ringGen) return;
    const style = getRingStyle();
    const ov = ringOverrideFor(call);
    const mode = ov.silent ? "silent" : effectiveMode(style);
    const vibrate = parsePattern(ov.pattern ?? call?.ringPattern) ?? DEFAULT_VIBRATE;
    const since = Date.now();
    const id = ov.ringtone && ringtoneUrl(ov.ringtone) ? ov.ringtone : resolveRingtone(remote);
    lastRingId = mode === "ring" ? id : mode;
    if (mode === "silent" || mode === "flash") return;
    if (mode === "vibrate") {
      startSynthRing(vibrate, false, since, false);
      ringGen = gen; // startLoop() stops tones first, which bumps the generation
      return;
    }
    navigator.vibrate?.(vibrate);
    let spoken = false;
    const announce = () => {
      if (spoken || !style.speakCaller || !call) return;
      spoken = true;
      speak(displayLabel(call), gen);
    };
    try {
      const [c, buf] = await Promise.all([runningContext(), loadBuffer(id)]);
      if (gen !== ringGen) return;
      const cycle = () => {
        ringSrc = playBuffer(c, buf, undefined, style.escalate ? since : 0);
        navigator.vibrate?.(vibrate);
      };
      cycle();
      loop = window.setInterval(cycle, (buf.duration + 1) * 1000);
      // after the first ring (#178)
      window.setTimeout(announce, buf.duration * 1000 + 300);
    } catch {
      if (gen === ringGen) {
        startSynthRing(vibrate, style.escalate, since);
        ringGen = gen;
        window.setTimeout(announce, 2500);
      }
    }
  })();
}

// ---- preview (ringtone picker) -------------------------------------------------------------

let previewSrc: AudioBufferSourceNode | null = null;
let previewing = "";
const previewListeners = new Set<() => void>();
export const previewingId = () => previewing;
export function onPreviewChange(fn: () => void) {
  previewListeners.add(fn);
  return () => previewListeners.delete(fn);
}
function setPreviewing(id: string) {
  previewing = id;
  previewListeners.forEach((fn) => fn());
}

export function stopPreview() {
  const src = previewSrc;
  previewSrc = null;
  try {
    src?.stop();
  } catch {
    /* ignore */
  }
  if (previewing) setPreviewing("");
}

/** Tap to play, tap again to stop. Plays once, through the chosen ringer output device. */
/** `key` identifies the button that started the preview (defaults to the tone id), so two rows that play the same
 * tone, e.g. "Default (Classic)" and "Classic", don't both show as playing. */
export async function togglePreview(id: string, key: string = id) {
  if (previewing === key) return stopPreview();
  stopTones();
  stopPreview();
  setPreviewing(key);
  try {
    const [c, buf] = await Promise.all([runningContext(), loadBuffer(id)]);
    if (previewing !== key) return;
    previewSrc = playBuffer(c, buf, () => {
      if (previewing === key) setPreviewing("");
    });
  } catch {
    if (previewing === key) setPreviewing("");
    throw new Error(t("call.err.playFailed"));
  }
}

// Debug/E2E hook: the ringtone id used for the current (or last) incoming ring.
{
  const w = window as unknown as { dialdeck?: Record<string, unknown> };
  w.dialdeck = Object.assign(w.dialdeck ?? {}, { ringtone: () => lastRingId });
}

/** Outgoing call before the other side answers (only if the network sends no early media). */
export function startRingback() {
  const ms = REGIONS[region].cadence.reduce((a, b) => a + b, 0) * 1000;
  startLoop(() => playCadence(region, 0.04), ms);
}

/** Call waiting: two short 440 Hz beeps in the earpiece of the live call (not the ringer), repeated every 10 s. */
export function startCallWaitingTone() {
  startLoop(() => {
    play([440], 0.2, 0.08, 0);
    play([440], 0.2, 0.08, 0.4);
  }, 10000);
}

/** #63: a soft, short beep (the hold reminder). Never stops other tones. */
export function holdBeep() {
  try {
    unlockAudio();
    play([520], 0.18, 0.03);
  } catch {
    /* audio blocked: skip the reminder */
  }
}

/** #121: short call-state tones in the earpiece (not the ringer): connect rises, disconnect falls, hold on/off. */
export function connectTone() {
  safe(() => {
    play([660], 0.08, 0.04, 0, "speaker");
    play([880], 0.1, 0.04, 0.1, "speaker");
  });
}
export function disconnectTone() {
  safe(() => {
    play([880], 0.08, 0.04, 0, "speaker");
    play([480], 0.14, 0.04, 0.1, "speaker");
  });
}
export function holdTone(on: boolean) {
  safe(() => (on ? play([520], 0.1, 0.04, 0, "speaker") : play([700], 0.1, 0.04, 0, "speaker")));
}
function safe(fn: () => void) {
  try {
    unlockAudio();
    fn();
  } catch {
    /* audio blocked: skip the tone */
  }
}

/** #68: a two-note chime at a minute mark. */
export function markChime() {
  try {
    unlockAudio();
    play([660], 0.14, 0.05, 0);
    play([880], 0.2, 0.05, 0.18);
  } catch {
    /* ignore */
  }
}

export { setRingOverride } from "../lib/ringStyle";

export function stopTones() {
  ringGen++;
  try {
    if (typeof speechSynthesis !== "undefined" && speechSynthesis.speaking) speechSynthesis.cancel();
  } catch {
    /* ignore */
  }
  if (ringSrc) {
    try {
      ringSrc.stop();
    } catch {
      /* ignore */
    }
    ringSrc = null;
  }
  if (loop !== null) {
    clearInterval(loop);
    loop = null;
  }
  navigator.vibrate?.(0);
}
