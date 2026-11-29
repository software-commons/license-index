const specifications = [{"count":267,"exception":false,"first":null,"id":"bzip2-1.0.6","last":null,"scope":{"end":1901,"sha256":"4919cfb14a73cd64fcef67b107613970cf1659a09aa675dba31314f373bc7204","start":0},"url":"https://sources.debian.org/data/main/r/rust-bzip2-sys/0.1.7-2/bzip2-1.0.6/LICENSE"}];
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
    const slug = id.toLowerCase().replaceAll(".", "-");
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
