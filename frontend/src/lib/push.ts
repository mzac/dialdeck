// Notifications: web push (wakes a phone when DialDeck is closed) and local ones (tab in background).
import { api } from "../api";

export type PushSupport = "ok" | "ios-install" | "insecure" | "unsupported";

const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const isStandalone = () =>
  matchMedia("(display-mode: standalone)").matches || (navigator as unknown as { standalone?: boolean }).standalone === true;

export function pushSupport(): PushSupport {
  if (!window.isSecureContext) return "insecure";
  if (isIOS() && !isStandalone()) return "ios-install"; // iOS only allows push for Home Screen apps
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) return "unsupported";
  return "ok";
}

export async function registerServiceWorker() {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  try {
    await navigator.serviceWorker.register("/sw.js");
  } catch {
    /* self-signed certs can block service workers; the app still works without push */
  }
}

async function registration() {
  return "serviceWorker" in navigator ? navigator.serviceWorker.getRegistration() : undefined;
}

export async function pushEnabled(): Promise<boolean> {
  if (pushSupport() !== "ok" || Notification.permission !== "granted") return false;
  return !!(await (await registration())?.pushManager.getSubscription());
}

function keyBytes(b64: string) {
  const s = atob(b64.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (b64.length % 4)) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

export async function enablePush() {
  const perm = await Notification.requestPermission();
  if (perm !== "granted") throw new Error(perm === "denied" ? "Notifications are blocked for this site in your browser settings." : "Permission not granted.");
  await registerServiceWorker();
  const reg = await navigator.serviceWorker.ready;
  const { public_key } = await api.get<{ public_key: string }>("/api/push/key");
  let sub = await reg.pushManager.getSubscription();
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(public_key) });
  await api.post("/api/push/subscribe", sub.toJSON());
}

export async function disablePush() {
  const sub = await (await registration())?.pushManager.getSubscription();
  if (sub) {
    await api.post("/api/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => {});
    await sub.unsubscribe();
  }
}

/** Incoming call while the tab is hidden (DialDeck still connected). */
export async function showCallNotification(title: string, body: string) {
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  const reg = await registration();
  if (reg) await reg.showNotification(title, { body, tag: "dialdeck-call", requireInteraction: true, icon: "/icon-192.png", data: { url: "/" } });
  else new Notification(title, { body, tag: "dialdeck-call", icon: "/icon-192.png" });
}

export async function closeCallNotifications() {
  const reg = await registration();
  (await reg?.getNotifications({ tag: "dialdeck-call" }))?.forEach((n) => n.close());
}

/** This browser's push endpoint (null when not subscribed). Send it with logout so the server drops the subscription. */
export async function currentPushEndpoint(): Promise<string | null> {
  try {
    return (await (await registration())?.pushManager.getSubscription())?.endpoint ?? null;
  } catch {
    return null;
  }
}

/** Parses a notification URL like "/?call=3&answer=1". Returns the profile id and whether to auto-answer. */
export function parseCallIntent(url: string): { profile: number; answer: boolean } | null {
  const q = new URL(url, location.origin).searchParams;
  const profile = Number(q.get("call"));
  return profile ? { profile, answer: q.get("answer") === "1" } : null;
}

/** Remove this browser's push subscription locally (after the server has been told to forget it). */
export async function unsubscribeThisDevice(): Promise<void> {
  try {
    await (await (await registration())?.pushManager.getSubscription())?.unsubscribe();
  } catch {
    /* ignore */
  }
}
