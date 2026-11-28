// Tab title + favicon call state (#138): ringing / in call / missed, restored when idle.
const COLORS = { ringing: "#f59e0b", incall: "#22c55e", missed: "#ef4444" } as const;
export type TabState = { kind: "idle" | keyof typeof COLORS; name?: string; missed?: number };

let original: string | null = null;

function dot(color: string) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><circle cx="16" cy="16" r="14" fill="${color}"/></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

export function applyTabState(s: TabState) {
  const link = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (link && original === null) original = link.getAttribute("href") || "/icon.svg";
  let title = "DialDeck";
  if (s.kind === "ringing") title = `● Ringing: ${s.name || "Unknown"}`;
  else if (s.kind === "incall") title = `● In call: ${s.name || "Unknown"}`;
  else if (s.kind === "missed") title = `(${s.missed}) DialDeck`;
  document.title = title;
  if (link) link.setAttribute("href", s.kind === "idle" ? (original ?? "/icon.svg") : dot(COLORS[s.kind]));
}
