import { SubPageHeader } from "../components/settings/ui";
import { useEffect, useState } from "react";
import { api } from "../api";
import { openRingCheck } from "../components/RingCheck";
import { usePhone } from "../phone/engine";
import { CHECK_SETTING, openSettings } from "../lib/settingsApi";
import { useApp } from "../store";
import { tRich, useT } from "../lib/i18n";

type Check = { id: string; level: "ok" | "info" | "warn" | "error"; title: string; detail: string; fix: string };

/** Admin-only setup checks: common misconfigurations with a suggested fix. */
function SetupChecks() {
  const t = useT();
  const user = useApp((s) => s.user);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    api.get<Check[]>("/api/system/checks").then(setChecks).catch(() => setChecks([]));
  }, []);
  if (!checks || checks.length === 0) return null;
  const bad = checks.filter((c) => c.level === "warn" || c.level === "error");
  const tone = (l: Check["level"]) => (l === "ok" ? "bg-ok" : l === "info" ? "bg-muted" : l === "warn" ? "bg-warn" : "bg-danger");
  const shown = open ? checks : bad;
  return (
    <section>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-medium text-muted">{bad.length === 0 ? t("admin.status.checksGood") : t("admin.status.checksReview", { n: bad.length })}</h2>
        <button className="text-xs text-accent" onClick={() => setOpen(!open)}>
          {open ? t("admin.status.onlyProblems") : t("admin.status.showAll")}
        </button>
      </div>
      <ul className="card divide-y divide-border">
        {shown.length === 0 && <li className="px-4 py-3 text-sm text-muted">{t("admin.status.nothing")}</li>}
        {shown.map((c) => (
          <li key={c.id} className="px-4 py-3">
            <div className="flex items-center gap-2 font-medium">
              <span aria-hidden="true" className={`inline-block h-2.5 w-2.5 shrink-0 rounded-full ${tone(c.level)}`} /> {c.title}
            </div>
            {c.detail && <p className="mt-1 text-sm text-muted">{c.detail}</p>}
            {c.fix && c.level !== "ok" && <p className="mt-1 text-sm">{t("admin.status.fix", { fix: c.fix })}</p>}
            {c.level !== "ok" && user?.role === "admin" && CHECK_SETTING[c.id] && (
              <button className="mt-2 text-sm text-accent" aria-label={t("admin.status.openAria", { title: c.title })} onClick={() => openSettings(CHECK_SETTING[c.id])}>
                {t("admin.status.openSettings")}
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function StatusPage() {
  const t = useT();
  const { status, loadStatus, setPage, user, activeProfileId } = useApp();
  const { reg, regError } = usePhone();

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const dot = (ok: boolean, warn = false) => `inline-block h-2.5 w-2.5 rounded-full ${ok ? "bg-ok" : warn ? "bg-warn" : "bg-danger"}`;

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4">
      <SubPageHeader title={t("settings.row.status")} />

      <button className="btn-ghost w-full justify-start text-sm text-accent" onClick={() => openRingCheck()}>
        {t("admin.status.notRinging")}
      </button>

      {user?.role === "admin" && (
        <button className="btn-ghost w-full justify-start text-sm text-accent" onClick={() => setPage("logs")}>
          {t("admin.status.logs")}
        </button>
      )}

      {user?.role === "admin" && <SetupChecks />}

      <section className="card divide-y divide-border">
        <div className="flex items-center justify-between px-4 py-3">
          <span>{t("admin.status.server")}</span>
          <span className="flex items-center gap-2 text-sm">
            <span className={dot(status?.asterisk === "up", status?.asterisk === "starting")} /> {status?.asterisk ?? "…"}
          </span>
        </div>
        <div className="px-4 py-3">
          <div className="flex items-center justify-between">
            <span>{t("admin.status.browser")}</span>
            <span className="flex items-center gap-2 text-sm">
              <span className={dot(reg === "registered", reg === "connecting")} /> {reg}
            </span>
          </div>
          {regError && <p className="mt-1 text-xs text-danger">{regError}</p>}
          {reg === "failed" && (
            <p className="mt-1 text-xs text-muted">{t("admin.status.failedHint")}</p>
          )}
        </div>
        {status?.last_error && <p className="px-4 py-3 text-sm text-danger">{t("admin.status.lastError", { error: status.last_error })}</p>}
      </section>

      <h2 className="pt-2 text-sm font-medium text-muted">{user?.role === "admin" ? t("admin.status.allAccounts") : t("admin.status.yourAccounts")}</h2>
      <ul className="card divide-y divide-border">
        {status?.profiles.length === 0 && <li className="px-4 py-3 text-muted">{t("admin.status.noAccounts")}</li>}
        {status?.profiles.map((p) => (
          <li key={p.id} className="flex items-center gap-3 px-4 py-3">
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">
                {p.label} {p.id === activeProfileId && <span className="text-xs text-accent">{t("admin.status.thisPhone")}</span>}
              </div>
              <div className="text-xs text-muted">
                {user?.role === "admin" && `${p.owner} · `}
                {t("admin.status.browsers", { n: p.browsers })}
              </div>
            </div>
            <span className="flex items-center gap-2 text-sm">
              <span className={dot(p.upstream === "Registered", p.upstream !== "Rejected")} />
              {p.upstream}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted">
        {tRich("admin.status.legend", { rejected: <b>{t("admin.status.rejected")}</b>, unregistered: <b>{t("admin.status.unregistered")}</b> })}
      </p>
    </div>
  );
}
