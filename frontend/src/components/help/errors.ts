/** Error-like phone-engine log lines for the diagnostics report, with numbers and secrets removed. */

const SECRETISH = /(password|passwd|secret|token|authorization|nonce|response=|cookie)/i;
const NUMBERISH = /\+?\d[\d\s().-]{5,}\d/g;

/** Phone-engine log lines that look like errors, with anything number-like or secret-like removed. */
export function recentErrors(log: { t: number; msg: string }[], max = 15): string[] {
  return log
    .filter((e) => /(fail|error|reject|denied|timeout|timed out|refus|unavailable|not allowed|blocked|4\d\d|5\d\d)/i.test(e.msg))
    .slice(-max)
    .map((e) => `${new Date(e.t).toISOString()} ${SECRETISH.test(e.msg) ? "[removed]" : e.msg.replace(NUMBERISH, "[number]")}`);
}
