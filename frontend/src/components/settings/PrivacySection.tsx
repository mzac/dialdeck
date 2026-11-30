import { useEffect, useState } from "react";
import { api } from "../../api";
import { useT } from "../../lib/i18n";

type Prefs = { hide_activity: boolean; admin_history_meta: boolean };

/** What admins can see about you (#197). The server enforces both choices; this only edits them. */
export default function PrivacySection() {
  const t = useT();
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.get<Prefs>("/api/me/privacy").then(setPrefs).catch((e) => setError((e as Error).message));
  }, []);

  async function save(patch: Partial<Prefs>) {
    setError("");
    try {
      setPrefs(await api.put<Prefs>("/api/me/privacy", patch));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <section className="card space-y-3 p-4" aria-labelledby="ac-priv">
      <h2 id="ac-priv" className="font-medium">
        {t("priv.title")}
      </h2>
      <p className="text-sm text-muted">{t("priv.intro")}</p>
      {prefs && (
        <>
          <div className="flex items-start gap-3">
            <input id="pv-board" type="checkbox" className="mt-1 size-5" checked={!prefs.hide_activity} onChange={(e) => void save({ hide_activity: !e.target.checked })} />
            <div>
              <label htmlFor="pv-board" className="block">
                {t("priv.board")}
              </label>
              <p className="text-xs text-muted">{t("priv.board.help")}</p>
            </div>
          </div>
          <div className="flex items-start gap-3">
            <input id="pv-hist" type="checkbox" className="mt-1 size-5" checked={prefs.admin_history_meta} onChange={(e) => void save({ admin_history_meta: e.target.checked })} />
            <div>
              <label htmlFor="pv-hist" className="block">
                {t("priv.history")}
              </label>
              <p className="text-xs text-muted">{t("priv.history.help")}</p>
            </div>
          </div>
        </>
      )}
      {error && <p className="text-sm text-danger">{error}</p>}
    </section>
  );
}
