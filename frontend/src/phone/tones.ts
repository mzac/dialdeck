// Ringtone, ringback and keypad beeps synthesised with WebAudio (no audio files).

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

function play(freqs: number[], seconds: number, gain = 0.08, at = 0) {
  const c = audio();
  const g = c.createGain();
  g.gain.value = gain;
  g.connect(c.destination);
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

let loop: number | null = null;

function startLoop(fn: () => void, everyMs: number) {
  stopTones();
  fn();
  loop = window.setInterval(fn, everyMs);
}

/** Incoming call: two short rings every 3 s, plus vibration on phones. */
export function startRingtone() {
  startLoop(() => {
    play([440, 480], 0.4, 0.12);
    play([440, 480], 0.4, 0.12, 0.6);
    navigator.vibrate?.([400, 200, 400]);
  }, 3000);
}

/** Outgoing call before the other side answers (only if the network sends no early media). */
export function startRingback() {
  startLoop(() => play([440, 480], 2, 0.04), 6000);
}

export function stopTones() {
  if (loop !== null) {
    clearInterval(loop);
    loop = null;
  }
  navigator.vibrate?.(0);
}
