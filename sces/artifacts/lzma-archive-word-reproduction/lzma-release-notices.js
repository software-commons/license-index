'use strict';

const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');

const pins = {
  release911: [20397, 'ae6f7968663c266491274ecad7c059bb65148084e11febb494b27a80c9f3de20'],
  release920: [20398, 'ecf55f6328ffab36ec2702904e92128a9a2c237a9576922b347d129bb793e521'],
  spdx: [2869, '53d55ff5eb4e06c11cb1226cba10f8c13bc33b76dddbb030cef7fee29329c23f'],
};
const bounds = {release911: [581, 827], release920: [581, 831]};
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const decoder = new TextDecoder('utf-8', {fatal: true});
const input = JSON.parse(readFileSync(0, 'utf8'));
const originals = {};
for (const [name, [size, expected]] of Object.entries(pins)) {
  const raw = Buffer.from(input[name], 'base64');
  if (raw.length !== size || hash(raw) !== expected) throw new Error('Original bytes differ from their exact pin');
  originals[name] = raw;
}

function orderedWords(text) {
  return text.replace(/^[ \t]*[12]\)[ \t]+/gm, '').toLowerCase().match(/[\p{L}\p{N}]+/gu);
}

const passages = {};
const words = {};
for (const [name, [start, end]] of Object.entries(bounds)) {
  const passage = originals[name].subarray(start, end);
  const text = decoder.decode(passage);
  if (!text.startsWith('LICENSE\r\n') || !text.trimEnd().endsWith('library)')) {
    throw new Error('Archive notice boundaries differ');
  }
  passages[name] = {start, end, sha256: hash(passage)};
  words[name] = orderedWords(text);
}
const expected = orderedWords(JSON.parse(decoder.decode(originals.spdx)).licenseText);
const identical = (first, second) => first.length === second.length && first.every((word, index) => word === second[index]);
if (expected.length !== 39 || !identical(words.release911, expected)) throw new Error('9.11 ordered words differ');
const insertion = expected.findIndex((word, index) => word !== words.release920[index]);
if (insertion < 1 || words.release920[insertion - 1] !== 'lzma' || words.release920[insertion] !== 'sdk' ||
    !identical(words.release920.toSpliced(insertion, 1), expected)) {
  throw new Error('9.20 differs beyond the single SDK insertion');
}
process.stdout.write(JSON.stringify({
  method_sha256: hash(readFileSync(__filename)),
  original_sha256: Object.fromEntries(Object.entries(originals).map(([name, raw]) => [name, hash(raw)])),
  passages,
  spdx_ordered_words: expected.length,
  release920_words: words.release920.length,
  inserted_word: 'SDK',
}) + '\n');
