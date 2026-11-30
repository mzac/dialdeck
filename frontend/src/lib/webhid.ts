/**
 * WebHID headset support (Chromium only). One paired headset at a time:
 *  - hook button: answers the ringing call, or hangs up the active one;
 *  - mute button and the engine's mute state stay in sync both ways;
 *  - Off-Hook / Ring / Mute LEDs follow the engine.
 * Parsing lives in hidTelephony.ts. Nothing here talks to the server. The paired device is remembered by
 * vendor/product id in localStorage (device-wide: it is hardware on this computer); the browser keeps the permission.
 */
import { useSyncExternalStore } from "react";
import { phone, usePhone, type Call } from "../phone/engine";
import { buildLayout, buildOutput, isTelephony, PAGE_TELEPHONY, parseInput, quirkFor, type HidCollection, type HidState, type Layout, type Leds, type Quirk } from "./hidTelephony";

// Minimal WebHID typing: lib.dom has none.
type HidDevice = EventTarget & {
  vendorId: number;
  productId: number;
  productName: string;
  opened: boolean;
  collections: HidCollection[];
  open(): Promise<void>;
  close(): Promise<void>;
  forget?(): Promise<void>;
  sendReport(reportId: number, data: BufferSource): Promise<void>;
};
type HidApi = EventTarget & {
  getDevices(): Promise<HidDevice[]>;
  requestDevice(o: { filters: { usagePage: number }[] }): Promise<HidDevice[]>;
};
const hidApi = (): HidApi | null => (typeof navigator !== "undefined" && "hid" in navigator ? ((navigator as unknown as { hid: HidApi }).hid ?? null) : null);

export const hidSupported = () => hidApi() !== null;

const KEY = "dialdeck.headset";
export type HeadsetInfo = { name: string; vendor: string; vendorId: number; productId: number };
export type HeadsetState = { supported: boolean; connected: boolean; info: HeadsetInfo | null; remembered: boolean; error: string };

let state: HeadsetState = { supported: hidSupported(), connected: false, info: null, remembered: false, error: "" };
const listeners = new Set<() => void>();
const set = (p: Partial<HeadsetState>) => {
  state = { ...state, ...p };
  listeners.forEach((l) => l());
};

let dev: HidDevice | null = null;
let layout: Layout | null = null;
let quirk: Quirk = quirkFor(0);
let hid: HidState = { hook: false, mute: false };
let lastLeds: Leds | null = null;
let queue: Promise<unknown> = Promise.resolve();
let unsubPhone: (() => void) | null = null;

function remembered(): { vendorId: number; productId: number } | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    return v && typeof v.vendorId === "number" && typeof v.productId === "number" ? v : null;
  } catch {
    return null;
  }
}

/** What the headset should show right now, from the engine's calls. */
export function ledsFor(calls: Pick<Call, "state" | "muted" | "silenced">[]): Leds {
  const live = calls.filter((c) => c.state !== "ended");
  const ring = live.some((c) => c.state === "incoming" && !c.silenced);
  const offHook = live.some((c) => c.state === "active" || c.state === "dialing" || c.state === "ringing");
  return { ring, offHook, mute: offHook && live.some((c) => c.state === "active" && c.muted) };
}

function writeLeds(force = false) {
  if (!dev || !layout) return;
  const leds = ledsFor(usePhone.getState().calls);
  if (!force && lastLeds && lastLeds.ring === leds.ring && lastLeds.offHook === leds.offHook && lastLeds.mute === leds.mute) return;
  lastLeds = leds;
  // Level-mode reports are compared with this: keep it equal to what the app (not the device) last decided.
  hid = { hook: leds.offHook, mute: leds.mute };
  const d = dev;
  const reports = buildOutput(layout, leds);
  queue = queue.then(async () => {
    for (const r of reports) {
      try {
        await d.sendReport(r.reportId, r.data as BufferSource);
      } catch {
        /* the device was unplugged or refuses LED writes: not worth bothering the user */
      }
    }
  });
}

const liveCalls = () => usePhone.getState().calls.filter((c) => c.state !== "ended");

function onInput(e: Event) {
  const ev = e as Event & { reportId: number; data: DataView };
  if (!layout) return;
  const data = new Uint8Array(ev.data.buffer, ev.data.byteOffset, ev.data.byteLength);
  const r = parseInput(layout, ev.reportId, data, hid, quirk);
  hid = r.state;
  for (const h of r.events) {
    if (h.type === "hook") {
      if (h.offHook) {
        const ringing = liveCalls().find((c) => c.state === "incoming");
        if (ringing) void phone.answer(ringing.id);
        else writeLeds(true); // nothing to pick up: keep the Off-Hook LED honest
      } else {
        const cur = usePhone.getState().call;
        const active =
          cur && cur.state !== "ended" && cur.state !== "incoming"
            ? cur
            : (liveCalls().find((c) => c.state === "active" && !c.held) ?? liveCalls().find((c) => c.state !== "incoming"));
        if (active) phone.hangup(active.id);
        else {
          const ringing = liveCalls().find((c) => c.state === "incoming");
          if (ringing) phone.decline(ringing.id);
        }
      }
    } else if (h.type === "flash") {
      // Flash: answer a waiting call (holding the current one); with two calls, swap to the held one.
      const calls = liveCalls();
      const waiting = calls.find((c) => c.state === "incoming");
      if (waiting && calls.some((c) => c.state !== "incoming")) void phone.holdAndAnswer(waiting.id);
      else if (!waiting && calls.filter((c) => c.state !== "incoming").length >= 2) void phone.swap();
    } else if (h.type === "mutePress" || h.type === "mute") {
      const c = usePhone.getState().call;
      if (c && (h.type === "mutePress" || c.muted !== h.muted)) phone.toggleMute();
    }
  }
}

async function attach(d: HidDevice) {
  await detach();
  if (!d.opened) await d.open();
  dev = d;
  layout = buildLayout(d.collections);
  quirk = quirkFor(d.vendorId);
  hid = { hook: false, mute: false };
  lastLeds = null;
  d.addEventListener("inputreport", onInput);
  unsubPhone = usePhone.subscribe(() => writeLeds());
  try {
    localStorage.setItem(KEY, JSON.stringify({ vendorId: d.vendorId, productId: d.productId }));
  } catch {
    /* private mode */
  }
  set({ connected: true, remembered: true, error: "", info: { name: d.productName || quirk.name, vendor: quirk.name, vendorId: d.vendorId, productId: d.productId } });
  writeLeds(true);
}

async function detach() {
  unsubPhone?.();
  unsubPhone = null;
  const d = dev;
  dev = null;
  layout = null;
  if (d) {
    d.removeEventListener("inputreport", onInput);
    try {
      // leave the LEDs dark
      for (const r of buildOutput(buildLayout(d.collections), { offHook: false, ring: false, mute: false })) await d.sendReport(r.reportId, r.data as BufferSource);
      await d.close();
    } catch {
      /* already gone */
    }
  }
  set({ connected: false, info: null });
}

/** `Pair headset`: shows the browser's device chooser, filtered on the Telephony usage page. Needs a user gesture. */
export async function pairHeadset() {
  const api = hidApi();
  if (!api) return;
  try {
    const [d] = await api.requestDevice({ filters: [{ usagePage: PAGE_TELEPHONY }] });
    if (!d) return;
    if (!isTelephony(d.collections)) {
      set({ error: "no-telephony" });
      return;
    }
    await attach(d);
  } catch (e) {
    if ((e as Error).name !== "NotFoundError") set({ error: (e as Error).message || "failed" }); // NotFoundError = chooser dismissed
  }
}

export async function forgetHeadset() {
  const d = dev;
  await detach();
  try {
    localStorage.removeItem(KEY);
    await d?.forget?.();
  } catch {
    /* ignore */
  }
  set({ remembered: false });
}

/** Re-attach the remembered headset (already permitted) at startup and when it is plugged in again. */
export async function restoreHeadset() {
  const api = hidApi();
  if (!api) return;
  const want = remembered();
  set({ remembered: !!want });
  if (!want || dev) return;
  try {
    const d = (await api.getDevices()).find((x) => x.vendorId === want.vendorId && x.productId === want.productId && isTelephony(x.collections));
    if (d) await attach(d);
  } catch (e) {
    set({ error: (e as Error).message });
  }
}

let watching = false;
/** Idempotent: start following plug/unplug events. HeadsetSection calls it on mount; the integrator may call it at startup. */
export function watchHeadset() {
  const api = hidApi();
  if (!api || watching) return;
  watching = true;
  api.addEventListener("connect", () => void restoreHeadset());
  api.addEventListener("disconnect", (e) => {
    if ((e as Event & { device?: HidDevice }).device === dev) void detach();
  });
  void restoreHeadset();
}

export function useHeadset(): HeadsetState {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    () => state,
  );
}
