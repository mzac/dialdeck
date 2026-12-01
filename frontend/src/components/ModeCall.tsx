import { Mic, MicOff, Phone, PhoneOff } from "lucide-react";
import { displayName } from "../lib/contacts";
import { useT } from "../lib/i18n";
import { type Call, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { useTimer } from "./InCall";

/**
 * The few call controls the reduced screens need (lock screen, kiosk, simple mode, guest): Answer / Decline for a ringing
 * call, and for a live call the caller, a timer, Mute and Hang up. Nothing else about the person is shown.
 * `incoming`: also render a ringing call (the lock screen does, because the normal incoming screen is covered).
 */
export default function ModeCall({ incoming = false, big = false }: { incoming?: boolean; big?: boolean }) {
  const call = usePhone((s) => s.call);
  const calls = usePhone((s) => s.calls);
  // every ringing call (a call-waiting second call too), not only the focused one
  const ringing = incoming ? calls.filter((c) => c.state === "incoming") : [];
  const live = call && call.state !== "incoming" && call.state !== "ended" ? call : null;
  return (
    <>
      {live && <Live call={live} big={big} />}
      {ringing.map((c) => (
        <Ringing key={c.id} call={c} />
      ))}
    </>
  );
}

function Live({ call, big }: { call: Call; big: boolean }) {
  const t = useT();
  const timer = useTimer(call.state === "active" ? call.startedAt : null);
  const name = displayName(call.remote, call.remoteName) || call.remote;
  return (
    <section aria-label={t("modes.call.inProgress")} className={`flex w-full flex-col items-center gap-4 ${big ? "py-10" : "py-2"}`}>
      <div className="text-sm text-muted">{t("modes.call.inProgress")}</div>
      <div className="max-w-full truncate text-3xl font-light" dir="auto">
        <bdi>{name}</bdi>
      </div>
      <div className="text-lg text-muted tabular-nums" dir="ltr">
        {timer}
      </div>
      <div className="flex items-center gap-8">
        <button
          type="button"
          aria-label={call.muted ? t("call.unmute") : t("call.mute")}
          aria-pressed={!!call.muted}
          onClick={() => phone.toggleMute()}
          className={`flex h-16 w-16 items-center justify-center rounded-full ${call.muted ? "bg-warn/20 text-warn" : "bg-surface-2"}`}
        >
          {call.muted ? <MicOff size={26} /> : <Mic size={26} />}
        </button>
        <button type="button" aria-label={t("call.hangUp")} onClick={() => phone.hangup()} className="flex h-16 w-16 items-center justify-center rounded-full bg-danger text-white">
          <PhoneOff size={26} />
        </button>
      </div>
    </section>
  );
}

function Ringing({ call }: { call: Call }) {
  const t = useT();
  const setPage = useApp((s) => s.setPage);
  const name = displayName(call.remote, call.remoteName);
  return (
    <section role="alert" aria-label={t("modes.call.incoming")} className="flex w-full flex-col items-center gap-4 py-2">
      <div className="text-sm text-muted">{t("modes.call.incoming")}</div>
      <div className="max-w-full truncate text-3xl font-light" dir="auto">
        <bdi>{name || call.remote || t("modes.call.unknown")}</bdi>
      </div>
      <div className="flex items-center gap-10">
        <button type="button" aria-label={t("incoming.decline")} onClick={() => phone.decline(call.id, 603)} className="flex flex-col items-center gap-1 text-sm">
          <span className="flex h-16 w-16 items-center justify-center rounded-full bg-danger text-white">
            <PhoneOff size={26} />
          </span>
          {t("incoming.decline")}
        </button>
        <button
          type="button"
          aria-label={t("incoming.answer")}
          onClick={() => {
            setPage("phone");
            void phone.answer(call.id, { video: false });
          }}
          className="flex flex-col items-center gap-1 text-sm"
        >
          <span className="flex h-16 w-16 items-center justify-center rounded-full bg-ok text-white">
            <Phone size={26} fill="currentColor" />
          </span>
          {t("incoming.answer")}
        </button>
      </div>
    </section>
  );
}
