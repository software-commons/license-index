const K = [
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
];
const rotateRight = (word, count) => (word >>> count) | (word << (32 - count));
function sha256(bytes) {
  const hash = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
  const padded = new Uint8Array(Math.ceil((bytes.length + 9) / 64) * 64);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  const input = new DataView(padded.buffer);
  input.setBigUint64(padded.length - 8, BigInt(bytes.length) * 8n);
  const words = new Uint32Array(64);
  for (let offset = 0; offset < padded.length; offset += 64) {
    for (let i = 0; i < 16; i++) words[i] = input.getUint32(offset + i * 4);
    for (let i = 16; i < 64; i++) {
      const x = words[i - 15], y = words[i - 2];
      const s0 = rotateRight(x, 7) ^ rotateRight(x, 18) ^ (x >>> 3);
      const s1 = rotateRight(y, 17) ^ rotateRight(y, 19) ^ (y >>> 10);
      words[i] = words[i - 16] + s0 + words[i - 7] + s1;
    }
    let [a,b,c,d,e,f,g,h] = hash;
    for (let i = 0; i < 64; i++) {
      const choose = (e & f) ^ (~e & g);
      const majority = (a & b) ^ (a & c) ^ (b & c);
      const large0 = rotateRight(a, 2) ^ rotateRight(a, 13) ^ rotateRight(a, 22);
      const large1 = rotateRight(e, 6) ^ rotateRight(e, 11) ^ rotateRight(e, 25);
      const t1 = (h + large1 + choose + K[i] + words[i]) >>> 0;
      const t2 = (large0 + majority) >>> 0;
      [a,b,c,d,e,f,g,h] = [(t1 + t2) >>> 0,a,b,c,(d + t1) >>> 0,e,f,g];
    }
    [a,b,c,d,e,f,g,h].forEach((value, index) => { hash[index] += value; });
  }
  return Array.from(hash, word => word.toString(16).padStart(8,"0")).join("");
}
const pins = {"bytes": 18435, "end": 9665, "excerpt_sha256": "29cf0ede89608b6a64d002ac5d13983e4a05ca27c9bc895bd689b7f3c8f62f5a", "has_explicit_law_qualifier": false, "sha256": "06403f8c2fd53f994c4a424a8eaa65175062afc96422671f60374f4baf16091a", "start": 9190};

const source = load("publisher_notice");
const byteArray = input => Uint8Array.from(encodeURIComponent(input)
    .replace(/%([0-9A-F]{2})/g, (_, hex) => String.fromCharCode(parseInt(hex, 16))), value => value.charCodeAt(0));
const fromBytes = input => decodeURIComponent(Array.from(input, byte => "%" + byte.toString(16).padStart(2, "0")).join(""));
const bytes = byteArray(source.source_text);
const passage = bytes.slice(pins.start, pins.end);
const normalized = fromBytes(passage).replace(/\s+/gu, " ").toLowerCase();
const after = fromBytes(bytes.slice(pins.end)).trimStart().toLowerCase();
const corrupt = passage.slice();
corrupt[corrupt.length - 1] ^= 1;
const result = {
    wholeOriginal: bytes.length === pins.bytes && sha256(bytes) === pins.sha256 && source.sha256 === pins.sha256,
    verifiedPassage: sha256(passage) === pins.excerpt_sha256 &&
        source.ranges.some(range => range.start === pins.start && range.end === pins.end && range.sha256 === pins.excerpt_sha256),
    changedPassageRejected: sha256(corrupt) !== pins.excerpt_sha256 && sha256(passage.slice(1)) !== pins.excerpt_sha256,
    warrantyWording: normalized.startsWith("there is no warranty for ") && normalized.includes("as is") &&
        normalized.includes("otherwise stated in writing"),
    lawQualifierScoped: normalized.includes("extent permitted by applicable law") === pins.has_explicit_law_qualifier,
    liabilityPassageSeparate: after.startsWith("in no event unless"),
};
text("NOTICE-OBSERVATION " + JSON.stringify(result));
