import { useState } from "react";
import { X } from "lucide-react";
import { useT } from "../lib/i18n";

const TAG_RE = /^[\p{L}\p{N} _-]{1,24}$/u;

/** Bottom sheet to edit a list of tags (also used in bulk mode to pick the tags to add to many rows). */
export default function TagEditor({ initial, suggestions, onSave, onClose }: { initial: string[]; suggestions: string[]; onSave: (tags: string[]) => void; onClose: () => void }) {
  const t = useT();
  const [tags, setTags] = useState(initial);
  const [text, setText] = useState("");
  const ok = (v: string) => !!v && TAG_RE.test(v) && !tags.some((x) => x.toLowerCase() === v.toLowerCase()) && tags.length < 5;
  const add = (raw: string) => {
    const v = raw.trim().replace(/\s+/g, " ");
    if (!ok(v)) return;
    setTags([...tags, v]);
    setText("");
  };
  const rest = suggestions.filter((s) => !tags.some((x) => x.toLowerCase() === s.toLowerCase())).slice(0, 12);
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/40">
      <button aria-label={t("history.recents.tagCancel")} tabIndex={-1} className="absolute inset-0 cursor-default" onClick={onClose} />
      <div role="dialog" aria-label={t("history.recents.tagTitle")} className="relative w-full max-w-md space-y-3 rounded-t-2xl bg-surface p-4">
        <div className="flex flex-wrap gap-2">
          {tags.map((x) => (
            <span key={x} className="flex items-center gap-1 rounded-full bg-accent/15 px-2.5 py-1 text-sm text-accent">
              {x}
              <button type="button" aria-label={t("history.recents.tagRemove", { tag: x })} onClick={() => setTags(tags.filter((y) => y !== x))}>
                <X size={14} />
              </button>
            </span>
          ))}
        </div>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            add(text);
          }}
        >
          <input className="input flex-1" aria-label={t("history.recents.tagInput")} placeholder={t("history.recents.tagInput")} maxLength={24} value={text} onChange={(e) => setText(e.target.value)} />
          <button className="btn-ghost">{t("history.recents.tagAdd")}</button>
        </form>
        {rest.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {rest.map((s) => (
              <button key={s} type="button" className="rounded-full bg-surface-2 px-2.5 py-1 text-sm text-muted" onClick={() => add(s)}>
                {s}
              </button>
            ))}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>
            {t("history.recents.tagCancel")}
          </button>
          <button className="btn-primary" onClick={() => onSave(ok(text.trim()) ? [...tags, text.trim()] : tags)}>
            {t("history.recents.tagSave")}
          </button>
        </div>
      </div>
    </div>
  );
}
