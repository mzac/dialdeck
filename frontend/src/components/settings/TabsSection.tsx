import { ChevronDown, ChevronUp } from "lucide-react";
import { type MessageKey, useT } from "../../lib/i18n";
import { DEFAULT_TABS, REQUIRED_TABS, type TabPage, keyTonesOn, setKeyTones, useTabs, visibleTabs, writeTabs } from "../../lib/tabs";
import { useState } from "react";
import { useApp } from "../../store";

const LABEL: Record<TabPage, MessageKey> = {
  phone: "nav.phone",
  recents: "nav.recents",
  contacts: "nav.contacts",
  profiles: "nav.accounts",
  settings: "nav.settings",
};

/** Settings > Tabs (#156): which tab opens first, which optional tabs show, their order. Also the key-tone switch (#147). */
export default function TabsSection() {
  const t = useT();
  const prefs = useTabs();
  const hasProfiles = useApp((s) => s.profiles.length > 0);
  const [tones, setTones] = useState(keyTonesOn());
  const shown = visibleTabs(prefs, hasProfiles);

  const move = (p: TabPage, d: -1 | 1) => {
    const order = [...prefs.order];
    const i = order.indexOf(p);
    const j = i + d;
    if (j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j]!, order[i]!];
    writeTabs({ ...prefs, order });
  };
  const toggle = (p: TabPage, on: boolean) => writeTabs({ ...prefs, hidden: on ? prefs.hidden.filter((h) => h !== p) : [...prefs.hidden, p] });

  return (
    <section className="card space-y-4 p-4" aria-labelledby="tabs-title">
      <h2 id="tabs-title" className="font-medium">
        {t("motion.tabs.title")}
      </h2>
      <div>
        <label className="label" htmlFor="tabs-first">
          {t("motion.tabs.first")}
        </label>
        <select id="tabs-first" className="input" value={prefs.first} onChange={(e) => writeTabs({ ...prefs, first: e.target.value as TabPage })}>
          {shown.map((p) => (
            <option key={p} value={p}>
              {t(LABEL[p])}
            </option>
          ))}
        </select>
        <p className="mt-1 text-xs text-muted">{t("motion.tabs.firstHint")}</p>
      </div>
      <ul className="divide-y divide-border">
        {prefs.order.map((p, i) => {
          const name = t(LABEL[p]);
          return (
            <li key={p} className="flex items-center gap-2 py-1.5">
              <label className="flex min-w-0 flex-1 items-center gap-3 text-sm">
                <input
                  type="checkbox"
                  aria-label={t("motion.tabs.visible", { name })}
                  checked={!prefs.hidden.includes(p)}
                  disabled={REQUIRED_TABS.includes(p) || prefs.first === p}
                  onChange={(e) => toggle(p, e.target.checked)}
                />
                <span className="truncate">{name}</span>
              </label>
              <button type="button" aria-label={t("motion.tabs.up", { name })} disabled={i === 0} onClick={() => move(p, -1)} className="p-1.5 text-muted disabled:opacity-30">
                <ChevronUp size={16} />
              </button>
              <button type="button" aria-label={t("motion.tabs.down", { name })} disabled={i === prefs.order.length - 1} onClick={() => move(p, 1)} className="p-1.5 text-muted disabled:opacity-30">
                <ChevronDown size={16} />
              </button>
            </li>
          );
        })}
      </ul>
      <button type="button" className="btn-ghost text-sm" onClick={() => writeTabs(DEFAULT_TABS)}>
        {t("motion.tabs.reset")}
      </button>
      <div className="border-t border-border pt-3">
        <label className="flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            checked={tones}
            onChange={(e) => {
              setKeyTones(e.target.checked);
              setTones(e.target.checked);
            }}
          />
          {t("motion.keytones")}
        </label>
        <p className="mt-1 text-xs text-muted">{t("motion.keytonesHint")}</p>
      </div>
    </section>
  );
}
