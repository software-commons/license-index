const specifications = [{"count":96,"first":"Copyright (c) 2001 by Sun Microsystems","id":"Sun-PPP","last":"WARRANTIES OF MERCHANTIBILITY AND FITNESS FOR A PARTICULAR PURPOSE.","scope":{"end":723,"sha256":"bd1b42f4a72a5609f3b5caa19fcd117114bd69986d95ccf7ae21e7f1fe44683a","start":74},"url":"https://raw.githubusercontent.com/ppp-project/ppp/4dc474cacfa045d1ee1b10c388d8c864e3ed3b30/pppd/eap.c"},{"count":93,"first":"Copyright (c) 2000 by Sun Microsystems","id":"Sun-PPP-2000","last":"DISTRIBUTING THIS SOFTWARE OR ITS DERIVATIVES","scope":{"end":817,"sha256":"d5378d4e7df7ed81699c4b82282fb1c0316a05eecf11d27870102f9f942d7f99","start":169},"url":"https://raw.githubusercontent.com/ppp-project/ppp/4fb319056f168bb8379865b91b4fd3e1ada73f1e/modules/ppp_ahdlc.c"},{"count":36,"first":"Copyright (C) 1993 by Sun Microsystems","id":"SunPro","last":"is preserved.","scope":{"end":322,"sha256":"9282794d51dac8925dd1e0ac0b538f878a9e97192378737a3c7bd3c1998c9763","start":63},"url":"https://raw.githubusercontent.com/freebsd/freebsd-src/4ba6fd2ef5a739b6fdc955890d27e07ae8794fb3/lib/msun/src/e_acosh.c"}];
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
