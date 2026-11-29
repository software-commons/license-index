const specifications = [{"count":231,"id":"BSD-4-Clause","url":"https://raw.githubusercontent.com/github/choosealicense.com/400bea62df033e3adf6ea05d1c6a96c8b507bb83/_licenses/bsd-4-clause.txt"},{"count":75,"id":"BSD-4.3RENO","url":"https://raw.githubusercontent.com/gcc-mirror/gcc/04696df09633baf97cdbbdd6e9929b9d472161d3/libiberty/strcasecmp.c"}];
const source = key => load(key);
const body = key => source(key).source_text;
const json = key => JSON.parse(body(key));
const words = value => value.toLowerCase().replace(/^\s*[1-4][.)]\s*/gmu, "").match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
function bounded(value, begin, end) {
    const first = value.indexOf(begin);
    const last = end === null ? value.length : value.toLowerCase().indexOf(end, first);
    if (first < 0 || last < first) throw new Error("Missing notice boundaries");
    return value.slice(first, last + (end?.length ?? 0));
}
const result = {};
for (const {id, url, count} of specifications) {
    const slug = id.toLowerCase().replace(/[^a-z0-9-]/gu, "-");
    const applied = source(slug + "-applied-notice-reference");
    const fixed = body(slug + "-spdx-3290-text");
    const detail = json(slug + "-spdx-3290-detail");
    let a, b, context, control;
    if (id === "BSD-4-Clause") {
        const start = "Redistribution and use in source and binary forms";
        const original = words(bounded(applied.source_text, start, null));
        const index = original.indexOf("project");
        if (index < 0 || index !== original.lastIndexOf("project")) throw new Error("Unexpected placeholder");
        a = [...original.slice(0, index), "the", "organization", ...original.slice(index + 1)];
        b = words(bounded(fixed, start, null));
        const named = body("bsd-generic-named-regents-control");
        const namedWords = words(bounded(named, start, "possibility of such damage."));
        context = original.length === 230 && !same(original, b) && named.includes("July 22, 1999");
        control = !same(namedWords, b);
    } else {
        const start = "Copyright (c) 1987 Regents of the University of California.";
        a = words(bounded(applied.source_text, start, "without express or implied warranty."));
        b = words(fixed);
        const different = body("bsd-reno-reconstructed-control");
        context = applied.source_text === body("bsd-reno-binutils-mirror") &&
            applied.source_text.includes("5.5 (Berkeley)") && different.includes("5.9 (Berkeley)");
        control = !same(words(bounded(different, start, "fitness for a particular purpose.")), b);
    }
    result[id] = {
        fixedRelease,
        exactSource: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false &&
            detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: context,
        tokenCounts: [a.length, b.length],
        normalizedMatch: b.length === count && same(a, b),
        alteredControlRejected: control && !same(["unrelated", ...a.slice(1)], b),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
