const specifications = [{"count":32,"first":"Copyright (C) 2008 Micah J. Cowan","id":"FSFAP-no-warranty-disclaimer","last":"this notice are preserved.","scope":{"end":321,"sha256":"293a91a9d03b2d9ddc67fffea7c90970f3a3a59ef1e7332eec532e4b82ce939d","start":102},"url":"https://sources.debian.org/data/main/w/wget/1.21.3-1%2Bdeb12u1/util/trunc.c"},{"count":87,"first":"Copyright (C) 1994","id":"FSFULLRWD","last":"PARTICULAR PURPOSE.","scope":{"end":644,"sha256":"55893ab3933d6b219a1621595f56536fa85dc3f313847216e4cfff3dac5ba079","start":84},"url":"https://sources.debian.org/data/main/a/autoconf/2.69-14/Makefile.in"}];
const release = JSON.parse(load("spdx-3290-data-release-tag").source_text);
const fixedRelease = release.tag === "v3.29.0" &&
    release.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const utf8Length = value => encodeURIComponent(value).replace(/%[\dA-F]{2}/g, "x").length;

const result = {};
for (const {id, scope, url, count, first, last} of specifications) {
    const slug = id.toLowerCase();
    const source = load(slug + "-applied-notice-reference");
    const fixed = load(slug + "-spdx-3290-text");
    const detail = JSON.parse(load(slug + "-spdx-3290-detail").source_text);
    const start = source.source_text.indexOf(first);
    const end = source.source_text.indexOf(last, start) + last.length;
    if (start < 0 || end < start + first.length) throw new Error("Missing notice boundaries");
    const body = source.source_text.slice(start, end).replace(/^\s*\* ?/gm, "");
    const observed = words(body);
    const expected = words(fixed.source_text);
    result[id] = {
        fixedRelease,
        exactSource: source.url === url,
        correctReleaseRecord: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.source_text.trimEnd(),
        exactScope: utf8Length(source.source_text.slice(0, start)) === scope.start &&
            utf8Length(source.source_text.slice(0, end)) === scope.end && source.ranges.some(range =>
                range.start === scope.start && range.end === scope.end && range.sha256 === scope.sha256),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        adjacentNoticeExcluded: id !== "Sun-PPP-2000" ||
            source.source_text.indexOf("Copyright (c) 1994 Paul Mackerras", end) > end,
        alteredControlRejected: !same(["unrelated", ...observed.slice(1)], expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
