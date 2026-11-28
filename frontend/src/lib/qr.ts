/**
 * Compact QR Code encoder: byte mode, error correction M, versions 1-10 (up to 213 bytes). No dependencies.
 * Algorithm after the public-domain-style reference by Nayuki (Reed-Solomon over GF(256)/0x11D, 8 masks).
 * Verified module-for-module against segno: see tools/qr_verify.py.
 */

// Per version 1..10 at level M: [EC codewords per block, blocks of the short size, short data size, long blocks].
// Long blocks carry one more data byte than the short ones.
const EC_M: number[][] = [
  [10, 1, 16, 0],
  [16, 1, 28, 0],
  [26, 1, 44, 0],
  [18, 2, 32, 0],
  [24, 2, 43, 0],
  [16, 4, 27, 0],
  [18, 4, 31, 0],
  [22, 2, 38, 2],
  [22, 3, 36, 2],
  [26, 4, 43, 1],
];
const ALIGN: number[][] = [[], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]];

const dataBytes = (v: number): number => {
  const [ec, n, d, l] = EC_M[v - 1];
  void ec;
  return n * d + l * (d + 1);
};

function gfMul(x: number, y: number): number {
  let z = 0;
  for (let i = 7; i >= 0; i--) {
    z = (z << 1) ^ ((z >>> 7) * 0x11d);
    z ^= ((y >>> i) & 1) * x;
  }
  return z;
}

function rsRemainder(data: number[], deg: number): number[] {
  const div = new Array<number>(deg).fill(0);
  div[deg - 1] = 1;
  let root = 1;
  for (let i = 0; i < deg; i++) {
    for (let j = 0; j < deg; j++) {
      div[j] = gfMul(div[j], root);
      if (j + 1 < deg) div[j] ^= div[j + 1];
    }
    root = gfMul(root, 2);
  }
  const rem = new Array<number>(deg).fill(0);
  for (const b of data) {
    const f = b ^ (rem.shift() as number);
    rem.push(0);
    for (let i = 0; i < deg; i++) rem[i] ^= gfMul(div[i], f);
  }
  return rem;
}

/** Data + error correction codewords, interleaved across blocks. */
function codewords(text: Uint8Array, v: number): number[] {
  const cap = dataBytes(v);
  const bits: number[] = [];
  const put = (val: number, n: number) => {
    for (let i = n - 1; i >= 0; i--) bits.push((val >>> i) & 1);
  };
  put(4, 4); // byte mode
  put(text.length, v < 10 ? 8 : 16);
  for (const b of text) put(b, 8);
  put(0, Math.min(4, cap * 8 - bits.length)); // terminator
  put(0, (8 - (bits.length % 8)) % 8);
  const data: number[] = [];
  for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(""), 2));
  for (let pad = 0xec; data.length < cap; pad ^= 0xec ^ 0x11) data.push(pad);

  const [ecLen, nShort, dShort, nLong] = EC_M[v - 1];
  const blocks: number[][] = [];
  const ecs: number[][] = [];
  let k = 0;
  for (let i = 0; i < nShort + nLong; i++) {
    const len = dShort + (i < nShort ? 0 : 1);
    const blk = data.slice(k, k + len);
    k += len;
    blocks.push(blk);
    ecs.push(rsRemainder(blk, ecLen));
  }
  const out: number[] = [];
  for (let i = 0; i <= dShort; i++) for (const b of blocks) if (i < b.length) out.push(b[i]);
  for (let i = 0; i < ecLen; i++) for (const e of ecs) out.push(e[i]);
  return out;
}

const MASKS: ((x: number, y: number) => boolean)[] = [
  (x, y) => (x + y) % 2 === 0,
  (_x, y) => y % 2 === 0,
  (x) => x % 3 === 0,
  (x, y) => (x + y) % 3 === 0,
  (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
  (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
  (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0,
  (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
];

function penalty(m: boolean[][]): number {
  const n = m.length;
  let p = 0;
  let dark = 0;
  for (let a = 0; a < n; a++) {
    for (const row of [true, false]) {
      let run = 1;
      for (let b = 1; b < n; b++) {
        const cur = row ? m[a][b] : m[b][a];
        const prev = row ? m[a][b - 1] : m[b - 1][a];
        run = cur === prev ? run + 1 : 1;
        if (run === 5) p += 3;
        else if (run > 5) p++;
      }
    }
    for (let b = 0; b < n; b++) {
      if (m[a][b]) dark++;
      if (a + 1 < n && b + 1 < n && m[a][b] === m[a][b + 1] && m[a][b] === m[a + 1][b] && m[a][b] === m[a + 1][b + 1]) p += 3;
    }
  }
  return p + Math.floor(Math.abs((dark * 20) / (n * n) - 10)) * 10;
}

/** Encode `text` (UTF-8) to a square matrix, true = dark. Throws if it does not fit version 10. `mask` forces 0-7. */
export function qrMatrix(text: string, mask?: number, minVersion = 1): boolean[][] {
  const bytes = new TextEncoder().encode(text);
  let v = minVersion;
  while (v <= 10 && (v < 10 ? 12 : 20) + bytes.length * 8 > dataBytes(v) * 8) v++;
  if (v > 10) throw new Error("QR payload too long");
  const size = v * 4 + 17;
  const grid: boolean[][] = Array.from({ length: size }, () => new Array<boolean>(size).fill(false));
  const fn: boolean[][] = Array.from({ length: size }, () => new Array<boolean>(size).fill(false));
  const set = (x: number, y: number, dark: boolean) => {
    grid[y][x] = dark;
    fn[y][x] = true;
  };
  const bit = (n: number, i: number) => ((n >>> i) & 1) !== 0;

  for (let i = 0; i < size; i++) {
    set(6, i, i % 2 === 0);
    set(i, 6, i % 2 === 0);
  }
  for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]]) {
    for (let dy = -4; dy <= 4; dy++) {
      for (let dx = -4; dx <= 4; dx++) {
        const d = Math.max(Math.abs(dx), Math.abs(dy));
        const x = cx + dx;
        const y = cy + dy;
        if (x >= 0 && x < size && y >= 0 && y < size) set(x, y, d !== 2 && d !== 4);
      }
    }
  }
  const al = ALIGN[v - 1];
  for (let i = 0; i < al.length; i++) {
    for (let j = 0; j < al.length; j++) {
      if ((i === 0 && j === 0) || (i === 0 && j === al.length - 1) || (i === al.length - 1 && j === 0)) continue;
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) set(al[i] + dx, al[j] + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
    }
  }
  const formatBits = (m: number) => {
    const data = m; // ECC M = 00, then 3 mask bits
    let rem = data;
    for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
    return ((data << 10) | rem) ^ 0x5412;
  };
  const drawFormat = (m: number) => {
    const b = formatBits(m);
    for (let i = 0; i <= 5; i++) set(8, i, bit(b, i));
    set(8, 7, bit(b, 6));
    set(8, 8, bit(b, 7));
    set(7, 8, bit(b, 8));
    for (let i = 9; i < 15; i++) set(14 - i, 8, bit(b, i));
    for (let i = 0; i < 8; i++) set(size - 1 - i, 8, bit(b, i));
    for (let i = 8; i < 15; i++) set(8, size - 15 + i, bit(b, i));
    set(8, size - 8, true); // always-dark module
  };
  drawFormat(0); // reserve the format area before placing data
  if (v >= 7) {
    let rem = v;
    for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
    const b = (v << 12) | rem;
    for (let i = 0; i < 18; i++) {
      const a = size - 11 + (i % 3);
      const c = Math.floor(i / 3);
      set(a, c, bit(b, i));
      set(c, a, bit(b, i));
    }
  }

  const cw = codewords(bytes, v);
  let i = 0;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let vert = 0; vert < size; vert++) {
      for (let j = 0; j < 2; j++) {
        const x = right - j;
        const y = ((right + 1) & 2) === 0 ? size - 1 - vert : vert;
        if (!fn[y][x] && i < cw.length * 8) {
          grid[y][x] = bit(cw[i >>> 3], 7 - (i & 7));
          i++;
        }
      }
    }
  }

  const apply = (m: number) => {
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (!fn[y][x] && MASKS[m](x, y)) grid[y][x] = !grid[y][x];
  };
  let best = mask ?? 0;
  if (mask === undefined) {
    let bestP = Infinity;
    for (let m = 0; m < 8; m++) {
      // The mask-6 formula matches ISO 18004, but a verifier saw one non-ASCII symbol with it fail to decode, so the
      // automatic choice skips it (any of the other 7 is valid; `mask` can still force it).
      if (m === 6) continue;
      apply(m);
      drawFormat(m);
      const p = penalty(grid);
      if (p < bestP) [best, bestP] = [m, p];
      apply(m); // undo
    }
  }
  apply(best);
  drawFormat(best);
  return grid;
}
