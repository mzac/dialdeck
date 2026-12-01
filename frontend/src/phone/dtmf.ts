// Dial-string parsing (#25) and an SDP helper. Pure, no browser dependencies.

export const PAUSE_MS = 2000;

export type PostDialToken = { t: "digits"; v: string } | { t: "pause" } | { t: "wait" };

/** Split "602,4242#" into the number to ring and the tones to send after connect (from the first `,` or `;`). */
export function splitPostDial(input: string): { number: string; postDial: string } {
  const i = input.search(/[,;]/);
  return i < 0 ? { number: input, postDial: "" } : { number: input.slice(0, i), postDial: input.slice(i) };
}

/** Like splitPostDial for a dial box value, but SIP/TEL URIs are not dial strings: `;` there starts URI params. */
export function splitDialInput(input: string): { number: string; postDial: string } {
  const s = input.trim().replace(/^tel:/i, "");
  return /^sips?:/i.test(s) || s.includes("@") ? { number: s, postDial: "" } : splitPostDial(s);
}

/** A number that came from the network (caller ID) must never turn into post-dial tones when called back. */
export const stripPostDial = (number: string) => splitPostDial(number).number;

/** Keep only characters that mean something after connect: tones 0-9 * # A-D, `,` pause and `;` wait. */
export const sanitizePostDial = (s: string) => s.toUpperCase().replace(/[^0-9*#A-D,;]/g, "");

/** "," is a 2 s pause, ";" waits for confirmation, everything else groups into tones. */
export function tokenizePostDial(s: string): PostDialToken[] {
  const out: PostDialToken[] = [];
  for (const ch of sanitizePostDial(s)) {
    if (ch === ",") out.push({ t: "pause" });
    else if (ch === ";") out.push({ t: "wait" });
    else {
      const last = out[out.length - 1];
      if (last?.t === "digits") last.v += ch;
      else out.push({ t: "digits", v: ch });
    }
  }
  return out;
}

/** Set (or add) Opus fmtp parameters in an SDP: maxaveragebitrate, useinbandfec, usedtx, stereo (+ sprop-stereo). */
export function modifyOpusFmtp(sdp: string, o: { maxAvgBitrate?: number; fec?: boolean; dtx?: boolean; stereo?: boolean }): string {
  const m = /^a=rtpmap:(\d+) opus\/48000/im.exec(sdp);
  if (!m) return sdp;
  const want: [string, string][] = [];
  if (o.maxAvgBitrate !== undefined) want.push(["maxaveragebitrate", String(Math.round(o.maxAvgBitrate))]);
  if (o.fec !== undefined) want.push(["useinbandfec", o.fec ? "1" : "0"]);
  if (o.dtx !== undefined) want.push(["usedtx", o.dtx ? "1" : "0"]);
  if (o.stereo !== undefined) want.push(["stereo", o.stereo ? "1" : "0"], ["sprop-stereo", o.stereo ? "1" : "0"]);
  if (!want.length) return sdp;
  const pt = m[1];
  const re = new RegExp(`^a=fmtp:${pt} (.*?)(\\r?)$`, "m");
  const cur = re.exec(sdp);
  if (cur) {
    const params = new Map<string, string>();
    for (const p of cur[1].split(";")) {
      const [k, ...v] = p.trim().split("=");
      if (k) params.set(k, v.join("="));
    }
    for (const [k, v] of want) params.set(k, v);
    return sdp.replace(re, `a=fmtp:${pt} ${[...params].map(([k, v]) => `${k}=${v}`).join(";")}$2`);
  }
  const eol = sdp.includes("\r\n") ? "\r\n" : "\n";
  const line = `a=fmtp:${pt} ${want.map(([k, v]) => `${k}=${v}`).join(";")}`;
  return sdp.replace(new RegExp(`^(a=rtpmap:${pt} opus/48000[^\\r\\n]*)(\\r?\\n)`, "im"), `$1$2${line}${eol}`);
}

/** Long-tone length from a key press: 100-2000 ms (RFC 4733 allows far longer, but a stuck key shouldn't). */
export const toneMs = (pressMs: number) => Math.max(100, Math.min(2000, Math.round(pressMs)));
