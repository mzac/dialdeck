import { ChevronLeft, Copy, ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import ComponentList from "../components/help/ComponentList";
import { useT } from "../lib/i18n";
import { toast } from "../lib/toast";
import { useApp } from "../store";

declare const __APP_VERSION__: string;

const REPO = "https://github.com/mzac/dialdeck";
type Build = { version: string; commit: string | null; image_tag: string | null };
type Server = { uptime_seconds: number; asterisk: string | null; migrations: { applied: number; latest: number } };

type UpdateInfo = { enabled: boolean; current: string; latest: string | null; url: string | null; checked_at: number | null; available: boolean };

/** Settings > About. Everything here is read from the running server; nothing is fetched from outside. */
export default function About({ onBack }: { onBack: () => void }) {
  const t = useT();
  const user = useApp((s) => s.user);
  const [build, setBuild] = useState<Build | null>(null);
  const [server, setServer] = useState<Server | null | "failed">(null);
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const isAdmin = user?.role === "admin";

  useEffect(() => {
    api.get<Build>("/api/about/build").then(setBuild).catch(() => {});
    if (isAdmin) api.get<Server>("/api/about/server").then(setServer).catch(() => setServer("failed"));
    if (isAdmin) api.get<UpdateInfo>("/api/about/update").then(setUpdate).catch(() => {});
  }, [isAdmin]);

  const version = build?.version ?? (typeof __APP_VERSION__ === "string" ? __APP_VERSION__ : "dev");
  const text = [`DialDeck ${version}`, build?.commit && `commit ${build.commit}`, build?.image_tag && `image ${build.image_tag}`].filter(Boolean).join(" · ");
  const tag = /^\d+\.\d+\.\d+/.test(version) ? `v${version.replace(/^v/, "")}` : "";
  const links: [string, string][] = [
    [t("about.link.project"), REPO],
    [t("about.link.docs"), `${REPO}/tree/main/docs`],
    [t("about.link.privacy"), `${REPO}/blob/main/PRIVACY.md`],
    [t("about.link.security"), `${REPO}/blob/main/SECURITY.md`],
    [t("about.link.release"), tag ? `${REPO}/releases/tag/${tag}` : `${REPO}/releases`],
  ];

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4 pb-10">
      <div className="flex items-center gap-2">
        <button onClick={onBack} className="-ms-2 p-2 text-muted" aria-label={t("about.back")}>
          <ChevronLeft className="rtl:rotate-180" />
        </button>
        <h1 className="text-xl font-semibold">{t("about.title")}</h1>
      </div>

      <section className="card space-y-2 p-4">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-muted">{t("about.version")}</dt>
          <dd data-testid="about-version" className="min-w-0 break-words font-medium">{version}</dd>
          {build?.commit && (
            <>
              <dt className="text-muted">{t("about.commit")}</dt>
              <dd className="min-w-0 break-all font-mono text-xs">{build.commit}</dd>
            </>
          )}
          {build?.image_tag && (
            <>
              <dt className="text-muted">{t("about.imageTag")}</dt>
              <dd className="min-w-0 break-all font-mono text-xs">{build.image_tag}</dd>
            </>
          )}
        </dl>
        <button
          className="btn-ghost w-full"
          onClick={() =>
            navigator.clipboard
              ?.writeText(text)
              .then(() => toast(t("about.copied"), { tone: "success" }))
              .catch(() => toast(t("about.copyFailed"), { tone: "warn" }))
          }
        >
          <Copy size={16} /> {t("about.copyBuild")}
        </button>
      </section>

      <section className="card divide-y divide-border">
        <h2 className="px-4 py-3 font-semibold">{t("about.links")}</h2>
        {links.map(([label, href]) => (
          <a key={href} href={href} target="_blank" rel="noopener noreferrer" className="flex min-h-12 items-center justify-between gap-3 px-4 text-accent active:bg-surface-2">
            <span className="min-w-0 break-words">{label}</span>
            <ExternalLink size={14} className="shrink-0" />
          </a>
        ))}
      </section>

      <p className="rounded-xl bg-surface-2 p-3 text-sm text-muted">{t("about.noCallHome")}</p>

      {isAdmin && (
        <section className="card space-y-2 p-4" aria-label={t("about.server")}>
          <h2 className="font-semibold">{t("about.server")}</h2>
          {server === "failed" && <p className="text-sm text-danger">{t("about.server.failed")}</p>}
          {server && server !== "failed" && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              <dt className="text-muted">{t("about.server.uptime")}</dt>
              <dd>{uptime(server.uptime_seconds, t)}</dd>
              <dt className="text-muted">{t("about.server.asterisk")}</dt>
              <dd className="min-w-0 break-words">{server.asterisk ?? t("about.server.asteriskNone")}</dd>
              <dt className="text-muted">{t("about.server.migrations")}</dt>
              <dd>{t("about.server.migrationsValue", { applied: server.migrations.applied, latest: server.migrations.latest })}</dd>
            </dl>
          )}
          {update && (
            <p className="text-sm" data-testid="about-update">
              {!update.enabled ? (
                <span className="text-muted">{t("about.update.off")}</span>
              ) : update.available && update.latest ? (
                <>
                  <span className="font-medium">{t("about.update.available", { version: `v${update.latest}` })}</span>{" "}
                  {update.url && (
                    <a href={update.url} target="_blank" rel="noopener noreferrer" className="text-accent">
                      {t("about.update.link")}
                    </a>
                  )}
                </>
              ) : (
                <span className="text-muted">{t(update.latest ? "about.update.current" : "about.update.unknown")}</span>
              )}
            </p>
          )}
        </section>
      )}

      <section className="card space-y-3 p-4">
        <h2 className="font-semibold">{t("about.components")}</h2>
        <p className="text-sm text-muted">{t("about.asteriskNote")}</p>
        <ComponentList />
      </section>
    </div>
  );
}

function uptime(s: number, t: ReturnType<typeof useT>): string {
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  return [d && t("about.days", { n: d }), (d || h) && t("about.hours", { n: h }), t("about.minutes", { n: m })].filter(Boolean).join(" ");
}
