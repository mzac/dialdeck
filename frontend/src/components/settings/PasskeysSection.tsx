import { KeyRound, Pencil, Plus, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../../api";
import { formatLocale, useT } from "../../lib/i18n";
import { refreshPasskeyUnlock } from "../../lib/unlock";
import { toast } from "../../lib/toast";
import { isCancelled, passkeyReauth, type PasskeyList, passkeysSupported, registerPasskey } from "../../lib/webauthn";

/** What the server wants before it changes passkeys: the password, or a passkey we just asserted. */
type Gate = { kind: "add" } | { kind: "delete"; id: number; label: string };

/** Add, rename and delete the signed-in user's passkeys (Account page). */
export default function PasskeysSection() {
  const t = useT();
  const [list, setList] = useState<PasskeyList | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: number; label: string } | null>(null);
  const [gate, setGate] = useState<Gate | null>(null);
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const supported = passkeysSupported();

  const load = useCallback(
    () =>
      api
        .get<PasskeyList>("/api/passkeys")
        .then(setList)
        .catch((e) => setError((e as Error).message)),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const fail = (e: unknown) => setError(isCancelled(e) ? t("account.passkeys.cancelled") : (e as Error).message);

  async function add(password?: string, totp?: string) {
    setBusy(true);
    setError("");
    try {
      await registerPasskey(name.trim() || t("account.passkeys.default"), password, totp);
      setName("");
      setGate(null);
      setPw("");
      setCode("");
      setNeedTotp(false);
      toast(t("account.passkeys.added"), { tone: "success" });
      await load();
      void refreshPasskeyUnlock();
    } catch (e) {
      const msg = (e as Error).message;
      if (msg === "password_required") setGate({ kind: "add" });
      else if (msg === "totp_required") {
        setGate({ kind: "add" });
        setNeedTotp(true);
      } else fail(e);
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number, password?: string) {
    setBusy(true);
    setError("");
    try {
      await api.post(`/api/passkeys/${id}/delete`, password ? { password } : {});
      setGate(null);
      setPw("");
      toast(t("account.passkeys.deleted"), { tone: "success" });
      await load();
      void refreshPasskeyUnlock();
    } catch (e) {
      if ((e as Error).message === "password_required") return; // the gate is already open
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  async function confirmWithPasskey() {
    if (!gate) return;
    setBusy(true);
    setError("");
    try {
      await passkeyReauth();
    } catch (e) {
      fail(e);
      setBusy(false);
      return;
    }
    setBusy(false);
    if (gate.kind === "add") await add();
    else await remove(gate.id);
  }

  async function rename(e: FormEvent) {
    e.preventDefault();
    if (!editing) return;
    try {
      await api.patch(`/api/passkeys/${editing.id}`, { label: editing.label });
      setEditing(null);
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function submitGate(e: FormEvent) {
    e.preventDefault();
    if (!gate || !pw || (needTotp && !code)) return;
    if (gate.kind === "add") void add(pw, needTotp ? code : undefined);
    else void remove(gate.id, pw);
  }

  const date = (iso: string) => new Date(iso).toLocaleDateString(formatLocale());
  const unavailable = list && !list.available ? list.reason : "";

  return (
    <section className="card space-y-3 p-4" aria-labelledby="ac-passkeys">
      <h2 id="ac-passkeys" className="flex items-center gap-2 font-medium">
        <KeyRound size={18} aria-hidden="true" /> {t("account.passkeys")}
      </h2>
      <p className="text-sm text-muted">{t("account.passkeys.help")}</p>
      {!supported && <p className="text-sm text-muted">{t("account.passkeys.unsupported")}</p>}
      {unavailable === "https_required" && <p className="text-sm text-muted">{t("account.passkeys.unavailable.https_required")}</p>}
      {unavailable === "hostname_required" && <p className="text-sm text-muted">{t("account.passkeys.unavailable.hostname_required")}</p>}
      {unavailable === "unusable_host" && <p className="text-sm text-muted">{t("account.passkeys.unavailable.unusable_host")}</p>}
      {unavailable === "disabled" && <p className="text-sm text-muted">{t("account.passkeys.unavailable.disabled")}</p>}
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}

      {list && list.items.length === 0 && !unavailable && <p className="text-sm text-muted">{t("account.passkeys.none")}</p>}
      <ul className="space-y-2">
        {list?.items.map((p) => (
          <li key={p.id} className="rounded-xl bg-surface-2 p-3">
            {editing?.id === p.id ? (
              <form onSubmit={rename} className="flex gap-2">
                <input
                  className="input min-w-0 flex-1"
                  aria-label={t("account.passkeys.name")}
                  maxLength={64}
                 
                  value={editing.label}
                  onChange={(e) => setEditing({ id: p.id, label: e.target.value })}
                />
                <button className="btn-primary" disabled={!editing.label.trim()}>
                  {t("account.passkeys.save")}
                </button>
                <button type="button" className="btn-ghost" onClick={() => setEditing(null)}>
                  {t("account.passkeys.cancel")}
                </button>
              </form>
            ) : (
              <div className="flex items-center gap-2">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{p.label}</p>
                  <p className="text-xs text-muted">
                    {t("account.passkeys.created", { date: date(p.created_at) })},{" "}
                    {p.last_used_at ? t("account.passkeys.lastUsed", { date: date(p.last_used_at) }) : t("account.passkeys.neverUsed")}
                  </p>
                </div>
                <button type="button" className="p-2 text-muted" aria-label={t("account.passkeys.rename", { name: p.label })} onClick={() => setEditing({ id: p.id, label: p.label })}>
                  <Pencil size={16} />
                </button>
                <button
                  type="button"
                  className="p-2 text-danger"
                  aria-label={t("account.passkeys.delete", { name: p.label })}
                  onClick={() => {
                    setError("");
                    setPw("");
                    setGate({ kind: "delete", id: p.id, label: p.label });
                  }}
                >
                  <Trash2 size={16} />
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>

      {gate && (
        <form onSubmit={submitGate} className="space-y-2 rounded-xl border border-border p-3" aria-label={t("account.passkeys.confirmTitle")}>
          <p className="text-sm font-medium">{t("account.passkeys.confirmTitle")}</p>
          <p className="text-sm text-muted">{t("account.passkeys.passwordFor")}</p>
          <input className="input" type="password" autoComplete="current-password" aria-label={t("account.passkeys.confirmPassword")} value={pw} onChange={(e) => setPw(e.target.value)} />
          {needTotp && (
            <input className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} aria-label={t("account.passkeys.confirmCode")} value={code} onChange={(e) => setCode(e.target.value)} />
          )}
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={busy || !pw || (needTotp && !code)}>
              {gate.kind === "delete" ? t("account.passkeys.confirmDelete") : t("account.passkeys.add")}
            </button>
            {list && list.items.length > 0 && (
              <button type="button" className="btn-ghost" disabled={busy} onClick={() => void confirmWithPasskey()}>
                {t("account.passkeys.confirmPasskey")}
              </button>
            )}
            <button type="button" className="btn-ghost" onClick={() => setGate(null)}>
              {t("account.passkeys.cancel")}
            </button>
          </div>
        </form>
      )}

      {supported && !unavailable && (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void add();
          }}
        >
          <div className="min-w-0 flex-1 basis-40">
            <label className="label" htmlFor="pk-name">
              {t("account.passkeys.name")}
            </label>
            <input id="pk-name" className="input" maxLength={64} placeholder={t("account.passkeys.name.ph")} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <button className="btn-primary" disabled={busy}>
            <Plus size={16} aria-hidden="true" /> {busy ? t("account.passkeys.adding") : t("account.passkeys.add")}
          </button>
        </form>
      )}
    </section>
  );
}
