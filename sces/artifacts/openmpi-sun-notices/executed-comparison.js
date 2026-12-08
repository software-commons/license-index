const source = key => load(key);
const json = key => JSON.parse(source(key).source_text);
const words = value => value.replace(/^\s*\(?[1-4][.)]\s+/gmu, "").toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const same = (a, b) => a.length === b.length && a.every((word, index) => word === b[index]);
const spdx = json("spdx-3290-data-release-tag");
const fixedRelease = spdx.tag === "v3.29.0" && spdx.object.sha === "31ba1a50e5397e00a304dbadc76531740e89ee48";
const candidates = [
    {
        id: "BSD-3-Clause-Open-MPI",
        url: "https://raw.githubusercontent.com/open-mpi/ompi/2566b82a200d7fba0b015b78f34874cbbce4c843/LICENSE",
        begin: "Redistribution and use in source and binary forms", end: "POSSIBILITY OF SUCH DAMAGE.",
        marker: "provide no reassurances", context: "Copyright from inclusion of MPICH code", count: 270,
    },
    {
        id: "BSD-3-Clause-Sun",
        url: "https://raw.githubusercontent.com/xmlark/msv/b9316e2f2270bc1606952ea4939ec87fbba157f3/xsdlib/src/main/java/com/sun/msv/datatype/regexp/InternalImpl.java",
        begin: "Copyright (c) 2001-2013", end: "POSSIBILITY OF SUCH DAMAGES.",
        marker: "reproduct", context: "DO NOT ALTER OR REMOVE COPYRIGHT NOTICES OR THIS HEADER.", count: 238,
    },
];
const result = {};
for (const {id, url, begin, end, marker, context, count} of candidates) {
    const slug = id.toLowerCase();
    const applied = source(slug + "-applied-notice-reference");
    const fixed = source(slug + "-spdx-3290-text").source_text;
    const detail = json(slug + "-spdx-3290-detail");
    const start = applied.source_text.indexOf(begin);
    const stop = applied.source_text.indexOf(end, start);
    if (start < 0 || stop < start) throw new Error("Missing bounded notice for " + id);
    const boundEnd = stop + end.length;
    const notice = applied.source_text.slice(start, boundEnd);
    const observed = words(notice);
    const expected = words(fixed);
    const outside = id === "BSD-3-Clause-Open-MPI" ? applied.source_text.slice(boundEnd) : applied.source_text.slice(0, start);
    const changed = id === "BSD-3-Clause-Sun" ? notice.replace(marker, "reproduce") : notice.replace(marker, "provide reassurances");
    result[id] = {
        fixedRelease,
        exactPublisherRevision: applied.url === url,
        correctDetail: detail.licenseId === id && detail.isDeprecatedLicenseId === false && detail.licenseText.trimEnd() === fixed.trimEnd(),
        exactScope: notice.includes(marker) && outside.includes(context) && !notice.includes(context),
        tokenCounts: [observed.length, expected.length],
        normalizedMatch: expected.length === count && same(observed, expected),
        alteredControlRejected: !same(words(changed), expected),
    };
}
text("NOTICE-OBSERVATION " + JSON.stringify(result));
