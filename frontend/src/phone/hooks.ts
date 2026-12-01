// Extension points for the phone engine. Later features register here instead of editing engine.ts.
// Pure TypeScript (no SIP.js / React runtime imports) so it can be unit-tested.

import type { Call } from "./engine";

/** Headers of an incoming INVITE, case-insensitive. */
export type InviteHeaders = { get(name: string): string | undefined; getAll(name: string): string[] };

export type CallSummary = {
  durationS: number;
  direction: "in" | "out";
  number: string;
  profileId: number;
  failed: boolean; // never answered, or ended with an error
  stats: unknown; // the last media-stats sample (engine.stats() shape), null if none was taken
};

export type PhoneEvents = {
  incoming: [call: Call, headers: InviteHeaders];
  answered: [call: Call];
  ended: [call: Call, summary: CallSummary];
  held: [call: Call, held: boolean];
  muted: [call: Call, muted: boolean];
  dtmf: [digit: string, callId: string | null];
};
export type PhoneEventType = keyof PhoneEvents;

/** A tiny typed event bus. A throwing listener never breaks the call flow or the other listeners. */
export class Emitter<E extends Record<string, unknown[]>> {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  private map = new Map<keyof E, Set<(...a: any[]) => void>>();
  on<K extends keyof E>(type: K, fn: (...a: E[K]) => void): () => void {
    let s = this.map.get(type);
    if (!s) this.map.set(type, (s = new Set()));
    s.add(fn);
    return () => void s.delete(fn);
  }
  emit<K extends keyof E>(type: K, ...args: E[K]) {
    for (const fn of [...(this.map.get(type) ?? [])]) {
      try {
        fn(...args);
      } catch (err) {
        console.error(`phone event "${String(type)}" listener failed`, err);
      }
    }
  }
}

/** What an incoming-call interceptor may ask for. */
export type IncomingVerdict = {
  /** `stillOk` is asked again when a delayed answer fires (DND, quiet hours, another call may have started since). */
  autoAnswer?: { afterMs: number; muted: boolean; stillOk?: () => boolean };
  silent?: boolean; // no ringtone / call-waiting tone
  ringPattern?: string; // stored on the call (as ringPattern) for the ringtone code
  badge?: string; // stored on the call (as badge), e.g. "Intercom"
};
export type IncomingInterceptor = (call: Call, headers: InviteHeaders) => IncomingVerdict | void;
export type DialOpts = { video?: boolean; postDial?: string; headers?: string[]; credRetry?: boolean };
/** Return `{cancel: true}` to stop the call, or `{number}` to dial something else. May be async (e.g. a confirm dialog). */
export type DialVerdict = { cancel?: boolean; number?: string } | void;
export type DialInterceptor = (number: string, profileId: number, opts: DialOpts) => DialVerdict | Promise<DialVerdict>;
export type OutgoingHeaders = (number: string, profileId: number, opts: DialOpts) => string[];
/** Return false to swallow the digit (it is then not sent). */
export type DtmfHook = (digit: string, callId: string | null) => boolean | void;
export type MediaPrefs = {
  audio?: MediaTrackConstraints;
  opus?: { maxAvgBitrate?: number; fec?: boolean; dtx?: boolean; stereo?: boolean };
};

/** An ordered list of callbacks; lower priority runs first, ties keep registration order. */
export class Registry<F> {
  private items: { fn: F; priority: number; seq: number }[] = [];
  private seq = 0;
  add(fn: F, priority = 0): () => void {
    const it = { fn, priority, seq: this.seq++ };
    this.items.push(it);
    this.items.sort((a, b) => a.priority - b.priority || a.seq - b.seq);
    return () => void (this.items = this.items.filter((x) => x !== it));
  }
  all(): F[] {
    return this.items.map((i) => i.fn);
  }
}

/** First interceptor that returns a verdict wins; one that throws is skipped. */
export function firstVerdict(list: IncomingInterceptor[], call: Call, headers: InviteHeaders): IncomingVerdict | undefined {
  for (const fn of list) {
    try {
      const v = fn(call, headers);
      if (v) return v;
    } catch (err) {
      console.error("incoming interceptor failed", err);
    }
  }
  return undefined;
}

/** Only X-DialDeck-* header lines (`Name: value`) are allowed on outgoing INVITEs. */
export function allowedHeaders(lines: string[]): string[] {
  return lines.filter((l) => /^X-DialDeck-[A-Za-z0-9-]+:\s*[^\r\n]*$/i.test(l));
}

export function inviteHeaders(read: (name: string) => string[]): InviteHeaders {
  return { get: (n) => read(n)[0], getAll: (n) => read(n) };
}

export const events = new Emitter<PhoneEvents>();
export const incomingInterceptors = new Registry<IncomingInterceptor>();
export const dialInterceptors = new Registry<DialInterceptor>();
export const outgoingHeaders = new Registry<OutgoingHeaders>();
export const dtmfHooks = new Registry<DtmfHook>();
export const mediaPrefs: MediaPrefs = {};
