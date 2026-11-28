/**
 * Locale-aware formatting on top of `Intl`. Everything follows the active UI language (`formatLocale()`), the user's
 * 12/24-hour choice and first day of the week. Components that call these should also call `useLocale()` (or `useT()`)
 * so they re-render when the language or the format prefs change.
 */
import { formatLocale, getFormatPrefs } from "./i18n";

type When = Date | number | string;
const toDate = (d: When) => (d instanceof Date ? d : new Date(d));

function hourOpts(): Intl.DateTimeFormatOptions {
  const { hourCycle } = getFormatPrefs();
  return hourCycle ? { hourCycle } : {};
}

/** 83 -> "1:23", 3725 -> "1:02:05". Digits follow the locale's numbering system. */
export function formatDuration(totalSeconds: number, locale = formatLocale()): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const two = new Intl.NumberFormat(locale, { minimumIntegerDigits: 2, useGrouping: false });
  const one = new Intl.NumberFormat(locale, { useGrouping: false });
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return h > 0 ? `${one.format(h)}:${two.format(m)}:${two.format(sec)}` : `${one.format(m)}:${two.format(sec)}`;
}

/** Clock time honouring the 12/24-hour preference ("3:07 PM" / "15:07"). */
export function formatTime(d: When, locale = formatLocale()): string {
  return new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit", ...hourOpts() }).format(toDate(d));
}

export type DateStyle = "short" | "medium" | "long" | "weekday";

export function formatDate(d: When, style: DateStyle = "medium", locale = formatLocale()): string {
  const opts: Record<DateStyle, Intl.DateTimeFormatOptions> = {
    short: { day: "numeric", month: "numeric", year: "2-digit" },
    medium: { day: "numeric", month: "short", year: "numeric" },
    long: { weekday: "long", day: "numeric", month: "long", year: "numeric" },
    weekday: { weekday: "long" },
  };
  return new Intl.DateTimeFormat(locale, opts[style]).format(toDate(d));
}

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());

/** "Today", "Yesterday", the weekday name for the last week, else a medium date. */
export function relativeDay(d: When, now: Date = new Date(), locale = formatLocale()): string {
  const date = toDate(d);
  const days = Math.round((startOfDay(now).getTime() - startOfDay(date).getTime()) / 86_400_000);
  if (days === 0 || days === 1) {
    const s = new Intl.RelativeTimeFormat(locale, { numeric: "auto" }).format(-days, "day");
    return s.charAt(0).toLocaleUpperCase(locale) + s.slice(1);
  }
  if (days > 1 && days < 7) return formatDate(date, "weekday", locale);
  return formatDate(date, "medium", locale);
}

/** "5 minutes ago", "in 2 hours": picks the largest sensible unit. */
export function formatRelative(d: When, now: Date | number = new Date(), locale = formatLocale()): string {
  const secs = Math.round((toDate(d).getTime() - +now) / 1000);
  const abs = Math.abs(secs);
  const rtf = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  if (abs < 45) return rtf.format(0, "second");
  if (abs < 3600) return rtf.format(Math.round(secs / 60), "minute");
  if (abs < 86_400) return rtf.format(Math.round(secs / 3600), "hour");
  return rtf.format(Math.round(secs / 86_400), "day");
}

export function formatNumber(n: number, opts?: Intl.NumberFormatOptions, locale = formatLocale()): string {
  return new Intl.NumberFormat(locale, opts).format(n);
}

/** Phone numbers are shown as typed (national formatting is the user's dial plan, not the UI language). */
export const formatNumberDisplay = (n: string): string => n;

/** First day of the week as 0 (Sunday) .. 6 (Saturday): the user's pick, else the locale's convention. */
export function firstDayOfWeek(locale = formatLocale()): number {
  const { weekStart } = getFormatPrefs();
  if (weekStart >= 0 && weekStart <= 6) return weekStart;
  try {
    const loc = new Intl.Locale(locale) as Intl.Locale & { getWeekInfo?: () => { firstDay: number }; weekInfo?: { firstDay: number } };
    const info = loc.getWeekInfo?.() ?? loc.weekInfo; // firstDay: 1 = Monday .. 7 = Sunday
    if (info) return info.firstDay % 7;
  } catch {
    /* fall through */
  }
  return /^(en-US|en-CA|ja|he|ko|pt-BR|zh)/.test(locale) || locale === "en" ? 0 : 1;
}

/** Weekday names starting from the first day of the week: [{ day: 1, label: "Mon" }, ...]. `day` is 0=Sun..6=Sat. */
export function weekdays(width: "short" | "long" | "narrow" = "short", locale = formatLocale()): { day: number; label: string }[] {
  const first = firstDayOfWeek(locale);
  const fmt = new Intl.DateTimeFormat(locale, { weekday: width });
  return Array.from({ length: 7 }, (_, i) => {
    const day = (first + i) % 7;
    return { day, label: fmt.format(new Date(2023, 0, 1 + day)) }; // 2023-01-01 is a Sunday
  });
}
