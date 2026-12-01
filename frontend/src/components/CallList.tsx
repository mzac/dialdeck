import { LineDot } from "../lib/lineColor";
import { ArrowLeftRight, Merge, Pause, PhoneForwarded, Split, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { displayName } from "../lib/contacts";
import { useT } from "../lib/i18n";
import { toast } from "../lib/toast";
import { type Call, phone, usePhone } from "../phone/engine";
import { useDemo } from "../phone/demo";

const fmt = (ms: number) => {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

const nameOf = (c: Call) => displayName(c.remote, c.remoteName) || c.remote;
const btn = "mt-1 flex w-full items-center justify-center gap-2 rounded-xl bg-white/15 py-2 text-sm font-medium disabled:opacity-40";

/**
 * Two calls: a compact row per call, plus what you can do with the pair: Swap, Merge calls (local 3-way mix),
 * Transfer to the other call (attended), or, mid-consult, Complete transfer / Cancel.
 */
export default function CallList({ calls, focusId, multiLine }: { calls: Call[]; focusId: string | null; multiLine: boolean }) {
  const t = useT();
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(false);
  const demo = useDemo((s) => s.active); // the demo has no SIP sessions to merge or transfer
  const consult = usePhone((s) => s.consult);
  const conference = usePhone((s) => s.conference);
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const bothActive = calls.length === 2 && calls.every((c) => c.state === "active");
  const merged = !!conference && calls.every((c) => conference.includes(c.id));
  const inConsult = !!consult && !merged && calls.some((c) => c.id === consult.consultId);
  const blocker = bothActive ? phone.transferBlocker() : t("call.err.needTwoConnected");
  const focused = calls.find((c) => c.id === focusId) ?? calls[0]!;
  const other = calls.find((c) => c.id !== focused.id);

  const transfer = async (fromId: string, toId: string) => {
    setBusy(true);
    try {
      await phone.transferCalls(fromId, toId);
    } catch (e) {
      toast((e as Error).message || t("call.list.transferFailed"), { tone: "error" }); // both calls stay up
    } finally {
      setBusy(false);
    }
  };
  const merge = async () => {
    setBusy(true);
    try {
      await phone.merge();
    } catch (e) {
      toast((e as Error).message || t("call.list.mergeFailed"), { tone: "error" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-3 w-full max-w-xs rounded-2xl bg-white/10 p-2 text-start text-sm" aria-label={t("call.list.aria")}>
      {merged && (
        <div className="flex items-center gap-2 px-2 pb-1 text-xs font-medium text-green-300">
          <Users size={14} /> {t("call.list.conference", { count: calls.length })}
        </div>
      )}
      <ul className="divide-y divide-white/10">
        {calls.map((c) => {
          const name = nameOf(c);
          const state = c.state === "active" ? (c.held ? t("call.onHold") : c.startedAt ? fmt(now - c.startedAt) : "") : c.state === "ringing" ? t("call.ringing") : t("call.calling");
          return (
            <li key={c.id} className="flex items-center gap-2 px-2 py-1.5" aria-current={c.id === focusId ? "true" : undefined}>
              {c.held ? <Pause size={14} className="shrink-0 text-white/60" /> : <span className="h-2 w-2 shrink-0 rounded-full bg-green-400" />}
              <span className="min-w-0 flex-1 truncate">{name}</span>
              {multiLine && <LineDot id={c.profileId} className="ring-1 ring-white/60" />}
              <span className="shrink-0 text-xs text-white/60 tabular-nums">
                {state}
                {multiLine && c.line ? ` · ${c.line}` : ""}
              </span>
              {merged && (
                <button aria-label={t("call.list.hangUpName", { name })} className="shrink-0 rounded-lg bg-red-500/80 px-2 py-1 text-xs font-medium" onClick={() => phone.hangup(c.id)}>
                  {t("call.hangUp")}
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {merged ? (
        <button aria-label={t("call.list.split")} onClick={() => void phone.split()} className={btn}>
          <Split size={16} /> {t("call.list.split")}
        </button>
      ) : inConsult && consult ? (
        <>
          <button aria-label={t("call.list.complete")} disabled={!bothActive || !!blocker || busy} onClick={() => void transfer(consult.heldId, consult.consultId)} className={`${btn} bg-green-500/80`}>
            <PhoneForwarded size={16} className="rtl:-scale-x-100" /> {t("call.list.complete")}
          </button>
          {bothActive && blocker && <p className="px-2 pt-1 text-xs text-amber-200">{blocker}</p>}
          <button aria-label={t("call.list.cancel")} disabled={busy} onClick={() => void phone.cancelConsult()} className={btn}>
            {t("call.list.cancel")}
          </button>
        </>
      ) : (
        <>
          <button aria-label={t("call.list.swapCalls")} disabled={!bothActive} onClick={() => void phone.swap()} className={btn}>
            <ArrowLeftRight size={16} /> {t("call.list.swap")}
          </button>
          {!demo && (
            <button aria-label={t("call.list.mergeCalls")} disabled={!bothActive || busy} onClick={() => void merge()} className={btn}>
              <Merge size={16} /> {t("call.list.mergeCalls")}
            </button>
          )}
          {other && !demo && (
            <button aria-label={t("call.list.transferTo", { name: nameOf(other) })} disabled={!bothActive || !!blocker || busy} onClick={() => void transfer(focused.id, other.id)} className={btn}>
              <PhoneForwarded size={16} className="rtl:-scale-x-100" /> {t("call.list.transferTo", { name: nameOf(other) })}
            </button>
          )}
          {bothActive && blocker && <p className="px-2 pt-1 text-xs text-amber-200">{blocker}</p>}
        </>
      )}
    </div>
  );
}
