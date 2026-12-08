const specifications = [{"count":35,"first":"Copying and distribution of this file","id":"FSFAP","last":"without any warranty.","scope":{"end":3233,"sha256":"5516f619be8ae0e35996bf8eb11593b5f35a15774be13d1d947026a4422da80a","start":3009},"url":"https://www.gnu.org/prep/maintain/html_node/License-Notices-for-Other-Files.html"},{"count":29,"first":"Copyright (C) 1992-1996, 1998-2012","id":"FSFUL","last":"permission to copy, distribute and modify it.","scope":{"end":4201,"sha256":"656115c930c222bccc14a97043db942e19312d919a9f41b09d28d440b6ef9a1a","start":3997},"url":"https://fedoraproject.org/wiki/Special:Export/Licensing/FSF_Unlimited_License"},{"count":36,"first":"Copyright 1996-2006","id":"FSFULLR","last":"modifications, as long as this notice is preserved.","scope":{"end":5276,"sha256":"f58e48d4ad1ce2c3393c328c4134ad17e29001f41aae1a9cf483276e29705b38","start":5028},"url":"https://fedoraproject.org/wiki/Special:Export/Licensing/FSF_Unlimited_License"},{"count":38,"first":"This file is free software","id":"FSFULLRSD","last":"without any warranty.","scope":{"end":419,"sha256":"089eec2b956788c633951a26d19dc3c57837e666c9ee97134bd4d6dcfbe1673e","start":188},"url":"https://raw.githubusercontent.com/coreutils/gnulib/7b08932179d0d6b017f7df01a2ddf6e096b038e3/modules/COPYING"}];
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
