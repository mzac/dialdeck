// Camera selection and small video helpers. Like the audio devices: remembered per browser, "" = system default.

import { useEffect, useState } from "react";

const KEY = "dialdeck.dev.camera";
const listeners = new Set<() => void>();

export function getCamera(): string {
  try {
    return localStorage.getItem(KEY) || "";
  } catch {
    return "";
  }
}

export function setCamera(id: string) {
  try {
    if (id) localStorage.setItem(KEY, id);
    else localStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
  listeners.forEach((fn) => fn());
}

export function onCameraChange(fn: () => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

/** The browser can capture and send video (needs HTTPS or localhost, like the microphone). */
export const canVideo = () =>
  typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof RTCPeerConnection !== "undefined";

/** Camera constraints for calls. 640x480 at 24 fps keeps the pass-through bitrate modest (sender cap: 800 kbps). */
export function cameraConstraints(extra?: MediaTrackConstraints): MediaTrackConstraints {
  const id = getCamera();
  return { ...(id ? { deviceId: { ideal: id } } : {}), width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 24 }, ...extra };
}

export const MAX_VIDEO_BITRATE = 800_000;

/** Human text for a getUserMedia failure on the camera. */
export function cameraMessage(e: unknown): string {
  const err = e as { name?: string; message?: string };
  const name = err?.name ?? "";
  const msg = err?.message ?? "";
  if (/NotAllowed|Permission/i.test(name + msg)) return "Camera blocked. Allow it in your browser settings.";
  if (/NotFound|DevicesNotFound|Overconstrained/i.test(name)) return "No camera found.";
  if (/NotReadable|TrackStart|AbortError/i.test(name)) return "The camera is in use by another app.";
  if (/SecurityError/i.test(name)) return "Needs HTTPS: the camera only works on secure pages.";
  return msg || "Couldn't start the camera.";
}

export async function listCameras(): Promise<MediaDeviceInfo[]> {
  try {
    return (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
  } catch {
    return [];
  }
}

/** Live list of cameras (re-read when one is plugged in or permission is granted). */
export function useCameras() {
  const [cams, setCams] = useState<MediaDeviceInfo[]>([]);
  useEffect(() => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    let alive = true;
    const load = () => void listCameras().then((c) => alive && setCams(c));
    load();
    navigator.mediaDevices.addEventListener?.("devicechange", load);
    return () => {
      alive = false;
      navigator.mediaDevices.removeEventListener?.("devicechange", load);
    };
  }, []);
  return cams;
}

export const isSafari = () => {
  const ua = navigator.userAgent;
  return /Safari\//.test(ua) && !/Chrome\/|Chromium\/|CriOS|FxiOS|Android/.test(ua);
};
export const isIOS = () => /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

/** SDP modifier: put H.264 first in video m-lines. iOS Safari has a hardware H.264 codec; VP8 is software there. */
export async function preferH264(desc: RTCSessionDescriptionInit): Promise<RTCSessionDescriptionInit> {
  if (!desc.sdp) return desc;
  const lines = desc.sdp.split("\r\n");
  const out: string[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i]!;
    if (!line.startsWith("m=video")) {
      out.push(line);
      i++;
      continue;
    }
    let end = i + 1;
    while (end < lines.length && !lines[end]!.startsWith("m=")) end++;
    const section = lines.slice(i + 1, end);
    const h264 = new Set<string>();
    for (const l of section) {
      const m = /^a=rtpmap:(\d+) H264\//i.exec(l);
      if (m) h264.add(m[1]!);
    }
    const parts = line.split(" ");
    const head = parts.slice(0, 3);
    const pts = parts.slice(3);
    out.push([...head, ...pts.filter((p) => h264.has(p)), ...pts.filter((p) => !h264.has(p))].join(" "));
    out.push(...section);
    i = end;
  }
  return { type: desc.type, sdp: out.join("\r\n") };
}

/** Does this SDP body offer a live video stream (m=video with a non-zero port)? */
export const sdpHasVideo = (body: string | undefined) => !!body && /^m=video\s+[1-9]\d*\s/m.test(body);

const KEEP_EXT = /sdes:mid|video-orientation|ssrc-audio-level/;
const DROP_AUDIO = new Set(["RED", "CN", "G722"]);

/**
 * Shrink an SDP that carries video. Chrome's video offer lists ~25 codecs, RTX/RED/FEC pairs, a dozen header
 * extensions and per-stream msid lines, so a call with video easily passes 6 KB, and Asterisk's pjsip drops any WebSocket
 * message over ~4000 bytes including the SIP headers ("Rx buffer overflow"). Asterisk relays only VP8 and one H.264 flavour
 * anyway, and ignores the rest. With BUNDLE the later m-sections share the first one's transport, so their ICE candidates
 * go too. Audio-only SDPs are returned untouched.
 */
export function slimVideoSdp(sdp: string): string {
  if (!/^m=video /m.test(sdp)) return sdp;
  const lines = sdp.split("\r\n");
  const bundled = lines.some((l) => l.startsWith("a=group:BUNDLE"));
  const out: string[] = [];
  let i = 0;
  let first = true;
  while (i < lines.length) {
    const line = lines[i]!;
    if (!line.startsWith("m=")) {
      out.push(line);
      i++;
      continue;
    }
    let end = i + 1;
    while (end < lines.length && !lines[end]!.startsWith("m=")) end++;
    const isFirst = first;
    first = false;
    // TCP candidates aren't used; with BUNDLE only the first section needs candidates; msid/xr/rsize are never read.
    const section = lines.slice(i + 1, end).filter((l) => {
      if (/^a=candidate:/.test(l)) return !/ tcp /.test(l) && (isFirst || !bundled);
      return !/^a=(msid:|rtcp-xr:|ssrc:\d+ msid:)/.test(l);
    });
    const isVideo = line.startsWith("m=video ");
    const names = new Map<string, string>();
    const clocks = new Map<string, string>();
    const fmtp = new Map<string, string>();
    for (const l of section) {
      const m = /^a=rtpmap:(\d+) ([A-Za-z0-9-]+)\/(\d+)/.exec(l);
      if (m) {
        names.set(m[1]!, m[2]!.toUpperCase());
        clocks.set(m[1]!, m[3]!);
      }
      const f = /^a=fmtp:(\d+) (.*)$/.exec(l);
      if (f) fmtp.set(f[1]!, f[2]!);
    }
    const parts = line.split(" ");
    const keep = new Set<string>();
    if (isVideo) {
      let h264: string | null = null;
      for (const pt of parts.slice(3)) {
        const n = names.get(pt);
        if (n === "VP8") keep.add(pt);
        else if (n === "H264" && /packetization-mode=1/.test(fmtp.get(pt) ?? "")) {
          // one flavour is enough: prefer constrained baseline (42xx), the most widely decodable
          if (h264 === null || (/profile-level-id=42/.test(fmtp.get(pt) ?? "") && !/profile-level-id=42/.test(fmtp.get(h264) ?? ""))) h264 = pt;
        }
      }
      if (h264 !== null) keep.add(h264);
      if (keep.size === 0) {
        out.push(line, ...section); // nothing we can relay: leave the section alone
        i = end;
        continue;
      }
    } else {
      for (const pt of parts.slice(3)) {
        const n = names.get(pt);
        if (n && (DROP_AUDIO.has(n) || (n === "TELEPHONE-EVENT" && clocks.get(pt) === "48000"))) continue;
        keep.add(pt);
      }
    }
    const rtxSsrc = new Set<string>();
    for (const l of section) {
      const g = /^a=ssrc-group:FID (\d+) (\d+)/.exec(l);
      if (g) rtxSsrc.add(g[2]!);
    }
    out.push([...parts.slice(0, 3), ...parts.slice(3).filter((p) => keep.has(p))].join(" "));
    for (const l of section) {
      const pt = /^a=(?:rtpmap|fmtp|rtcp-fb):(\d+) /.exec(l)?.[1];
      if (pt !== undefined && !keep.has(pt)) continue;
      if (isVideo && /^a=rtcp-fb:\d+ transport-cc/.test(l)) continue;
      if (l.startsWith("a=ssrc-group:")) continue;
      const ss = /^a=ssrc:(\d+) /.exec(l)?.[1];
      if (ss !== undefined && rtxSsrc.has(ss)) continue;
      if (l.startsWith("a=extmap:") && !KEEP_EXT.test(l)) continue;
      out.push(l);
    }
    i = end;
  }
  return out.join("\r\n");
}
