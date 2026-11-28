import { ChevronDown, ChevronLeft, Plus, Star } from "lucide-react";
import { type FormEvent, useState } from "react";
import { api, type Codec, type Profile } from "../api";
import { useApp } from "../store";

const CODECS: { id: Codec; label: string }[] = [
  { id: "ulaw", label: "G.711 µ-law (North America)" },
  { id: "alaw", label: "G.711 A-law (Europe, most of the world)" },
  { id: "g722", label: "G.722 (HD voice)" },
  { id: "opus", label: "Opus (only if your PBX supports it)" },
];

function upstreamLabel(s: string | undefined) {
  if (!s) return { text: "Unknown", cls: "bg-surface-2 text-muted" };
  if (s === "Registered") return { text: "Registered", cls: "bg-ok/15 text-ok" };
  if (s === "Rejected") return { text: "Rejected: check password", cls: "bg-danger/15 text-danger" };
  if (s === "Not configured") return { text: "Disabled", cls: "bg-surface-2 text-muted" };
  return { text: s, cls: "bg-warn/15 text-warn" };
}

export default function Profiles() {
  const { profiles, status, activeProfileId, setActiveProfile, loadProfiles, loadStatus } = useApp();
  const [editing, setEditing] = useState<Profile | "new" | null>(() => {
    if (!useApp.getState().openNewProfile) return null;
    useApp.setState({ openNewProfile: false });
    return "new";
  });

  if (editing) {
    return (
      <ProfileForm
        profile={editing === "new" ? null : editing}
        onClose={async () => {
          setEditing(null);
          await loadProfiles();
          window.setTimeout(loadStatus, 1500);
        }}
      />
    );
  }

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-xl font-semibold">SIP accounts</h1>
        <button className="btn-primary min-h-10 px-3 text-sm" onClick={() => setEditing("new")}>
          <Plus size={18} /> Add
        </button>
      </div>
      {profiles.length === 0 && (
        <p className="card p-6 text-center text-muted">
          No accounts yet. Add the SIP extension or provider account this phone should use. It's the same details you'd put in a desk phone.
        </p>
      )}
      <ul className="space-y-3">
        {profiles.map((p) => {
          const st = upstreamLabel(status?.profiles.find((s) => s.id === p.id)?.upstream);
          const active = p.id === activeProfileId;
          return (
            <li key={p.id} className={`card p-4 ${active ? "border-accent" : ""}`}>
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-semibold">{p.label}</span>
                    {p.is_default && <Star size={14} className="shrink-0 fill-warn text-warn" aria-label="Default" />}
                  </div>
                  <div className="truncate text-sm text-muted">
                    {p.username}@{p.domain || p.server_host}
                  </div>
                  <span className={`mt-2 inline-block rounded-full px-2 py-0.5 text-xs font-medium ${st.cls}`}>{st.text}</span>
                </div>
                <div className="flex shrink-0 flex-col gap-2">
                  <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setEditing(p)}>
                    Edit
                  </button>
                  {p.is_enabled && !active && (
                    <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setActiveProfile(p.id)}>
                      Use
                    </button>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

type FormState = Omit<Profile, "id" | "owner_id" | "has_password"> & { password: string };

const EMPTY: FormState = {
  label: "",
  is_default: false,
  is_enabled: true,
  server_host: "",
  server_port: 5060,
  transport: "udp",
  username: "",
  auth_username: "",
  domain: "",
  display_name: "",
  codecs: ["ulaw", "alaw"],
  expiry: 3600,
  password: "",
};

export function ProfileForm({
  profile,
  onClose,
  base = "/api/profiles",
}: {
  profile: Profile | null;
  onClose: () => void;
  base?: string; // admins editing someone else's accounts use /api/users/{id}/profiles
}) {
  const [f, setF] = useState<FormState>(profile ? { ...profile, password: "" } : EMPTY);
  const [advanced, setAdvanced] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const up = <K extends keyof FormState>(k: K, v: FormState[K]) => setF((s) => ({ ...s, [k]: v }));

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = { ...f, label: f.label || f.username };
      const res = profile
        ? await api.put<Profile & { apply_error: string }>(`${base}/${profile.id}`, body)
        : await api.post<Profile & { apply_error: string }>(base, body);
      if (res.apply_error) setError(`Saved, but the phone server couldn't apply it: ${res.apply_error}`);
      else onClose();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!profile || !confirm(`Delete "${profile.label}"?`)) return;
    await api.del(`${base}/${profile.id}`);
    onClose();
  }

  return (
    <form onSubmit={save} className="mx-auto max-w-2xl space-y-4 p-4 pb-10">
      <div className="flex items-center gap-2">
        <button type="button" onClick={onClose} className="-ml-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft />
        </button>
        <h1 className="text-xl font-semibold">{profile ? "Edit account" : "Add account"}</h1>
      </div>

      <section className="card space-y-4 p-4">
        <Field label="Name (for you)" hint="e.g. Office, Home line">
          <input className="input" value={f.label} onChange={(e) => up("label", e.target.value)} placeholder={f.username || "Office"} />
        </Field>
        <Field label="SIP server" hint="Your PBX or provider's hostname or IP">
          <input
            className="input"
            required
            autoCapitalize="none"
            autoCorrect="off"
            inputMode="url"
            value={f.server_host}
            onChange={(e) => up("server_host", e.target.value.trim())}
            placeholder="pbx.example.com"
          />
        </Field>
        <Field label="Username / extension">
          <input
            className="input"
            required
            autoCapitalize="none"
            autoCorrect="off"
            autoComplete="off"
            value={f.username}
            onChange={(e) => up("username", e.target.value.trim())}
            placeholder="1001"
          />
        </Field>
        <Field label="Password" hint={profile?.has_password ? "A password is saved. Leave blank to keep it." : undefined}>
          <input
            className="input"
            type="password"
            autoComplete="new-password"
            required={!profile?.has_password}
            value={f.password}
            onChange={(e) => up("password", e.target.value)}
            placeholder={profile?.has_password ? "••••••••" : ""}
          />
        </Field>
        <Field label="Display name" hint="Shown to people you call, if your PBX allows it">
          <input className="input" value={f.display_name} onChange={(e) => up("display_name", e.target.value)} placeholder="Alice Smith" />
        </Field>
      </section>

      <button type="button" className="flex items-center gap-1 text-sm font-medium text-muted" onClick={() => setAdvanced(!advanced)}>
        <ChevronDown size={16} className={advanced ? "rotate-180" : ""} /> Advanced
      </button>

      {advanced && (
        <section className="card space-y-4 p-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Port">
              <input className="input" type="number" inputMode="numeric" min={1} max={65535} value={f.server_port} onChange={(e) => up("server_port", Number(e.target.value))} />
            </Field>
            <Field label="Transport">
              <select className="input" value={f.transport} onChange={(e) => up("transport", e.target.value as "udp" | "tcp")}>
                <option value="udp">UDP</option>
                <option value="tcp">TCP</option>
              </select>
            </Field>
          </div>
          <p className="-mt-2 text-xs text-muted">UDP and TCP aren't encrypted between DialDeck and your PBX. TLS is planned.</p>
          <Field label="Auth username" hint="Only if different from the username">
            <input className="input" autoCapitalize="none" value={f.auth_username} onChange={(e) => up("auth_username", e.target.value.trim())} />
          </Field>
          <Field label="Domain / realm" hint="Defaults to the server">
            <input className="input" autoCapitalize="none" value={f.domain} onChange={(e) => up("domain", e.target.value.trim())} />
          </Field>
          <Field label="Codecs toward your PBX" hint="The browser side is handled for you">
            <div className="space-y-2 pt-1">
              {CODECS.map((c) => (
                <label key={c.id} className="flex items-center gap-3 text-sm">
                  <input
                    type="checkbox"
                    className="h-5 w-5 accent-[var(--accent)]"
                    checked={f.codecs.includes(c.id)}
                    onChange={(e) => up("codecs", e.target.checked ? [...f.codecs, c.id] : f.codecs.filter((x) => x !== c.id))}
                  />
                  {c.label}
                </label>
              ))}
            </div>
          </Field>
          <Field label="Registration expiry (seconds)">
            <input className="input" type="number" inputMode="numeric" min={60} max={86400} value={f.expiry} onChange={(e) => up("expiry", Number(e.target.value))} />
          </Field>
        </section>
      )}

      <section className="card divide-y divide-border">
        <Toggle label="Default account" checked={f.is_default} onChange={(v) => up("is_default", v)} />
        <Toggle label="Enabled" checked={f.is_enabled} onChange={(v) => up("is_enabled", v)} />
      </section>

      {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}

      <div className="flex gap-3">
        <button className="btn-primary flex-1" disabled={busy}>
          {busy ? "Saving…" : "Save"}
        </button>
        {profile && (
          <button type="button" className="btn-ghost text-danger" onClick={remove}>
            Delete
          </button>
        )}
      </div>
    </form>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div>
      <span className="label">{label}</span>
      {children}
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex min-h-12 items-center justify-between px-4">
      <span>{label}</span>
      <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    </label>
  );
}
