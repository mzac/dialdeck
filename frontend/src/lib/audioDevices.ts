import { useEffect, useState } from "react";

// Chosen microphone / speaker / ringer, remembered per browser. "" means the system default.

export type DeviceKind = "mic" | "speaker" | "ringer";
const KEY = (k: DeviceKind) => `dialdeck.dev.${k}`;
const listeners = new Set<() => void>();

export function getDevice(kind: DeviceKind): string {
  try {
    return localStorage.getItem(KEY(kind)) || "";
  } catch {
    return "";
  }
}

export function setDevice(kind: DeviceKind, id: string) {
  try {
    if (id) localStorage.setItem(KEY(kind), id);
    else localStorage.removeItem(KEY(kind));
  } catch {
    /* ignore */
  }
  listeners.forEach((fn) => fn());
}

export function onDeviceChange(fn: () => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export const canPickOutput = () => typeof HTMLMediaElement !== "undefined" && "setSinkId" in HTMLMediaElement.prototype;

/** Route an <audio> element to a speaker; silently ignored where unsupported. */
export async function sinkTo(el: HTMLMediaElement, id: string) {
  try {
    await (el as HTMLMediaElement & { setSinkId?: (id: string) => Promise<void> }).setSinkId?.(id);
  } catch {
    /* device gone or not allowed */
  }
}

/** getUserMedia constraints for calls. */
export function micConstraints(): MediaStreamConstraints {
  const id = getDevice("mic");
  return { audio: id ? { deviceId: { ideal: id } } : true, video: false };
}

/** Real devices of one kind for a picker: no "default"/"communications" aliases, no duplicates, a readable label. */
export function deviceList(list: Pick<MediaDeviceInfo, "deviceId" | "kind" | "label">[], kind: MediaDeviceKind): { deviceId: string; label: string }[] {
  const seen = new Set<string>();
  const out: { deviceId: string; label: string }[] = [];
  for (const d of list) {
    if (d.kind !== kind || !d.deviceId || d.deviceId === "default" || d.deviceId === "communications" || seen.has(d.deviceId)) continue;
    seen.add(d.deviceId);
    out.push({ deviceId: d.deviceId, label: d.label || "" });
  }
  return out.map((d, i) => ({ ...d, label: d.label || `Device ${i + 1}` }));
}

/** #116: headsets that switch to the low-quality "hands-free" profile when the microphone is in use. */
export const isBluetoothLabel = (label: string) => /bluetooth|airpods|hands-?free|headset \(/i.test(label);

/** True when the chosen microphone or speaker looks like a Bluetooth headset. */
export function bluetoothInUse(list: Pick<MediaDeviceInfo, "deviceId" | "kind" | "label">[], mic = getDevice("mic"), speaker = getDevice("speaker")): boolean {
  // No choice = the system default: the "default" alias, or (Firefox/Safari expose none) the first device of that kind.
  const pick = (kind: MediaDeviceKind, id: string) => {
    const of = list.filter((d) => d.kind === kind);
    if (id) return of.filter((d) => d.deviceId === id);
    return of.filter((d) => d.deviceId === "default").concat(of.some((d) => d.deviceId === "default") ? [] : of.slice(0, 1));
  };
  return [...pick("audioinput", mic), ...pick("audiooutput", speaker)].some((d) => isBluetoothLabel(d.label));
}

export function useBluetoothHint(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const md = navigator.mediaDevices;
    const check = () =>
      void md
        ?.enumerateDevices()
        .then((l) => setOn(bluetoothInUse(l)))
        .catch(() => {});
    check();
    md?.addEventListener?.("devicechange", check);
    const off = onDeviceChange(check);
    return () => {
      md?.removeEventListener?.("devicechange", check);
      off();
    };
  }, []);
  return on;
}
