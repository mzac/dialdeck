import { useEffect, useState } from "react";
import { getHistoryPrefs, type HistoryPrefs, putHistoryPrefs } from "../../lib/historyApi";
import { useT } from "../../lib/i18n";
import { History } from "lucide-react";
import { SaveStatus, SettingsCard, SettingsCardSkeleton, Toggle } from "./ui";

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
  if (!prefs)
    return error ? (
      <SettingsCard title={t("history.prefs.title")} icon={History}>
        <SaveStatus msg={{ ok: false, text: t("history.prefs.error") }} />
      </SettingsCard>
    ) : (
      <SettingsCardSkeleton rows={2} title={t("history.prefs.title")} />
    );
  return (
    <SettingsCard title={t("history.prefs.title")} icon={History}>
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
      <Toggle id="hp-digest" label={t("history.prefs.digest")} help={t("history.prefs.digestHelp")} checked={prefs.digest} onChange={(v) => void save({ ...prefs, digest: v })} />
      <SaveStatus msg={error ? { ok: false, text: t("history.prefs.error") } : null} />
    </SettingsCard>
  );
}
