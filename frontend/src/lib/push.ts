import { apiUrl } from "./base";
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

/** Why the service worker couldn't start (e.g. an untrusted/self-signed HTTPS certificate), or "" if it's fine. */
export let serviceWorkerError = "";

const SW_MARK = "?app=dialdeck";
type Worker = { scriptURL: string } | null | undefined;

/** True only for DialDeck's own worker: `<scope>sw.js?app=dialdeck`, or the old unmarked `<scope>sw.js` of that exact scope. */
export function isDialDeckWorker(r: { scope: string; active?: Worker; waiting?: Worker; installing?: Worker }): boolean {
  const raw = (r.active ?? r.waiting ?? r.installing)?.scriptURL;
  if (!raw) return false;
  const u = new URL(raw);
  const scope = new URL(r.scope);
  if (u.origin !== scope.origin || u.pathname !== scope.pathname + "sw.js") return false;
  return u.search === SW_MARK || u.search === "";
}

export async function registerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return null;
  try {
    // BASE_PATH changed (e.g. "/" -> "/dd"): a root-scope worker from the old deployment would still control this page.
    const here = apiUrl("/");
    for (const r of await navigator.serviceWorker.getRegistrations()) {
      const scope = new URL(r.scope).pathname;
      if (scope !== here && here.startsWith(scope) && isDialDeckWorker(r)) await r.unregister();
    }
    const reg = await navigator.serviceWorker.register(apiUrl("/sw.js") + SW_MARK, { scope: apiUrl("/") });
    serviceWorkerError = "";
    return reg;
  } catch (e) {
    // Browsers refuse service workers on pages whose certificate isn't trusted (self-signed),
    // which also rules out web push. The rest of the app works without it.
    serviceWorkerError = (e as Error).message || "service worker blocked";
    return null;
  }
}

const SW_BLOCKED =
  "Notifications are on while DialDeck is open in a tab. To also get calls when it's closed, the browser needs a trusted HTTPS certificate (a self-signed one blocks background notifications).";

function withTimeout<T>(p: Promise<T>, ms: number, msg: string): Promise<T> {
  return Promise.race([p, new Promise<T>((_, rej) => setTimeout(() => rej(new Error(msg)), ms))]);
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
  const registered = await registerServiceWorker();
  if (!registered) throw new Error(SW_BLOCKED);
  const reg = await withTimeout(navigator.serviceWorker.ready, 10000, SW_BLOCKED);
  const { public_key } = await api.get<{ public_key: string }>("/api/push/key");
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    try {
      sub = await withTimeout(
        reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(public_key) }),
        15000,
        "The browser's push service didn't respond. Check your connection and try again.",
      );
    } catch (e) {
      const m = (e as Error).message;
      throw new Error(/push service|AbortError|registration failed/i.test(m) ? `Couldn't reach the browser's push service (${m}).` : m);
    }
  }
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
  if (reg) await reg.showNotification(title, { body, tag: "dialdeck-call", requireInteraction: true, icon: apiUrl("/icon-192.png"), data: { url: apiUrl("/") } });
  else new Notification(title, { body, tag: "dialdeck-call", icon: apiUrl("/icon-192.png") });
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
