import { useEffect, useState } from "react";
import { api } from "../../api";
import { useT } from "../../lib/i18n";
import { ShieldCheck } from "lucide-react";
import { SaveStatus, SettingsCard, Toggle } from "./ui";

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
    <SettingsCard title={t("priv.title")} icon={ShieldCheck} help={t("priv.intro")}>
      {prefs && (
        <>
          <Toggle id="pv-board" label={t("priv.board")} help={t("priv.board.help")} checked={!prefs.hide_activity} onChange={(v) => void save({ hide_activity: !v })} />
          <Toggle id="pv-hist" label={t("priv.history")} help={t("priv.history.help")} checked={prefs.admin_history_meta} onChange={(v) => void save({ admin_history_meta: v })} />
        </>
      )}
      <SaveStatus msg={error ? { ok: false, text: error } : null} />
    </SettingsCard>
  );
}
