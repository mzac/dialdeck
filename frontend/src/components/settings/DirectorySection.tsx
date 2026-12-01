import { useEffect, useState } from "react";
import { api } from "../../api";
import { useT } from "../../lib/i18n";
import { useApp } from "../../store";
import { Contact } from "lucide-react";
import { SaveStatus, SettingsCard, SettingsCardSkeleton, Toggle } from "./ui";

type Listing = { listed: boolean; display_name: string; extension: string; profile_id: number | null };

/** Opt-in: list yourself (name + extension only) in the other users' Contacts. Mounted by the integrator in Settings. */
export default function DirectorySection() {
  const t = useT();
  const profiles = useApp((s) => s.profiles);
  const [l, setL] = useState<Listing | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<Listing>("/api/me/directory").then(setL).catch((e) => setError((e as Error).message));
  }, []);
  if (!l)
    return error ? (
      <SettingsCard title={t("directory.me.title")} icon={Contact}>
        <SaveStatus msg={{ ok: false, text: error }} />
      </SettingsCard>
    ) : (
      <SettingsCardSkeleton rows={3} title={t("directory.me.title")} />
    );

  const edit = (p: Partial<Listing>) => {
    setMsg("");
    setL({ ...l, ...p });
  };
  const save = async () => {
    setError("");
    try {
      setL(await api.put<Listing>("/api/me/directory", { ...l, extension: l.extension.trim(), display_name: l.display_name.trim() }));
      setMsg(t("directory.me.saved"));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <SettingsCard ariaLabel={t("directory.me.aria")} title={t("directory.me.title")} icon={Contact} help={t("directory.me.intro")}>
      <Toggle label={t("directory.me.list")} checked={l.listed} onChange={(v) => edit({ listed: v })} />
      <div>
        <label className="label" htmlFor="dir-name">
          {t("directory.me.name")}
        </label>
        <input id="dir-name" className="input" maxLength={80} value={l.display_name} onChange={(e) => edit({ display_name: e.target.value })} />
      </div>
      {profiles.length > 0 && (
        <div>
          <label className="label" htmlFor="dir-line">
            {t("directory.me.line")}
          </label>
          <select
            id="dir-line"
            className="input"
            value={l.profile_id ?? ""}
            onChange={(e) => {
              const p = profiles.find((x) => x.id === Number(e.target.value));
              edit({ profile_id: p ? p.id : null, extension: p ? p.username : l.extension });
            }}
          >
            <option value="">{t("directory.me.custom")}</option>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </div>
      )}
      <div>
        <label className="label" htmlFor="dir-ext">
          {t("directory.me.ext")}
        </label>
        <input id="dir-ext" className="input" maxLength={32} value={l.extension} onChange={(e) => edit({ extension: e.target.value })} />
      </div>
      <button className="btn-primary" onClick={() => void save()}>
        {t("directory.save")}
      </button>
      <SaveStatus msg={error ? { ok: false, text: error } : msg ? { ok: true, text: msg } : null} />
    </SettingsCard>
  );
}
