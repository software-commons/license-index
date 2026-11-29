const specifications = [{"count":145,"id":"BSD-4-Clause-Shortened","selection":["Redistribution and use in source and binary forms","fitness for a particular purpose.",true],"url":"https://sources.debian.org/data/main/a/arpwatch/2.1a15-7/arpwatch.c"},{"count":240,"id":"BSD-4-Clause-UC","selection":["Redistribution and use in source and binary forms","possibility of such damage.",true],"url":"https://raw.githubusercontent.com/freebsd/freebsd-doc/989d921f5d4ac8d8b7c831c13b8954ad1901be24/website/content/en/copyright/license.adoc"},{"count":114,"id":"BSD-4.3TAHOE","selection":["Copyright (c) 1987 Regents of the University of California.","fitness for a particular purpose.",false],"url":"https://raw.githubusercontent.com/dspinellis/unix-history-repo/b98826995697c37ced684813f008619460bd7ff8/usr/src/include/sysexits.h"}];
const source = key => load(key);
const json = key => JSON.parse(source(key).source_text);
const words = value => value.toLowerCase().replace(/^\s*[1-4]\.\s*/gmu, "").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
function bounded(value, start, end) {
    const opening = value.indexOf(start);
    const stop = value.toLowerCase().indexOf(end.toLowerCase(), opening);
    if (opening < 0 || stop < opening) throw new Error("Missing scoped notice");
    return value.slice(opening, stop + end.length);
}
const result = {};
for (const {id, url, count, selection} of specifications) {
    const slug = id.toLowerCase().replace(/[^a-z0-9-]/gu, "-");
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const [begin, end, sliceFixed] = selection;
    const notice = bounded(applied.source_text, begin, end);
    const a = words(notice);
    const b = words(sliceFixed ? bounded(fixed, begin, end) : fixed);
    let context;
    if (id === "BSD-4-Clause-UC") {
        const later = applied.source_text.slice(applied.source_text.indexOf(notice) + notice.length);
        context = later.includes("July 22, 1999") &&
            later.includes("those BSD Unix files containing it is hereby deleted in its entirety") &&
            notice.includes("All advertising materials");
    } else {
        const alias = id === "BSD-4.3TAHOE" ? "tahoe-389ds-compat-header" : "arpwatch-debian-package-metadata";
        const other = source(alias).source_text;
        context = same(words(bounded(other, begin, end)), b) &&
            (id === "BSD-4.3TAHOE" ? notice.includes("MERCHANTIBILITY") : other.includes("License: BSD-4-Clause-Shortened"));
    }
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context,
        tokenCounts: [a.length, b.length],
        normalizedMatch: b.length === count && same(a, b),
        alteredControlRejected: !same(["unrelated", ...a.slice(1)], b),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
