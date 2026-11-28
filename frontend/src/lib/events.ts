// Tiny event hub so api.ts, the phone engine and the store can talk without import cycles.

type Fn = () => void;
const authLost = new Set<Fn>();

/** Subscribe to "the login session is no longer valid". Returns an unsubscribe function. */
export function onAuthLost(fn: Fn) {
  authLost.add(fn);
  return () => authLost.delete(fn);
}

export function emitAuthLost() {
  authLost.forEach((fn) => fn());
}
