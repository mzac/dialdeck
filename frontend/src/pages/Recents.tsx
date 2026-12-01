import { LineDot } from "../lib/lineColor";
import { Clock, Star, CheckCheck, ChevronDown, ChevronUp, Copy, Flag, ListChecks, Pin, Search, Tag, MoreVertical, Pencil, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Plus, BarChart3, Info, ShieldOff, Trash2, UserPlus } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Favorite } from "../api";
import FavoriteSheet from "../components/FavoriteSheet";
import { FavoriteStar, initials, useUndoableFavoriteRemove } from "../components/FavoritesStrip";
import SwipeRow from "../components/SwipeRow";
import { displayName, matchContact } from "../lib/contacts";
import { openRingCheck } from "../components/RingCheck";
import { blockNumber } from "../lib/screening";
import { openAddContact } from "../lib/contactsStore";
import { toast, undoable } from "../lib/toast";
import { phone, usePhone } from "../phone/engine";
import { stripPostDial } from "../phone/dtmf";
import { useApp } from "../store";
import EmptyState from "../components/EmptyState";
import PullToRefresh from "../components/PullToRefresh";
import { SkeletonList } from "../components/Skeleton";
import FollowUps from "../components/FollowUps";
import Sheet from "../components/Sheet";
import TagEditor from "../components/TagEditor";
import VirtualList, { type VItem } from "../components/VirtualList";
import StatsCard from "../components/StatsCard";
import { formatLocale, t as tr, useT } from "../lib/i18n";
import { formatTime } from "../lib/format";
import Ltr from "../components/Ltr";
import { uset } from "../lib/storage";

const when = (ts: number) => formatTime(ts);

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** Section header: Today, Yesterday, weekday within the last week, then a locale date. */
export function dayLabel(ts: number, now = new Date()): string {
  const days = Math.round((startOfDay(now) - startOfDay(new Date(ts))) / 86400000);
  if (days <= 0) return tr("recents.today");
  if (days === 1) return tr("recents.yesterday");
  if (days < 7) return new Intl.DateTimeFormat(formatLocale(), { weekday: "long" }).format(ts);
  return new Intl.DateTimeFormat(formatLocale(), { weekday: "short", year: "numeric", month: "short", day: "numeric" }).format(ts);
}

function dur(s: number) {
  return s < 60 ? tr("recents.dur.s", { n: s }) : tr("recents.dur.ms", { m: Math.floor(s / 60), s: s % 60 });
}

export default function Recents() {
  const t = useT();
  const [tab, setTab] = useState<"recents" | "favorites">("recents");
  return (
    <div className="mx-auto max-w-2xl p-4">
      <div role="tablist" aria-label={t("recents.tab.group")} className="mb-4 grid grid-cols-2 rounded-xl bg-surface-2 p-1 text-sm font-medium">
        {(["recents", "favorites"] as const).map((k) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`rounded-lg py-2 ${tab === k ? "bg-surface shadow-sm" : "text-muted"}`}>
            {k === "recents" ? t("recents.tab.recents") : t("recents.tab.favorites")}
          </button>
        ))}
      </div>
      {tab === "recents" ? <RecentList /> : <Favorites />}
    </div>
  );
}

function Favorites() {
  const t = useT();
  const { addFavorite, updateFavorite, moveFavorite } = useApp();
  const all = useApp((s) => s.favorites);
  const { hidden, remove } = useUndoableFavoriteRemove();
  const favorites = all.filter((f) => !hidden.includes(f.id));
  const reg = usePhone((s) => s.reg);
  const [name, setName] = useState("");
  const [number, setNumber] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Favorite | null>(null);

  return (
    <>
      {favorites.length === 0 && (
        <EmptyState
          icon={<Star size={32} />}
          title={t("motion.empty.favorites")}
          hint={t("motion.empty.favoritesHint")}
          action={{
            label: t("motion.empty.favoritesAction"),
            onClick: () => {
              const el = document.getElementById("fav-add-name");
              el?.scrollIntoView({ block: "center" });
              el?.focus();
            },
          }}
        />
      )}
      {favorites.length > 0 && (
        <ul className="card mb-4 divide-y divide-border overflow-hidden">
          {favorites.map((f, i) => (
            <li key={f.id}>
              <div className="flex items-center gap-2 px-3 py-2">
                <div className="flex flex-col">
                  <button aria-label={t("recents.fav.moveUp", { name: f.name })} disabled={i === 0} onClick={() => void moveFavorite(f.id, -1)} className="p-0.5 text-muted disabled:opacity-30">
                    <ChevronUp size={16} />
                  </button>
                  <button aria-label={t("recents.fav.moveDown", { name: f.name })} disabled={i === favorites.length - 1} onClick={() => void moveFavorite(f.id, 1)} className="p-0.5 text-muted disabled:opacity-30">
                    <ChevronDown size={16} />
                  </button>
                </div>
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-accent/15 text-sm font-semibold text-accent">{initials(f.name)}</span>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{f.name}</div>
                  <Ltr as="div" className="truncate text-xs text-muted">{f.number}</Ltr>
                </div>
                <button aria-label={t("recents.fav.call", { name: f.name })} disabled={reg !== "registered"} onClick={() => void phone.dialConfirm(f.number)} className="p-2 text-ok disabled:opacity-40">
                  <Phone size={20} />
                </button>
                <button aria-label={t("recents.fav.edit", { name: f.name })} onClick={() => setEditing(f)} className="p-2 text-muted">
                  <Pencil size={18} />
                </button>
                <button aria-label={t("recents.fav.remove", { name: f.name })} onClick={() => remove(f)} className="p-2 text-muted">
                  <Trash2 size={18} />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <FavoriteSheet
          title={t("recents.fav.editTitle")}
          initialName={editing.name}
          initialNumber={editing.number}
          numberEditable
          onSave={(n, num) => updateFavorite(editing.id, n, num)}
          onClose={() => setEditing(null)}
        />
      )}
      <form
        className="card space-y-3 p-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setError("");
          try {
            await addFavorite(name, number);
            toast(t("recents.fav.added"), { tone: "success" });
            setName("");
            setNumber("");
          } catch (err) {
            setError((err as Error).message);
          }
        }}
      >
        <div className="text-sm font-medium text-muted">{t("recents.fav.addTitle")}</div>
        <input id="fav-add-name" className="input" placeholder={t("recents.fav.name")} aria-label={t("recents.fav.name")} value={name} onChange={(e) => setName(e.target.value)} required />
        <input className="input" placeholder={t("recents.fav.number")} aria-label={t("recents.fav.number")} type="tel" dir="ltr" inputMode="tel" value={number} onChange={(e) => setNumber(e.target.value)} required />
        {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
        <button className="btn-primary w-full">
          <Plus size={18} /> {t("recents.fav.add")}
        </button>
      </form>
    </>
  );
}

type Call = {
  id: number;
  profile_id: number | null;
  profile_label: string;
  direction: "in" | "out";
  remote_number: string;
  remote_name: string;
  started_at: number;
  seconds: number;
  tags?: string[];
  follow_up?: boolean;
  pinned?: boolean;
  disposition: "answered" | "missed" | "busy" | "failed" | "cancelled" | "answered_elsewhere" | "blocked" | "screened" | "quiet" | null;
};

type Group = { calls: Call[]; first: Call };

/** Merge consecutive calls from the same number, direction and account into one row. */
function group(calls: Call[]): Group[] {
  const out: Group[] = [];
  for (const c of calls) {
    const last = out[out.length - 1];
    if (last && last.first.remote_number === c.remote_number && last.first.direction === c.direction && last.first.profile_id === c.profile_id && startOfDay(new Date(last.first.started_at)) === startOfDay(new Date(c.started_at))) last.calls.push(c);
    else out.push({ calls: [c], first: c });
  }
  return out;
}

function status(c: Call): { text: string; bad: boolean } {
  switch (c.disposition) {
    case "answered":
      return { text: dur(c.seconds), bad: false };
    case "missed":
      return { text: tr("recents.status.missed"), bad: true };
    case "answered_elsewhere":
      return { text: tr("recents.status.answeredElsewhere"), bad: false };
    case "busy":
      return { text: tr("history.disposition.busy"), bad: false };
    case "failed":
      return { text: tr("history.disposition.failed"), bad: false };
    case "blocked":
      return { text: tr("history.disposition.blocked"), bad: false };
    case "screened":
      return { text: tr("recents.status.screened"), bad: false };
    case "quiet":
      return { text: tr("history.disposition.quiet"), bad: false };
    case "cancelled":
      return { text: tr("history.disposition.cancelled"), bad: false };
    default:
      return { text: tr("history.disposition.open"), bad: false };
  }
}


type Filter = "all" | "missed" | "in" | "out" | `line:${number}`;

function Chip({ label, on, onClick }: { label: string; on: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={tr("recents.filter.aria", { label })}
      aria-pressed={on}
      onClick={onClick}
      className={`shrink-0 rounded-full px-3 py-1.5 text-sm font-medium ${on ? "bg-accent text-accent-fg" : "bg-surface-2 text-muted"}`}
    >
      {label}
    </button>
  );
}

const ROW_H = 64;
const HEAD_H = 28;
const PAGE = 100;

type Entry = { kind: "head"; label: string; key: string } | { kind: "row"; g: Group; key: string };

function RecentList() {
  const [calls, setCalls] = useState<Call[] | null>(null);
  const [pinned, setPinned] = useState<Call[]>([]);
  const [followUps, setFollowUps] = useState<Call[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [menu, setMenu] = useState<Group | null>(null);
  const [hidden, setHidden] = useState<number[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [tag, setTag] = useState<string | null>(null);
  const [knownTags, setKnownTags] = useState<string[]>([]);
  const [selecting, setSelecting] = useState(false);
  const [sel, setSel] = useState<number[]>([]); // first-call id of each selected row
  const [tagging, setTagging] = useState<{ ids: number[]; initial: string[]; bulk: boolean; opener?: string } | null>(null);
  const [seenIds, setSeenIds] = useState<number[]>([]);
  const seenAtMount = useRef(useApp.getState().recentsSeenAt);
  const [seenAll, setSeenAll] = useState(false);
  const t = useT();
  const [showStats, setShowStats] = useState(false);
  const setPage = useApp((s) => s.setPage);
  const openCallDetail = useApp((s) => s.openCallDetail);
  const profiles = useApp((s) => s.profiles);
  const reg = usePhone((s) => s.reg);
  const showAccount = profiles.length > 1;
  const count = useRef(0);
  const gen = useRef(0); // bumped when the tag filter changes: responses from an older filter are dropped
  const paging = useRef(false);
  const selectingRef = useRef(false);
  useEffect(() => {
    count.current = calls?.length ?? 0;
  }, [calls]);
  useEffect(() => {
    selectingRef.current = selecting;
  }, [selecting]);

  const load = useCallback(async () => {
    const mine = gen.current;
    try {
      const tq = tag ? `&tag=${encodeURIComponent(tag)}` : "";
      const first = count.current === 0;
      const [c, p, f] = await Promise.all([
        api.get<Call[]>(`/api/history?limit=${PAGE}${tq}`),
        api.get<Call[]>(`/api/history?pinned=true&limit=50${tq}`),
        api.get<Call[]>("/api/history?follow_up=true&limit=50"),
      ]);
      if (mine !== gen.current) return; // the filter changed while this was in flight
      // refresh only the newest page; keep whatever older pages are already loaded
      const oldest = c[c.length - 1];
      setCalls((cur) => {
        if (!cur || c.length < PAGE || !oldest) return c;
        const older = cur.filter((x) => x.started_at < oldest.started_at || (x.started_at === oldest.started_at && x.id < oldest.id));
        return [...c, ...older];
      });
      if (first || c.length < PAGE) setHasMore(c.length >= PAGE);
      setPinned(p);
      setFollowUps(f);
    } catch {
      /* keep what we have */
    }
  }, [tag]);

  const more = useCallback(async () => {
    if (paging.current || !hasMore || !calls || calls.length === 0) return;
    paging.current = true;
    const mine = gen.current;
    try {
      const last = calls[calls.length - 1]!;
      const tq = tag ? `&tag=${encodeURIComponent(tag)}` : "";
      const next = await api.get<Call[]>(`/api/history?limit=${PAGE}&before=${last.started_at}&before_id=${last.id}${tq}`);
      if (mine !== gen.current) return;
      setCalls((cur) => {
        const have = new Set((cur ?? []).map((c) => c.id));
        return [...(cur ?? []), ...next.filter((c) => !have.has(c.id))];
      });
      setHasMore(next.length >= PAGE);
    } catch {
      /* try again on the next scroll */
    } finally {
      paging.current = false;
    }
  }, [calls, hasMore, tag]);

  // The tag chips follow what the loaded rows carry, so a tag removed from every call disappears. While a tag filter is
  // on, the rows only show tags that co-occur with it: keep the list as it is (plus the active tag).
  useEffect(() => {
    if (calls === null) return;
    if (tag) setKnownTags((k) => (k.includes(tag) ? k : [...k, tag].sort()));
    else setKnownTags([...new Set([...calls, ...pinned, ...followUps].flatMap((x) => x.tags ?? []))].sort());
  }, [calls, pinned, followUps, tag]);

  useEffect(() => {
    void load();
    const timer = setInterval(() => document.visibilityState === "visible" && !paging.current && !selectingRef.current && void load(), 15000);
    const onVis = () => document.visibilityState === "visible" && !selectingRef.current && void load();
    document.addEventListener("visibilitychange", onVis);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [load]);

  const patch = async (id: number, body: Record<string, unknown>) => {
    try {
      await api.patch(`/api/history/${id}`, body);
      await load();
    } catch {
      toast(t("history.recents.failed"), { tone: "warn" });
    }
  };

  /** Hide rows now; the server delete happens after the 5 s Undo window. */
  const remove = (ids: number[], text: string, all = false) => {
    setMenu(null);
    const before = Math.max(0, ...(calls ?? []).filter((c) => !hidden.includes(c.id)).map((c) => c.started_at));
    setHidden((h) => [...h, ...ids]);
    const unhide = () => setHidden((h) => h.filter((i) => !ids.includes(i)));
    undoable(
      text,
      async (ctx) => {
        // "Clear all" only removes what was on screen: rows that arrived since stay.
        if (all) await api.del(`/api/history?before=${before}`, ctx).catch(() => {});
        else for (let i = 0; i < ids.length; i += 500) await api.post("/api/history/bulk", { ids: ids.slice(i, i + 500), action: "delete" }, ctx).catch(() => {});
        await load();
        unhide();
      },
      unhide,
    );
  };

  const matches = (c: Call) => {
    if (filter === "all") return true;
    if (filter === "missed") return c.disposition === "missed";
    if (c.disposition === "blocked" || c.disposition === "screened" || c.disposition === "quiet") return false; // All only
    if (filter === "in" || filter === "out") return c.direction === filter;
    return c.profile_id === Number(filter.slice(5));
  };
  const visible = (calls ?? []).filter((c) => !hidden.includes(c.id));
  const pinnedIds = new Set(pinned.map((c) => c.id));
  const pinnedRows = pinned.filter((c) => !hidden.includes(c.id) && matches(c));
  const groups = group(visible.filter((c) => !pinnedIds.has(c.id) && matches(c)));
  const unseen = (c: Call) => !seenAll && !seenIds.includes(c.id) && c.disposition === "missed" && c.direction === "in" && c.started_at > seenAtMount.current;
  const anyUnseen = visible.some(unseen);

  const entries: Entry[] = [];
  if (pinnedRows.length) {
    entries.push({ kind: "head", label: t("history.recents.pinned"), key: "h-pinned" });
    for (const c of pinnedRows) entries.push({ kind: "row", g: { calls: [c], first: c }, key: `p${c.id}` });
  }
  let lastDay = "";
  for (const g of groups) {
    const day = dayLabel(g.first.started_at);
    if (day !== lastDay) entries.push({ kind: "head", label: day, key: `h-${day}-${g.first.id}` });
    lastDay = day;
    entries.push({ kind: "row", g, key: `r${g.first.id}` });
  }
  const vitems: VItem[] = entries.map((e) => (e.kind === "head" ? { key: e.key, height: HEAD_H, header: e.label } : { key: e.key, height: ROW_H }));
  const rowCount = entries.filter((e) => e.kind === "row").length;

  const callBack = (r: { profile_id?: number | null; remote_number: string }) => {
    const ok = r.profile_id != null && profiles.some((p) => p.id === r.profile_id);
    if (ok) useApp.getState().setActiveProfile(r.profile_id!);
    if (reg === "registered" && r.remote_number) void phone.dialConfirm(stripPostDial(r.remote_number), ok ? r.profile_id! : undefined);
    else toast(t("recents.notRegistered"), { tone: "warn" });
  };
  const nameOf = (c: { remote_number: string; remote_name: string }) => displayName(c.remote_number, c.remote_name) || c.remote_number || t("recents.unknown");

  const selectedCalls = (): number[] => entries.flatMap((e) => (e.kind === "row" && sel.includes(e.g.first.id) ? e.g.calls.map((c) => c.id) : []));
  const endSelect = () => {
    setSelecting(false);
    setSel([]);
  };
  /** POST a bulk action in chunks of 500 ids (the server's cap); resolves with every chunk's response. */
  const bulkChunks = async <R,>(ids: number[], body: Record<string, unknown>): Promise<R[]> => {
    const out: R[] = [];
    for (let i = 0; i < ids.length; i += 500) out.push(await api.post<R>("/api/history/bulk", { ...body, ids: ids.slice(i, i + 500) }));
    return out;
  };
  const bulkTag = async (tags: string[]) => {
    const ids = selectedCalls();
    setTagging(null);
    try {
      let skipped = 0; // rows already at the 5-tag cap (the worst tag decides)
      for (const tg of tags) {
        const res = await bulkChunks<{ skipped?: number }>(ids, { action: "tag", tag: tg });
        skipped = Math.max(skipped, res.reduce((n, r) => n + (r.skipped ?? 0), 0));
      }
      if (skipped) toast(t("history.recents.taggedPartial", { done: ids.length - skipped, n: ids.length, skipped }), { tone: "warn" });
      else toast(t("history.recents.tagged", { n: ids.length, tag: tags.join(", ") }), { tone: "success" });
      endSelect();
      await load();
    } catch {
      toast(t("history.recents.failed"), { tone: "warn" });
      await load();
    }
  };
  const markSeen = async () => {
    const ids = selectedCalls();
    let seenUntil = 0;
    try {
      for (const r of await bulkChunks<{ seen_until?: number | null }>(ids, { action: "seen" })) seenUntil = Math.max(seenUntil, r.seen_until ?? 0);
    } catch {
      toast(t("history.recents.failed"), { tone: "warn" });
      return;
    }
    // Advance the badge marker only when no older unseen missed call is left out of the selection (never backwards).
    const picked = new Set(ids);
    const leftOut = [...(calls ?? []), ...pinned].some((c) => unseen(c) && c.started_at <= seenUntil && !picked.has(c.id));
    if (seenUntil > useApp.getState().recentsSeenAt && !leftOut) {
      uset("recentsSeen", String(seenUntil));
      useApp.setState({ recentsSeenAt: seenUntil });
    }
    setSeenIds((s) => [...s, ...ids]);
    toast(t("history.recents.marked"), { tone: "success" });
    endSelect();
  };

  const renderRow = (g: Group, isPinned: boolean) => {
    const r = g.first;
    const st = status(r);
    const missed = r.disposition === "missed";
    const Icon = missed ? PhoneMissed : r.direction === "in" ? PhoneIncoming : PhoneOutgoing;
    const name = nameOf(r);
    const ids = g.calls.map((c) => c.id);
    const checked = sel.includes(r.id);
    const tags = r.tags ?? [];
    return (
      <div className="h-16 overflow-hidden bg-surface">
        <SwipeRow onDelete={() => remove(ids, t("recents.deletedWith", { name }))} onCall={() => callBack(r)}>
          <div className="flex h-16 items-center pe-1">
            {selecting && (
              <input type="checkbox" aria-label={t("history.recents.selectRow", { who: name })} checked={checked} onChange={() => setSel((s) => (checked ? s.filter((i) => i !== r.id) : [...s, r.id]))} className="ms-4 h-5 w-5 shrink-0 accent-[var(--color-accent)]" />
            )}
            <button
              className="flex h-full min-w-0 flex-1 items-center gap-3 ps-4 text-start active:bg-surface-2"
              onClick={() => {
                if (selecting) return setSel((s) => (checked ? s.filter((i) => i !== r.id) : [...s, r.id]));
                if (r.profile_id != null && profiles.some((p) => p.id === r.profile_id)) useApp.getState().setActiveProfile(r.profile_id);
                sessionStorage.setItem("dialdeck.dial", r.remote_number);
                setPage("phone");
              }}
            >
              <Icon size={18} className={missed ? "shrink-0 text-danger" : "shrink-0 text-muted"} />
              <div className="min-w-0 flex-1">
                <div className={`truncate font-medium ${missed ? "text-danger" : ""}`}>
                  {isPinned && <Pin size={12} className="me-1 inline text-accent" aria-hidden />}
                  <bdi>{name}</bdi>
                  {g.calls.length > 1 && <span className="font-normal text-muted"> ({g.calls.length})</span>}
                  {unseen(r) && <span role="img" aria-label={t("recents.new")} className="ms-2 inline-block h-2 w-2 rounded-full bg-accent align-middle" />}
                </div>
                <div className="truncate text-xs text-muted">
                  <span className={st.bad ? "text-danger" : ""}>{st.text}</span>
                  {showAccount && (
                    <>
                      {" · "}
                      <LineDot id={r.profile_id} className="me-1 align-middle" />
                      {r.profile_label}
                    </>
                  )}
                  {r.follow_up && <span className="ms-1 rounded-full bg-warn/20 px-1.5 text-warn">{t("history.recents.followUp")}</span>}
                  {tags.map((x) => (
                    <span key={x} className="ms-1 rounded-full bg-accent/15 px-1.5 text-accent">
                      {x}
                    </span>
                  ))}
                </div>
              </div>
              <span className="shrink-0 text-sm text-muted">{when(r.started_at)}</span>
            </button>
            {!selecting && <FavoriteStar number={r.remote_number} name={r.remote_name} who={name} />}
            {!selecting && (
              <button aria-label={t("recents.moreActions", { name })} aria-expanded={menu?.first.id === r.id} className="p-2 text-muted" onClick={() => setMenu(g)}>
                <MoreVertical size={18} />
              </button>
            )}
          </div>
        </SwipeRow>
      </div>
    );
  };

  const sheet = (g: Group) => {
    const r = g.first;
    const name = nameOf(r);
    const ids = g.calls.map((c) => c.id);
    const missed = r.disposition === "missed";
    const unknown = !!r.remote_number && !matchContact(r.remote_number);
    const act = (fn: () => void) => () => {
      setMenu(null);
      fn();
    };
    const copy = () => {
      void navigator.clipboard?.writeText(r.remote_number).catch(() => {});
      toast(t("history.recents.copied"), { tone: "success" });
    };
    return (
      <Sheet label={t("history.recents.actions", { who: name })} onClose={() => setMenu(null)}>
        <div>
          <div className="mb-2 truncate text-sm font-medium text-muted">{name}</div>
          <div className="flex flex-wrap gap-2 text-sm">
            <button className="btn-ghost" disabled={reg !== "registered" || !r.remote_number} onClick={act(() => callBack(r))}>
              <Phone size={16} /> {t("recents.callBtn")}
            </button>
            <button className="btn-ghost" onClick={act(() => void patch(r.id, { pinned: !r.pinned }))}>
              <Pin size={16} /> {r.pinned ? t("history.recents.unpin") : t("history.recents.pin")}
            </button>
            <button className="btn-ghost" onClick={act(() => void patch(r.id, { follow_up: !r.follow_up }))}>
              <Flag size={16} /> {r.follow_up ? t("history.recents.clearFollowUp") : t("history.recents.followUp")}
            </button>
            <button className="btn-ghost" onClick={act(() => setTagging({ ids: [r.id], initial: r.tags ?? [], bulk: false, opener: t("recents.moreActions", { name }) }))}>
              <Tag size={16} /> {t("history.recents.tags")}
            </button>
            <button className="btn-ghost" onClick={act(copy)}>
              <Copy size={16} /> {t("history.recents.copy")}
            </button>
            {unknown && (
              <button className="btn-ghost" onClick={act(() => window.open(`https://duckduckgo.com/?q=${encodeURIComponent(r.remote_number)}`, "_blank", "noopener,noreferrer"))}>
                <Search size={16} /> {t("history.recents.search")}
              </button>
            )}
            {r.remote_number && (
              <button className="btn-ghost" onClick={act(() => openCallDetail(r.remote_number, name))}>
                <Info size={16} /> {t("history.recents.details")}
              </button>
            )}
            {unknown && (
              <button className="btn-ghost" onClick={act(() => openAddContact({ number: r.remote_number, name: r.remote_name || "" }))}>
                <UserPlus size={16} /> {t("recents.addContact")}
              </button>
            )}
            {r.remote_number && (
              <button className="btn-ghost" onClick={act(() => void blockNumber(r.remote_number, r.remote_name || ""))}>
                <ShieldOff size={16} /> {t("recents.block")}
              </button>
            )}
            {missed && (
              <button className="btn-ghost" onClick={act(() => openRingCheck(r.remote_number))}>
                <PhoneMissed size={16} /> {t("recents.whyNoRing")}
              </button>
            )}
            <button className="btn-ghost text-danger" onClick={() => remove(ids, t("recents.deletedWith", { name }))}>
              <Trash2 size={16} /> {g.calls.length > 1 ? t("recents.deleteCount", { n: g.calls.length }) : t("recents.deleteBtn")}
            </button>
          </div>
          <button className="mt-3 w-full py-2 text-sm text-muted" onClick={() => setMenu(null)}>
            {t("history.recents.close")}
          </button>
        </div>
      </Sheet>
    );
  };

  return (
    <PullToRefresh onRefresh={load}>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">{t("recents.title")}</h1>
        <div className="flex items-center gap-3">
          <button className="flex items-center gap-1 text-sm text-muted" aria-expanded={showStats} onClick={() => setShowStats((v) => !v)}>
            <BarChart3 size={16} /> {t("history.recents.stats")}
          </button>
          {anyUnseen && !selecting && (
            <button
              className="flex items-center gap-1 text-sm text-muted"
              onClick={() => {
                useApp.getState().markRecentsSeen();
                setSeenAll(true);
                toast(t("recents.allSeen"), { tone: "success" });
              }}
            >
              <CheckCheck size={16} /> {t("recents.markAllSeen")}
            </button>
          )}
          {rowCount > 0 && (
            <button className="flex items-center gap-1 text-sm text-muted" aria-pressed={selecting} onClick={() => (selecting ? endSelect() : setSelecting(true))}>
              <ListChecks size={16} /> {selecting ? t("history.recents.cancelSelect") : t("history.recents.select")}
            </button>
          )}
          {visible.length > 0 && !selecting && !tag && (
            <button className="text-sm text-muted" onClick={() => remove(visible.map((c) => c.id), t("recents.clearedAll"), true)}>
              {t("recents.clear")}
            </button>
          )}
        </div>
      </div>
      {showStats && (
        <div className="card mb-3 p-3">
          <StatsCard weeks={8} />
        </div>
      )}
      {selecting && (
        <div role="toolbar" aria-label={t("history.recents.select")} className="mb-3 flex flex-wrap items-center gap-2 rounded-xl bg-surface-2 px-3 py-2 text-sm">
          <span className="me-auto font-medium">{t("history.recents.selected", { n: sel.length })}</span>
          <button className="btn-ghost text-danger" disabled={!sel.length} onClick={() => { const ids = selectedCalls(); endSelect(); remove(ids, t("history.recents.deleted", { n: ids.length })); }}>
            <Trash2 size={16} /> {t("history.recents.bulkDelete")}
          </button>
          <button className="btn-ghost" disabled={!sel.length} onClick={() => void markSeen()}>
            <CheckCheck size={16} /> {t("history.recents.bulkSeen")}
          </button>
          <button className="btn-ghost" disabled={!sel.length} onClick={() => setTagging({ ids: [], initial: [], bulk: true })}>
            <Tag size={16} /> {t("history.recents.bulkTag")}
          </button>
        </div>
      )}
      <FollowUps
        items={followUps.filter((c) => !hidden.includes(c.id))}
        nameOf={nameOf}
        canCall={reg === "registered"}
        onCall={(c) => callBack(c as Call)}
        onDone={(c) => void patch(c.id, { follow_up: false })}
      />
      {calls && (calls.length > 0 || tag) && (
        <div className="-mx-4 mb-3 flex gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none]" role="group" aria-label={t("recents.filter.group")}>
          <Chip label={t("recents.filter.all")} on={filter === "all"} onClick={() => setFilter("all")} />
          <Chip label={t("recents.filter.missed")} on={filter === "missed"} onClick={() => setFilter("missed")} />
          <Chip label={t("recents.filter.in")} on={filter === "in"} onClick={() => setFilter("in")} />
          <Chip label={t("recents.filter.out")} on={filter === "out"} onClick={() => setFilter("out")} />
          {showAccount && profiles.map((p) => <Chip key={p.id} label={p.label} on={filter === `line:${p.id}`} onClick={() => setFilter(`line:${p.id}`)} />)}
          {knownTags.map((x) => (
            <Chip key={`tag:${x}`} label={t("history.recents.tagFilter", { tag: x })} on={tag === x} onClick={() => {
                gen.current++;
                setCalls(null);
                setHasMore(false);
                setPinned([]);
                setTag(tag === x ? null : x);
              }} />
          ))}
        </div>
      )}
      {entries.length === 0 ? (
        calls === null ? (
          <SkeletonList />
        ) : visible.length > 0 || tag ? (
          <div className="py-16 text-center text-muted">
            <p>{t("recents.noMatch")}</p>
          </div>
        ) : (
          <div className="text-center">
            <EmptyState
              icon={<Clock size={32} />}
              title={t("motion.empty.recents")}
              hint={t("motion.empty.recentsHint")}
              action={{ label: t("motion.empty.recentsAction"), onClick: () => setPage("phone") }}
            />
            <button className="text-sm text-accent underline" onClick={() => openRingCheck()}>
              {t("recents.expecting")}
            </button>
          </div>
        )
      ) : (
        <VirtualList
          className="card h-[60dvh] min-h-64 overflow-hidden"
          label={t("recents.listLabel")}
          items={vitems}
          onEnd={() => void more()}
          render={(i) => {
            const e = entries[i]!;
            if (e.kind === "head") return <div className="bg-surface-2 px-4 py-1.5 text-xs font-semibold tracking-wide text-muted uppercase">{e.label}</div>;
            return <div className="border-b border-border">{renderRow(e.g, e.key.startsWith("p"))}</div>;
          }}
        />
      )}
      {menu && sheet(menu)}
      {tagging && (
        <TagEditor
          initial={tagging.initial}
          suggestions={knownTags}
          returnFocus={() => [...document.querySelectorAll<HTMLElement>("button[aria-label]")].find((b) => b.getAttribute("aria-label") === tagging.opener) ?? null}
          onClose={() => setTagging(null)}
          onSave={(tags) => {
            if (tagging.bulk) void bulkTag(tags);
            else {
              const id = tagging.ids[0]!;
              setTagging(null);
              void patch(id, { tags });
            }
          }}
        />
      )}
    </PullToRefresh>
  );
}
