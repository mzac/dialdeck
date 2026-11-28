// One shared microphone analyser for the in-call meter and the muted reminder.
// It listens to a clone of the call's audio sender track (a clone stays live while the sender is disabled for mute),
// never sends anything, and stops everything (clone, AudioContext, timer) when the last user releases it.
import { phone } from "../phone/engine";

type Listener = (level: number) => void;

let users = 0;
let ctx: AudioContext | null = null;
let clone: MediaStreamTrack | null = null;
let srcId = "";
let src: MediaStreamAudioSourceNode | null = null;
let analyser: AnalyserNode | null = null;
let buf: Float32Array<ArrayBuffer> | null = null;
let timer = 0;
let level = 0;
const listeners = new Set<Listener>();

/** Debug counter for E2E: how many analysers are live right now (must be 0 after a call). */
export const liveAnalysers = () => (analyser ? 1 : 0);
Object.assign(window as unknown as { dialdeckAudio?: object }, { dialdeckAudio: { liveAnalysers } });

function senderTrack(): MediaStreamTrack | null {
  try {
    const s = phone.getPeerConnection()?.getSenders().find((x) => x.track?.kind === "audio");
    return s?.track ?? phone.getLocalStream()?.getAudioTracks()[0] ?? null;
  } catch {
    return null;
  }
}

function detach() {
  try {
    src?.disconnect();
  } catch {
    /* ignore */
  }
  clone?.stop();
  src = null;
  analyser = null;
  clone = null;
  srcId = "";
  level = 0;
}

function attach(track: MediaStreamTrack) {
  detach();
  try {
    const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AC) return;
    ctx ??= new AC();
    void ctx.resume().catch(() => {});
    clone = track.clone();
    clone.enabled = true;
    srcId = track.id;
    src = ctx.createMediaStreamSource(new MediaStream([clone]));
    analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    buf = new Float32Array(analyser.fftSize);
    src.connect(analyser); // not connected to the destination: nothing is played
  } catch {
    detach();
  }
}

function tick() {
  const t = senderTrack();
  if (!t || t.readyState !== "live") {
    if (analyser) detach();
    level = 0;
  } else {
    if (t.id !== srcId) attach(t); // the call (or mic) changed
    if (analyser && buf) {
      analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) sum += buf[i]! * buf[i]!;
      level = Math.sqrt(sum / buf.length);
    }
  }
  listeners.forEach((fn) => fn(level));
}

/** Start (or share) the analyser. Returns a release function; the last release tears everything down. */
export function acquireMic(fn: Listener): () => void {
  listeners.add(fn);
  if (users++ === 0) timer = window.setInterval(tick, 100);
  let released = false;
  return () => {
    if (released) return;
    released = true;
    listeners.delete(fn);
    if (--users === 0) {
      clearInterval(timer);
      detach();
      void ctx?.close().catch(() => {});
      ctx = null;
    }
  };
}
