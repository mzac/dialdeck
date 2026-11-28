// Headset hot-plug during a call, plus OS mute sync. Started once from useKeyboard (initAudioUx); everything is feature-detected.
import { phone, usePhone } from "../phone/engine";
import { canPickOutput, getDevice, setDevice } from "./audioDevices";
import { toast } from "./toast";

const virtual = (id: string) => id === "default" || id === "communications" || id === "";
const clean = (l: string) => l.replace(/^(default|communications)\s*-\s*/i, "") || "device";

let started = false;
let known: { in: Map<string, string>; out: Map<string, string> } | null = null;
let autoSpeaker: { prev: string; id: string } | null = null; // output we switched to, to restore afterwards

async function snapshot() {
  const list = await navigator.mediaDevices.enumerateDevices();
  const m = (kind: MediaDeviceKind) => new Map(list.filter((d) => d.kind === kind && !virtual(d.deviceId)).map((d) => [d.deviceId, d.label || ""]));
  return { in: m("audioinput"), out: m("audiooutput") };
}

const inCall = () => usePhone.getState().calls.some((c) => c.state === "active");

function currentMicId(): string {
  const t = phone.getPeerConnection()?.getSenders().find((s) => s.track?.kind === "audio")?.track;
  return t?.getSettings().deviceId ?? "";
}

async function onChange() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  let now;
  try {
    now = await snapshot();
  } catch {
    return;
  }
  const prev = known;
  known = now;
  if (!prev || !inCall()) return;

  // ---- input ----
  const explicitMic = getDevice("mic");
  const used = currentMicId();
  const addedIn = [...now.in].find(([id]) => !prev.in.has(id));
  const goneIn = used && !virtual(used) && !now.in.has(used) && prev.in.has(used);
  if (goneIn) {
    const fallback = explicitMic && now.in.has(explicitMic) ? explicitMic : "default";
    await phone.switchMic(fallback).catch(() => {});
    toast("Your microphone was unplugged. Switched to the default microphone.", { tone: "warn" });
  } else if (addedIn && !explicitMic) {
    // only when the user has no explicit choice: a new headset wins
    await phone.switchMic(addedIn[0]).catch(() => {});
    toast(`Switched microphone to ${clean(addedIn[1])}`, { action: { label: "Undo", run: () => void phone.switchMic(used || "default") } });
  }

  // ---- output (browsers with setSinkId only; elsewhere the OS routes it) ----
  if (!canPickOutput()) return;
  const spk = getDevice("speaker");
  const isAuto = !!autoSpeaker && spk === autoSpeaker.id;
  const addedOut = [...now.out].find(([id]) => !prev.out.has(id));
  if (spk && !now.out.has(spk)) {
    setDevice("speaker", ""); // engine re-routes all call audio to the default output
    autoSpeaker = null;
    toast("Your speaker was unplugged. Switched to the default output.", { tone: "warn" });
  } else if (addedOut && (!spk || isAuto)) {
    const before = isAuto ? autoSpeaker!.prev : spk;
    autoSpeaker = { prev: before, id: addedOut[0] };
    setDevice("speaker", addedOut[0]);
    toast(`Switched sound to ${clean(addedOut[1])}`, {
      action: {
        label: "Undo",
        run: () => {
          setDevice("speaker", before);
          autoSpeaker = null;
        },
      },
    });
  }
}

function syncMediaSession(muted: boolean | undefined) {
  try {
    const ms = navigator.mediaSession as (MediaSession & { setMicrophoneActive?: (a: boolean) => void }) | undefined;
    ms?.setMicrophoneActive?.(muted === undefined ? false : !muted);
  } catch {
    /* unsupported */
  }
}

/** Install the listeners once. Safe to call repeatedly. */
export function initAudioUx() {
  if (started || typeof navigator === "undefined") return;
  started = true;
  let timer = 0;
  try {
    navigator.mediaDevices?.addEventListener?.("devicechange", () => {
      clearTimeout(timer);
      timer = window.setTimeout(() => void onChange(), 400); // plugging a headset fires several events
    });
  } catch {
    /* ignore */
  }
  let wasIn = false;
  let lastMuted: boolean | undefined;
  usePhone.subscribe((s) => {
    const active = s.calls.some((c) => c.state === "active");
    if (active && !wasIn && navigator.mediaDevices) void snapshot().then((k) => (known = k)).catch(() => {});
    if (!active && wasIn && autoSpeaker) {
      setDevice("speaker", autoSpeaker.prev); // a headset switch lasts for that call only
      autoSpeaker = null;
    }
    wasIn = active;
    const muted = active ? !!s.call?.muted : undefined;
    if (muted !== lastMuted) {
      lastMuted = muted;
      syncMediaSession(muted);
    }
  });
}
