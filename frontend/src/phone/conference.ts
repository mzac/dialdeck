// Local 3-way merge: one AudioContext mixes both calls in the browser. Each call's outgoing audio is
// (our microphone + the OTHER call's remote audio), so all three people hear each other. Nothing is
// mixed on the server; both calls stay separate SIP dialogs.

export type ConfLeg = {
  pc: RTCPeerConnection;
  /** The remote audio of this call (what the other party says). */
  remote: MediaStreamTrack;
  /** The microphone track that call was started with (restored on split). */
  mic: MediaStreamTrack | null;
};

export type ConferenceHandle = {
  /** The mic gain follows this: muting the conference silences only our own voice. */
  setMuted(muted: boolean): void;
  /** Put the original microphone tracks back and release the audio graph. */
  stop(): Promise<void>;
};

const audioSender = (pc: RTCPeerConnection) => pc.getSenders().find((s) => s.track?.kind === "audio") ?? pc.getTransceivers().find((t) => t.receiver.track.kind === "audio")?.sender;

/** Mix two established calls. Resolves once both senders carry the mix. Throws when WebAudio is unavailable. */
export async function startConference(a: ConfLeg, b: ConfLeg, muted: boolean): Promise<ConferenceHandle> {
  const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AC) throw new Error("This browser can't mix audio");
  const ctx = new AC();
  await ctx.resume().catch(() => {});
  const micTrack = a.mic ?? b.mic;
  if (!micTrack) throw new Error("No microphone to mix");
  micTrack.enabled = true; // a held call had it switched off
  const micGain = ctx.createGain();
  micGain.gain.value = muted ? 0 : 1;
  ctx.createMediaStreamSource(new MediaStream([micTrack])).connect(micGain);
  const srcA = ctx.createMediaStreamSource(new MediaStream([a.remote]));
  const srcB = ctx.createMediaStreamSource(new MediaStream([b.remote]));
  // Remote tracks are still played by each call's own <audio> element; these sources only feed the mixes.
  const toA = ctx.createMediaStreamDestination(); // what call A's party hears: mic + B
  const toB = ctx.createMediaStreamDestination(); // what call B's party hears: mic + A
  micGain.connect(toA);
  micGain.connect(toB);
  srcB.connect(toA);
  srcA.connect(toB);
  const sa = audioSender(a.pc);
  const sb = audioSender(b.pc);
  if (!sa || !sb) {
    void ctx.close();
    throw new Error("No audio sender");
  }
  const mixA = toA.stream.getAudioTracks()[0]!;
  const mixB = toB.stream.getAudioTracks()[0]!;
  const prev = { a: sa.track, b: sb.track };
  await sa.replaceTrack(mixA);
  await sb.replaceTrack(mixB);
  let stopped = false;
  return {
    setMuted(m) {
      micGain.gain.value = m ? 0 : 1;
    },
    async stop() {
      if (stopped) return;
      stopped = true;
      // Back to each call's own microphone track. A track that died with its call is simply skipped.
      const back = async (s: RTCRtpSender, original: MediaStreamTrack | null | undefined) => {
        try {
          if (original && original.readyState === "live") await s.replaceTrack(original);
        } catch {
          /* the call is gone */
        }
      };
      await back(sa, a.mic ?? prev.a);
      await back(sb, b.mic ?? prev.b);
      mixA.stop();
      mixB.stop();
      void ctx.close().catch(() => {});
    },
  };
}
