// Minimal typing so tests can read repo files (the project does not depend on @types/node).
declare module "node:fs" {
  export function readFileSync(path: URL | string, encoding: "utf8"): string;
}
