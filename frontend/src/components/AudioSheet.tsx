import { X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { canPickOutput, deviceList, useBluetoothHint, type DeviceKind, getDevice, setDevice } from "../lib/audioDevices";
import { useT } from "../lib/i18n";
import { CallAudioControls } from "./settings/AudioProcessingSection";

type Dev = { deviceId: string; label: string };
const selectAudioOutput = () => (navigator.mediaDevices as { selectAudioOutput?: () => Promise<MediaDeviceInfo> } | undefined)?.selectAudioOutput;

/**
 * #75: choose the microphone and speaker (and, outside a call, the ringer) from the Phone screen or during a call.
 * Choices go through setDevice, the same store as Settings; the engine moves live calls to a new microphone at once
 * and re-routes call audio to a new speaker.
 */
export default function AudioSheet({ onClose, ringer = false, dark = false }: { onClose: () => void; ringer?: boolean; dark?: boolean }) {
  const t = useT();
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [choice, setChoice] = useState<Record<DeviceKind, string>>({ mic: getDevice("mic"), speaker: getDevice("speaker"), ringer: getDevice("ringer") });
  const [err, setErr] = useState("");
  const bt = useBluetoothHint();

  const refresh = useCallback(() => {
    navigator.mediaDevices
      ?.enumerateDevices()
      .then(setDevices)
      .catch(() => {});
  }, []);
  useEffect(() => {
    refresh();
    navigator.mediaDevices?.addEventListener?.("devicechange", refresh);
    return () => navigator.mediaDevices?.removeEventListener?.("devicechange", refresh);
  }, [refresh]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const pick = (kind: DeviceKind, id: string) => {
    setDevice(kind, id);
    setChoice((c) => ({ ...c, [kind]: id }));
  };
  const mics = deviceList(devices, "audioinput");
  const outs = deviceList(devices, "audiooutput");
  const noLabels = devices.some((d) => d.kind === "audioinput") && devices.filter((d) => d.kind === "audioinput").every((d) => !d.label);
  const output = canPickOutput();

  async function allowMic() {
    setErr("");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      s.getTracks().forEach((x) => x.stop());
      refresh();
    } catch {
      setErr(t("incall.audioBlocked"));
    }
  }
  async function chooseOutput() {
    try {
      const d = await selectAudioOutput()?.();
      if (d) {
        pick("speaker", d.deviceId);
        refresh();
      }
    } catch {
      /* dismissed */
    }
  }

  const surface = dark ? "bg-slate-800 text-white" : "bg-surface text-text";
  const muted = dark ? "text-white/70" : "text-muted";
  const group = (kind: DeviceKind, title: string, list: Dev[]) => (
    <div>
      <div className={`mb-1 text-sm font-medium ${muted}`} id={`audio-${kind}`}>
        {title}
      </div>
      <div role="radiogroup" aria-labelledby={`audio-${kind}`} className="space-y-1">
        {[{ deviceId: "", label: t("incall.speakerDefault") }, ...list].map((d) => {
          const on = choice[kind] === d.deviceId;
          return (
            <button
              key={d.deviceId || "default"}
              type="button"
              role="radio"
              aria-checked={on}
              onClick={() => pick(kind, d.deviceId)}
              className={`block min-h-11 w-full truncate rounded-xl px-3 py-2.5 text-start text-sm ${on ? (dark ? "bg-white text-slate-900" : "bg-accent text-accent-fg") : dark ? "bg-white/10" : "bg-surface-2"}`}
            >
              {d.label}
            </button>
          );
        })}
      </div>
    </div>
  );

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50">
      <button aria-hidden="true" tabIndex={-1} className="absolute inset-0 cursor-default" onClick={onClose} />
      <div role="dialog" aria-modal="true" aria-label={t("incall.audioTitle")} className={`relative max-h-[85vh] w-full max-w-md space-y-4 overflow-y-auto rounded-t-2xl p-5 pb-8 ${surface}`}>
        <div className="flex items-center justify-between">
          <div className="text-lg font-medium">{t("incall.audioTitle")}</div>
          <button type="button" aria-label={t("incall.contactClose")} className={`p-2 ${muted}`} onClick={onClose}>
            <X size={20} />
          </button>
        </div>

        {noLabels && (
          <button type="button" className={`btn w-full ${dark ? "bg-white/15 text-white" : "bg-surface-2"}`} onClick={() => void allowMic()}>
            {t("incall.audioAllow")}
          </button>
        )}
        {err && <p className="text-sm text-danger">{err}</p>}

        {group("mic", t("incall.audioMic"), mics)}

        {output ? (
          group("speaker", t("incall.audioSpeaker"), outs)
        ) : selectAudioOutput() ? (
          <div>
            <div className={`mb-1 text-sm font-medium ${muted}`}>{t("incall.audioSpeaker")}</div>
            <button type="button" className={`btn w-full ${dark ? "bg-white/15 text-white" : "bg-surface-2"}`} onClick={() => void chooseOutput()}>
              {t("incall.speakerChoose")}
            </button>
          </div>
        ) : (
          <div>
            <div className={`mb-1 text-sm font-medium ${muted}`}>{t("incall.audioSpeaker")}</div>
            <p className={`text-sm ${muted}`}>{t("incall.audioOutputSystem")}</p>
          </div>
        )}

        {ringer && output && group("ringer", t("incall.audioRinger"), outs)}

        {bt && <p className={`text-sm ${muted}`}>{t("incall.btHint")}</p>}

        {!ringer && <CallAudioControls dark={dark} />}
      </div>
    </div>
  );
}
