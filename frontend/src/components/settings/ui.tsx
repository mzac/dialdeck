import { ChevronDown, ChevronLeft, ChevronRight, type LucideIcon } from "lucide-react";
import { Fragment, type ReactNode, useEffect, useId } from "react";
import { getLanguage, useT } from "../../lib/i18n";
import { useApp } from "../../store";
import { Skeleton } from "../Skeleton";

/**
 * Shared building blocks of the Settings page and its sub-pages (#87): one header, one card, one on/off control, one
 * way to show a save result. Use these instead of hand-rolling `card` / `h2` / checkbox markup.
 */

/** True when Escape should be left to the focused control or an open dialog. */
function escapeIsBusy(e: KeyboardEvent): boolean {
  if (e.defaultPrevented) return true;
  const el = document.activeElement;
  if (el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))) return true;
  return !!document.querySelector("[role='dialog'], [role='alertdialog'], dialog[open]");
}

/** Header of every Settings sub-page: back button (mirrors in RTL), title, optional right-hand action, Esc goes back. */
export function SubPageHeader({ title, onBack, action, intro }: { title: string; onBack?: () => void; action?: ReactNode; intro?: ReactNode }) {
  const t = useT();
  const backToSettings = useApp((s) => s.backToSettings);
  const back = onBack ?? backToSettings;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || escapeIsBusy(e)) return;
      back();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return (
    <div className="mb-1">
      <div className="flex items-center gap-2">
        <button type="button" aria-label={t("settings.back")} className="-ms-2 flex min-h-11 min-w-11 items-center justify-center p-2 text-muted" onClick={back}>
          <ChevronLeft className="rtl:-scale-x-100" aria-hidden="true" />
        </button>
        <h1 className="min-w-0 flex-1 truncate text-xl font-semibold">{title}</h1>
        {action}
      </div>
      {intro && <p className="mt-1 text-sm text-muted">{intro}</p>}
    </div>
  );
}

export function AdminBadge() {
  const t = useT();
  return <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs font-normal text-muted">{t("settings.admin")}</span>;
}

/** A titled group of nav rows and cards on the main Settings page. */
export function SettingsGroup({ id, title, admin, children }: { id?: string; title: string; admin?: boolean; children: ReactNode }) {
  const hid = useId();
  return (
    <section id={id} aria-labelledby={hid} className="scroll-mt-4 space-y-3">
      <h2 id={hid} className="flex items-center gap-2 px-1 pt-2 text-sm font-medium text-muted">
        {title} {admin && <AdminBadge />}
      </h2>
      {children}
    </section>
  );
}

/** One settings card: icon + title (+ action) + one line of help, then the controls. */
export function SettingsCard({
  id,
  title,
  icon: Icon,
  help,
  action,
  children,
  ariaLabel,
  tabIndex,
  className = "",
}: {
  id?: string;
  title: string;
  icon?: LucideIcon;
  help?: ReactNode;
  action?: ReactNode;
  children?: ReactNode;
  ariaLabel?: string;
  tabIndex?: number;
  className?: string;
}) {
  const tid = useId();
  return (
    <section
      id={id}
      tabIndex={tabIndex}
      aria-label={ariaLabel}
      aria-labelledby={ariaLabel ? undefined : tid}
      className={`card space-y-4 p-4 ${id ? "scroll-mt-4 outline-none" : ""} ${className}`}
    >
      <div>
        <div className="flex items-center gap-2">
          {Icon && <Icon size={18} className="shrink-0 text-muted" aria-hidden="true" />}
          <h3 id={tid} className="min-w-0 flex-1 font-medium">
            {title}
          </h3>
          {action}
        </div>
        {help && <p className="mt-1 text-xs text-muted">{help}</p>}
      </div>
      {children}
    </section>
  );
}

export type NavRowSpec = { key: string; icon: LucideIcon; label: string; summary?: string; badge?: ReactNode; onClick: () => void; expanded?: boolean; panel?: ReactNode; hidden?: boolean };

export function NavRow({ icon: Icon, label, summary, badge, onClick, expanded }: Omit<NavRowSpec, "key" | "panel" | "hidden">) {
  const Chevron = expanded === undefined ? ChevronRight : expanded ? ChevronDown : ChevronRight;
  return (
    <button onClick={onClick} aria-expanded={expanded} className="row-h flex w-full items-center gap-3 px-4 text-start active:bg-surface-2">
      <Icon size={18} className="text-muted" aria-hidden="true" />
      <span className="min-w-0 flex-1 py-2">
        <span className="flex items-center gap-2">
          {label}
          {badge}
        </span>
        {summary && <span className="block text-xs text-muted">{summary}</span>}
      </span>
      <Chevron size={18} className={`text-muted ${expanded === undefined ? "rtl:-scale-x-100" : ""}`} aria-hidden="true" />
    </button>
  );
}

/** A card of nav rows, sorted by label in the UI language unless `ordered` (new rows land in place automatically). */
export function NavList({ rows, ordered }: { rows: NavRowSpec[]; ordered?: boolean }) {
  const shown = rows.filter((r) => !r.hidden);
  const visible = ordered ? shown : shown.sort((a, b) => a.label.localeCompare(b.label, getLanguage(), { sensitivity: "base" }));
  return (
    <div className="card divide-y divide-border overflow-hidden">
      {visible.map((r) => (
        <Fragment key={r.key}>
          <NavRow icon={r.icon} label={r.label} summary={r.summary} badge={r.badge} onClick={r.onClick} expanded={r.expanded} />
          {r.panel}
        </Fragment>
      ))}
    </div>
  );
}

/** On/off setting: label (+ help) and a switch. A real checkbox underneath; pass `asSwitch` only where tests/AT expect it. */
export function Toggle({
  id,
  label,
  help,
  checked,
  onChange,
  disabled,
  ariaLabel,
  asSwitch,
}: {
  id?: string;
  label: ReactNode;
  help?: ReactNode;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  ariaLabel?: string;
  asSwitch?: boolean;
}) {
  return (
    <label className="flex min-h-11 items-start justify-between gap-3">
      <span className="min-w-0">
        <span className="block text-sm font-medium">{label}</span>
        {help && <span className="block text-xs text-muted">{help}</span>}
      </span>
      <input id={id} type="checkbox" role={asSwitch ? "switch" : undefined} aria-checked={asSwitch ? checked : undefined} aria-label={ariaLabel} className="switch mt-0.5" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    </label>
  );
}

/** One-of-N buttons (radiogroup). */
export function Segmented<V extends string>({
  label,
  value,
  options,
  onChange,
  className = "grid grid-cols-2 gap-2",
}: {
  label: string;
  value: V;
  options: { id: V; label: string; icon?: LucideIcon }[];
  onChange: (v: V) => void;
  className?: string;
}) {
  return (
    <div>
      <div className="label">{label}</div>
      <div role="radiogroup" aria-label={label} className={className}>
        {options.map((o) => (
          <button
            key={o.id}
            type="button"
            role="radio"
            aria-checked={value === o.id}
            onClick={() => onChange(o.id)}
            className={`btn px-2 text-sm ${value === o.id ? "bg-accent text-accent-fg" : "bg-surface-2"}`}
          >
            {o.icon && <o.icon size={16} aria-hidden="true" />} {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Result of a save: ok = polite status, error = alert. Renders nothing for null. */
export function SaveStatus({ msg }: { msg: { ok: boolean; text: string } | null | undefined }) {
  if (!msg || !msg.text) return null;
  return msg.ok ? (
    <p role="status" className="text-sm text-ok">
      {msg.text}
    </p>
  ) : (
    <p role="alert" className="text-sm text-danger">
      {msg.text}
    </p>
  );
}

/** Same title row as SettingsCard while the data loads, so the page does not jump. */
export function SettingsCardSkeleton({ rows = 2, title }: { rows?: number; title?: string }) {
  const t = useT();
  return (
    <section role="status" aria-busy="true" aria-label={title ?? t("motion.loading")} className="card space-y-3 p-4">
      <Skeleton className="h-5 w-1/3" />
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </section>
  );
}
