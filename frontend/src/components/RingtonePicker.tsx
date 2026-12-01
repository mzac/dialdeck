import { Pause, Play, Trash2, Upload } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { deleteRingtone, MAX_CUSTOM, uploadRingtone, useRingtones } from "../lib/ringtones";
import { onPreviewChange, previewingId, stopPreview, togglePreview } from "../phone/tones";
import { useT } from "../lib/i18n";

/**
 * Radio list of the built-in and custom ringtones with tap-to-preview. Reused by the account setting (Settings) and by
 * per-contact ringtones: pass `noneLabel` to add a leading "" option (e.g. "Default"), and `manage={false}` to hide
 * upload/delete.
 */
export default function RingtonePicker({
  value,
  onChange,
  noneLabel,
  defaultId,
  manage = true,
}: {
  value: string;
  onChange: (id: string) => void;
  noneLabel?: string;
  /** The tone the "" (noneLabel) option actually plays, so it can be named and previewed. */
  defaultId?: string;
  manage?: boolean;
}) {
  const t = useT();
  const { builtins, customs } = useRingtones();
  const playing = useSyncExternalStore(onPreviewChange, previewingId);
  const [err, setErr] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const group = `ringtone-${useRef(Math.random().toString(36).slice(2)).current}`;

  useEffect(() => stopPreview, []); // stop on leave

  const nameOf = (id?: string) =>
    builtins.find((b) => `builtin:${b.id}` === id)?.label ?? customs.find((c) => `custom:${c.id}` === id)?.label ?? "Classic";
  const rows: { id: string; label: string; custom?: number; play?: string }[] = [
    ...(noneLabel !== undefined
      ? [{ id: "", label: defaultId ? `${noneLabel} (${nameOf(defaultId)})` : noneLabel, play: defaultId }]
      : []),
    ...builtins.map((b) => ({ id: `builtin:${b.id}`, label: b.label })),
    ...customs.map((c) => ({ id: `custom:${c.id}`, label: c.label, custom: c.id })),
  ];

  async function preview(id: string, key: string = id) {
    setErr("");
    try {
      await togglePreview(id, key);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  async function upload(f: File | undefined) {
    if (!f) return;
    setErr("");
    try {
      const c = await uploadRingtone(f);
      onChange(`custom:${c.id}`);
    } catch (e) {
      setErr((e as Error).message);
    }
    if (file.current) file.current.value = "";
  }

  async function remove(id: number) {
    setErr("");
    try {
      if (playing === `custom:${id}`) stopPreview();
      const wasChosen = value === `custom:${id}`;
      await deleteRingtone(id);
      if (wasChosen) onChange("");
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return (
    <div className="space-y-2">
      <div role="radiogroup" aria-label={t("shell.ring.group")} className="divide-y divide-border rounded-lg border border-border">
        {rows.map((r) => (
          <div key={r.id || "none"} className="flex items-center gap-2 px-3 py-1">
            <label className="flex min-h-11 flex-1 cursor-pointer items-center gap-3">
              <input
                type="radio"
                name={group}
                aria-label={r.label}
                checked={value === r.id}
                onChange={() => {
                  onChange(r.id);
                  if (r.id) void preview(r.id);
                  else if (r.play) void preview(r.play, `default:${r.play}`);
                }}
              />
              <span className="truncate">{r.label}</span>
            </label>
            {(r.id || r.play) && (() => {
              const key = r.id || `default:${r.play}`;
              return (
                <button
                  type="button"
                  className="btn-ghost shrink-0"
                  aria-label={`Preview ${r.label}`}
                  aria-pressed={playing === key}
                  onClick={() => void preview((r.id || r.play)!, key)}
                >
                  {playing === key ? <Pause size={18} /> : <Play size={18} />}
                </button>
              );
            })()}
            {manage && r.custom !== undefined && (
              <button
                type="button"
                className="btn-ghost shrink-0 text-danger"
                aria-label={t("shell.ring.delete", { name: r.label })}
                onClick={() => void remove(r.custom!)}
              >
                <Trash2 size={18} />
              </button>
            )}
          </div>
        ))}
      </div>
      {manage && (
        <>
          <input
            ref={file}
            type="file"
            accept="audio/*"
            hidden
            aria-label={t("shell.ring.upload")}
            onChange={(e) => void upload(e.target.files?.[0])}
          />
          <button
            type="button"
            className="btn-ghost"
            disabled={customs.length >= MAX_CUSTOM}
            onClick={() => file.current?.click()}
          >
            <Upload size={18} /> {t("shell.ring.upload")}
          </button>
          <p className="text-xs text-muted">
            {t("shell.ring.limits", { max: MAX_CUSTOM, used: customs.length })}
          </p>
        </>
      )}
      {err && <p className="text-sm text-danger">{err}</p>}
    </div>
  );
}
