// Memory side of sign-out: lib/storage.ts wipes the stored user data, this drops the copies held by modules.
import { usePhone } from "../phone/engine";
import { useApp } from "../store";
import { resetRingMap } from "./alertInfo";
import { usePostCall } from "./callSession";
import { useFeatures } from "./features";
import { resetNotes } from "./incallPrefs";
import { resetIntercomSettings } from "./intercom";
import { resetRingtones } from "./ringtones";

useApp.subscribe((s, prev) => {
  if (s.user || !prev.user) return;
  usePhone.setState({ dnd: false });
  resetIntercomSettings();
  resetRingMap();
  resetRingtones();
  useFeatures.getState().reset();
  usePostCall.getState().set(null);
  resetNotes();
});
