// Ringtone, ringback and keypad beeps synthesised with WebAudio (no audio files).
import { canPickOutput, getDevice, onDeviceChange, sinkTo } from "../lib/audioDevices";

let ctx: AudioContext | null = null;
const audio = () => (ctx ??= new AudioContext());

/** Call from a user gesture once so iOS lets us play sound later. */
export function unlockAudio() {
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
let ringerDest: MediaStreamAudioDestinationNode | null = null;
let ringerEl: HTMLAudioElement | null = null;
let ringerFor = "";

function ringerNode(c: AudioContext): AudioNode {
  const id = getDevice("ringer");
  if (!id || !canPickOutput() || !c.createMediaStreamDestination) return c.destination;
  if (!ringerDest || ringerFor !== id) {
    ringerDest ??= c.createMediaStreamDestination();
    if (!ringerEl) {
      ringerEl = document.createElement("audio");
      ringerEl.setAttribute("playsinline", "");
      ringerEl.srcObject = ringerDest.stream;
      document.body.appendChild(ringerEl);
    }
    ringerFor = id;
    void sinkTo(ringerEl, id).then(() => ringerEl?.play().catch(() => {}));
  } else if (ringerEl?.paused) {
    void ringerEl.play().catch(() => {});
  }
  return ringerDest;
}

onDeviceChange(() => {
  ringerFor = ""; // re-route on next sound
});

function play(freqs: number[], seconds: number, gain = 0.08, at = 0, ring = false) {
  const c = audio();
  const g = c.createGain();
  g.gain.value = gain;
  g.connect(ring ? ringerNode(c) : c.destination);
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
  na: { label: "North America", freqs: [440, 480], cadence: [2, 4] },
  uk: { label: "UK & Ireland", freqs: [400, 450], cadence: [0.4, 0.2, 0.4, 2] },
  eu: { label: "Europe (most countries)", freqs: [425], cadence: [1, 4] },
  au: { label: "Australia & New Zealand", freqs: [400, 425], cadence: [0.4, 0.2, 0.4, 2] },
  jp: { label: "Japan", freqs: [400], cadence: [1, 2] },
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

/** Incoming call: the region's ring cadence (louder), plus vibration on phones. */
export function startRingtone() {
  const ms = REGIONS[region].cadence.reduce((a, b) => a + b, 0) * 1000;
  startLoop(() => {
    playCadence(region, 0.12);
    navigator.vibrate?.([400, 200, 400]);
  }, Math.max(ms, 2500));
}

/** Outgoing call before the other side answers (only if the network sends no early media). */
export function startRingback() {
  const ms = REGIONS[region].cadence.reduce((a, b) => a + b, 0) * 1000;
  startLoop(() => playCadence(region, 0.04), ms);
}

export function stopTones() {
  if (loop !== null) {
    clearInterval(loop);
    loop = null;
  }
  navigator.vibrate?.(0);
}
