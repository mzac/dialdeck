/** Reduce "tel:+1 (555) 123-4567", "sip:1001@host;transport=udp" or a plain number to dialable characters. */
export function cleanDial(raw: string): string {
  let s = raw.trim();
  try {
    s = decodeURIComponent(s);
  } catch {
    /* keep as is */
  }
  s = s.replace(/^(?:web\+sip|sips?|tel):(?:\/\/)?/i, "");
  s = s.split("@")[0].split(";")[0].split("?")[0];
  return s.replace(/[^0-9A-Za-z+*#]/g, "").slice(0, 64);
}

/** Pulls the first phone-like string out of shared text/URL ("call me on +1 555 123 4567", "tel:+1555..."). */
export function extractShared(raw: string): string {
  let s = raw;
  try {
    s = decodeURIComponent(raw);
  } catch {
    /* keep as is */
  }
  const tel = s.match(/(?:tel|sip|sips):[^\s]+/i);
  if (tel) return cleanDial(tel[0]);
  const m = s.match(/\+?\d[\d\s().-]{3,}\d|\+?\d{3,}/);
  return m ? cleanDial(m[0]) : "";
}

/** Reads ?dial= (set by tel:/sip: protocol handlers and links), removes it from the URL, returns the cleaned number. */
export function takeDialParam(): string | null {
  try {
    const url = new URL(window.location.href);
    const raw = url.searchParams.get("dial");
    // Share target (manifest share_target): ?share=text&share_title=...&share_url=...
    const shared = ["share", "share_title", "share_url"].map((k) => url.searchParams.get(k)).filter((v): v is string => v !== null);
    if (raw === null && shared.length === 0) return null;
    ["dial", "share", "share_title", "share_url"].forEach((k) => url.searchParams.delete(k));
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    if (raw !== null) return cleanDial(raw) || null;
    for (const v of shared) {
      const n = extractShared(v);
      if (n) return n;
    }
    return null;
  } catch {
    return null;
  }
}
