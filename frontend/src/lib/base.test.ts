import { afterEach, describe, expect, it } from "vitest";
import { absUrl, apiUrl, basePath, setBaseForTests, wsUrl } from "./base";

afterEach(() => setBaseForTests(null));

describe("at the root", () => {
  it("is the identity", () => {
    setBaseForTests("http://h/");
    expect(apiUrl("/api/x?y=1")).toBe("/api/x?y=1");
    expect(apiUrl("api/x")).toBe("/api/x");
    expect(apiUrl("/")).toBe("/");
    expect(basePath()).toBe("");
    expect(wsUrl("ws-sip")).toBe("ws://h/ws-sip");
  });
});

describe("under a sub-path", () => {
  it("prefixes paths, keeps query and hash", () => {
    setBaseForTests("https://h:8443/dialdeck/");
    expect(apiUrl("/api/x?y=1#z")).toBe("/dialdeck/api/x?y=1#z");
    expect(apiUrl("/")).toBe("/dialdeck/");
    expect(basePath()).toBe("/dialdeck");
    expect(wsUrl("ws-sip")).toBe("wss://h:8443/dialdeck/ws-sip");
    expect(absUrl("/?dial=%s")).toBe("https://h:8443/dialdeck/?dial=%s");
  });
  it("leaves absolute URLs alone", () => {
    setBaseForTests("http://h/dd/");
    expect(apiUrl("https://other.example/x")).toBe("https://other.example/x");
    expect(apiUrl("//cdn.example/x")).toBe("//cdn.example/x");
  });
});
