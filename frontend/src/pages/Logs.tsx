import { Download, Pause, Play } from "lucide-react";
import { SubPageHeader } from "../components/settings/ui";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { apiUrl } from "../lib/base";
import { t, useT } from "../lib/i18n";

type Line = { id: number; ts: number; source: "asterisk" | "app"; level: string; text: string };
type Verbose = { active: boolean; remaining_seconds: number; sip: boolean };
type Batch = { lines: Line[]; last_id: number; verbose: Verbose };

/** Lines kept in the DOM; older ones scroll out of the page (the server keeps its own, larger buffer). */
const MAX_DOM = 2000;
const LEVELS = ["", "DEBUG", "VERBOSE", "NOTICE", "WARNING", "ERROR"] as const;

const tone = (level: string) =>
  level === "ERROR" ? "text-danger" : level === "WARNING" ? "text-warn" : level === "NOTICE" ? "text-accent" : level === "DEBUG" ? "text-muted" : "";

const clock = (ts: number) => new Date(ts * 1000).toTimeString().slice(0, 8);

function Highlight({ text, q }: { text: string; q: string }) {
  if (!q) return <>{text}</>;
  const parts: React.ReactNode[] = [];
  const lower = text.toLowerCase();
  const needle = q.toLowerCase();
  let at = 0;
  for (let i = lower.indexOf(needle); i >= 0; i = lower.indexOf(needle, at)) {
    if (i > at) parts.push(text.slice(at, i));
    parts.push(
      <mark key={i} className="rounded bg-accent/30 text-inherit">
        {text.slice(i, i + needle.length)}
      </mark>,
    );
    at = i + needle.length;
  }
  parts.push(text.slice(at));
  return <>{parts}</>;
}

/** Admin-only live view of Asterisk + DialDeck logs (scrubbed server-side). */
export default function Logs() {
  useT(); // re-render on language change (t() is also used inside the effects)
  const [lines, setLines] = useState<Line[]>([]);
  const [source, setSource] = useState("");
  const [level, setLevel] = useState("");
  const [q, setQ] = useState("");
  const [qLive, setQLive] = useState("");
  const [paused, setPaused] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const [wrap, setWrap] = useState(false);
  const [mode, setMode] = useState<"connecting" | "live" | "polling" | "ended">("connecting");
  const [error, setError] = useState("");
  const [sip, setSip] = useState(false);
  const [endsAt, setEndsAt] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(false);
  const lastId = useRef(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const t = window.setTimeout(() => setQLive(q), 300);
    return () => clearTimeout(t);
  }, [q]);

  const applyVerbose = useCallback((v: Verbose) => {
    setEndsAt(v.active ? Date.now() + v.remaining_seconds * 1000 : 0);
    if (v.active) setSip(v.sip);
  }, []);

  const append = useCallback((fresh: Line[], replace = false) => {
    if (!fresh.length && !replace) return;
    setLines((cur) => {
      const have = replace ? [] : cur;
      const top = have.length ? have[have.length - 1].id : 0;
      const add = fresh.filter((l) => l.id > top);
      if (!add.length && !replace) return cur;
      const next = have.concat(add);
      return next.length > MAX_DOM ? next.slice(next.length - MAX_DOM) : next;
    });
    if (fresh.length) lastId.current = Math.max(lastId.current, fresh[fresh.length - 1].id);
  }, []);

  const params = useMemo(() => {
    const p = new URLSearchParams();
    if (source) p.set("source", source);
    if (level) p.set("level", level);
    if (qLive) p.set("q", qLive);
    return p;
  }, [source, level, qLive]);

  // A new filter starts over; pausing and resuming does not.
  useEffect(() => {
    lastId.current = 0;
    setLines([]);
  }, [params]);

  useEffect(() => {
    if (paused) return;
    let cancelled = false;
    let es: EventSource | null = null;
    let timer = 0;
    let fails = 0;
    setError("");

    const poll = async () => {
      try {
        const p = new URLSearchParams(params);
        p.set("limit", lastId.current ? "2000" : "500");
        if (lastId.current) p.set("after_id", String(lastId.current));
        const r = await api.get<Batch>(`/api/admin/logs?${p}`);
        if (cancelled) return null;
        append(r.lines, lastId.current === 0);
        applyVerbose(r.verbose);
        return r;
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : t("admin.logs.loadFailed"));
        return null;
      }
    };

    const startPolling = () => {
      setMode("polling");
      const tick = async () => {
        await poll();
        if (!cancelled) timer = window.setTimeout(tick, 2000);
      };
      void tick();
    };

    void (async () => {
      const first = await poll();
      if (cancelled) return;
      // After the first load, `lastId` may still be 0 when nothing matched: follow from the server's cursor.
      if (first && lastId.current === 0) lastId.current = first.last_id;
      if (typeof EventSource === "undefined") return startPolling();
      const p = new URLSearchParams(params);
      p.set("after_id", String(lastId.current));
      es = new EventSource(apiUrl(`/api/admin/logs/stream?${p}`));
      es.onopen = () => {
        fails = 0;
        setMode("live");
      };
      es.onmessage = (ev) => {
        try {
          append([JSON.parse(ev.data) as Line]);
        } catch {
          /* ignore a malformed frame */
        }
      };
      es.addEventListener("end", () => {
        es?.close();
        setMode("ended");
        setError(t("admin.logs.signedOut"));
      });
      es.onerror = () => {
        // EventSource reconnects by itself; after repeated failures (proxy buffering, 403) fall back to polling.
        if (++fails >= 3 && !cancelled) {
          es?.close();
          startPolling();
        } else setMode("connecting");
      };
    })();

    return () => {
      cancelled = true;
      es?.close();
      clearTimeout(timer);
    };
  }, [params, paused, append, applyVerbose]);

  useEffect(() => {
    if (autoScroll && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines, autoScroll]);

  // verbose countdown
  useEffect(() => {
    api.get<Verbose>("/api/admin/logs/verbose").then(applyVerbose).catch(() => {});
  }, [applyVerbose]);
  useEffect(() => {
    if (!endsAt) return;
    const t = window.setInterval(() => {
      setNow(Date.now());
      if (Date.now() >= endsAt) {
        setEndsAt(0);
        api.get<Verbose>("/api/admin/logs/verbose").then(applyVerbose).catch(() => {});
      }
    }, 1000);
    return () => clearInterval(t);
  }, [endsAt, applyVerbose]);

  const left = endsAt ? Math.max(0, Math.round((endsAt - now) / 1000)) : 0;
  const mmss = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;

  async function toggleVerbose() {
    setBusy(true);
    setError("");
    try {
      applyVerbose(endsAt ? await api.del<Verbose>("/api/admin/logs/verbose") : await api.post<Verbose>("/api/admin/logs/verbose", { minutes: 10, sip }));
      setNow(Date.now());
    } catch (e) {
      setError(e instanceof Error ? e.message : t("admin.logs.verboseFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex h-full max-w-5xl flex-col gap-3 p-4 pb-6">
      <SubPageHeader
        title={t("settings.row.logs")}
        action={
          <span className="text-xs text-muted" role="status" aria-label={t("admin.logs.connection")}>
            {paused ? t("admin.logs.paused") : mode === "live" ? t("admin.logs.live") : mode === "polling" ? t("admin.logs.polling") : mode === "ended" ? t("admin.logs.ended") : t("admin.logs.connecting")}
          </span>
        }
      />

      <p className="rounded-xl border border-border bg-surface-2 px-3 py-2 text-sm text-muted">
        {t("admin.logs.privacy")}
      </p>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <select className="input" aria-label={t("admin.logs.source")} value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">{t("admin.logs.both")}</option>
          <option value="asterisk">Asterisk</option>
          <option value="app">DialDeck</option>
        </select>
        <select className="input" aria-label={t("admin.logs.level")} value={level} onChange={(e) => setLevel(e.target.value)}>
          {LEVELS.map((l) => (
            <option key={l} value={l}>
              {l ? t("admin.logs.andUp", { level: `${l.charAt(0)}${l.slice(1).toLowerCase()}` }) : t("admin.logs.allLevels")}
            </option>
          ))}
        </select>
        <input className="input col-span-2" type="search" aria-label={t("admin.logs.searchAria")} placeholder={t("call.search.button")} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        <button className="btn-ghost px-3" onClick={() => setPaused(!paused)} aria-label={paused ? t("admin.logs.resume") : t("admin.logs.pause")}>
          {paused ? <Play size={16} aria-hidden="true" /> : <Pause size={16} aria-hidden="true" />} {paused ? t("admin.logs.resume") : t("admin.logs.pause")}
        </button>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={autoScroll} onChange={(e) => setAutoScroll(e.target.checked)} /> {t("admin.logs.autoscroll")}
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={wrap} onChange={(e) => setWrap(e.target.checked)} /> {t("admin.logs.wrap")}
        </label>
        <a className="btn-ghost ms-auto px-3" href={apiUrl("/api/admin/logs/download")} download>
          <Download size={16} aria-hidden="true" /> {t("admin.logs.download")}
        </a>
      </div>

      <div className="card space-y-2 p-3 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <button className={endsAt ? "btn-ghost" : "btn-primary"} disabled={busy} onClick={() => void toggleVerbose()}>
            {endsAt ? t("admin.logs.stopVerbose", { time: mmss }) : t("admin.logs.verbose")}
          </button>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={sip} disabled={!!endsAt} onChange={(e) => setSip(e.target.checked)} /> {t("admin.logs.sip")}
          </label>
        </div>
        <p className="text-xs text-muted">
          {t("admin.logs.verboseHelp")}
        </p>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      <div
        ref={box}
        role="log"
        dir="ltr"
        aria-label={t("admin.logs.lines")}
        className={`min-h-[40vh] flex-1 overflow-auto rounded-xl border border-border bg-surface-2 p-2 font-mono text-xs leading-5 ${wrap ? "" : "whitespace-pre"}`}
        style={{ maxHeight: "60vh" }}
      >
        {lines.length === 0 && <p className="p-2 text-muted">{t("admin.logs.none")}</p>}
        {lines.map((l) => (
          <div key={l.id} data-source={l.source} data-level={l.level} className={`${tone(l.level)} ${wrap ? "break-all" : ""}`}>
            <span className="text-muted">
              {clock(l.ts)} {l.source === "asterisk" ? "AST" : "APP"}{" "}
            </span>
            <Highlight text={l.text} q={qLive} />
          </div>
        ))}
      </div>
      <p className="text-xs text-muted">{t("admin.logs.max", { n: MAX_DOM })}</p>
    </div>
  );
}
