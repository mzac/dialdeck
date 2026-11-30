import { describe, expect, it } from "vitest";
import { modifyOpusFmtp } from "../phone/dtmf";
import { bluetoothInUse, isBluetoothLabel } from "./audioDevices";
import { audioConstraints, DEFAULT_AUDIO, lowBandwidthSuggested, mediaPrefsFor, opusParams, processingFor, remoteSettings, sanitizeAudio } from "./audioPrefs";

describe("audio constraints", () => {
  it("maps the three toggles", () => {
    expect(audioConstraints({ ec: true, ns: false, agc: true })).toEqual({ echoCancellation: true, noiseSuppression: false, autoGainControl: true });
  });
  it("Music mode turns all processing off", () => {
    expect(audioConstraints(DEFAULT_AUDIO, true)).toEqual({ echoCancellation: false, noiseSuppression: false, autoGainControl: false });
  });
});

describe("opus params and SDP", () => {
  const sdp = "a=rtpmap:111 opus/48000/2\r\na=fmtp:111 minptime=10;useinbandfec=0\r\n";
  it("is off by default", () => expect(opusParams(DEFAULT_AUDIO)).toBeUndefined());
  it("Low bandwidth writes bitrate, fec and dtx", () => {
    const out = modifyOpusFmtp(sdp, opusParams({ lowBandwidth: true })!);
    expect(out).toContain("maxaveragebitrate=16000");
    expect(out).toContain("useinbandfec=1");
    expect(out).toContain("usedtx=1");
  });
  it("Music mode wins over Low bandwidth", () => {
    expect(mediaPrefsFor({ ...DEFAULT_AUDIO, lowBandwidth: true }, true).opus).toEqual({ maxAvgBitrate: 128000, fec: false, dtx: false, stereo: true });
  });
});

describe("Low bandwidth suggestion", () => {
  it("follows saveData and slow networks", () => {
    expect(lowBandwidthSuggested({ saveData: true })).toBe(true);
    expect(lowBandwidthSuggested({ effectiveType: "3g" })).toBe(true);
    expect(lowBandwidthSuggested({ effectiveType: "4g" })).toBe(false);
    expect(lowBandwidthSuggested(undefined)).toBe(false);
  });
});

describe("sanitizeAudio", () => {
  it("defaults and clamps", () => {
    expect(sanitizeAudio(null)).toEqual(DEFAULT_AUDIO);
    const p = sanitizeAudio({ volume: 900, balance: -5, ec: false, tones: false });
    expect(p).toMatchObject({ volume: 200, balance: -1, ec: false, tones: false });
    expect(remoteSettings(sanitizeAudio({ volume: 50 }))).toEqual({ gain: 0.5, mono: false, balance: 0 });
  });
});

describe("per-microphone processing", () => {
  const p = sanitizeAudio({ ns: true, dev: { m1: { ec: false, ns: false, agc: true } } });
  it("uses the mic's entry, else the global default", () => {
    expect(processingFor(p, "m1")).toEqual({ ec: false, ns: false, agc: true });
    expect(processingFor(p, "")).toEqual({ ec: true, ns: true, agc: true });
    expect(mediaPrefsFor(p, false, "m1").audio).toEqual({ echoCancellation: false, noiseSuppression: false, autoGainControl: true });
  });
});

describe("Bluetooth hint", () => {
  it("matches headset labels", () => {
    expect(isBluetoothLabel("AirPods Pro")).toBe(true);
    expect(isBluetoothLabel("Headset (Jabra Evolve)")).toBe(true);
    expect(isBluetoothLabel("MacBook Pro Microphone")).toBe(false);
  });
  it("checks the chosen devices, the default alias when none is chosen", () => {
    const list = [
      { deviceId: "default", kind: "audioinput" as const, label: "Default - AirPods" },
      { deviceId: "m1", kind: "audioinput" as const, label: "Built-in Microphone" },
    ];
    expect(bluetoothInUse(list, "", "")).toBe(true);
    expect(bluetoothInUse(list, "m1", "")).toBe(false);
    // Firefox/Safari: no "default" alias, so the first device stands in
    expect(bluetoothInUse([{ deviceId: "x", kind: "audioinput" as const, label: "AirPods" }], "", "")).toBe(true);
  });
});
