// #112 / #180: the far end's audio goes through a small WebAudio graph before it is played:
//   source -> (mono down-mix) -> gain 0..2 -> stereo pan -> MediaStream -> the call's <audio> element.
// The <audio> element stays the output, so setSinkId() speaker routing keeps working.

export type RemoteSettings = { gain: number; mono: boolean; balance: number };

let settings: RemoteSettings = { gain: 1, mono: false, balance: 0 };
let ctx: AudioContext | null = null;
type Graph = { input: MediaStream; keep: HTMLAudioElement; mono: GainNode; gain: GainNode; pan: StereoPannerNode };
const graphs = new Set<Graph>();

function apply(g: Graph) {
  g.gain.gain.value = settings.gain;
  g.pan.pan.value = settings.balance;
  // A one-channel "speakers" node mixes both channels down; the panner then spreads it back out.
  g.mono.channelCount = settings.mono ? 1 : 2;
  g.mono.channelCountMode = settings.mono ? "explicit" : "max";
}

export function setRemoteSettings(s: RemoteSettings) {
  settings = s;
  graphs.forEach(apply);
}

function prune() {
  for (const g of graphs) {
    if (g.input.getAudioTracks().every((t) => t.readyState === "ended")) {
      g.keep.srcObject = null;
      graphs.delete(g);
    }
  }
}

/** Matches `MediaStream | null` of setRemoteAudioProcessor: null keeps the original stream (no WebAudio available). */
export function remoteAudioProcessor(stream: MediaStream): MediaStream | null {
  try {
    if (typeof AudioContext === "undefined") return null;
    prune();
    ctx ??= new AudioContext();
    if (ctx.state === "suspended") void ctx.resume();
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
    const dest = ctx.createMediaStreamDestination();
    src.connect(mono).connect(gain).connect(pan).connect(dest);
    const g: Graph = { input: stream, keep, mono, gain, pan };
    apply(g);
    graphs.add(g);
    return dest.stream;
  } catch {
    return null;
  }
}
