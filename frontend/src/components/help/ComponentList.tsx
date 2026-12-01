import { Download, ExternalLink } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { type MessageKey, useT } from "../../lib/i18n";
import { type Component, type ComponentList as Data, filterComponents, toCycloneDx } from "./sbom";

const GROUPS = ["all", "app", "server", "web", "os"] as const;
const GROUP_LABEL: Record<(typeof GROUPS)[number], MessageKey> = {
  all: "about.group.all",
  app: "about.group.app",
  server: "about.group.server",
  web: "about.group.web",
  os: "about.group.os",
};
const ASTERISK_SOURCE = "https://downloads.asterisk.org/pub/telephony/asterisk/";

/** Searchable, grouped component and licence list. The data is the static file the image build generates. */
export default function ComponentList() {
  const t = useT();
  const [data, setData] = useState<Data | null | "none">(null);
  const [q, setQ] = useState("");
  const [group, setGroup] = useState<(typeof GROUPS)[number]>("all");
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    api.get<Data>("/api/about/components").then(setData).catch(() => setData("none"));
  }, []);

  const shown = useMemo(() => (data && data !== "none" ? filterComponents(data.components, q, group) : []), [data, q, group]);

  if (data === null) return <p className="text-sm text-muted">{t("about.components.loading")}</p>;
  if (data === "none") return <p className="text-sm text-muted">{t("about.components.unavailable")}</p>;

  function download() {
    const blob = new Blob([JSON.stringify(toCycloneDx(data as Data), null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `dialdeck-${(data as Data).version}.cdx.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">{t("about.components.intro")}</p>
      <input
        type="search"
        className="input w-full"
        aria-label={t("about.components.search")}
        placeholder={t("about.components.search")}
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <div className="flex flex-wrap gap-2" role="group" aria-label={t("about.components")}>
        {GROUPS.map((g) => (
          <button key={g} aria-pressed={group === g} onClick={() => setGroup(g)} className={`btn min-h-9 px-3 text-sm ${group === g ? "bg-accent text-accent-fg" : "bg-surface-2"}`}>
            {t(GROUP_LABEL[g])}
          </button>
        ))}
      </div>
      <div className="text-xs text-muted" aria-live="polite">
        {t("about.components.count", { shown: shown.length, total: data.components.length })}
      </div>
      <ul className="divide-y divide-border rounded-xl border border-border">
        {shown.length === 0 && <li className="p-3 text-sm text-muted">{t("about.components.empty")}</li>}
        {shown.map((c) => {
          const id = `${c.type}/${c.name}`;
          return (
            <li key={id}>
              <button className="flex min-h-12 w-full items-center gap-2 px-3 py-2 text-start" aria-expanded={open === id} onClick={() => setOpen(open === id ? null : id)}>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{c.name}</span>
                  <span className="block truncate text-xs text-muted">
                    {c.version} · {c.license || "?"}
                  </span>
                </span>
                <span className="shrink-0 rounded bg-surface-2 px-2 py-0.5 text-xs text-muted">{t(GROUP_LABEL[c.type])}</span>
              </button>
              {open === id && <Detail c={c} texts={data.licenseTexts} />}
            </li>
          );
        })}
      </ul>
      <button className="btn-ghost w-full" onClick={download}>
        <Download size={16} /> {t("about.components.sbom")}
      </button>
    </div>
  );
}

function Detail({ c, texts }: { c: Component; texts: Record<string, string> }) {
  const t = useT();
  const source = c.source ?? (c.name === "asterisk" ? ASTERISK_SOURCE : "");
  return (
    <div className="space-y-2 bg-surface-2 px-3 py-3 text-sm">
      {c.note && <p>{c.note}</p>}
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {/^https?:\/\//.test(c.url) && (
          <a className="inline-flex items-center gap-1 text-accent underline" href={c.url} target="_blank" rel="noopener noreferrer">
            {c.url.replace(/^https?:\/\//, "")} <ExternalLink size={12} />
          </a>
        )}
        {/^https?:\/\//.test(source) && (
          <a className="inline-flex items-center gap-1 text-accent underline" href={source} target="_blank" rel="noopener noreferrer">
            {t("about.components.source")} <ExternalLink size={12} />
          </a>
        )}
      </div>
      <div className="text-xs font-medium text-muted">{t("about.components.licenseText")}</div>
      {c.texts.length === 0 && <p className="text-xs text-muted">{t("about.components.noText")}</p>}
      {c.texts.map((h) => (
        <pre key={h} className="max-h-60 overflow-auto whitespace-pre-wrap break-words rounded bg-surface p-2 text-xs">
          {texts[h]}
        </pre>
      ))}
    </div>
  );
}
