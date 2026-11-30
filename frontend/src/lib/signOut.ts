import { phone } from "../phone/engine";
import { useApp } from "../store";

/** Sign out (Settings and the desktop account menu share this): end every call and drop the registration, then log out. */
export async function signOutNow(inCall: boolean) {
  if (inCall) await phone.disconnect(); // ends every call (held and waiting too)
  await useApp.getState().logout();
}
