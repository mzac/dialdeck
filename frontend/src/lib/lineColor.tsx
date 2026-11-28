import type { Profile } from "../api";
import { useApp } from "../store";

/** Same list as backend/schemas.py PROFILE_COLORS: mid-tones that read as a dot or stripe on both themes. */
export const LINE_COLORS = ["#3b82f6", "#22c55e", "#f97316", "#a855f7", "#ec4899", "#14b8a6", "#ef4444", "#eab308"];
export const COLOR_NAMES: Record<string, string> = {
  "#3b82f6": "Blue",
  "#22c55e": "Green",
  "#f97316": "Orange",
  "#a855f7": "Purple",
  "#ec4899": "Pink",
  "#14b8a6": "Teal",
  "#ef4444": "Red",
  "#eab308": "Yellow",
};

export function lineColorOf(profiles: Profile[], id: number | null | undefined): string {
  return profiles.find((p) => p.id === id)?.color || "";
}

/** A small coloured dot for a line; renders nothing when only one account exists or the colour is unknown. */
export function LineDot({ id, className = "" }: { id: number | null | undefined; className?: string }) {
  const color = useApp((s) => (s.profiles.length > 1 ? lineColorOf(s.profiles, id) : ""));
  if (!color) return null;
  return <span aria-hidden="true" data-line-dot={color} className={`inline-block h-2.5 w-2.5 shrink-0 rounded-full ${className}`} style={{ backgroundColor: color }} />;
}
