import { describe, expect, it } from "vitest";
import { cleanDial, extractShared } from "./dialParam";

describe("cleanDial", () => {
  it("strips tel: and formatting", () => {
    expect(cleanDial("tel:+1 (555) 123-4567")).toBe("+15551234567");
    expect(cleanDial("TEL://5551234")).toBe("5551234");
  });
  it("reduces sip URIs to the user part", () => {
    expect(cleanDial("sip:1001@pbx.example.com;transport=udp")).toBe("1001");
    expect(cleanDial("sips:alice@host?subject=hi")).toBe("alice");
    expect(cleanDial("web+sip:*7979")).toBe("*7979");
  });
  it("decodes percent escapes, keeps * and #", () => {
    expect(cleanDial("%2B44%2020%207946%200958")).toBe("+442079460958");
    expect(cleanDial("*67%2318005551212")).toBe("*67#18005551212");
  });
  it("survives malformed escapes and caps the length", () => {
    expect(cleanDial("100%")).toBe("100");
    expect(cleanDial("1".repeat(200))).toHaveLength(64);
  });
  it("drops control and markup characters", () => {
    expect(cleanDial("1001\r\nBye:x<script>")).toBe("1001Byexscript");
  });
});

describe("extractShared", () => {
  it("finds a tel: link inside text", () => {
    expect(extractShared("call tel:+15551234567 please")).toBe("+15551234567");
  });
  it("finds a phone-like run", () => {
    expect(extractShared("call me on +1 555 123 4567 tonight")).toBe("+15551234567");
    expect(extractShared("ring 0207-946-0958")).toBe("02079460958");
  });
  it("returns empty when there is no number", () => {
    expect(extractShared("hello world")).toBe("");
    expect(extractShared("see item 12")).toBe("");
  });
});
