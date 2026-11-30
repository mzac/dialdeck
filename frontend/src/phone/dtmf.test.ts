import { describe, expect, it } from "vitest";
import { modifyOpusFmtp, sanitizePostDial, splitDialInput, splitPostDial, stripPostDial, tokenizePostDial, toneMs } from "./dtmf";

describe("splitPostDial", () => {
  it("leaves a plain number alone", () => {
    expect(splitPostDial("602")).toEqual({ number: "602", postDial: "" });
  });
  it("splits at the first comma", () => {
    expect(splitPostDial("602,4242#")).toEqual({ number: "602", postDial: ",4242#" });
  });
  it("splits at a semicolon", () => {
    expect(splitPostDial("+15551234;1234#")).toEqual({ number: "+15551234", postDial: ";1234#" });
  });
});

describe("tokenizePostDial", () => {
  it("turns commas into pauses and groups tones", () => {
    expect(tokenizePostDial(",,42#")).toEqual([{ t: "pause" }, { t: "pause" }, { t: "digits", v: "42#" }]);
  });
  it("turns semicolons into waits", () => {
    expect(tokenizePostDial("12;34#")).toEqual([{ t: "digits", v: "12" }, { t: "wait" }, { t: "digits", v: "34#" }]);
  });
  it("drops junk and upper-cases A-D", () => {
    expect(sanitizePostDial("1 2-a,x")).toBe("12A,");
  });
  it("is empty for empty input", () => {
    expect(tokenizePostDial("")).toEqual([]);
  });
});

describe("toneMs", () => {
  it("clamps to 100-2000 ms", () => {
    expect(toneMs(10)).toBe(100);
    expect(toneMs(700)).toBe(700);
    expect(toneMs(9000)).toBe(2000);
  });
});

describe("modifyOpusFmtp", () => {
  const sdp = ["m=audio 9 UDP/TLS/RTP/SAVPF 111", "a=rtpmap:111 opus/48000/2", "a=fmtp:111 minptime=10;useinbandfec=1", "a=rtpmap:0 PCMU/8000", ""].join("\r\n");
  it("updates existing params and adds new ones", () => {
    const out = modifyOpusFmtp(sdp, { maxAvgBitrate: 24000, fec: false, dtx: true });
    expect(out).toContain("a=fmtp:111 minptime=10;useinbandfec=0;maxaveragebitrate=24000;usedtx=1\r\n");
    expect(out).toContain("a=rtpmap:0 PCMU/8000");
  });
  it("adds stereo and sprop-stereo", () => {
    expect(modifyOpusFmtp(sdp, { stereo: true })).toContain("a=fmtp:111 minptime=10;useinbandfec=1;stereo=1;sprop-stereo=1\r\n");
  });
  it("adds an fmtp line when there is none", () => {
    const bare = "a=rtpmap:111 opus/48000/2\r\na=rtpmap:0 PCMU/8000\r\n";
    expect(modifyOpusFmtp(bare, { dtx: true })).toBe("a=rtpmap:111 opus/48000/2\r\na=fmtp:111 usedtx=1\r\na=rtpmap:0 PCMU/8000\r\n");
  });
  it("is a no-op without opus or without options", () => {
    expect(modifyOpusFmtp("a=rtpmap:0 PCMU/8000\r\n", { dtx: true })).toBe("a=rtpmap:0 PCMU/8000\r\n");
    expect(modifyOpusFmtp(sdp, {})).toBe(sdp);
  });
});

describe("splitDialInput / stripPostDial", () => {
  it("does not treat SIP URI params as post-dial", () => {
    expect(splitDialInput("sip:alice@example.com;transport=tcp")).toEqual({ number: "sip:alice@example.com;transport=tcp", postDial: "" });
    expect(splitDialInput("alice@example.com;x=1").postDial).toBe("");
  });
  it("still splits plain and tel: numbers", () => {
    expect(splitDialInput("602,4242#")).toEqual({ number: "602", postDial: ",4242#" });
    expect(splitDialInput("tel:602;1234")).toEqual({ number: "602", postDial: ";1234" });
  });
  it("strips post-dial from network numbers", () => {
    expect(stripPostDial("555,9;1")).toBe("555");
    expect(stripPostDial("555")).toBe("555");
  });
});
