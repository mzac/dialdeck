/** Mirrors the server-side dialing rules (backend/asterisk/render.py `_rules_block`) so the preview matches reality. */
export type DialRules = {
  plus_replacement: string;
  strip_country_code: string;
  outside_line_prefix: string;
  min_length_for_prefix: number;
};

export const NO_RULES: DialRules = { plus_replacement: "", strip_country_code: "", outside_line_prefix: "", min_length_for_prefix: 7 };

/** What the server will actually dial for `input` (the same cleaning as the phone: digits and + * # only). */
export function applyDialRules(input: string, r: DialRules): string {
  let n = input.replace(/[^0-9a-zA-Z+*#]/g, "");
  const cc = r.strip_country_code;
  if (cc && n.startsWith("+" + cc)) n = n.slice(cc.length + 1);
  else if (r.plus_replacement && n.startsWith("+")) n = r.plus_replacement + n.slice(1);
  if (r.outside_line_prefix && /^[0-9]+$/.test(n) && n.length >= r.min_length_for_prefix) n = r.outside_line_prefix + n;
  return n;
}
