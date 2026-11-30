const specifications = [{"count":485,"exception":false,"first":"Copyright (c)","id":"Info-ZIP","last":"own source and binary releases.","scope":{"end":5205,"sha256":"58cfc16e29ae3a8b69a450187980f59e2d58c10f66da4daf44ee78eb0894da43","start":1641},"url":"https://www.glaver.org/infozip/license.html"},{"count":89,"exception":true,"first":null,"id":"LZMA-exception","last":null,"scope":{"end":17344,"sha256":"0207a187e73f986a0d2f337cc09c050cdbccfd7746a16b9d24b14769b29288e1","start":16766},"url":"https://nsis.sourceforge.io/Docs/AppendixI.html"},{"count":130,"exception":false,"first":"This software is provided","id":"Zlib","last":"any source distribution.","scope":{"end":1849,"sha256":"45bc30838a4fd5c23093b4cbf04ac5ed3b9039feb0e7198ea7a0ef7e9230fbf8","start":1007},"url":"https://www.zlib.net/zlib_license.html"},{"count":183,"exception":false,"first":null,"id":"zlib-acknowledgement","last":null,"scope":{"end":4096,"sha256":"523a94b73d88ba3259a78b78941a05f964347c82a63ea20050d25bf0cb2c6e9e","start":2869},"url":"https://docs.nunit.org/2.4.6/license.html"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.replace(/^\s*(?:[1-4][.)]|[a-d][.)])\s+/gm, "")
    .toLowerCase().replaceAll("©", "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((token, index) => token === b[index]);

function visibleScope(source, scope) {
    const bytes = encodeURIComponent(source.source_text).replace(/%([\dA-F]{2})/g,
        (_, hex) => String.fromCharCode(parseInt(hex, 16)));
    if (bytes.length !== source.bytes) throw new Error("Original byte count differs");
    const html = decodeURIComponent(bytes.slice(scope.start, scope.end).replace(/[\s\S]/g,
        letter => "%" + letter.charCodeAt(0).toString(16).padStart(2, "0")));
    const entities = {quot: '"', copy: "©", nbsp: " "};
    return html.replace(/<[^>]*>/g, " ").replace(/&([\w#]+);/g, (_, name) => {
        if (!Object.hasOwn(entities, name)) throw new Error("Unexpected entity " + name);
        return entities[name];
    });
}

function fixedScope(text, first, last) {
    if (first === null) return text;
    const start = text.indexOf(first);
    const pattern = last.split(" ").map(word => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
    const end = new RegExp(pattern).exec(text.slice(start));
    if (start < 0 || !end) throw new Error("Missing generated text boundaries");
    return text.slice(start, start + end.index + end[0].length);
}

const results = {};
for (const {id, scope, url, count, first, last, exception} of specifications) {
    const slug = id.toLowerCase();
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text").source_text;
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const field = exception ? "licenseException" : "license";
    const observed = words(visibleScope(source, scope));
    const expected = words(fixedScope(fixed, first, last));
    results[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail[field + "Id"] === id && detail[field + "Text"] === fixed &&
            detail.isDeprecatedLicenseId === false,
        exactScope: source.ranges.some(entry => entry.start === scope.start && entry.end === scope.end && entry.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: observed.length === count && same(observed, expected),
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(results));
