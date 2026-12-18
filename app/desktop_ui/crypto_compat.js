// LANのHTTPではWeb Cryptoの一部だけが使える。乱数の品質は落とさない。
export function canGenerateUUID() {
  return typeof globalThis.crypto?.randomUUID === 'function' ||
    typeof globalThis.crypto?.getRandomValues === 'function';
}

function hex(bytes) {
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

export function randomUUID() {
  if (typeof globalThis.crypto?.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const id = hex(bytes);
  return [id.slice(0,8), id.slice(8,12), id.slice(12,16), id.slice(16,20), id.slice(20)].join('-');
}

// SHA-256 (FIPS 180-4)。端末内の保存キーと画像検証で同じバイト列を照合する。
const K = new Uint32Array([
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
]);

const rotr = (x, n) => (x >>> n) | (x << (32 - n));

function sha256(bytes) {
  const state = new Uint32Array([
    0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19,
  ]);
  const words = new Uint32Array(64);
  function compress(view, offset) {
    for (let i = 0; i < 16; i++) words[i] = view.getUint32(offset + 4*i);
    for (let i = 16; i < 64; i++) {
      const x = words[i-15], y = words[i-2];
      const s0 = rotr(x,7) ^ rotr(x,18) ^ (x >>> 3);
      const s1 = rotr(y,17) ^ rotr(y,19) ^ (y >>> 10);
      words[i] = words[i-16] + s0 + words[i-7] + s1;
    }
    let [a,b,c,d,e,f,g,h] = state;
    for (let i = 0; i < 64; i++) {
      const sum1 = rotr(e,6) ^ rotr(e,11) ^ rotr(e,25);
      const choice = (e & f) ^ (~e & g);
      const t1 = h + sum1 + choice + K[i] + words[i];
      const sum0 = rotr(a,2) ^ rotr(a,13) ^ rotr(a,22);
      const majority = (a & b) ^ (a & c) ^ (b & c);
      h = g; g = f; f = e; e = (d + t1) >>> 0;
      d = c; c = b; b = a; a = (t1 + sum0 + majority) >>> 0;
    }
    state[0] += a; state[1] += b; state[2] += c; state[3] += d;
    state[4] += e; state[5] += f; state[6] += g; state[7] += h;
  }

  // 大きな画像全体のコピーを避け、末尾の1〜2ブロックだけを別途確保する。
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const end = bytes.length - bytes.length % 64;
  for (let offset = 0; offset < end; offset += 64) compress(view, offset);
  const tail = new Uint8Array(bytes.length - end < 56 ? 64 : 128);
  tail.set(bytes.subarray(end));
  tail[bytes.length - end] = 0x80;
  const last = new DataView(tail.buffer);
  last.setUint32(tail.length - 8, Math.floor(bytes.length / 0x20000000));
  last.setUint32(tail.length - 4, bytes.length * 8);
  for (let offset = 0; offset < tail.length; offset += 64) compress(last, offset);
  return Array.from(state, word => word.toString(16).padStart(8, '0')).join('');
}

export async function sha256Hex(input) {
  if (typeof globalThis.crypto?.subtle?.digest === 'function') {
    return hex(new Uint8Array(await crypto.subtle.digest('SHA-256', input)));
  }
  return sha256(input instanceof Uint8Array ? input : new Uint8Array(input));
}
