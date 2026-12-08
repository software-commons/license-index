const specifications = [{"affero":true,"catalogName":"Affero General Public License v1.0","count":2674,"deprecated":true,"id":"AGPL-1.0","scope":{"end":24432,"sha256":"83e59824327a3dfd02a8d69679e846cded764d50b8c989d3beb18a135fb1812f","start":5676},"url":"https://web.archive.org/web/20190826200024id_/http://www.affero.org/oagpl.html"},{"affero":true,"catalogName":"Affero General Public License v1.0 only","count":2674,"deprecated":false,"id":"AGPL-1.0-only","scope":{"end":24432,"sha256":"83e59824327a3dfd02a8d69679e846cded764d50b8c989d3beb18a135fb1812f","start":5676},"url":"https://web.archive.org/web/20190826200024id_/http://www.affero.org/oagpl.html"},{"affero":true,"catalogName":"Affero General Public License v1.0 or later","count":2674,"deprecated":false,"id":"AGPL-1.0-or-later","scope":{"end":24432,"sha256":"83e59824327a3dfd02a8d69679e846cded764d50b8c989d3beb18a135fb1812f","start":5676},"url":"https://web.archive.org/web/20190826200024id_/http://www.affero.org/oagpl.html"},{"affero":false,"catalogName":"Server Side Public License, v 1","count":4795,"deprecated":false,"id":"SSPL-1.0","scope":{"end":30608,"sha256":"09d99ca61eb07873d5334077acba22c33e7f7d0a9fa08c92734e0ac8430d6e27","start":0},"url":"https://raw.githubusercontent.com/mongodb/mongo/a214562511e6e919ca14c258a158f0df4b60214a/LICENSE-Community.txt"},{"affero":false,"catalogName":"copyleft-next 0.3.0","count":1534,"deprecated":false,"id":"copyleft-next-0.3.0","scope":{"end":10571,"sha256":"fb1e982dc26f539d1ba48ab2e7ba16e9d573fa9e4cdca3a36c47ceb2b42f8cb1","start":0},"url":"https://raw.githubusercontent.com/copyleft-next/copyleft-next/50961c6ca090a9fd55a9650f698010e0fb836122/Releases/copyleft-next-0.3.0"},{"affero":false,"catalogName":"copyleft-next 0.3.1","count":1544,"deprecated":false,"id":"copyleft-next-0.3.1","scope":{"end":10637,"sha256":"022cd683fdf2b2a3566501e75e3036c44b75283ebeab2e058e67cd7c0ced9998","start":0},"url":"https://raw.githubusercontent.com/copyleft-next/copyleft-next/50961c6ca090a9fd55a9650f698010e0fb836122/Releases/copyleft-next-0.3.1"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);

function afferoScope(source, scope) {
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    const encoded = source.body_base64;
    if (source.body_encoding !== "base64" || !/^[A-Za-z0-9+/]+={0,2}$/u.test(encoded) || encoded.length % 4) {
        throw new Error("Expected complete archive bytes");
    }
    let buffer = 0;
    let bits = 0;
    let bytes = "";
    for (const letter of encoded.replace(/=+$/u, "")) {
        buffer = (buffer << 6) | alphabet.indexOf(letter);
        bits += 6;
        if (bits < 8) continue;
        bits -= 8;
        bytes += String.fromCharCode((buffer >>> bits) & 255);
    }
    if (bytes.length !== source.bytes) throw new Error("Archive byte count differs");
    const selected = bytes.slice(scope.start, scope.end);
    if (/[^\x00-\x7f©]|&(?:[A-Za-z]+|#\w+);/u.test(selected)) throw new Error("Unexpected archive encoding");
    return selected.replace(/<[^>]*>/g, " ");
}

const result = {};
for (const spec of specifications) {
    const {id, scope, url, count, affero, catalogName, deprecated} = spec;
    const slug = id.toLowerCase().replaceAll(".", "-");
    const source = load(affero ? "affero-march-2002-applied-notice-reference" : slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text");
    const xml = id === "SSPL-1.0";
    const metadata = load(slug + (xml ? "-spdx-3290-xml" : "-spdx-3290-detail")).source_text;
    const detail = xml ? null : JSON.parse(metadata);
    const body = affero ? afferoScope(source, scope) : source.source_text;
    const observed = words(body);
    const expected = words(fixed.source_text);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: xml ? metadata.includes('licenseId="SSPL-1.0"') && metadata.includes("<text>") :
            detail.licenseId === id && detail.name === catalogName && detail.isDeprecatedLicenseId === deprecated &&
            detail.licenseText.trimEnd() === fixed.source_text.trimEnd(),
        exactScope: (affero || scope.start === 0 && scope.end === source.bytes) && source.ranges.some(range =>
            range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
