import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Users } from "lucide-react";
import { api, type Status, type User } from "../../api";
import { useT } from "../../lib/i18n";
import { useReauth } from "../Reauth";

type Share = { profile_id: number; profile_label: string; owner_id: number; owner: string; user_id: number; username: string };

/**
 * Admin: share a line with other users (P2). Sharing and unsharing ask for the admin's own password. A member gets the
 * line's name, colour and status and can make and take calls on it; the owner keeps it and its credentials.
 */
export default function LineSharing() {
  const t = useT();
  const { ask, node } = useReauth();
  const [shares, setShares] = useState<Share[]>([]);
  const [lines, setLines] = useState<{ id: number; label: string; owner: string }[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [lineId, setLineId] = useState("");
  const [userId, setUserId] = useState("");
  const [error, setError] = useState("");
  const [warn, setWarn] = useState("");

  const fetchAll = useCallback(
    () => Promise.all([api.get<Share[]>("/api/shares"), api.get<Status>("/api/status"), api.get<User[]>("/api/users")]),
    [],
  );
  const apply = useCallback(([s, st, u]: [Share[], Status, User[]]) => {
    setShares(s);
    setLines(st.profiles.map((p) => ({ id: p.id, label: p.label, owner: p.owner })));
    setUsers(u.filter((x) => !x.is_disabled));
  }, []);
  const load = useCallback(() => fetchAll().then(apply).catch((e) => setError((e as Error).message)), [fetchAll, apply]);
  useEffect(() => {
    let live = true;
    fetchAll()
      .then((r) => live && apply(r))
      .catch((e) => live && setError((e as Error).message));
    return () => {
      live = false;
    };
  }, [fetchAll, apply]);

  const line = lines.find((l) => String(l.id) === lineId);
  const member = users.find((u) => String(u.id) === userId);
  // owners and existing members can't be picked twice
  const candidates = users.filter((u) => u.username !== line?.owner && !shares.some((s) => String(s.profile_id) === lineId && s.user_id === u.id));

  function share(override: boolean) {
    if (!line || !member) return;
    setError("");
    setWarn("");
    ask(t("shares.confirmAdd", { line: line.label, user: member.username }), async (c) => {
      try {
        await api.post("/api/shares", { profile_id: line.id, user_id: member.id, override_policy: override, ...c });
      } catch (err) {
        // the member's own outbound policy is stricter than the line's: ask before sharing anyway
        if ((err as Error).message.startsWith("policy_mismatch")) {
          setWarn(t("shares.policyWarn", { user: member.username }));
          return;
        }
        throw err;
      }
      setUserId("");
      await load();
    });
  }

  function add(e: FormEvent) {
    e.preventDefault();
    share(false);
  }

  function remove(s: Share) {
    setError("");
    ask(t("shares.confirmRemove", { line: s.profile_label, user: s.username }), async (c) => {
      await api.post(`/api/shares/${s.profile_id}/${s.user_id}/revoke`, c);
      await load();
    });
  }

  return (
    <section className="card mt-6 space-y-3 p-4" aria-label={t("shares.title")}>
      {node}
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Users size={18} aria-hidden="true" /> {t("shares.title")}
      </h2>
      <p className="text-sm text-muted">{t("shares.intro")}</p>
      {shares.length === 0 ? (
        <p className="text-sm text-muted">{t("shares.none")}</p>
      ) : (
        <ul className="divide-y divide-border">
          {shares.map((s) => (
            <li key={`${s.profile_id}-${s.user_id}`} className="flex items-center gap-3 py-2">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">
                  {s.profile_label} <span className="text-muted">→ {s.username}</span>
                </div>
                <div className="truncate text-xs text-muted">{t("shares.owner", { name: s.owner })}</div>
              </div>
              <button type="button" className="btn-ghost min-h-9 px-3 text-sm" onClick={() => remove(s)} aria-label={`${t("shares.remove")}: ${s.profile_label} / ${s.username}`}>
                {t("shares.remove")}
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={add} className="space-y-2">
        <select className="input" aria-label={t("shares.line")} value={lineId} onChange={(e) => { setLineId(e.target.value); setUserId(""); }}>
          <option value="">{t("shares.pickLine")}</option>
          {lines.map((l) => (
            <option key={l.id} value={l.id}>
              {l.label} ({t("shares.owner", { name: l.owner })})
            </option>
          ))}
        </select>
        <select className="input" aria-label={t("shares.with")} value={userId} onChange={(e) => setUserId(e.target.value)} disabled={!line}>
          <option value="">{t("shares.pickUser")}</option>
          {candidates.map((u) => (
            <option key={u.id} value={u.id}>
              {u.username}
            </option>
          ))}
        </select>
        {error && <p className="text-sm text-danger">{error}</p>}
        {warn && (
          <div role="alert" className="space-y-2 rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm">
            <p>{warn}</p>
            <button type="button" className="btn-ghost min-h-9 px-3 text-sm" onClick={() => share(true)}>
              {t("shares.shareAnyway")}
            </button>
          </div>
        )}
        <button className="btn-primary w-full" disabled={!line || !member}>
          {t("shares.add")}
        </button>
      </form>
    </section>
  );
}
