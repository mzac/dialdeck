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

/** Reads ?dial= (set by tel:/sip: protocol handlers and links), removes it from the URL, returns the cleaned number. */
export function takeDialParam(): string | null {
  try {
    const url = new URL(window.location.href);
    const raw = url.searchParams.get("dial");
    if (raw === null) return null;
    url.searchParams.delete("dial");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    return cleanDial(raw) || null;
  } catch {
    return null;
  }
}
