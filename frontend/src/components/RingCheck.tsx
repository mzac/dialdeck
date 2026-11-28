import { apiUrl } from "../lib/base";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { getDevice } from "../lib/audioDevices";
import { installSteps, isIOS, isStandalone } from "../lib/platform";
import { enablePush, pushEnabled, pushSupport } from "../lib/push";
import { takeOverPhone, useTab } from "../lib/tabLock";
import { phone, usePhone } from "../phone/engine";
import { keyBeep, unlockAudio } from "../phone/tones";
import { useApp } from "../store";
import { usePrimer } from "./PermissionPrimer";

const FLAG = "dialdeck.ringcheck";

/** Open Diagnostics on the "Why didn't it ring?" view (Recents empty state / a missed call's menu call this). */
export function openRingCheck(remote?: string) {
  try {
    sessionStorage.setItem(FLAG, remote || "1");
  } catch {
    /* ignore */
  }
  useApp.getState().setPage("diag");
}
/** Read-and-clear the flag set by openRingCheck. null = not requested, else the caller number ("" if none). */
export function takeRingCheckRequest(): string | null {
  try {
    const v = sessionStorage.getItem(FLAG);
    sessionStorage.removeItem(FLAG);
    return v === null ? null : v === "1" ? "" : v;
  } catch {
    return null;
  }
}

type Level = "ok" | "warn" | "bad";
type Item = { id: string; level: Level; title: string; detail?: string; fix?: ReactNode };

const dot: Record<Level, string> = { ok: "bg-ok", warn: "bg-warn", bad: "bg-danger" };
const sr: Record<Level, string> = { ok: "OK", warn: "Check", bad: "Problem" };

type Screening = { quietActive: boolean | null; blocked: boolean; known: boolean };

async function loadScreening(remote: string): Promise<Screening> {
  try {
    // The screening API may not exist on this server (404): then nothing is screened.
    const s = await api.get<Record<string, unknown>>("/api/screening");
    const qh = s?.quiet_hours as { active?: boolean } | undefined;
    const q = s?.quiet_hours_active ?? s?.quiet_active ?? qh?.active ?? null;
    const list: unknown[] = Array.isArray(s?.blocked) ? (s.blocked as unknown[]) : [];
    const digits = remote.replace(/\D/g, "");
    const blocked =
      !!digits &&
      list.some((b) => {
        const n = typeof b === "string" ? b : String((b as { number?: string })?.number ?? "");
        return n.replace(/\D/g, "") === digits;
      });
    return { quietActive: typeof q === "boolean" ? q : null, blocked, known: true };
  } catch {
    return { quietActive: null, blocked: false, known: false };
  }
}

async function swState(): Promise<{ ok: boolean; detail: string }> {
  if (!window.isSecureContext) return { ok: false, detail: "This page is not on HTTPS, so the browser blocks service workers." };
  if (!("serviceWorker" in navigator)) return { ok: false, detail: "This browser has no service worker support." };
  const reg = await navigator.serviceWorker.getRegistration();
  if (reg?.active) return { ok: true, detail: "Running." };
  try {
    await navigator.serviceWorker.register(apiUrl("/sw.js"), { scope: apiUrl("/") });
    return { ok: true, detail: "Registered just now." };
  } catch (e) {
    return {
      ok: false,
      detail: `${(e as Error).message}. If DialDeck uses a self-signed certificate, browsers refuse service workers even after you click through the warning. Notifications while the app is closed will not work until it has a trusted HTTPS certificate (for example Let's Encrypt).`,
    };
  }
}

/** "Why didn't it ring?" checklist. Pass the caller's number to also check whether that caller is blocked. */
export default function RingCheck({ remote = "" }: { remote?: string }) {
  const { profiles, status, loadStatus } = useApp();
  const { regByProfile, dnd } = usePhone();
  const tab = useTab((s) => s.state);
  const [push, setPush] = useState(false);
  const [perm, setPerm] = useState<string>("Notification" in window ? Notification.permission : "unsupported");
  const [sw, setSw] = useState<{ ok: boolean; detail: string } | null>(null);
  const [scr, setScr] = useState<Screening | null>(null);
  const [err, setErr] = useState("");
  const [beeped, setBeeped] = useState(false);
  const { ask, primer } = usePrimer();

  const refresh = useCallback(async () => {
    void loadStatus();
    setPerm("Notification" in window ? Notification.permission : "unsupported");
    setPush(await pushEnabled().catch(() => false));
    setSw(await swState());
    setScr(await loadScreening(remote));
  }, [loadStatus, remote]);

  useEffect(() => {
    void refresh();
    const t = window.setInterval(() => void refresh(), 5000);
    return () => clearInterval(t);
  }, [refresh]);

  const support = pushSupport();
  const items: Item[] = [];
  const subscribe = () => {
    setErr("");
    enablePush()
      .catch((e: Error) => setErr(e.message))
      .finally(() => void refresh());
  };

  for (const p of profiles) {
    const reg = regByProfile[p.id]?.reg ?? "off";
    items.push({
      id: `reg-${p.id}`,
      level: reg === "registered" ? "ok" : reg === "connecting" ? "warn" : "bad",
      title: reg === "registered" ? `This device is registered (${p.label})` : `This device is not registered (${p.label})`,
      detail: reg === "registered" ? "Calls to this line ring here while DialDeck is open." : `State: ${reg}. Nothing can ring here until it is registered.`,
      fix:
        reg !== "registered" ? (
          <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => void phone.connect(p.id, true)}>
            Re-register
          </button>
        ) : undefined,
    });
    const up = status?.profiles.find((s) => s.id === p.id);
    const upOk = up?.upstream === "registered";
    items.push({
      id: `up-${p.id}`,
      level: !up ? "warn" : upOk ? "ok" : "bad",
      title: upOk ? `DialDeck is registered with your PBX (${p.label})` : `DialDeck is not registered with your PBX (${p.label})`,
      detail: up ? `PBX state: ${up.upstream}. Devices online on this account: ${up.browsers}.` : "Status not loaded yet.",
      fix: !upOk && up ? "Check the account's server, username and password under Accounts. The PBX sends no calls to a line that is not registered." : undefined,
    });
  }
  if (profiles.length === 0) items.push({ id: "noprof", level: "bad", title: "No SIP account yet", fix: "Add an account under Accounts." });

  items.push({
    id: "dnd",
    level: dnd ? "bad" : "ok",
    title: dnd ? "Do Not Disturb is on" : "Do Not Disturb is off",
    detail: dnd ? "Incoming calls are rejected on this device." : undefined,
    fix: dnd ? (
      <button className="btn-primary min-h-9 px-3 text-sm" onClick={() => phone.setDnd(false)}>
        Turn off Do Not Disturb
      </button>
    ) : undefined,
  });

  if (scr)
    items.push(
      !scr.known
        ? { id: "scr", level: "ok", title: "No call screening is set up", detail: "Quiet hours and blocking are not in use on this server." }
        : {
            id: "scr",
            level: scr.blocked ? "bad" : scr.quietActive ? "warn" : "ok",
            title: scr.blocked ? "This caller is blocked" : scr.quietActive ? "Quiet hours are active right now" : "Quiet hours and blocking are not stopping calls",
            detail: scr.blocked ? "Calls from this number are rejected before they ring." : scr.quietActive ? "Calls are silenced during quiet hours." : undefined,
            fix: scr.blocked || scr.quietActive ? "Change this under Settings > Call screening." : undefined,
          },
    );

  const canAsk = support === "ok" && perm === "default";
  items.push(
    perm === "granted"
      ? { id: "perm", level: "ok", title: "Notifications are allowed" }
      : perm === "denied"
        ? { id: "perm", level: "bad", title: "Notifications are blocked", fix: "Allow notifications in your browser's site settings (lock icon in the address bar), then come back here." }
        : {
            id: "perm",
            level: "warn",
            title: "Notifications are not allowed yet",
            fix: canAsk ? (
              <button className="btn-primary min-h-9 px-3 text-sm" onClick={() => ask("notifications", subscribe)}>
                Allow notifications
              </button>
            ) : undefined,
          },
  );

  items.push({
    id: "push",
    level: push ? "ok" : support === "ok" && perm === "granted" ? "bad" : "warn",
    title: push ? "Push is subscribed on this device" : "Push is not subscribed on this device",
    detail: push ? "A notification can reach this device when DialDeck is closed." : "Without it, calls only ring while DialDeck is open.",
    fix:
      !push && support === "ok" && perm === "granted" ? (
        <button className="btn-ghost min-h-9 px-3 text-sm" onClick={subscribe}>
          Subscribe
        </button>
      ) : undefined,
  });

  if (sw) items.push({ id: "sw", level: sw.ok ? "ok" : "warn", title: sw.ok ? "Service worker is running" : "Service worker is not running", detail: sw.detail });

  if (isIOS())
    items.push(
      isStandalone()
        ? { id: "ios", level: "ok", title: "Installed to the Home Screen" }
        : { id: "ios", level: "bad", title: "Not installed to the Home Screen", detail: "iPhone and iPad only deliver notifications to Home Screen apps.", fix: (installSteps() ?? []).join(" ") },
    );

  items.push({
    id: "open",
    level: "warn",
    title: "DialDeck has to stay open to ring",
    detail: "Browsers put background tabs to sleep and phones suspend web apps. Keep it open, or rely on notifications.",
    fix: isIOS() ? "See the iOS reliability guide below." : undefined,
  });

  const unlocked = beeped || !!navigator.userActivation?.hasBeenActive;
  items.push({
    id: "sound",
    level: unlocked ? "ok" : "warn",
    title: unlocked ? "Sound is unlocked in this tab" : "The browser may block ringing sound until you tap",
    detail: `Ringer: ${getDevice("ringer") ? "chosen output device" : "system default"}. Check the device volume and the silent switch.`,
    fix: (
      <button
        className="btn-ghost min-h-9 px-3 text-sm"
        onClick={() => {
          unlockAudio();
          keyBeep("5");
          setBeeped(true);
        }}
      >
        Play test sound
      </button>
    ),
  });

  items.push({
    id: "tab",
    level: tab === "other" ? "bad" : "ok",
    title: tab === "other" ? "Another tab or window owns the phone" : "This tab owns the phone",
    detail: tab === "other" ? "Only one DialDeck tab rings at a time." : undefined,
    fix:
      tab === "other" ? (
        <button className="btn-primary min-h-9 px-3 text-sm" onClick={takeOverPhone}>
          Use here
        </button>
      ) : undefined,
  });

  const problems = items.filter((i) => i.level !== "ok").length;
  return (
    <section aria-label="Why didn't it ring?" className="space-y-2">
      <h2 className="text-sm font-medium text-muted">
        Why didn't it ring?{remote ? ` (${remote})` : ""} · {problems === 0 ? "all good" : `${problems} to check`}
      </h2>
      <ul className="card divide-y divide-border">
        {items.map((i) => (
          <li key={i.id} className="space-y-1 px-4 py-3">
            <div className="flex items-start gap-2 font-medium">
              <span className={`mt-1.5 inline-block h-2.5 w-2.5 shrink-0 rounded-full ${dot[i.level]}`} />
              <span className="sr-only">{sr[i.level]}: </span>
              <span>{i.title}</span>
            </div>
            {i.detail && <p className="text-sm text-muted">{i.detail}</p>}
            {typeof i.fix === "string" ? <p className="text-sm">Fix: {i.fix}</p> : i.fix}
          </li>
        ))}
      </ul>
      {err && <p className="text-sm text-danger">{err}</p>}
      {primer}
    </section>
  );
}
