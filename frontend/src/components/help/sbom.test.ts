import { describe, expect, it } from "vitest";
import { type Component, type ComponentList, filterComponents, toCycloneDx } from "./sbom";

const c = (o: Partial<Component>): Component => ({ type: "server", name: "x", version: "1", license: "MIT", url: "", purl: "pkg:pypi/x@1", texts: [], ...o });

describe("filterComponents", () => {
  const list = [c({ name: "fastapi", version: "0.1" }), c({ name: "lucide-react", type: "web" }), c({ name: "musl", type: "os", license: "MIT" })];
  it("matches every word in name, version or licence", () => {
    expect(filterComponents(list, "fast 0.1", "all").map((x) => x.name)).toEqual(["fastapi"]);
    expect(filterComponents(list, "mit", "all")).toHaveLength(3);
  });
  it("filters by group", () => {
    expect(filterComponents(list, "", "web").map((x) => x.name)).toEqual(["lucide-react"]);
  });
});

describe("toCycloneDx", () => {
  it("emits CycloneDX 1.5 with licence expressions and hashes", () => {
    const list: ComponentList = {
      generated: "2026-01-01T00:00:00Z",
      version: "1.1.0",
      licenseTexts: {},
      components: [c({ license: "Apache-2.0 OR BSD-3-Clause", hashes: ["ab"] }), c({ name: "y", license: "MIT", type: "os", purl: "pkg:apk/alpine/y@1" })],
    };
    const bom = toCycloneDx(list) as { specVersion: string; components: { licenses: unknown[]; hashes?: unknown[]; type: string }[] };
    expect(bom.specVersion).toBe("1.5");
    expect(bom.components[0]!.licenses).toEqual([{ expression: "Apache-2.0 OR BSD-3-Clause" }]);
    expect(bom.components[0]!.hashes).toEqual([{ alg: "SHA-256", content: "ab" }]);
    expect(bom.components[1]!.licenses).toEqual([{ license: { id: "MIT" } }]);
    expect(bom.components[1]!.type).toBe("library");
  });
});
