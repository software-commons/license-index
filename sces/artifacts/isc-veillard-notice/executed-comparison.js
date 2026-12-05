const source = name => load(name);
const json = name => JSON.parse(source(name).source_text);
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const spdx = json("spdx-3290-data-release-tag");
const fixed = source("isc-veillard-spdx-3290-text").source_text;
const detail = json("isc-veillard-spdx-3290-detail");
const positive = source("isc-veillard-applied-notice-reference");
const historical = source("libxml2-v2-9-0-dict-control");
const newerTag = json("libxml2-v2-12-8-tag");
const olderTag = json("libxml2-v2-9-0-tag");
function notice(item) {
    const begin = "Copyright (C) 2003-2012 Daniel Veillard.";
    const end = "IN ANY CONCEIVABLE MANNER.";
    const start = item.source_text.indexOf(begin);
    const stop = item.source_text.indexOf(end, start);
    if (start < 0 || stop < start) throw new Error("Missing bounded notice");
    return item.source_text.slice(start, stop + end.length);
}
function identifies(tag, version, commit, item) {
    return tag.tag === version && tag.object.type === "commit" && tag.object.sha === commit &&
        item.url.endsWith("/" + commit + "/dict.c");
}
const fixedWords = words(fixed);
const positiveWords = words(notice(positive));
const historicalWords = words(notice(historical));
const differences = fixedWords.flatMap((word, i) => word === historicalWords[i] ? [] : [[word, historicalWords[i]]]);
const result = {
    fixedRelease: spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48",
    correctDetail: detail.licenseId === "ISC-Veillard" && detail.isDeprecatedLicenseId === false &&
        detail.licenseText.trimEnd() === fixed.trimEnd(),
    newerEdition: identifies(newerTag, "v2.12.8", "83fce0a3f9ef22c90a980b03bb90cbd364d5c9ab", positive),
    olderEdition: identifies(olderTag, "v2.9.0", "38bbd3412d1c2a2016cf5a1a221ad4010216d28e", historical),
    tokenCounts: [positiveWords.length, fixedWords.length],
    normalizedMatch: fixedWords.length === 77 && same(positiveWords, fixedWords),
    historicalSpellingDifference: historicalWords.length === fixedWords.length && differences.length === 1 &&
        same(differences[0], ["merchantability", "merchantibility"]),
    olderComparisonRejected: !same(historicalWords, fixedWords),
};
text("NOTICE-OBSERVATION " + JSON.stringify({"ISC-Veillard": result}));
