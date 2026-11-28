// Match a call's remote party against the user's favorites so calls show a name, not just digits.
import { useApp } from "../store";

const norm = (s: string) => s.toLowerCase().replace(/[^0-9a-z+*#]/g, "");
const digits = (s: string) => s.replace(/\D/g, "");

/** The favorite whose number equals `number`, or (for +country / trunk-prefix variants) shares its last 7+ digits. */
export function matchFavorite(number: string, favorites = useApp.getState().favorites) {
  const n = norm(number);
  if (!n) return undefined;
  const exact = favorites.find((f) => norm(f.number) === n);
  if (exact) return exact;
  if (/[a-z*#]/.test(n)) return undefined;
  const d = digits(n);
  if (d.length < 7) return undefined;
  return favorites.find((f) => {
    const fn = norm(f.number);
    const fd = digits(fn);
    return !/[a-z*#]/.test(fn) && fd.length >= 7 && (d.endsWith(fd) || fd.endsWith(d));
  });
}

/** A readable name for a party: the SIP/history name unless it's empty or just the number, else the favorite's name. */
export function displayName(number: string, name = ""): string {
  const given = name.trim();
  if (given && norm(given) !== norm(number)) return given;
  return matchFavorite(number)?.name ?? given;
}
