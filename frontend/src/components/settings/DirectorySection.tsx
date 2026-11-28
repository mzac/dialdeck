import { useEffect, useState } from "react";
import { api } from "../../api";
import { useApp } from "../../store";

type Listing = { listed: boolean; display_name: string; extension: string; profile_id: number | null };

/** Opt-in: list yourself (name + extension only) in the other users' Contacts. Mounted by the integrator in Settings. */
export default function DirectorySection() {
  const profiles = useApp((s) => s.profiles);
  const [l, setL] = useState<Listing | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<Listing>("/api/me/directory").then(setL).catch((e) => setError((e as Error).message));
  }, []);
  if (!l) return error ? <p className="text-sm text-danger">{error}</p> : null;

  const edit = (p: Partial<Listing>) => {
    setMsg("");
    setL({ ...l, ...p });
  };
  const save = async () => {
    setError("");
    try {
      setL(await api.put<Listing>("/api/me/directory", { ...l, extension: l.extension.trim(), display_name: l.display_name.trim() }));
      setMsg("Saved");
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <section aria-label="Directory listing" className="card space-y-3 p-4">
      <h2 className="font-semibold">Directory</h2>
      <p className="text-sm text-muted">
        Let the other people on this DialDeck see you in their Contacts so they can call you. Only the name and extension below are shared. Never your server, password or lines.
      </p>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={l.listed} onChange={(e) => edit({ listed: e.target.checked })} />
        List me in the user directory
      </label>
      <div>
        <label className="label" htmlFor="dir-name">
          Name shown
        </label>
        <input id="dir-name" className="input" maxLength={80} value={l.display_name} onChange={(e) => edit({ display_name: e.target.value })} />
      </div>
      {profiles.length > 0 && (
        <div>
          <label className="label" htmlFor="dir-line">
            Extension of line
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
            <option value="">Custom</option>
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
          Extension
        </label>
        <input id="dir-ext" className="input" maxLength={32} value={l.extension} onChange={(e) => edit({ extension: e.target.value })} />
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}
      {msg && <p className="text-sm text-ok">{msg}</p>}
      <button className="btn-primary" onClick={() => void save()}>
        Save
      </button>
    </section>
  );
}
