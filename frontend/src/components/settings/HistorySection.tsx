import { useEffect, useState } from "react";
import { getHistoryPrefs, type HistoryPrefs, putHistoryPrefs } from "../../lib/historyApi";
import { useT } from "../../lib/i18n";

const CHOICES: HistoryPrefs["retention_days"][] = [0, 30, 90, 180, 365];

/** Settings > Call history: automatic deletion after N days, and the missed-call push digest. */
export default function HistorySection() {
  const t = useT();
  const [prefs, setPrefs] = useState<HistoryPrefs | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    getHistoryPrefs()
      .then(setPrefs)
      .catch(() => setError(true));
  }, []);
  const save = async (next: HistoryPrefs) => {
    const before = prefs;
    setPrefs(next);
    setError(false);
    try {
      setPrefs(await putHistoryPrefs(next));
    } catch {
      setPrefs(before);
      setError(true);
    }
  };
  if (!prefs) return null;
  return (
    <section className="card space-y-4 p-4" aria-labelledby="hp-title">
      <h2 id="hp-title" className="font-medium">
        {t("history.prefs.title")}
      </h2>
      <div>
        <label className="label" htmlFor="hp-retention">
          {t("history.prefs.retention")}
        </label>
        <select
          id="hp-retention"
          className="input"
          value={prefs.retention_days}
          onChange={(e) => void save({ ...prefs, retention_days: Number(e.target.value) as HistoryPrefs["retention_days"] })}
        >
          {CHOICES.map((n) => (
            <option key={n} value={n}>
              {n === 0 ? t("history.prefs.forever") : t("history.prefs.days", { n })}
            </option>
          ))}
        </select>
        <p className="mt-1 text-xs text-muted">{t("history.prefs.retentionHelp")}</p>
      </div>
      <div className="flex items-start gap-3 text-sm">
        <input id="hp-digest" type="checkbox" className="mt-1" checked={prefs.digest} onChange={(e) => void save({ ...prefs, digest: e.target.checked })} />
        <label htmlFor="hp-digest">
          <span className="block">{t("history.prefs.digest")}</span>
          <span className="block text-xs text-muted">{t("history.prefs.digestHelp")}</span>
        </label>
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {t("history.prefs.error")}
        </p>
      )}
    </section>
  );
}
