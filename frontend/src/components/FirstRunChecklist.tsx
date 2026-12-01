import { Check, Circle } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { enablePush, pushEnabled, pushSupport } from "../lib/push";
import { uget, uset } from "../lib/storage";
import { useT } from "../lib/i18n";
import { startDemo } from "../phone/demo";
import { useApp } from "../store";
import { usePrimer } from "./PermissionPrimer";

// iOS Home Screen apps forget the microphone permission between launches and report "prompt" again, so remember on this
// device that the microphone worked once (device-wide, not user data) instead of nagging on every launch.
const MIC_OK_KEY = "dialdeck.mic.ok";
const micOk = () => {
  try {
    return localStorage.getItem(MIC_OK_KEY) === "1";
  } catch {
    return false;
  }
};
const rememberMic = () => {
  try {
    localStorage.setItem(MIC_OK_KEY, "1");
  } catch {
    /* private mode: just nag again */
  }
};

type InstallEvent = Event & { prompt: () => Promise<void> };

let deferredInstall: InstallEvent | null = null;
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstall = e as InstallEvent;
  });
}

function hidden(): boolean {
  return uget("checklist.hidden") === "1";
}

const standalone = () =>
  window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
const isIos = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

type Step = { id: string; title: string; done: boolean; help?: ReactNode; action?: ReactNode };

/** First-run card for the Phone page: what's left to do before the phone is fully usable. Hides itself when done. */
export default function FirstRunChecklist() {
  const t = useT();
  const { profiles, setPage } = useApp();
  const [gone, setGone] = useState(hidden);
  const [mic, setMic] = useState(false);
  const [push, setPush] = useState(false);
  const [installed, setInstalled] = useState(standalone);
  const [canInstall, setCanInstall] = useState(!!deferredInstall);
  const [called, setCalled] = useState(false);
  const [err, setErr] = useState("");
  const { ask, primer } = usePrimer();

  const refresh = useCallback(async () => {
    try {
      const st = await navigator.permissions?.query({ name: "microphone" as PermissionName });
      if (st?.state === "granted") rememberMic();
      setMic(st?.state === "granted" || (st?.state !== "denied" && micOk()));
    } catch {
      setMic(micOk()); // Safari/Firefox variants without a microphone permission query
    }
    setPush(await pushEnabled().catch(() => false));
    setInstalled(standalone());
    setCanInstall(!!deferredInstall);
    api
      .get<unknown[]>("/api/history?limit=1")
      .then((r) => {
        setCalled(r.length > 0);
        if (r.length > 0) {
          rememberMic(); // a call went through, so the microphone works on this device
          setMic(true);
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (gone) return;
    void refresh();
    const onPrompt = () => setCanInstall(true);
    const onInstalled = () => setInstalled(true);
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, [gone, refresh]);

  if (gone) return null;

  async function run(fn: () => Promise<void>) {
    setErr("");
    try {
      await fn();
    } catch (e) {
      setErr((e as Error).message);
    }
    await refresh();
  }

  const support = pushSupport();
  const steps: Step[] = [
    {
      id: "account",
      title: t("settings.checklist.account"),
      done: profiles.length > 0,
      help: profiles.length === 0 ? t("onboarding.demo.step") : undefined,
      action: (
        <div className="flex gap-2">
          {profiles.length === 0 && (
            <button className="btn-ghost min-h-9 px-3 text-sm" onClick={startDemo}>
              {t("onboarding.demo.try")}
            </button>
          )}
          <button className="btn-primary min-h-9 px-3 text-sm" onClick={() => setPage("profiles")}>
            {t("settings.profile.add")}
          </button>
        </div>
      ),
    },
    {
      id: "mic",
      title: t("settings.checklist.mic"),
      done: mic,
      action: (
        <button
          className="btn-ghost min-h-9 px-3 text-sm"
          onClick={() =>
            ask("mic", () => void run(async () => {
              try {
                const s = await navigator.mediaDevices.getUserMedia({ audio: true });
                s.getTracks().forEach((t) => t.stop());
                rememberMic();
                setMic(true);
              } catch {
                throw new Error(t("settings.checklist.micBlocked"));
              }
            }))
          }
        >
          {t("common.allow")}
        </button>
      ),
    },
    {
      id: "push",
      title: t("settings.checklist.push"),
      done: push,
      help:
        support === "ios-install"
          ? t("settings.checklist.pushIos")
          : support === "insecure"
            ? t("settings.checklist.pushHttps")
            : support === "unsupported"
              ? t("settings.checklist.pushUnsupported")
              : t("settings.checklist.pushWhy"),
      action:
        support === "ok" ? (
          <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => ask("notifications", () => void run(enablePush))}>
            {t("auth.totp.turnOn")}
          </button>
        ) : undefined,
    },
    {
      id: "install",
      title: t("settings.checklist.install"),
      done: installed,
      help: !canInstall && isIos() ? t("settings.checklist.installIos") : undefined,
      action: canInstall ? (
        <button
          className="btn-ghost min-h-9 px-3 text-sm"
          onClick={() =>
            run(async () => {
              await deferredInstall?.prompt();
              deferredInstall = null;
            })
          }
        >
          {t("settings.checklist.installBtn")}
        </button>
      ) : undefined,
    },
    { id: "call", title: t("settings.checklist.call"), done: called, help: t("settings.checklist.callHelp") },
  ];

  if (steps.every((s) => s.done)) return null;
  const left = steps.filter((s) => !s.done).length;

  return (
    <section className="card space-y-3 p-4" aria-label={t("settings.checklist.aria")}>
      <div className="flex items-baseline justify-between">
        <h2 className="font-semibold">{t("settings.checklist.title")}</h2>
        <span className="text-xs text-muted">{t("settings.checklist.left", { n: left })}</span>
      </div>
      <ul className="space-y-3">
        {steps.map((s) => (
          <li key={s.id} className="flex items-center gap-3">
            {s.done ? <Check size={18} className="shrink-0 text-ok" aria-hidden="true" /> : <Circle size={18} className="shrink-0 text-muted" aria-hidden="true" />}
            <div className="min-w-0 flex-1">
              <div className={s.done ? "text-muted line-through" : "font-medium"}>{s.title}</div>
              {!s.done && s.help && <div className="text-xs text-muted">{s.help}</div>}
            </div>
            {!s.done && s.action}
          </li>
        ))}
      </ul>
      {err && <p className="text-sm text-danger">{err}</p>}
      {primer}
      <button
        className="text-sm font-medium text-muted"
        onClick={() => {
          try {
            uset("checklist.hidden", "1");
          } catch {
            /* private mode: hide for this visit only */
          }
          setGone(true);
        }}
      >
        {t("settings.checklist.hide")}
      </button>
    </section>
  );
}
