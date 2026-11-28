// Keep the screen awake and show call info on lock screens / headsets while a call rings or is active.
// Everything is feature-detected: iOS and older browsers just skip it.

type Sentinel = { release: () => Promise<void> };
let sentinel: Sentinel | null = null;
let wanted = false;

async function acquire() {
  try {
    const wl = (navigator as unknown as { wakeLock?: { request: (t: "screen") => Promise<Sentinel> } }).wakeLock;
    if (!wl || sentinel || document.visibilityState !== "visible") return;
    sentinel = await wl.request("screen");
  } catch {
    sentinel = null;
  }
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") sentinel = null; // the browser releases it when hidden
  else if (wanted) void acquire();
});

export function holdWake() {
  wanted = true;
  void acquire();
}

export function releaseWake() {
  wanted = false;
  const s = sentinel;
  sentinel = null;
  try {
    void s?.release().catch(() => {});
  } catch {
    /* ignore */
  }
}

export function setMediaSession(title: string, handlers: { hangup: () => void; mute: () => void }) {
  try {
    const ms = navigator.mediaSession;
    if (!ms) return;
    if (typeof MediaMetadata !== "undefined") ms.metadata = new MediaMetadata({ title, artist: "DialDeck" });
    const set = (a: string, fn: () => void) => {
      try {
        ms.setActionHandler(a as MediaSessionAction, fn);
      } catch {
        /* action not supported */
      }
    };
    set("hangup", handlers.hangup);
    set("stop", handlers.hangup);
    set("togglemicrophone", handlers.mute);
  } catch {
    /* ignore */
  }
}

export function clearMediaSession() {
  try {
    const ms = navigator.mediaSession;
    if (!ms) return;
    ms.metadata = null;
    for (const a of ["hangup", "stop", "togglemicrophone"]) {
      try {
        ms.setActionHandler(a as MediaSessionAction, null);
      } catch {
        /* ignore */
      }
    }
  } catch {
    /* ignore */
  }
}
