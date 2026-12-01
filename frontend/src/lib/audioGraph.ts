// #112 / #180: when the user changes call volume, mono or balance, the far end's audio goes through a small WebAudio graph:
//   source -> (mono down-mix) -> gain 0..2 -> stereo pan -> analyser -> MediaStream -> the call's <audio> element.
// At the defaults (100 %, stereo, centred) there is NO graph: the original stream plays untouched, which keeps iOS/Safari
// playback and Chrome's echo-cancellation reference on the normal path. The AudioContext is created and resumed from a
// user gesture (tones.ts unlockAudio, or the slider); if it is not running when a call attaches, the original stream plays.

export type RemoteSettings = { gain: number; mono: boolean; balance: number };

let settings: RemoteSettings = { gain: 1, mono: false, balance: 0 };
let ctx: AudioContext | null = null;
type Graph = { input: MediaStream; keep: HTMLAudioElement; nodes: AudioNode[]; mono: GainNode; gain: GainNode; pan: StereoPannerNode; analyser: AnalyserNode; out: MediaStream };
const graphs = new Map<MediaStreamTrack, Graph>();

let waking = false;
let onGraphReady: (() => void) | null = null;
/** Called when the context became running after a call attached without it: the host re-attaches the call audio. */
export function setGraphReadyHandler(fn: (() => void) | null) {
  onGraphReady = fn;
}

export const isDefaultRemote = (s: RemoteSettings) => s.gain === 1 && !s.mono && s.balance === 0;

/** Create/resume the context. Call from a user gesture (it is a no-op without WebAudio). */
export async function primeGraphContext(): Promise<void> {
  try {
    if (typeof AudioContext === "undefined") return;
    ctx ??= new AudioContext();
    if (ctx.state === "suspended") await ctx.resume();
  } catch {
    /* blocked: the original stream plays */
  }
}

function apply(g: Graph) {
  g.gain.gain.value = settings.gain;
  g.pan.pan.value = settings.balance;
  // A one-channel "speakers" node mixes both channels down; the panner then spreads it back out.
  g.mono.channelCount = settings.mono ? 1 : 2;
  g.mono.channelCountMode = settings.mono ? "explicit" : "max";
}

function dispose(track: MediaStreamTrack) {
  const g = graphs.get(track);
  if (!g) return;
  g.nodes.forEach((n) => {
    try {
      n.disconnect();
    } catch {
      /* already gone */
    }
  });
  g.keep.srcObject = null;
  graphs.delete(track);
}

/** Drop graphs of finished calls; `all` drops every one. Suspends the context when none remain. */
export function releaseRemoteGraphs(all = false) {
  for (const [track, g] of graphs) {
    if (all || g.input.getAudioTracks().every((t) => t.readyState === "ended")) dispose(track);
  }
  if (!graphs.size && ctx && ctx.state === "running") void ctx.suspend().catch(() => {});
}

export function setRemoteSettings(s: RemoteSettings) {
  settings = s;
  graphs.forEach(apply);
}

/** For setRemoteAudioProcessor: null keeps the original stream. */
export function remoteAudioProcessor(stream: MediaStream): MediaStream | null {
  const track = stream.getAudioTracks()[0];
  if (!track) return null;
  if (isDefaultRemote(settings)) {
    dispose(track);
    return null;
  }
  try {
    const have = graphs.get(track);
    if (have) {
      apply(have);
      return have.out;
    }
    if (!ctx || ctx.state !== "running") {
      // Never hand out a graph on a context that isn't running (iOS). Play the original for now, wake the context (the
      // last call suspended it; auto-answer never runs a gesture), and re-attach once it runs.
      if (!waking) {
        waking = true;
        void primeGraphContext().then(() => {
          waking = false;
          if (ctx?.state === "running") onGraphReady?.();
        });
      }
      return null;
    }
    // Chrome only feeds a remote WebRTC stream into WebAudio while it is also attached to a media element.
    const keep = new Audio();
    keep.muted = true;
    keep.srcObject = stream;
    void keep.play().catch(() => {});
    const src = ctx.createMediaStreamSource(stream);
    const mono = ctx.createGain();
    mono.channelInterpretation = "speakers";
    const gain = ctx.createGain();
    const pan = ctx.createStereoPanner();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    const dest = ctx.createMediaStreamDestination();
    src.connect(mono).connect(gain).connect(pan).connect(analyser).connect(dest);
    const g: Graph = { input: stream, keep, nodes: [src, mono, gain, pan, analyser, dest], mono, gain, pan, analyser, out: dest.stream };
    apply(g);
    graphs.set(track, g);
    return g.out;
  } catch {
    return null;
  }
}

/** Debug/E2E: the graph context's state and the peak level (0..1) on the processed output. */
export function remoteAudioLevel(): { state: string; graphs: number; level: number } {
  let level = 0;
  const buf = new Uint8Array(128);
  for (const g of graphs.values()) {
    g.analyser.getByteTimeDomainData(buf);
    for (const v of buf) level = Math.max(level, Math.abs(v - 128) / 128);
  }
  return { state: ctx?.state ?? "none", graphs: graphs.size, level };
}
Object.assign(window as unknown as { dialdeck?: object }, { dialdeck: Object.assign((window as unknown as { dialdeck?: object }).dialdeck ?? {}, { remoteAudioLevel }) });
