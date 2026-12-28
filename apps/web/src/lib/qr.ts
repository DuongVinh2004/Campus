// A QR code (ISO/IEC 18004) of a short ASCII text: byte mode, error correction level M, versions 1 to 13 (331 bytes). Made here because
// what it holds, the secret of a second step, must not travel to a drawing service. qr.test.ts compares it with another encoder.
const ECC = [10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22]; // error correction bytes of a block, by version
const BLOCKS = [1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9];
const FINDER = [true, false, true, true, true, false, true]; // 1011101: what the penalty rule looks for

function times(a: number, b: number): number { // in GF(256) with 0x11d
  let product = 0;
  for (let bit = 7; bit >= 0; bit--) { product = (product << 1) ^ ((product >>> 7) * 0x11d); product ^= ((b >>> bit) & 1) * a; }
  return product;
}

function correction(data: number[], length: number): number[] {
  const divisor: number[] = Array(length).fill(0); divisor[length - 1] = 1;
  for (let i = 0, root = 1; i < length; i++, root = times(root, 2))
    for (let j = 0; j < length; j++) divisor[j] = times(divisor[j], root) ^ (divisor[j + 1] ?? 0);
  const rest: number[] = Array(length).fill(0);
  for (const byte of data) {
    const factor = byte ^ rest.shift()!;
    rest.push(0);
    divisor.forEach((value, i) => { rest[i] ^= times(value, factor); });
  }
  return rest;
}

/** Bytes a symbol of this version holds, data and correction together. */
function capacity(version: number): number {
  const aligned = version < 2 ? 0 : Math.floor(version / 7) + 2;
  const modules = (16 * version + 128) * version + 64 - (aligned ? (25 * aligned - 10) * aligned - 55 : 0) - (version >= 7 ? 36 : 0);
  return Math.floor(modules / 8);
}

function codewords(bytes: number[], version: number): number[] {
  const total = capacity(version), ecc = ECC[version - 1], count = BLOCKS[version - 1], room = total - ecc * count;
  const bits: number[] = [];
  const put = (value: number, length: number) => { for (let i = length - 1; i >= 0; i--) bits.push((value >>> i) & 1); };
  put(4, 4); put(bytes.length, version < 10 ? 8 : 16); bytes.forEach(byte => put(byte, 8));
  put(0, Math.min(4, room * 8 - bits.length)); put(0, (8 - bits.length % 8) % 8);
  const data = Array.from({ length: bits.length / 8 }, (_, i) => bits.slice(i * 8, i * 8 + 8).reduce((sum, bit) => sum * 2 + bit, 0));
  for (let pad = 0xec; data.length < room; pad ^= 0xec ^ 0x11) data.push(pad);
  const long = room % count, short = Math.floor(room / count); // the last `long` blocks hold one byte more
  let from = 0;
  const blocks = Array.from({ length: count }, (_, i) => { const size = short + (i >= count - long ? 1 : 0); from += size; return data.slice(from - size, from); });
  const checks = blocks.map(block => correction(block, ecc)), out: number[] = [];
  for (let i = 0; i <= short; i++) for (const block of blocks) if (i < block.length) out.push(block[i]);
  for (let i = 0; i < ecc; i++) for (const check of checks) out.push(check[i]);
  return out;
}

const MASKS: ((x: number, y: number) => boolean)[] = [
  (x, y) => (x + y) % 2 === 0, (_, y) => y % 2 === 0, x => x % 3 === 0, (x, y) => (x + y) % 3 === 0,
  (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0, (x, y) => (x * y) % 2 + (x * y) % 3 === 0,
  (x, y) => ((x * y) % 2 + (x * y) % 3) % 2 === 0, (x, y) => ((x + y) % 2 + (x * y) % 3) % 2 === 0,
];

/** How hard a mask would be to read (the four rules of the standard); the lowest wins. */
function penalty(dark: boolean[][]): number {
  const size = dark.length;
  let points = 0, black = 0;
  const lines = [...dark, ...dark.map((_, x) => dark.map(row => row[x]))];
  for (const line of lines) {
    for (let i = 0, run = 1; i < size; i++, run++) if (line[i] !== line[i + 1]) { if (run >= 5) points += run - 2; run = 0; }
    for (let i = 0; i + 7 <= size; i++) {
      if (!FINDER.every((on, k) => line[i + k] === on)) continue;
      const light = (a: number, b: number) => { for (let k = a; k < b; k++) if (line[k]) return false; return true; }; // outside the symbol is light
      if (light(i - 4, i) || light(i + 7, i + 11)) points += 40;
    }
  }
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    if (dark[y][x]) black++;
    if (y + 1 < size && x + 1 < size && dark[y][x] === dark[y][x + 1] && dark[y][x] === dark[y + 1][x] && dark[y][x] === dark[y + 1][x + 1]) points += 3;
  }
  return points + 10 * Math.floor(Math.abs(black * 20 - size * size * 10) / (size * size));
}

/** The squares of the code, true for a dark one; null when the text is too long or not ASCII. */
export function qrModules(text: string): boolean[][] | null {
  const bytes = Array.from(text, ch => ch.charCodeAt(0));
  const version = ECC.findIndex((ecc, i) => (4 + (i < 9 ? 8 : 16) + bytes.length * 8) <= (capacity(i + 1) - ecc * BLOCKS[i]) * 8) + 1;
  if (!version || bytes.some(byte => byte > 126)) return null;
  const size = version * 4 + 17;
  const dark: boolean[][] = Array.from({ length: size }, () => Array(size).fill(false));
  const fixed: boolean[][] = Array.from({ length: size }, () => Array(size).fill(false));
  const set = (x: number, y: number, on: boolean) => { if (x >= 0 && y >= 0 && x < size && y < size) { dark[y][x] = on; fixed[y][x] = true; } };

  for (let i = 0; i < size; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
  for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]])
    for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) { const ring = Math.max(Math.abs(dx), Math.abs(dy)); set(cx + dx, cy + dy, ring !== 2 && ring !== 4); }
  const count = version < 2 ? 0 : Math.floor(version / 7) + 2, step = count > 1 ? Math.ceil((version * 4 + 4) / (count * 2 - 2)) * 2 : 0;
  const at = Array.from({ length: count }, (_, i) => i === 0 ? 6 : size - 7 - (count - 1 - i) * step);
  at.forEach((cy, i) => at.forEach((cx, j) => {
    if ((i === 0 && j === 0) || (i === 0 && j === count - 1) || (i === count - 1 && j === 0)) return; // where the corners are
    for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) set(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
  }));
  if (version >= 7) {
    let rest = version;
    for (let i = 0; i < 12; i++) rest = (rest << 1) ^ ((rest >>> 11) * 0x1f25);
    const bits = (version << 12) | rest;
    for (let i = 0; i < 18; i++) { const a = size - 11 + i % 3, b = Math.floor(i / 3), on = ((bits >>> i) & 1) === 1; set(a, b, on); set(b, a, on); }
  }
  const format = (mask: number) => { // level M is 00, so the five bits are the mask alone
    let rest = mask;
    for (let i = 0; i < 10; i++) rest = (rest << 1) ^ ((rest >>> 9) * 0x537);
    const bits = ((mask << 10) | rest) ^ 0x5412, on = (i: number) => ((bits >>> i) & 1) === 1;
    for (let i = 0; i <= 5; i++) set(8, i, on(i));
    set(8, 7, on(6)); set(8, 8, on(7)); set(7, 8, on(8));
    for (let i = 9; i < 15; i++) set(14 - i, 8, on(i));
    for (let i = 0; i < 8; i++) set(size - 1 - i, 8, on(i));
    for (let i = 8; i < 15; i++) set(8, size - 15 + i, on(i));
    set(8, size - 8, true);
  };
  format(0); // holds the place

  const words = codewords(bytes, version);
  let bit = 0;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let row = 0; row < size; row++) for (let side = 0; side < 2; side++) {
      const x = right - side, y = ((right + 1) & 2) === 0 ? size - 1 - row : row;
      if (!fixed[y][x] && bit < words.length * 8) { dark[y][x] = ((words[bit >>> 3] >>> (7 - (bit & 7))) & 1) === 1; bit++; }
    }
  }
  const flip = (mask: number) => { for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (!fixed[y][x] && MASKS[mask](x, y)) dark[y][x] = !dark[y][x]; };
  let best = 0, lowest = Infinity;
  for (let mask = 0; mask < 8; mask++) {
    flip(mask); format(mask);
    const points = penalty(dark);
    if (points < lowest) { best = mask; lowest = points; }
    flip(mask);
  }
  flip(best); format(best);
  return dark;
}

/** The dark squares as one path, in units of a square, with the light border of four that a reader needs. */
export function qrPath(text: string): { size: number; path: string } | null {
  const dark = qrModules(text);
  if (!dark) return null;
  return { size: dark.length + 8, path: dark.flatMap((row, y) => row.map((on, x) => on ? `M${x + 4} ${y + 4}h1v1h-1z` : "")).join("") };
}
