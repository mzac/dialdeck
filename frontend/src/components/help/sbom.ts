/** The shipped component list (static/licenses.json, made by tools/licenses.py) and its CycloneDX 1.5 export. */

export type Component = {
  type: "app" | "server" | "web" | "os";
  name: string;
  version: string;
  license: string;
  url: string;
  purl: string;
  texts: string[];
  hashes?: string[];
  integrity?: string;
  note?: string;
  source?: string;
};

export type ComponentList = { generated: string; version: string; components: Component[]; licenseTexts: Record<string, string> };

/** Components whose name, licence or version contains every word of the query (case-insensitive). */
export function filterComponents(list: Component[], query: string, group: Component["type"] | "all"): Component[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return list.filter((c) => {
    if (group !== "all" && c.type !== group) return false;
    const hay = `${c.name} ${c.version} ${c.license}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  });
}

type CdxLicense = { expression: string } | { license: { id: string } } | { license: { name: string } };
const SPDX_ID = /^[A-Za-z0-9.+-]+$/;

export function toCycloneDx(list: ComponentList): object {
  return {
    bomFormat: "CycloneDX",
    specVersion: "1.5",
    version: 1,
    metadata: { timestamp: list.generated, component: { type: "application", name: "DialDeck", version: list.version } },
    components: list.components.map((c) => {
      const lic: CdxLicense[] = c.license ? (/\s(AND|OR|WITH)\s/.test(c.license) ? [{ expression: c.license }] : [SPDX_ID.test(c.license) ? { license: { id: c.license } } : { license: { name: c.license } }]) : [];
      return {
        type: c.type === "app" ? "application" : c.type === "os" && !c.purl.startsWith("pkg:apk/") ? "operating-system" : "library",
        name: c.name,
        version: c.version,
        purl: c.purl,
        licenses: lic,
        ...(c.url ? { externalReferences: [{ type: "website", url: c.url }] } : {}),
        ...(c.hashes?.length ? { hashes: c.hashes.map((content) => ({ alg: "SHA-256", content })) } : {}),
      };
    }),
  };
}
