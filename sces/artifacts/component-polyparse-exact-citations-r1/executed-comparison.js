const spec = {"data":"31ba1a50e5397e00a304dbadc76531740e89ee48","publisher":"polyparse-exception-publisher-document-r1","publisherRange":[610,1029],"release":"spdx-3290-tag-r2","spdx":"polyparse-exception-spdx-3290-text-r1"};
function utf8(text) {
  const encoded = encodeURIComponent(text);
  const output = [];
  for (let pos = 0; pos < encoded.length; pos += 1) {
    if (encoded[pos] === "%") {
      output.push(Number.parseInt(encoded.slice(pos + 1, pos + 3), 16));
      pos += 2;
    } else {
      output.push(encoded.charCodeAt(pos));
    }
  }
  return output;
}
const tag = JSON.parse(load(spec.release).source_text);
const left = utf8(load(spec.publisher).source_text).slice(...spec.publisherRange);
const right = utf8(load(spec.spdx).source_text);
const equal = (a, b) => a.length === b.length && a.every((byte, index) => byte === b[index]);
const answer = {
  normalizedMatch: equal(left, right),
  alteredControlRejected: !equal([0, ...left], right),
  exactRelease: tag.tag === "v3.29.0" && tag.object.type === "commit" && tag.object.sha === spec.data,
  byteCounts: [left.length, right.length],
};
text("COMPONENT-BYTE-OBSERVATION " + JSON.stringify(answer));
