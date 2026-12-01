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
import Ltr from "./Ltr";
import { type MessageKey, t, useT } from "../lib/i18n";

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
const sr: Record<Level, MessageKey> = { ok: "diag.net.state.ok", warn: "diag.net.state.warn", bad: "diag.net.state.bad" };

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
  if (!window.isSecureContext) return { ok: false, detail: t("diag.ring.sw.https") };
  if (!("serviceWorker" in navigator)) return { ok: false, detail: t("diag.ring.sw.none") };
  const reg = await navigator.serviceWorker.getRegistration();
  if (reg?.active) return { ok: true, detail: t("diag.ring.sw.running") };
  try {
    await navigator.serviceWorker.register(apiUrl("/sw.js"), { scope: apiUrl("/") });
    return { ok: true, detail: t("diag.ring.sw.registered") };
  } catch (e) {
    return {
      ok: false,
      detail: t("diag.ring.sw.failed", { error: (e as Error).message }),
    };
  }
}

/** "Why didn't it ring?" checklist. Pass the caller's number to also check whether that caller is blocked. */
export default function RingCheck({ remote = "" }: { remote?: string }) {
  useT();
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
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => clearInterval(timer);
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
      title: reg === "registered" ? t("diag.ring.reg.ok", { label: p.label }) : t("diag.ring.reg.bad", { label: p.label }),
      detail: reg === "registered" ? t("diag.ring.reg.okDetail") : t("diag.ring.reg.badDetail", { state: reg }),
      fix:
        reg !== "registered" ? (
          <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => void phone.connect(p.id, true)}>
            {t("diag.page.reregister")}
          </button>
        ) : undefined,
    });
    const up = status?.profiles.find((s) => s.id === p.id);
    const upOk = up?.upstream === "registered";
    items.push({
      id: `up-${p.id}`,
      level: !up ? "warn" : upOk ? "ok" : "bad",
      title: upOk ? t("diag.ring.up.ok", { label: p.label }) : t("diag.ring.up.bad", { label: p.label }),
      detail: up ? t("diag.ring.up.detail", { state: up.upstream, n: up.browsers }) : t("diag.ring.up.loading"),
      fix: !upOk && up ? t("diag.ring.up.fix") : undefined,
    });
  }
  if (profiles.length === 0) items.push({ id: "noprof", level: "bad", title: t("diag.ring.noAccount"), fix: t("diag.ring.noAccountFix") });

  items.push({
    id: "dnd",
    level: dnd ? "bad" : "ok",
    title: dnd ? t("diag.ring.dnd.on") : t("diag.ring.dnd.off"),
    detail: dnd ? t("diag.ring.dnd.detail") : undefined,
    fix: dnd ? (
      <button className="btn-primary min-h-9 px-3 text-sm" onClick={() => phone.setDnd(false)}>
        {t("diag.ring.dnd.turnOff")}
      </button>
    ) : undefined,
  });

  if (scr)
    items.push(
      !scr.known
        ? { id: "scr", level: "ok", title: t("diag.ring.scr.none"), detail: t("diag.ring.scr.noneDetail") }
        : {
            id: "scr",
            level: scr.blocked ? "bad" : scr.quietActive ? "warn" : "ok",
            title: scr.blocked ? t("diag.ring.scr.blocked") : scr.quietActive ? t("diag.ring.scr.quiet") : t("diag.ring.scr.ok"),
            detail: scr.blocked ? t("diag.ring.scr.blockedDetail") : scr.quietActive ? t("diag.ring.scr.quietDetail") : undefined,
            fix: scr.blocked || scr.quietActive ? t("diag.ring.scr.fix") : undefined,
          },
    );

  const canAsk = support === "ok" && perm === "default";
  items.push(
    perm === "granted"
      ? { id: "perm", level: "ok", title: t("diag.ring.perm.ok") }
      : perm === "denied"
        ? { id: "perm", level: "bad", title: t("diag.ring.perm.blocked"), fix: t("diag.ring.perm.blockedFix") }
        : {
            id: "perm",
            level: "warn",
            title: t("diag.ring.perm.ask"),
            fix: canAsk ? (
              <button className="btn-primary min-h-9 px-3 text-sm" onClick={() => ask("notifications", subscribe)}>
                {t("diag.ring.perm.allow")}
              </button>
            ) : undefined,
          },
  );

  items.push({
    id: "push",
    level: push ? "ok" : support === "ok" && perm === "granted" ? "bad" : "warn",
    title: push ? t("diag.ring.push.ok") : t("diag.ring.push.bad"),
    detail: push ? t("diag.ring.push.okDetail") : t("diag.ring.push.badDetail"),
    fix:
      !push && support === "ok" && perm === "granted" ? (
        <button className="btn-ghost min-h-9 px-3 text-sm" onClick={subscribe}>
          {t("diag.ring.push.subscribe")}
        </button>
      ) : undefined,
  });

  if (sw) items.push({ id: "sw", level: sw.ok ? "ok" : "warn", title: sw.ok ? t("diag.ring.sw.on") : t("diag.ring.sw.off"), detail: sw.detail });

  if (isIOS())
    items.push(
      isStandalone()
        ? { id: "ios", level: "ok", title: t("diag.ring.ios.ok") }
        : { id: "ios", level: "bad", title: t("diag.ring.ios.bad"), detail: t("diag.ring.ios.detail"), fix: (installSteps() ?? []).join(" ") },
    );

  items.push({
    id: "open",
    level: "warn",
    title: t("diag.ring.open"),
    detail: t("diag.ring.openDetail"),
    fix: isIOS() ? t("diag.ring.openIos") : undefined,
  });

  const unlocked = beeped || !!navigator.userActivation?.hasBeenActive;
  items.push({
    id: "sound",
    level: unlocked ? "ok" : "warn",
    title: unlocked ? t("diag.ring.sound.ok") : t("diag.ring.sound.bad"),
    detail: t("diag.ring.sound.detail", { device: getDevice("ringer") ? t("diag.ring.sound.chosen") : t("diag.ring.sound.system") }),
    fix: (
      <button
        className="btn-ghost min-h-9 px-3 text-sm"
        onClick={() => {
          unlockAudio();
          keyBeep("5");
          setBeeped(true);
        }}
      >
        {t("diag.ring.sound.play")}
      </button>
    ),
  });

  items.push({
    id: "tab",
    level: tab === "other" ? "bad" : "ok",
    title: tab === "other" ? t("diag.ring.tab.other") : t("diag.ring.tab.mine"),
    detail: tab === "other" ? t("diag.ring.tab.detail") : undefined,
    fix:
      tab === "other" ? (
        <button className="btn-primary min-h-9 px-3 text-sm" onClick={takeOverPhone}>
          {t("diag.ring.tab.use")}
        </button>
      ) : undefined,
  });

  const problems = items.filter((i) => i.level !== "ok").length;
  return (
    <section aria-label={t("diag.page.whyNoRing")} className="space-y-2">
      <h2 className="text-sm font-medium text-muted">
        {t("diag.page.whyNoRing")}{remote ? <> (<Ltr>{remote}</Ltr>)</> : ""} · {problems === 0 ? t("diag.ring.allGood") : t("diag.ring.toCheck", { n: problems })}
      </h2>
      <ul className="card divide-y divide-border">
        {items.map((i) => (
          <li key={i.id} className="space-y-1 px-4 py-3">
            <div className="flex items-start gap-2 font-medium">
              <span aria-hidden="true" className={`mt-1.5 inline-block h-2.5 w-2.5 shrink-0 rounded-full ${dot[i.level]}`} />
              <span className="sr-only">{t(sr[i.level])}: </span>
              <span>{i.title}</span>
            </div>
            {i.detail && <p className="text-sm text-muted">{i.detail}</p>}
            {typeof i.fix === "string" ? <p className="text-sm">{t("admin.status.fix", { fix: i.fix })}</p> : i.fix}
          </li>
        ))}
      </ul>
      {err && <p className="text-sm text-danger">{err}</p>}
      {primer}
    </section>
  );
}
