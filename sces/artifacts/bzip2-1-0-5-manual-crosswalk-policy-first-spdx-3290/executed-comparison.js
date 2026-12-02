const [spec] = [{"comparison":"bounded-html","detail":"bzip2-1-0-5-spdx-3290-text","identifier":"bzip2-1.0.5","manual_range":[4216,6759],"source":"bzip2-1-0-5-publisher-document"}];
const release = JSON.parse(load("spdx-3290-tag").source_text);
const releasePin = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const base64 = load(spec.source).body_base64.replace(/=+$/u, "");
const [start, stop] = spec.manual_range;
let accumulator = 0;
let digits = 0;
let offset = 0;
let section = "";
for (const character of base64) {
    const code = alphabet.indexOf(character);
    if (code < 0) throw new Error("Unexpected Base64 value");
    accumulator = (accumulator << 6) | code;
    digits += 6;
    if (digits >= 8) {
        digits -= 8;
        if (start <= offset && offset < stop) section += String.fromCharCode((accumulator >> digits) & 255);
        offset++;
    }
}
const named = {copy: "©", quot: '"', amp: "&", nbsp: " ", lt: "<", gt: ">"};
const manual = section.replace(/<[^>]*>/gu, " ").replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/giu, (all, entry) => {
    if (entry.startsWith("#x")) return String.fromCodePoint(parseInt(entry.slice(2), 16));
    if (entry.startsWith("#")) return String.fromCodePoint(Number(entry.slice(1)));
    return named[entry.toLowerCase()] ?? all;
});
const words = text => text.replace(/^\s*(?:[1-4][.)]|[a-d][.)])\s+/gmu, "").toLowerCase()
    .replace(/©/gu, "(c)").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const selected = words(manual);
const fixed = words(load(spec.detail).source_text);
const xml = load("bzip2-1-0-5-spdx-obsolescence-xml").source_text;
const xmlRelease = JSON.parse(load("bzip2-spdx-3290-xml-release").source_text);
function deprecated(document) {
    return /<license\b[^>]*licenseId="bzip2-1\.0\.5"[^>]*deprecatedVersion="3\.16"/u.test(document) &&
        /<notes>[\s\S]*?deprecated in favor of bzip2-1\.0\.6[\s\S]*?optional PATENTS statement[\s\S]*?<\/notes>/u.test(document);
}
const results = {};
results[spec.identifier] = {
    releasePin,
    normalizedMatch: same(selected, fixed),
    alteredControlRejected: !same(words(manual.split("PATENTS:", 1)[0]), fixed),
    expectedCount: selected.length === 304,
    manualBoundaryMatches: section.startsWith('<p class="releaseinfo">') &&
        manual.includes("Version 1.0.5 of 10 December 2007") && manual.includes("cannot give any guarantee"),
    tokenCounts: [selected.length, fixed.length],
};
results[spec.identifier + "/deprecation"] = {
    releasePin,
    normalizedMatch: deprecated(xml),
    alteredControlRejected: !deprecated(xml.replace('deprecatedVersion="3.16"', 'deprecatedVersion="4.0"')),
    exactXmlRelease: xmlRelease.sha === "b1dbeb5c8bca21af860a90e187f71d60b84a7a40",
    tokenCounts: [selected.length, fixed.length],
};
text("NOTICE-OBSERVATION " + JSON.stringify(results));
