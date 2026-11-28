import { describe, expect, it } from "vitest";
import { qrMatrix } from "./qr";

const render = (m: boolean[][]) => m.map((r) => r.map((c) => (c ? "#" : ".")).join("")).join("\n");

/** Golden: "HELLO WORLD" at mask 0 (version 1). Decode-verified with OpenCV by tools/qr_verify.py. */
const HELLO_MASK0 = `
#######..##.#.#######
#.....#.##..#.#.....#
#.###.#.....#.#.###.#
#.###.#...##..#.###.#
#.###.#.##..#.#.###.#
#.....#..#..#.#.....#
#######.#.#.#.#######
..........###........
#.#.#.#..#.#....#..#.
#.#..#...##...##...#.
#...#.#####.##.######
#.##...####.....#..#.
#.##..###...#####.#..
........####.#....##.
#######...##...##.###
#.....#..####..#....#
#.###.#.####..#.#.#..
#.###.#....#..###.##.
#.###.#.#.#.#.#.#.#.#
#.....#...##....#..#.
#######.##.##.##..###`.trim();

/** The 15 format bits around the top-left finder (ISO 18004 §7.9), unmasked with 0x5412. */
function formatBits(m: boolean[][]): number {
  const at = (r: number, c: number) => (m[r][c] ? 1 : 0);
  let v = 0;
  for (let i = 0; i < 15; i++) {
    const bit = i < 6 ? at(i, 8) : i === 6 ? at(7, 8) : i === 7 ? at(8, 8) : i === 8 ? at(8, 7) : at(8, 14 - i);
    v |= bit << i;
  }
  return v ^ 0x5412;
}

/** BCH(15,5) remainder with generator 0x537: zero for a valid format word. */
function bchRemainder(v: number): number {
  for (let i = 14; i >= 10; i--) if ((v >> i) & 1) v ^= 0x537 << (i - 10);
  return v;
}

describe("qrMatrix", () => {
  it("reproduces the known matrix", () => {
    expect(render(qrMatrix("HELLO WORLD", 0))).toBe(HELLO_MASK0);
  });

  it("is deterministic and sized 17 + 4 * version", () => {
    expect(qrMatrix("a")).toEqual(qrMatrix("a"));
    expect(qrMatrix("a")).toHaveLength(21);
    expect(qrMatrix("x".repeat(30))).toHaveLength(29); // version 3
    expect(qrMatrix("q".repeat(100))).toHaveLength(41); // version 6
  });

  it("draws finder patterns, timing and the dark module", () => {
    for (const text of ["a", "https://x.example/#/provision/" + "A".repeat(43)]) {
      const m = qrMatrix(text);
      const n = m.length;
      for (const [r0, c0] of [
        [0, 0],
        [0, n - 7],
        [n - 7, 0],
      ]) {
        for (let r = 0; r < 7; r++)
          for (let c = 0; c < 7; c++) {
            const ring = Math.max(Math.abs(r - 3), Math.abs(c - 3));
            expect(m[r0 + r][c0 + c], `${text} finder ${r0},${c0} @${r},${c}`).toBe(ring !== 2);
          }
      }
      for (let i = 8; i < n - 8; i++) {
        expect(m[6][i]).toBe(i % 2 === 0);
        expect(m[i][6]).toBe(i % 2 === 0);
      }
      expect(m[n - 8][8]).toBe(true);
    }
  });

  it("writes a valid BCH-protected format word naming the mask used", () => {
    for (const mask of [0, 1, 2, 3, 4, 5, 6, 7]) {
      const f = formatBits(qrMatrix("dialdeck", mask));
      expect(bchRemainder(f), `mask ${mask}`).toBe(0);
      expect((f >> 10) & 7, `mask ${mask}`).toBe(mask);
    }
    const auto = formatBits(qrMatrix("dialdeck"));
    expect(bchRemainder(auto)).toBe(0);
  });

  it("handles UTF-8 and rejects oversize payloads", () => {
    expect(() => qrMatrix("é€漢".repeat(10))).not.toThrow();
    expect(() => qrMatrix("z".repeat(500))).toThrow(/too long/);
  });
});
