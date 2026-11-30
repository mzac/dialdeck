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
