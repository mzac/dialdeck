import { describe, expect, it } from "vitest";
import { deviceList } from "./audioDevices";

const d = (deviceId: string, kind: MediaDeviceKind, label = "") => ({ deviceId, kind, label });

describe("deviceList", () => {
  it("keeps only the requested kind and drops the default/communications aliases", () => {
    const list = [d("default", "audioinput", "Default - Headset"), d("communications", "audioinput", "Comms"), d("a1", "audioinput", "Headset"), d("o1", "audiooutput", "Speakers")];
    expect(deviceList(list, "audioinput")).toEqual([{ deviceId: "a1", label: "Headset" }]);
    expect(deviceList(list, "audiooutput")).toEqual([{ deviceId: "o1", label: "Speakers" }]);
  });

  it("drops duplicates and empty ids", () => {
    expect(deviceList([d("a1", "audioinput", "One"), d("a1", "audioinput", "One"), d("", "audioinput")], "audioinput")).toHaveLength(1);
  });

  it("numbers unlabelled devices (no microphone permission yet)", () => {
    expect(deviceList([d("a1", "audioinput"), d("a2", "audioinput")], "audioinput").map((x) => x.label)).toEqual(["Device 1", "Device 2"]);
  });
});
