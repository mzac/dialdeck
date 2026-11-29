// Memory side of sign-out: lib/storage.ts wipes the stored user data, this drops the copies held by modules.
import { usePhone } from "../phone/engine";
import { useApp } from "../store";
import { reloadRingMap, resetRingMap } from "./alertInfo";
import { usePostCall } from "./callSession";
import { useFeatures } from "./features";
import { resetNotes } from "./incallPrefs";
import { reloadIntercomSettings, resetIntercomSettings } from "./intercom";
import { reloadRingtones, resetRingtones } from "./ringtones";

// Sign-in (or a different person signing in): pick up their stored settings. Registered after store.ts's own
// subscription, which has already pointed lib/storage.ts at the new user.
useApp.subscribe((s, prev) => {
  if (!s.user || s.user.id === prev.user?.id) return;
  reloadIntercomSettings();
  reloadRingMap();
  reloadRingtones();
});

useApp.subscribe((s, prev) => {
  if (s.user || !prev.user) return;
  usePhone.setState({ dnd: false }); // in memory only: the choice stays stored for its user
  resetIntercomSettings();
  resetRingMap();
  resetRingtones();
  useFeatures.getState().reset();
  usePostCall.getState().set(null);
  resetNotes();
});
