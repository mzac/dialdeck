// Weekly call stats (#87): sparkline bars of calls per week and the answered minutes, per line. Mount it in the
// Recents header menu / a sheet: <StatsCard weeks={8} />.
import { useEffect, useState } from "react";
import { formatDate } from "../lib/format";
import { exportUrl, fetchStats, type HistoryStats } from "../lib/historyApi";
import { useT } from "../lib/i18n";

function Bars({ values, title, label }: { values: number[]; title: (i: number) => string; label: string }) {
  const max = Math.max(1, ...values);
  return (
    <div role="img" aria-label={label} className="flex h-12 items-end gap-1">
      {values.map((v, i) => (
        <div key={i} title={title(i)} className="flex h-full min-w-0 flex-1 items-end">
          <div className="w-full rounded-t bg-accent" style={{ height: `${v > 0 ? Math.max(6, (v / max) * 100) : 2}%`, opacity: v > 0 ? 1 : 0.3 }} />
        </div>
      ))}
    </div>
  );
}

export default function StatsCard({ weeks = 8 }: { weeks?: number }) {
  const t = useT();
  const [stats, setStats] = useState<HistoryStats | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    fetchStats(weeks)
      .then((s) => live && setStats(s))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [weeks]);

  const week = (s: HistoryStats, i: number) =>
    t("history.stats.week", {
      date: formatDate(new Date(`${s.weeks[i]}T00:00:00Z`), "medium"),
      calls: s.totals.calls[i] ?? 0,
      minutes: s.totals.minutes[i] ?? 0,
    });
  const sum = (a: number[]) => a.reduce((n, v) => n + v, 0);

  return (
    <section className="card space-y-3 p-4" aria-label={t("history.stats.title")}>
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="font-semibold">{t("history.stats.title")}</h2>
        <span className="text-xs text-muted">{t("history.stats.weeks", { n: weeks })}</span>
      </div>
      {failed && <p className="text-sm text-danger">{t("history.stats.error")}</p>}
      {stats && sum(stats.totals.calls) === 0 && <p className="text-sm text-muted">{t("history.stats.empty")}</p>}
      {stats && sum(stats.totals.calls) > 0 && (
        <>
          <div>
            <div className="mb-1 flex justify-between text-xs text-muted">
              <span>{t("history.stats.calls")}</span>
              <span>{t("history.stats.total", { n: sum(stats.totals.calls) })}</span>
            </div>
            <Bars values={stats.totals.calls} title={(i) => week(stats, i)} label={t("history.stats.calls")} />
          </div>
          <div>
            <div className="mb-1 flex justify-between text-xs text-muted">
              <span>{t("history.stats.minutes")}</span>
              <span>{t("history.stats.totalMinutes", { n: Math.round(sum(stats.totals.minutes)) })}</span>
            </div>
            <Bars values={stats.totals.minutes} title={(i) => week(stats, i)} label={t("history.stats.minutes")} />
          </div>
          {sum(stats.totals.missed) > 0 && (
            <div className="text-xs text-muted">
              {t("history.stats.missed")}: <span className="text-danger">{sum(stats.totals.missed)}</span>
            </div>
          )}
          {stats.lines.length > 1 && (
            <ul className="divide-y divide-border text-sm">
              {stats.lines.map((l) => (
                <li key={l.profile_id ?? "none"} className="flex items-center gap-3 py-1.5">
                  <span className="min-w-0 flex-1 truncate">{l.label}</span>
                  <span className="text-muted">{t("history.stats.total", { n: sum(l.calls) })}</span>
                  <span className="w-16 text-end text-muted">{t("history.stats.totalMinutes", { n: Math.round(sum(l.minutes)) })}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <a href={exportUrl()} download className="inline-block text-sm text-accent underline">
        {t("history.stats.export")}
      </a>
    </section>
  );
}
