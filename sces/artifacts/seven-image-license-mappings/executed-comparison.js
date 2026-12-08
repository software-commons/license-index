const specifications = [{"count":691,"deprecated":false,"dropTitle":true,"edits":[],"id":"IJG","scope":{"end":9812,"sha256":"3a9abe42a0c861cd39f030974ba2e1d32daab627981af76997da73ff9707272b","start":5571},"url":"https://raw.githubusercontent.com/libjpeg-turbo/ijg/5ead57a34a398aa798f35bd7a6abad19b2e453e2/README"},{"count":262,"deprecated":false,"dropTitle":false,"edits":[],"id":"IJG-short","scope":{"end":18946,"sha256":"e70386057c33d9f97a664150eb0a43121cddc2dbce10463c98be01d53466062c","start":17315},"url":"https://raw.githubusercontent.com/libjpeg-turbo/ijg/cc7150e281999ac2642e21f13e2c160f68b1d675/README"},{"count":425,"deprecated":false,"dropTitle":false,"edits":[],"id":"JasPer-2.0","scope":{"end":2744,"sha256":"edf9f4257cc33a1f396f9b062ca4a01dca7c79747c7d85b8947e603e5166760e","start":0},"url":"https://www.ece.uvic.ca/~frodo/jasper/LICENSE"},{"count":666,"deprecated":false,"dropTitle":false,"edits":[{"end":309,"fixed":["digger"],"source":["dilger"],"start":308}],"id":"Libpng","scope":{"end":4200,"sha256":"eb1dc1541f3053633b737185e0fa24d5a5ed69e7c4a93d4db3235c436dbc6033","start":0},"url":"https://raw.githubusercontent.com/pnggroup/libpng/df68ef4d5e1fc90a4def8a52f87096a2d95d7530/LICENSE"},{"count":567,"deprecated":false,"dropTitle":false,"edits":[],"id":"libpng-1.6.35","scope":{"end":5338,"sha256":"a8d9ed5f77e2f5803a17882aec92f1f5ba7de0d44ee77ef64a86fa70d2d65369","start":1637},"url":"https://raw.githubusercontent.com/pnggroup/libpng/eddf9023206dc40974c26f589ee2ad63a4227a1e/LICENSE"},{"count":233,"deprecated":false,"dropTitle":false,"edits":[{"end":79,"fixed":["event"],"source":["even"],"start":78}],"id":"libpng-2.0","scope":{"end":1637,"sha256":"2e35ff12660d9ec2d304cd894b0ff7f31624d972394436efa281af32b768b321","start":85},"url":"https://raw.githubusercontent.com/pnggroup/libpng/eddf9023206dc40974c26f589ee2ad63a4227a1e/LICENSE"},{"count":182,"deprecated":false,"dropTitle":false,"edits":[],"id":"libtiff","scope":{"end":1165,"sha256":"791abf361392949409674e2a2c715cf2c964048aa1761930ab3522539b35961a","start":19},"url":"https://gitlab.com/libtiff/libtiff/-/raw/b2dbe7cbc86860d25acecf658047f46d65959b16/LICENSE.md"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().replaceAll("©", "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((token, index) => token === b[index]);

function scopedUtf8(source, start, end) {
    const bytes = encodeURIComponent(source.source_text).replace(/%([\dA-F]{2})/g,
        (_, hex) => String.fromCharCode(parseInt(hex, 16)));
    if (bytes.length !== source.bytes) throw new Error("Original byte count differs");
    return decodeURIComponent(bytes.slice(start, end).replace(/[\s\S]/g,
        letter => "%" + letter.charCodeAt(0).toString(16).padStart(2, "0")));
}

function reconcile(observed, changes) {
    const result = observed.slice();
    for (const change of changes.slice().reverse()) {
        if (!same(result.slice(change.start, change.end), change.source)) throw new Error("Unexpected text variation");
        result.splice(change.start, change.end - change.start, ...change.fixed);
    }
    return result;
}

const result = {};
for (const {id, scope, url, count, dropTitle, deprecated, edits} of specifications) {
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text").source_text;
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const observed = words(scopedUtf8(source, scope.start, scope.end));
    const expected = words(dropTitle ? fixed.slice(fixed.indexOf("\n") + 1) : fixed);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === deprecated && detail.licenseText === fixed,
        exactScope: source.ranges.some(entry => entry.start === scope.start && entry.end === scope.end && entry.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: observed.length === count && same(reconcile(observed, edits), expected),
        alteredControlRejected: !same(reconcile(["unrelated", ...observed.slice(1)], edits), expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
