const source = name => load(name);
const json = name => JSON.parse(source(name).source_text);
const words = value => value.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, i) => word === b[i]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const freebsd = json("freebsd-14-3-annotated-tag");
const release = freebsd.tag === "release/14.3.0" && freebsd.object.type === "commit" &&
    freebsd.object.sha === "8c9ce319fef765890ce518cab85d3a470b669849";
const cases = [
    ["BSD-Source-beginning-file", "sys/cam/cam.c", "Copyright (c) 1997 Justin T. Gibbs.", "immediately at the beginning of the file", 196],
    ["BSD-Source-alt-GPL", "sys/dev/aic7xxx/aic7xxx_osm.c", "Redistribution and use in source and binary forms", 'GNU Public License ("GPL").', 195],
];
const result = {};
for (const [id, path, begin, marker, count] of cases) {
    const slug = id.toLowerCase();
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const end = "SUCH DAMAGE.";
    const start = applied.source_text.indexOf(begin);
    const stop = applied.source_text.indexOf(end, start);
    if (start < 0 || stop < start) throw new Error("Missing bounded notice for " + id);
    const notice = applied.source_text.slice(start, stop + end.length);
    const observed = words(notice);
    const expected = words(fixed);
    const scope = id === "BSD-Source-beginning-file" ?
        applied.source_text.slice(0, start).includes("SPDX-License-Identifier: BSD-2-Clause") :
        !/\b(?:version|v)\s*\d/i.test(notice);
    result[id] = {
        fixedRelease,
        exactPublisherRelease: release && applied.url.endsWith("/" + freebsd.object.sha + "/" + path),
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false && detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: notice.includes(marker) && scope,
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(words(notice.replace(marker, "")), expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
